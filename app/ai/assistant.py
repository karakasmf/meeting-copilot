"""Cevap önerisi.

Kısayol (varsayılan Ctrl+Alt+Space) ya da sağ paneldeki "Suggest" düğmesiyle
son birkaç dakikanın dökümü ve bağlam dosyaları Claude'a gönderilir; öneri
akarak (streaming) sağ panele yazılır. Bağlam dosyaları 1 saatlik önbelleğe
alınır: ilk istekten sonra her soru çok daha ucuz ve hızlıdır.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..languages import name_of
from .claude import CostTracker, classify_error
from .context import ContextFile, general_folders, load_context

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-sonnet-5-5"

# 5.5 modellerinde Claude cevaptan önce düşünür ve bu düşünme max_tokens'tan yer. Düşünme miktarını
# "effort" belirler; kullanıcı Ayarlar'dan seçer (Fast = low, Balanced = medium). Sınır düşünme + kısa
# cevaba yetecek kadar geniş (yalnızca kullanılan token ödenir).
EFFORT = "low"
EFFORT_CHOICES = [
    ("low", "Fast — answers in a few seconds"),
    ("medium", "Balanced — thinks a bit more, a few seconds slower"),
]
EFFORT_SHORT = {"low": "Fast", "medium": "Balanced"}
MAX_TOKENS = 4000
MAX_TOKENS_BY_EFFORT = {"low": 4000, "medium": 8000}

SYSTEM_PROMPT = """You are a discreet assistant helping the user ("Me") during a live online meeting.
You receive a live speech-recognition transcript ("Them" = other participants, "Me" = the user; it may \
contain recognition errors) and, when available, the user's background documents.

When asked, draft what the user could say next:
- Address the most recent question or topic directed at the user.
- Give 3-5 short bullet points, {language_rule}.
- Every bullet is something the user can say out loud exactly as written: first person ("I…", "we…"), \
spoken words only. Never write instructions to the user in second person or imperative ("Say you like…", \
"Mention that…", "Add that…", "Explain…", "Turn it back:", "Keep it light", "Tip:", "I can say…", \
"Honest answer:"), and no comments about the conversation or about these instructions.
- Right: "I'd say trains are my favourite: relaxed, and I can read on the way." / "Do you travel much for work?" \
Wrong: "Say you like trains." / "Mention your conference trips." / "Keep it light and short."
- Ground facts about the user in the documents. Never invent publications, numbers, dates, places, dishes, \
or experience. If the documents do not cover the topic, still write natural sentences the user can truthfully \
say in general terms (a preference, an opinion, a general interest). Never mention the documents, never say \
what is missing, never address the user, and never add notes in parentheses.
- A follow-up question to the others may be one of the bullets, written as the question itself.
- At most ~90 words. No preamble, no headings.{native_rule}"""

LANGUAGE_AUTO = "in the language the meeting is held in"
LANGUAGE_FIXED = "in {lang}. The meeting is held in {lang}; always write the points in {lang}, even if the \
documents or the request are in another language"

NATIVE_RULE = """
- If the meeting is not in {native}, finish with one line starting with "{native}:" that gives the gist \
in {native}."""


@dataclass
class AnswerChunk:
    req_id: int
    text: str


@dataclass
class AnswerDone:
    req_id: int
    cost: float
    error: str = ""
    latency_first_s: float = 0.0


@dataclass
class AnswerStarted:
    req_id: int
    question: str


_ids = itertools.count(1)


class AnswerAssistant:
    def __init__(
        self,
        client_factory: Callable[[], object],
        cost: CostTracker,
        on_event: Callable[[object], None],
        *,
        model: str = DEFAULT_MODEL,
        context_dir: Path | None = None,
        profile: str = "",
        glossary: Callable[[], str] = lambda: "",
        native: str = "",
        effort: str = EFFORT,
        meeting_language: str = "auto",
    ):
        self.client_factory = client_factory
        self.cost = cost
        self.on_event = on_event
        self.model = model
        self.context_dir = context_dir
        self.profile = profile
        self.glossary = glossary
        self.native = native
        self.effort = effort if effort in EFFORT_SHORT else EFFORT
        self.meeting_language = meeting_language   # "auto" ya da Ayarlar'da seçilen toplantı dili (Them)
        self._client = None
        self._lock = threading.Lock()
        self._current = 0
        self._ctx_sig: tuple = ()
        self._ctx_text = ""
        self.context_files: list[ContextFile] = []

    # ------------------------------------------------------------------
    def reset(self, client_factory: Callable[[], object] | None = None) -> None:
        with self._lock:
            if client_factory is not None:
                self.client_factory = client_factory
            self._client = None

    def cancel(self) -> None:
        self._current = 0

    def context(self) -> tuple[str, list[ContextFile]]:
        """Bağlamı yükler; dosyalar değişmediyse önbellekteki metni kullanır."""
        if not self.context_dir:
            return "", []
        sig_parts = [self.profile]
        for folder in general_folders(self.context_dir) + ([self.context_dir / self.profile] if self.profile else []):
            if folder.is_dir():
                for p in sorted(folder.rglob("*")):
                    if p.is_file():
                        st = p.stat()
                        sig_parts.append((str(p), st.st_mtime, st.st_size))
        sig = tuple(sig_parts)
        if sig != self._ctx_sig:
            self._ctx_text, self.context_files = load_context(self.context_dir, self.profile)
            self._ctx_sig = sig
        return self._ctx_text, self.context_files

    def build_request(self, transcript: list[tuple[str, str]], question: str = "") -> dict:
        native = self.native if self.native not in ("", "off") else ""
        meeting = self.meeting_language if self.meeting_language not in ("", "auto") else ""
        if meeting and meeting == native:      # toplantı zaten çeviri dilinde: özet satırı gereksiz
            native = ""
        rule = NATIVE_RULE.format(native=name_of(native)) if native else ""
        language_rule = LANGUAGE_FIXED.format(lang=name_of(meeting)) if meeting else LANGUAGE_AUTO
        system = [{"type": "text", "text": SYSTEM_PROMPT.format(native_rule=rule, language_rule=language_rule)}]
        ctx, _ = self.context()
        gl = self.glossary()
        extra = []
        if ctx:
            extra.append(f"Background documents about the user:\n{ctx}")
        if gl:
            extra.append(f"Glossary:\n{gl}")
        if extra:
            system.append({"type": "text", "text": "\n\n".join(extra)})
        system[-1]["cache_control"] = {"type": "ephemeral", "ttl": "1h"}

        lines = [f"{spk}: {txt}" for spk, txt in transcript] or ["(no speech yet)"]
        user = "Live transcript (most recent last):\n" + "\n".join(lines)
        if question:
            user += f"\n\nThe user asks you: {question}"
        else:
            user += "\n\nDraft what I could say next."
        return {
            "model": self.model,
            "max_tokens": MAX_TOKENS_BY_EFFORT.get(self.effort, MAX_TOKENS),
            "output_config": {"effort": self.effort},
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }

    def request(self, transcript: list[tuple[str, str]], question: str = "") -> int:
        req_id = next(_ids)
        self._current = req_id
        threading.Thread(target=self._run, args=(req_id, transcript, question), daemon=True,
                         name="answer").start()
        return req_id

    # ------------------------------------------------------------------
    def _client_get(self):
        with self._lock:
            if self._client is None:
                self._client = self.client_factory()
            return self._client

    def _run(self, req_id: int, transcript, question: str) -> None:
        self.on_event(AnswerStarted(req_id, question))
        t0 = time.monotonic()
        first = 0.0
        try:
            req = self.build_request(transcript, question)
            got_text = False
            with self._client_get().messages.stream(**req) as stream:
                for text in stream.text_stream:
                    if self._current != req_id:
                        break  # yeni bir istek geldi, bunu bırak
                    if not first:
                        first = time.monotonic() - t0
                    got_text = got_text or bool(text.strip())
                    self.on_event(AnswerChunk(req_id, text))
                final = stream.get_final_message()
            cost = self.cost.add(self.model, final.usage)
            stop = getattr(final, "stop_reason", "") or ""
            out_tokens = getattr(getattr(final, "usage", None), "output_tokens", 0)
            log.info("Suggestion: model=%s effort=%s first=%.1fs total=%.1fs out_tokens=%s stop=%s",
                     self.model, self.effort, first, time.monotonic() - t0, out_tokens, stop)
            error = ""
            if stop == "refusal":
                error = "Claude declined to answer this request."
            elif not got_text and self._current == req_id:
                error = ("No answer came back (the reply ran out of room). Try again."
                         if stop == "max_tokens" else "No answer came back. Try again.")
            elif stop == "max_tokens":
                self.on_event(AnswerChunk(req_id, " …"))
            self.on_event(AnswerDone(req_id, cost, error=error, latency_first_s=first))
        except Exception as exc:
            info = classify_error(exc)
            log.warning("Cevap önerisi hatası (%s): %s", info.kind, exc)
            self.on_event(AnswerDone(req_id, 0.0, error=info.message))
