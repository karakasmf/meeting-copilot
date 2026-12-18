"""Canlı çeviri (Claude Haiku).

Her kesinleşen cümle, önceki birkaç cümle bağlam olarak eklenerek seçilen
dile çevrilir. Terim sözlüğü (context/glossary.md) her istekte modele
verilir; dosya toplantı sırasında düzenlenirse bir sonraki cümlede devreye girer.

İstekler küçük bir iş parçacığı havuzunda paralel gider; arayüz çeviriyi
cümle kimliğiyle (utt_id) eşleştirdiği için sıra karışmaz.
"""

from __future__ import annotations

import difflib
import logging
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..languages import name_of
from .claude import CostTracker, classify_error

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-haiku-5-5"
# Düşünme seviyesi (5.5 modellerinde düşünme varsayılan açık). Ayarlardan seçilir:
# Fast = low (altyazı konuşmaya yetişir), Balanced = medium (daha özenli, her satır birkaç saniye geç).
EFFORT = "low"
EFFORT_CHOICES = [
    ("low", "Fast — captions keep up with the speech"),
    ("medium", "Balanced — more careful, each line a few seconds later"),
]
MAX_TOKENS = 1500       # düşünme + çeviri; yalnızca kullanılan ödenir
MAX_TOKENS_BY_EFFORT = {"low": 1500, "medium": 4000}

GLOSSARY_TEMPLATE = """# Glossary / Terim sözlüğü
#
# Çeviride uyulacak kurallar. Bu dosyayı toplantı sırasında da düzenleyebilirsiniz.
# Satır başında # olanlar yorumdur ve modele gönderilmez.
#
# Örnekler:
# Keep in English: API, KPI, SQL, CRM, SaaS
# feature = öznitelik
# deadline = teslim tarihi
# budget = bütçe
"""

SYSTEM_PROMPT = """You translate live subtitles for an online meeting into {target}.
The input is an automatic speech-recognition transcript, so it may contain recognition errors, \
filler words, and it is often a fragment that starts or ends in the middle of a sentence.

Rules:
- Reply with the {target} translation of the text inside <utterance>, wrapped in <t> and </t>. \
Nothing before or after it.
- Always write in {target}. Never repeat the source text, never explain, never correct yourself.
- Translate only the words inside <utterance>. If it starts or ends mid-sentence, translate just that \
fragment; do not repeat or complete words from the recent conversation.
- Use the recent conversation only to resolve references and fix obvious recognition errors.
- Drop fillers (uh, um, you know, like) and false starts.
- Keep technical terms, acronyms, names, and numbers accurate. Follow the glossary when given.
- Be concise and natural, like a good subtitle."""

RETRY_NOTE = ("\n\nYour previous reply was not a {target} translation. Reply only with the {target} "
              "translation inside <t></t>.")

_TAG = re.compile(r"<t>(.*?)(?:</t>|$)", re.S | re.I)
_WORD = re.compile(r"\w+", re.U)


def extract_translation(raw: str) -> str:
    """Model cevabından çeviriyi alır. <t>…</t> birden fazlaysa (model kendini düzelttiyse) sonuncusu."""
    found = [m.strip() for m in _TAG.findall(raw or "") if m.strip()]
    if found:
        return found[-1]
    return re.sub(r"</?t>", "", raw or "", flags=re.I).strip()


def looks_untranslated(source: str, out: str) -> bool:
    """Çeviri kaynak metnin aynısı mı? (Kısa metinler — isim, sayı, "OK" — hariç.)"""
    src = _WORD.findall(source.lower())
    dst = _WORD.findall(out.lower())
    if len(src) <= 3 or not dst:
        return False
    return difflib.SequenceMatcher(None, src, dst).ratio() >= 0.8


@dataclass
class TranslationEvent:
    channel: str
    utt_id: int
    text: str
    target: str
    cost: float
    latency_s: float


class Translator:
    def __init__(
        self,
        client_factory: Callable[[], object],
        on_translation: Callable[[TranslationEvent], None],
        on_status: Callable[[str], None],
        cost: CostTracker,
        *,
        target: str = "off",
        model: str = DEFAULT_MODEL,
        effort: str = EFFORT,
        glossary_path: Path | None = None,
        context_lines: int = 4,
        max_workers: int = 3,
        guard: Callable[[], str | None] = lambda: None,
    ):
        self.client_factory = client_factory
        self.on_translation = on_translation
        self.on_status = on_status
        self.cost = cost
        self.target = target
        self.model = model
        self.effort = effort if effort in MAX_TOKENS_BY_EFFORT else EFFORT
        self.glossary_path = glossary_path
        self._client = None
        self._client_lock = threading.Lock()
        self._context: deque[tuple[str, str]] = deque(maxlen=context_lines)
        self._ctx_lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="translate")
        self._glossary_cache: tuple[float, str] = (-1.0, "")
        self.disabled_reason: str | None = None
        self._last_warning = 0.0
        self.guard = guard  # harcama limiti doluysa sebebini döndürür
        self._guard_notified = False
        self._closed = False

    # ------------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self.target not in ("", "off") and self.disabled_reason is None

    def set_target(self, target: str) -> None:
        self.target = target

    def reset(self, client_factory: Callable[[], object] | None = None) -> None:
        """Yeni API anahtarından sonra: istemciyi yeniden oluştur, hatayı temizle."""
        with self._client_lock:
            if client_factory is not None:
                self.client_factory = client_factory
            self._client = None
        self.disabled_reason = None

    def shutdown(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)

    def add_context(self, speaker: str, text: str) -> None:
        if text:
            with self._ctx_lock:
                self._context.append((speaker, text))

    def submit(self, channel: str, utt_id: int, text: str, language: str, speaker: str) -> bool:
        """Çeviri iste. Gönderildiyse True döner."""
        if self._closed or not self.enabled or not text or len(text.strip()) < 2:
            return False
        target = self.target
        if language and language == target:
            return False  # zaten hedef dilde
        blocked = self.guard()
        if blocked:
            if not self._guard_notified:
                self._guard_notified = True
                self.on_status(f"Warning: translation paused — {blocked}")
            return False
        self._guard_notified = False
        with self._ctx_lock:
            context = [c for c in self._context if c != (speaker, text)]
        t0 = time.monotonic()
        try:
            self._pool.submit(self._work, channel, utt_id, text, target, context, t0)
        except RuntimeError:  # program kapanırken gelen son cümle
            return False
        return True

    # ------------------------------------------------------------------
    def _client_get(self):
        with self._client_lock:
            if self._client is None:
                self._client = self.client_factory()
            return self._client

    def glossary(self) -> str:
        p = self.glossary_path
        if not p or not p.exists():
            return ""
        try:
            mtime = p.stat().st_mtime
            if mtime != self._glossary_cache[0]:
                lines = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines()]
                text = "\n".join(ln for ln in lines if ln and not ln.startswith("#"))
                self._glossary_cache = (mtime, text)
            return self._glossary_cache[1]
        except OSError:
            return ""

    def build_request(self, text: str, target: str, context: list[tuple[str, str]], retry: bool = False) -> dict:
        target_name = name_of(target)
        system = [{"type": "text", "text": SYSTEM_PROMPT.format(target=target_name)}]
        gl = self.glossary()
        if gl:
            system.append({"type": "text", "text": f"Glossary:\n{gl}"})
        system[-1]["cache_control"] = {"type": "ephemeral"}
        parts = []
        if context:
            parts.append("Recent conversation (context only, do not translate):")
            parts += [f"{spk}: {t}" for spk, t in context]
            parts.append("")
        parts.append(f"<utterance>{text}</utterance>")
        content = "\n".join(parts) + (RETRY_NOTE.format(target=target_name) if retry else "")
        return {
            "model": self.model,
            "max_tokens": MAX_TOKENS_BY_EFFORT.get(self.effort, MAX_TOKENS),
            "output_config": {"effort": self.effort},
            "system": system,
            "messages": [{"role": "user", "content": content}],
        }

    def _ask(self, text, target, context, retry: bool = False) -> tuple[str, float]:
        resp = self._client_get().messages.create(**self.build_request(text, target, context, retry))
        raw = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "text") == "text")
        if not raw.strip():
            log.info("Empty translation reply (stop=%s)", getattr(resp, "stop_reason", ""))
        return extract_translation(raw), self.cost.add(self.model, resp.usage)

    def _work(self, channel, utt_id, text, target, context, t0) -> None:
        if self.disabled_reason:
            return
        try:
            out, cost = self._ask(text, target, context)
            if looks_untranslated(text, out):          # kaynağı tekrarladı: bir kez daha, daha kesin iste
                log.info("Translation repeated the source (utt %s); retrying", utt_id)
                out, more = self._ask(text, target, context, retry=True)
                cost += more
                if looks_untranslated(text, out):
                    log.info("Translation dropped (utt %s): still the source text", utt_id)
                    out = ""
            if out:
                self.on_translation(TranslationEvent(channel, utt_id, out, target, cost, time.monotonic() - t0))
            else:
                log.info("No translation for utt %s (%d chars)", utt_id, len(text))
        except Exception as exc:
            info = classify_error(exc)
            log.warning("Çeviri hatası (%s): %s", info.kind, exc)
            if info.fatal:
                self.disabled_reason = info.message
                self.on_status(f"Error: translation stopped — {info.message}")
            elif time.monotonic() - self._last_warning > 10:
                self._last_warning = time.monotonic()
                self.on_status(f"Warning: {info.message}")
