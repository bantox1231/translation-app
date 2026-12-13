# -*- coding: utf-8 -*-
"""Правила для бланков вокруг перевода (src/translation/doc_rules.py) и разметка строк-форм."""
from src.translation import doc_rules as d
from src.translation.model import layout_text


def test_fields_split_on_tabs_and_keep_separators():
    assert d.split_fields("Кызмат орду\t\t(колу)\t   \tаты-жөнү") == [
        ("", "Кызмат орду"), ("\t\t", "(колу)"), ("\t   \t", "аты-жөнү")]
    assert not d.has_fields("\tКыргыз Республикасынын Эмгек кодексинин")   # отступ абзаца - не поле


def test_letterless_segments_are_not_translated():
    assert d.no_letters("00.00.0000") and d.no_letters("№ ______") and not d.no_letters("Бишкек ш.")
    assert d.passthrough("№ ______", "de") == "Nr. ______"
    assert d.passthrough("№ ______", "ru") == "№ ______"
    assert d.prepare_source("актовая запись № 345", "de") == "актовая запись Nr. 345"


def test_glossary_whole_segment_and_caps():
    assert d.glossary_lookup("БУЙРУК", "de") == "ANORDNUNG"
    assert d.glossary_lookup("Негизи:", "de") == "Grundlage:"
    assert d.glossary_lookup("(колу)", "de") == "(Unterschrift)"
    assert d.glossary_lookup("Бишкек ш.", "en") == "Bishkek"
    assert d.glossary_lookup("Бул маалымкат берилди.", "de") is None     # только целый сегмент


def test_names_transliterated_like_passport():
    assert d.transliterate("Жээнбеков") == "Zheenbekov"
    assert d.transliterate("Үсөнов") == "Usonov"
    s = d.protect_names("орун басары Асанов Асан Асановичке 2023-жылдын, Негизи: А.А. Асановдун арызы")
    assert "Asanov Asan Asanovich 2023" in s and "A.A. Asanov арызы" in s
    assert d.protect_names("Кыргыз Республикасынын Эмгек кодекси") == "Кыргыз Республикасынын Эмгек кодекси"


def test_output_normalization():
    assert d.normalize_output("der Kirgistanischen Republik und der Kirgischen Republik", "de") == \
        "der Kirgisischen Republik und der Kirgisischen Republik"


def test_layout_text_labels_and_fields():
    layout = layout_text("БУЙРУК\n00.00.0000\t\t\tБишкек ш.\nНегизи: А.А. Асановдун арызы", 40)
    assert layout[0] == [("", ["БУЙРУК"])]
    assert layout[1] == [("", ["00.00.0000"]), ("\t\t\t", ["Бишкек ш."])]
    assert layout[2] == [("", ["Негизи:", "А.А. Асановдун арызы"])]
