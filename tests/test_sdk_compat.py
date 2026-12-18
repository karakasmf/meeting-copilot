"""İsteklerin, kurulu anthropic SDK'sının gerçekten kabul ettiği parametrelerle yapıldığını denetler.
Sahte istemcili testler bunu yakalayamaz (0.4.1'de "temperature" çeviriyi bozmuştu)."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

anthropic = pytest.importorskip("anthropic")
from anthropic.resources.messages import Messages  # noqa: E402

from app.ai.assistant import AnswerAssistant  # noqa: E402
from app.ai.claude import CostTracker  # noqa: E402
from app.ai.translator import Translator  # noqa: E402


def _accepted(fn) -> set[str]:
    params = inspect.signature(fn).parameters
    if any(p.kind is p.VAR_KEYWORD for p in params.values()):
        pytest.skip("SDK accepts **kwargs; nothing to check")
    return set(params) - {"self"}


def test_translator_request_matches_sdk(tmp_path: Path):
    tr = Translator(lambda: None, lambda e: None, lambda s: None, CostTracker(), target="tr",
                    glossary_path=tmp_path / "glossary.txt")
    try:
        req = tr.build_request("Hello there", "tr", [("Them", "Hi")])
    finally:
        tr.shutdown()
    unknown = set(req) - _accepted(Messages.create)
    assert not unknown, f"messages.create() does not accept: {sorted(unknown)}"


def test_assistant_request_matches_sdk(tmp_path: Path):
    a = AnswerAssistant(lambda: None, CostTracker(), lambda e: None, native="tr")
    req = a.build_request([("Them", "What is the timeline?")])
    unknown = set(req) - _accepted(Messages.stream)
    assert not unknown, f"messages.stream() does not accept: {sorted(unknown)}"
