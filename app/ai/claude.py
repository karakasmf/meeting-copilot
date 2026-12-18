"""Claude API yardımcıları: istemci, maliyet hesabı, hata sınıflandırma, bağlantı testi."""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

# USD / milyon token (platform.claude.com fiyat sayfası, Aralık 2026)
PRICES = {
    #                     girdi  çıktı  5dk-önbellek-yazma  önbellek-okuma
    "claude-haiku-5-5":  (0.10, 0.50, 0.125, 0.01),
    "claude-sonnet-5-5": (2.00, 10.0, 2.50, 0.10),
    "claude-opus-5-5":   (4.00, 20.0, 5.00, 0.20),
}
DEFAULT_PRICE = PRICES["claude-sonnet-5-5"]

# Ayarlardaki model seçenekleri: (kimlik, görünen ad)
MODEL_CHOICES = [
    ("claude-haiku-5-5", "Claude Haiku 5.5 — fastest, cheapest"),
    ("claude-sonnet-5-5", "Claude Sonnet 5.5 — higher quality, ~20× cost"),
    ("claude-opus-5-5", "Claude Opus 5.5 — best quality, ~40× cost"),
]


def make_client(api_key: str):
    import anthropic
    return anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=20.0)


def usage_cost(model: str, usage) -> float:
    p_in, p_out, p_cw, p_cr = PRICES.get(model, DEFAULT_PRICE)
    g = lambda name: (getattr(usage, name, 0) or 0)  # noqa: E731
    return (g("input_tokens") * p_in + g("output_tokens") * p_out
            + g("cache_creation_input_tokens") * p_cw + g("cache_read_input_tokens") * p_cr) / 1e6


class UsageLedger:
    """Uygulamanın API harcamasını diske kaydeder (tüm zamanlar ve aylık).

    Not: Claude API kalan bakiyeyi uygulamalara bildirmiyor; gerçek bakiye
    platform.claude.com → Billing sayfasında görülür.
    """

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self.data = {"total_usd": 0.0, "requests": 0, "input_tokens": 0, "output_tokens": 0, "months": {}}
        self._last_save = 0.0
        try:
            if path.exists():
                self.data.update(json.loads(path.read_text(encoding="utf-8")))
        except Exception as exc:
            log.warning("Kullanım kaydı okunamadı: %s", exc)

    def add(self, cost: float, usage) -> None:
        g = lambda name: (getattr(usage, name, 0) or 0)  # noqa: E731
        with self._lock:
            d = self.data
            d["total_usd"] += cost
            month = time.strftime("%Y-%m")
            d.setdefault("months", {})[month] = d["months"].get(month, 0.0) + cost
            d["requests"] += 1
            d["input_tokens"] += g("input_tokens") + g("cache_creation_input_tokens") + g("cache_read_input_tokens")
            d["output_tokens"] += g("output_tokens")
            if time.monotonic() - self._last_save > 5:
                self._save_locked()

    @property
    def this_month(self) -> float:
        return self.data.get("months", {}).get(time.strftime("%Y-%m"), 0.0)

    def save(self) -> None:
        with self._lock:
            self._save_locked()

    def _save_locked(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            self._last_save = time.monotonic()
        except Exception as exc:
            log.warning("Kullanım kaydı yazılamadı: %s", exc)


class CostTracker:
    """Oturum boyunca harcanan tutarı ve token sayısını biriktirir (iş parçacığı güvenli)."""

    def __init__(self, ledger: UsageLedger | None = None):
        self._lock = threading.Lock()
        self.ledger = ledger
        self.total = 0.0
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def add(self, model: str, usage) -> float:
        c = usage_cost(model, usage)
        g = lambda name: (getattr(usage, name, 0) or 0)  # noqa: E731
        with self._lock:
            self.total += c
            self.calls += 1
            self.input_tokens += g("input_tokens") + g("cache_creation_input_tokens") + g("cache_read_input_tokens")
            self.output_tokens += g("output_tokens")
        if self.ledger and (c > 0 or g("output_tokens")):  # demo modunda (sıfır kullanım) kayda geçme
            self.ledger.add(c, usage)
        return c


@dataclass
class APIErrorInfo:
    kind: str        # auth | credit | permission | rate | overloaded | network | other
    message: str
    fatal: bool      # True: anahtar/kredi düzelmeden tekrar denemenin anlamı yok


def classify_error(exc: Exception) -> APIErrorInfo:
    status = getattr(exc, "status_code", None)
    text = str(exc)
    low = text.lower()
    name = type(exc).__name__
    if status == 401 or name == "AuthenticationError":
        return APIErrorInfo("auth", "Invalid API key", True)
    if status == 402 or "credit balance" in low or "billing" in low:
        return APIErrorInfo("credit", "API credit balance too low — add credits at platform.claude.com", True)
    if status == 403 or name == "PermissionDeniedError":
        return APIErrorInfo("permission", "API key has no permission for this model", True)
    if status == 429 or name == "RateLimitError":
        return APIErrorInfo("rate", "Rate limited — retrying shortly", False)
    if status in (500, 502, 503, 529) or name in ("OverloadedError", "InternalServerError"):
        return APIErrorInfo("overloaded", "Claude is temporarily overloaded", False)
    if name in ("APIConnectionError", "APITimeoutError") or "connect" in low or "timed out" in low:
        return APIErrorInfo("network", "No connection to Claude (network)", False)
    return APIErrorInfo("other", text[:160], False)


def test_connection(api_key: str, model: str = "claude-haiku-5-5") -> tuple[bool, str]:
    """Anahtarı ve krediyi 1 tokenlik bir istekle doğrular (maliyeti ihmal edilebilir)."""
    if not api_key:
        return False, "No API key entered"
    try:
        client = make_client(api_key)
        client.messages.create(model=model, max_tokens=1, messages=[{"role": "user", "content": "OK"}])
        return True, "Connected — API key and credits OK"
    except Exception as exc:
        return False, classify_error(exc).message
