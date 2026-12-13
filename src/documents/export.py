"""Файл с результатом перевода (TXT или DOCX) для скачивания.

Файл собирается в памяти и сразу отдаётся: на сервере ничего не сохраняется.
Подписи в файле («Перевод», «Оригинал», названия языков) - на языке интерфейса (ru или ky).
"""
from __future__ import annotations

import datetime
import io

# Названия языков и подписи на языке интерфейса.
_LANG_NAMES = {
    "ru": {"ky": "кыргызский", "ru": "русский", "en": "английский", "de": "немецкий"},
    "ky": {"ky": "кыргызча", "ru": "орусча", "en": "англисче", "de": "немисче"},
}
_LABELS = {
    "ru": {"translation": "Перевод", "original": "Оригинал", "note": "Машинный перевод, требуется проверка"},
    "ky": {"translation": "Котормо", "original": "Түп нуска", "note": "Машиналык котормо, текшерүү талап кылынат"},
}


def _ui(ui_lang: str | None) -> str:
    return ui_lang if ui_lang in _LABELS else "ru"


def _title(source_lang: str | None, target_lang: str | None, ui_lang: str | None = None) -> str:
    ui = _ui(ui_lang)
    names = _LANG_NAMES[ui]
    src = names.get(source_lang or "", source_lang or "?")
    tgt = names.get(target_lang or "", target_lang or "?")
    return f"{_LABELS[ui]['translation']}: {src} → {tgt}"


def to_txt(translated: str, source: str | None, source_lang: str | None, target_lang: str | None,
           ui_lang: str | None = None) -> bytes:
    ui = _ui(ui_lang)
    parts = [_title(source_lang, target_lang, ui), "", translated.strip()]
    if source:
        parts += ["", "-" * 40, _LABELS[ui]["original"] + ":", "", source.strip()]
    # BOM, чтобы Блокнот и Excel в Windows сразу открыли кириллицу правильно
    return ("﻿" + "\n".join(parts) + "\n").encode("utf-8")


def to_docx(translated: str, source: str | None, source_lang: str | None, target_lang: str | None,
            ui_lang: str | None = None) -> bytes:
    import docx
    from docx.shared import Pt

    ui = _ui(ui_lang)
    document = docx.Document()
    style = document.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(12)

    document.add_heading(_title(source_lang, target_lang, ui), level=1)
    meta = document.add_paragraph(datetime.date.today().strftime("%d.%m.%Y") + ". " + _LABELS[ui]["note"])
    meta.runs[0].italic = True
    for line in translated.strip().split("\n"):
        document.add_paragraph(line)
    if source:
        document.add_page_break()
        document.add_heading(_LABELS[ui]["original"], level=2)
        for line in source.strip().split("\n"):
            document.add_paragraph(line)

    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()
