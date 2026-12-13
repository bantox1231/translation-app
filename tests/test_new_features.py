"""Тесты разбиения, выбора варианта перевода, определения языка, DOCX/TXT и скачивания.
Модель не нужна (MOCK_TRANSLATOR=1 в conftest.py)."""
import io

import docx
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.ocr.ocr import extract_text
from src.translation import detect as detect_module
from src.translation.model import choose_candidate
from src.translation.splitter import split_text

client = TestClient(app)


# --- разбиение -------------------------------------------------------------------------

def test_abbreviations_do_not_split_sentence():
    text = "Проживает по адресу: г. Бишкек, ул. Токтогула, д. 25. Справка дана."
    assert split_text(text) == [["Проживает по адресу: г. Бишкек, ул. Токтогула, д. 25.", "Справка дана."]]


def test_initials_do_not_split_sentence():
    assert len(split_text("Университет им. Ж. Баласагына выдал диплом.")[0]) == 1


def test_year_abbreviation_can_end_sentence():
    assert split_text("Работает с 01.09.2019 г. Справка дана.") == [["Работает с 01.09.2019 г.", "Справка дана."]]


def test_wrapped_lines_and_hyphens_are_merged():
    text = "Справка выдана по месту\nтребования. Зарегистри-\nрован в г. Ош."
    assert split_text(text) == [["Справка выдана по месту требования.", "Зарегистрирован в г. Ош."]]


def test_form_fields_and_list_items_stay_on_own_lines():
    text = "Фамилия: Иванов\nИмя: Иван\n1) первый пункт\n2) второй"
    assert len(split_text(text)) == 4


def test_long_sentence_is_split_at_comma_first():
    left = " ".join(["слово"] * 30)
    right = " ".join(["другое"] * 30)
    chunks = split_text(f"{left}, {right}.", max_words=40)[0]
    assert chunks == [f"{left},", f"{right}."]


# --- выбор варианта перевода ---------------------------------------------------------

def test_candidate_with_same_numbers_is_preferred():
    src = "Паспорт номер 1234567 выдан 15.06.2018."
    cands = ["Pass Nummer 1234576 ausgestellt am 15.06.2018.", "Pass Nummer 1234567 ausgestellt am 15.06.2018."]
    assert choose_candidate(src, cands) == cands[1]


def test_first_candidate_kept_when_none_matches():
    assert choose_candidate("Доход 45000 сомов.", ["Einkommen 4500 Som.", "Einkommen 450 Som."]) == "Einkommen 4500 Som."


def test_hallucinated_length_is_skipped():
    src = "Токтогула, д."
    cands = ["Ich bin nicht derjenige, der es dir erzählt hat, und ich weiß es nicht genau.", "Toktogul, Haus."]
    assert choose_candidate(src, cands) == "Toktogul, Haus."


# --- определение языка (запасное правило, без файла модели) ----------------------------

@pytest.fixture
def rule_detector(monkeypatch):
    monkeypatch.setattr(detect_module, "_model", False)


@pytest.mark.parametrize("text,lang", [
    ("Бул маалымкат Асанова Айгүлгө берилди жана ал үч ай бою жарактуу.", "ky"),
    ("Справка выдана для предоставления по месту требования.", "ru"),
    ("The certificate is issued for submission to the relevant authority.", "en"),
    ("Die Bescheinigung wurde für die zuständige Stelle ausgestellt.", "de"),
])
def test_rule_detector(rule_detector, text, lang):
    assert detect_module.detect(text)["lang"] == lang


def test_detect_endpoint_and_auto_translation(rule_detector):
    r = client.post("/api/detect", json={"text": "Die Bescheinigung wurde ausgestellt und ist gültig."})
    assert r.status_code == 200 and r.json()["data"]["lang"] == "de"

    r = client.post("/api/translate-text", json={"text": "Мен Бишкекте төрөлгөм жана ушул жерде иштейм."})
    data = r.json()["data"]
    assert data["source_lang"] == "ky" and data["detected"]["lang"] == "ky"
    assert set(data["translations"]) == {"ru", "en", "de"}


def test_single_word_is_not_confident(rule_detector):
    assert detect_module.detect("Привет")["confident"] is False


# --- DOCX и TXT ----------------------------------------------------------------------

def _docx_bytes() -> bytes:
    d = docx.Document()
    d.add_paragraph("Справка выдана Иванову.")
    table = d.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Фамилия"
    table.cell(0, 1).text = "Иванов"
    d.add_paragraph("Действительна 30 дней.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_docx_text_is_extracted_in_order(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes(_docx_bytes())
    result = extract_text(str(path), "auto")
    text = result["pages"][0]
    assert result["used_ocr"] is False
    assert text.index("Справка") < text.index("Фамилия") < text.index("Иванов\n") < text.index("Действительна")


def test_txt_is_read_without_ocr(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes("﻿Маалымкат берилди.".encode("utf-8"))
    assert extract_text(str(path), "auto")["pages"] == ["Маалымкат берилди."]


def test_zip_that_is_not_word_is_rejected(tmp_path):
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("hello.txt", "hi")
    path = tmp_path / "a.zip"
    path.write_bytes(buf.getvalue())
    from src.ocr.ocr import DocumentError
    with pytest.raises(DocumentError) as ei:
        extract_text(str(path), "auto")
    assert ei.value.code == "UNSUPPORTED_TYPE"


# --- скачивание ----------------------------------------------------------------------

def test_export_docx_and_txt():
    body = {"translated_text": "Die Bescheinigung.", "source_text": "Справка.", "source_lang": "ru", "target_lang": "de"}
    r = client.post("/api/export", json={**body, "format": "docx"})
    assert r.status_code == 200 and r.content.startswith(b"PK")
    texts = [p.text for p in docx.Document(io.BytesIO(r.content)).paragraphs]
    assert "Die Bescheinigung." in texts and "Справка." in texts

    r = client.post("/api/export", json={**body, "format": "txt"})
    assert r.status_code == 200 and "Die Bescheinigung." in r.content.decode("utf-8-sig")


def test_export_empty_text_rejected():
    r = client.post("/api/export", json={"translated_text": "  ", "format": "txt"})
    assert r.status_code == 422
