"""Demo modu: Claude'a istek göndermeden çeviri ve cevap önerisinin nerede ve
nasıl göründüğünü test etmek için sahte istemci (run.bat --demo).

Gerçek çeviri yapmaz; sadece arayüzü, akışı ve gecikmeyi taklit eder. Maliyet sıfırdır.
"""

from __future__ import annotations

import re
import time
from types import SimpleNamespace

_ZERO = SimpleNamespace(input_tokens=0, output_tokens=0, cache_creation_input_tokens=0, cache_read_input_tokens=0)


class _Stream:
    def __init__(self, chunks):
        self._chunks = chunks

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @property
    def text_stream(self):
        for c in self._chunks:
            time.sleep(0.15)  # akarak gelişi taklit et
            yield c

    def get_final_message(self):
        return SimpleNamespace(usage=_ZERO)


class _Messages:
    def create(self, **req):
        time.sleep(0.6)  # gerçek çeviri gecikmesine yakın
        target = re.search(r"into (\w+)\.", req["system"][0]["text"])
        lang = target.group(1) if target else "?"
        words = len(re.search(r"<utterance>(.*?)</utterance>", req["messages"][0]["content"], re.S).group(1).split())
        text = (f"DEMO — the {lang} translation of this sentence ({words} words) will appear here. "
                "No request was sent to Claude.")
        return SimpleNamespace(content=[SimpleNamespace(text=text)], usage=_ZERO)

    def stream(self, **req):
        content = req["messages"][0]["content"]
        native = re.search(r'starting with "([^":]+):"', req["system"][0]["text"])
        q = re.search(r"The user asks you: (.*)", content)
        lines = [ln for ln in content.splitlines() if ln.startswith(("Them:", "Me:"))]
        last = lines[-1] if lines else "(no speech yet)"
        chunks = [
            "- **DEMO** — no request was sent to Claude.\n",
            f"- Last line seen: {last[:120]}\n",
            f"- Your request: {q.group(1)[:120]}\n" if q else "- With an API key, talking points appear here.\n",
            "- Context files and glossary would be included.\n\n",
        ]
        if native:
            chunks.append(f"{native.group(1)}: (a one-line gist in {native.group(1)} appears here)")
        return _Stream(chunks)


class DemoClient:
    def __init__(self, *_, **__):
        self.messages = _Messages()
