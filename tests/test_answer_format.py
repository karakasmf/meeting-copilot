"""Cevap panelinde söylenecekler ile yönergelerin ayrılması (0.4.8)."""

from __future__ import annotations

from app.ui.answer_format import NOTE_STYLE, answer_html, classify

USER_EXAMPLE = """- Hearing "In style" is fun; Lion's Head at sunrise sounds beautiful.
- Honest, safe answer for me: I enjoy a mix, comfortable but simple.
- I can say I'm often travelling for conferences, so I try to add a day to explore.
- Last summer I visited Vienna and Graz and really enjoyed both.
- Keep it light and short, then hand the turn back: "How was the climb, was it very crowded at sunrise?"
Turkish: Seyahat tarzını soruyorlar; rahat ama sade seyahat ettiğini söyle."""


def test_coaching_lines_are_marked():
    kinds = [classify(line, "Turkish")[0] for line in USER_EXAMPLE.splitlines()]
    assert kinds == ["speak", "speak", "speak", "speak", "speak", "gist"]
    kind, label, body = classify(USER_EXAMPLE.splitlines()[4])
    assert label.startswith("Keep it light and short, then hand the turn back")   # yönerge soluk
    assert body == '"How was the climb, was it very crowded at sunrise?"'      # soru söylenebilir


def test_label_before_speakable_text_is_dimmed_only():
    kind, label, body = classify("- Honest, safe answer for me: I enjoy a mix, comfortable but simple.")
    assert kind == "speak" and label.startswith("Honest, safe answer for me")
    assert body == "I enjoy a mix, comfortable but simple."
    kind, label, body = classify("- Follow-up question: How was the climb?")
    assert kind == "speak" and label.startswith("Follow-up question") and body == "How was the climb?"


def test_plain_sentences_stay_speakable():
    for line in ("- If they need the report, I can send it tomorrow.",
                 "- Remember the pilot study? It showed the same trend.",
                 "- I'd say trains are my favourite: relaxed and scenic.",
                 "- 1. We start in March.",
                 "- Projenin ilk aşaması mart ayında bitiyor."):
        assert classify(line)[0] == "speak" and classify(line)[1] == "", line


def test_turkish_and_bracketed_notes():
    for line in ("- Kısa tut, sonra sözü geri ver.", "- İpucu: gülümse.", "- (pause briefly here)",
                 "- [Optional] mention the budget", "- Tip: smile.", "- If asked, mention the grant."):
        assert classify(line)[0] == "note", line


def test_html_rendering():
    out = answer_html(USER_EXAMPLE, "Turkish")
    assert out.count("<li") == 5 and out.startswith("<ul")
    assert f"<span style='{NOTE_STYLE}'>Keep it light and short, then hand the turn back:</span>" in out
    assert f"<span style='{NOTE_STYLE}'>Honest, safe answer for me:</span> I enjoy" in out
    assert "<p style='color:#86efac" in out and "Seyahat tarzını" in out  # özet ayrı renkte
    assert "&quot;In style&quot;" in out                                # metin kaçışlanır


def test_html_escapes_and_bold():
    out = answer_html("- **Budget:** <script>alert(1)</script> is fine")
    assert "<script>" not in out and "&lt;script&gt;" in out
    assert "<b>" in out


def test_streaming_partial_line_is_safe():
    assert answer_html("- I enjoy trav") .startswith("<ul")
    assert answer_html("") == ""


def test_speakable_sentence_with_colon_is_not_dimmed():
    assert classify("- My answer is simple: trains.") == ("speak", "", "My answer is simple: trains.")


FOOD_EXAMPLE = """The documents don't mention anything about food or travel experiences, so I can't ground a specific dish. Here is a safe, honest way to answer:
* "One thing I'd mention is a regional dish I tried while travelling." (Name a real dish you actually ate.)
* "Last summer I visited two cities, so local food comes to mind." (Only use this if you did try something there.)
* "There are many regional dishes worth trying."
* Then turn it back: "How was the cookery course? What did you cook?"
"""


def test_preamble_trailing_notes_and_turn_back():
    from app.ui.answer_format import split_trailing_note
    lines = FOOD_EXAMPLE.splitlines()
    assert classify(lines[0])[0] == "note"                                   # önsöz soluk
    assert split_trailing_note(classify(lines[1])[2])[1] == "(Name a real dish you actually ate.)"
    assert split_trailing_note(classify(lines[2])[2])[1].startswith("(Only use this")
    assert split_trailing_note(classify(lines[3])[2])[1] == ""
    assert classify(lines[4])[1] == "Then turn it back:"
    out = answer_html(FOOD_EXAMPLE)
    assert out.startswith(f"<li style='{NOTE_STYLE}'>") is False and f"style='{NOTE_STYLE}'>The documents" in out
    assert f"<span style='{NOTE_STYLE}'>(Name a real dish you actually ate.)</span>" in out


def test_plain_paragraph_answer_stays_speakable():
    """Model madde işareti kullanmazsa normal cümleler soluklaşmasın."""
    assert classify("I really enjoyed the street food in the old town.")[0] == "speak"
    assert classify("Short spoken parenthesis (like this) stays.")[2] == "Short spoken parenthesis (like this) stays."


def test_prompt_forbids_meta_explanations():
    from app.ai.assistant import AnswerAssistant
    from app.ai.claude import CostTracker
    a = AnswerAssistant(lambda: None, CostTracker(), lambda e: None)
    text = a.build_request([("Them", "Favourite food?")])["system"][0]["text"]
    assert "Never mention the documents" in text and "never add notes in parentheses" in text


PUB_EXAMPLE = """* Say you like a small local place with a relaxed atmosphere, where you can sit and talk without rushing.
* Mention that you enjoy traditional food, like home-style dishes, and strong tea afterwards.
* Add that good food and a friendly place matter more to you than anything fancy.
* Turn it back: "Do you have a favourite pub near you? What do you usually order there?"
* Keep it light and short, since this is just small talk before the main meeting."""


def test_second_person_instructions_are_notes():
    rows = [classify(line) for line in PUB_EXAMPLE.splitlines()]
    assert [r[0] for r in rows] == ["note", "note", "note", "speak", "note"]
    assert rows[3][1] == "Turn it back:" and rows[3][2].startswith('"Do you have a favourite pub')


def test_spoken_sentences_starting_with_similar_words_stay_white():
    for line in ("- Say, have you been to the new place downtown?", "- Tell me more about the course!",
                 "- I'd mention the pilot results first.", "- Ben genelde sade ve yerel yemekleri seviyorum.",
                 "- Asked about it before, I'd still pick trains."):
        assert classify(line) == ("speak", "", line[2:]), line


def test_turkish_imperative_lines_are_notes():
    assert classify("- Bütçe konusunda kısa bilgi ver ve sonra soruyu sor.")[0] == "note"
    assert classify("- Projeden kısaca bahset.")[0] == "note"


def test_prompt_shows_right_and_wrong_examples():
    from app.ai.assistant import AnswerAssistant
    from app.ai.claude import CostTracker
    a = AnswerAssistant(lambda: None, CostTracker(), lambda e: None)
    text = a.build_request([("Them", "Q?")])["system"][0]["text"]
    assert 'Right: "I\'d say trains are my favourite' in text and 'Wrong: "Say you like trains."' in text
    assert "first person" in text and '"Mention that…"' in text
