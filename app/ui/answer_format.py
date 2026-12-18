"""Cevap önerisinin HTML'e çevrilmesi.

Sağ paneldeki her şey toplantıda yüksek sesle okunabilir olmalı. Model talimata rağmen
"Keep it short", "Tip:", "Honest answer:" gibi yönlendirme yazarsa bu satırlar (ya da satır
başındaki etiket) soluk ve italik gösterilir; söylenecek cümleler beyaz kalır. Sondaki
"Turkish: …" özet satırı kullanıcının anlaması içindir, çeviri renginde gösterilir.
"""

from __future__ import annotations

import html
import re

SPEAK_COLOR = "#f3f4f6"
NOTE_STYLE = "color:#6b7280;font-style:italic"
GIST_COLOR = "#86efac"

_BULLET = re.compile(r"^\s*(?:[-*•–]|\d+[.)])\s+")
# Satırın tamamı ya da iki noktadan önceki kısmı bir yönerge mi? (İngilizce ve Türkçe sık kalıplar)
_NOTE_LINE = re.compile(
    r"^(?:tip|note|advice|hint|reminder|remember to|optional|keep (?:it|this|your|the)|"
    r"(?:then )?(?:turn|hand|pass|give) (?:it|the (?:turn|question|floor|conversation)) back|"
    r"pause|smile|nod|then (?:ask|hand|pass|turn|add|close|end)|end (?:with|by)|close (?:with|by)|"
    r"you (?:can|could|might) (?:say|add|mention|ask)|say something like|if (?:asked|needed|time allows)|"
    r"only (?:use|say|mention)|use this only|name (?:a|the) |replace |ipucu|İpucu|not:|kısa tut|"
    r"sözü (?:geri )?ver|söyleyebilirsin|diyebilirsin|gerekirse|"
    # İkinci şahısla verilen talimatlar: "Say you like…", "Mention that…", "Add that…"
    r"(?:say|mention|add|explain|share|describe|emphasi[sz]e|stress|highlight|point out|acknowledge|admit|"
    r"express|compliment|offer|note) (?:that|you|your|how|why|what|it|a|an|the|some|something|briefly|"
    r"one|two|both|any|where|when|this)\b|"
    r"(?:tell|thank|ask) (?:them|him|her|the others|about|if|whether)\b|talk (?:about|briefly)\b|"
    r".*\b(?:söyle|bahset|ekle|anlat|vurgula|belirt|sor)[.!]?$|"
    r"\(.*\)$|\[[^\]]{1,30}\])",
    re.IGNORECASE,
)
# Söylenecek cümlenin başına eklenmiş kısa etiket: "Honest, safe answer for me: I enjoy…"
_LABEL = re.compile(
    r"^((?:(?:[\w'’-]+[ ,/]+){0,5}(?:answer|reply|option|tip|note|pivot|opener|closing|follow-?up|"
    r"question|bridge|cevap|yanıt|seçenek|soru)(?:\s+(?:for (?:me|you|this|them)|here|to (?:say|use)))?"
    r"|(?:I|you) (?:can|could) say)"
    r"\s*[:—–]\s+)(.+)$",
    re.IGNORECASE,
)
_NOTE_ONLY = re.compile(r"^(?:tip|note|advice|hint|reminder|optional|ipucu|İpucu|not|öneri)$", re.IGNORECASE)
_PREFIX = re.compile(r"^([^:\"“]{2,90}):\s+(.+)$")
# Madde dışı satırlarda açıklama/önsöz belirtisi
_META = re.compile(
    r"(?:\bdocuments?\b|\btranscript\b|\bcontext files?\b|\bground\b|safe,? (?:and )?honest|honest,? (?:and )?safe|"
    r"\bhere(?:'s| is) (?:a|an|one|how|what|some)\b|\bI (?:can't|cannot|don't have)\b|belge|döküman|:\s*$)",
    re.IGNORECASE,
)
# Madde sonundaki parantez içi not: "… (Name a real dish you actually ate.)"
_TRAILING_NOTE = re.compile(r"^(.*?\S)\s*(\((?:[^()]*\s){2,}[^()]*\))\s*$")


def _inline(text: str) -> str:
    """**kalın** ve *italik* dışında biçim yok; geri kalan her şey kaçışlanır."""
    t = html.escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", t)
    return t


def classify(line: str, gist_label: str = "") -> tuple[str, str, str]:
    """(tür, etiket, metin): tür 'speak' | 'note' | 'gist'. Etiket varsa soluk gösterilir."""
    is_bullet = bool(_BULLET.match(line))
    body = _BULLET.sub("", line).strip()
    if gist_label and body.lower().startswith(gist_label.lower() + ":"):
        return "gist", "", body
    if not is_bullet and _META.search(body):           # "The documents don't mention… Here is a safe way:"
        return "note", "", body
    m = _PREFIX.match(body)
    if m and _NOTE_ONLY.match(m.group(1).strip()):    # "Tip: smile." — tamamı kullanıcıya not
        return "note", "", body
    if m and _NOTE_LINE.match(m.group(1)):             # "Then turn it back: "How was the course?""
        return "speak", m.group(1).strip() + ":", m.group(2).strip()
    if _NOTE_LINE.match(body):
        return "note", "", body
    m = _LABEL.match(body)
    if m:
        return "speak", m.group(1).strip(), m.group(2).strip()
    return "speak", "", body


def split_trailing_note(body: str) -> tuple[str, str]:
    """Söylenecek metin ile sondaki parantez içi notu ayırır."""
    m = _TRAILING_NOTE.match(body)
    return (m.group(1), m.group(2)) if m else (body, "")


def answer_html(text: str, gist_label: str = "") -> str:
    """Model cevabını sağ panel için HTML'e çevirir."""
    items: list[str] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        kind, label, body = classify(raw, gist_label)
        if kind == "note":
            items.append(f"<li style='{NOTE_STYLE}'>{_inline(body)}</li>")
        elif kind == "gist":
            items.append(f"<p style='color:{GIST_COLOR};margin-top:6px'>{_inline(body)}</p>")
        else:
            prefix = f"<span style='{NOTE_STYLE}'>{_inline(label)}</span> " if label else ""
            body, note = split_trailing_note(body)
            suffix = f" <span style='{NOTE_STYLE}'>{_inline(note)}</span>" if note else ""
            items.append(f"<li style='color:{SPEAK_COLOR}'>{prefix}{_inline(body)}{suffix}</li>")
    out, in_list = [], False
    for it in items:                       # ardışık <li>'leri tek listede topla
        if it.startswith("<li"):
            if not in_list:
                out.append("<ul style='margin:0 0 0 -12px'>")
                in_list = True
        elif in_list:
            out.append("</ul>")
            in_list = False
        out.append(it)
    if in_list:
        out.append("</ul>")
    return "".join(out)
