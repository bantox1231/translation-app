# -*- coding: utf-8 -*-
"""
Тесты режима документов. Tesseract не нужен: OCR подменён заглушкой.
Каждый тест работает в своём временном TMP_DIR и с пустым хранилищем.
"""
import logging
import os
import threading
import time
from pathlib import Path

import pytest

# Режим мок-переводчика включаем ДО импорта приложения (реальная модель не грузится).
os.environ["MOCK_TRANSLATOR"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from src import config  # noqa: E402
from src.api import storage  # noqa: E402
from src.api.main import app  # noqa: E402
from src.documents import service  # noqa: E402
from src.ocr.ocr import DocumentError  # noqa: E402

SECRET_NAME = "secret_passport_ivanov.pdf"
LEAK_MARKERS = ("secret_passport", "SECRET-CONTENT-MARKER")

PDF_BYTES = b"%PDF-1.4\n" + b"0" * 200
PAGES = ["Иванов Иван\nДата рождения: 12.03.1995", "Паспорт AN 1234567"]
SOURCE_TEXT = "\n\n".join(PAGES)

DOCUMENT_ERROR_CODES = [
    "UNSUPPORTED_TYPE", "EMPTY_FILE", "FILE_TOO_LARGE", "TOO_MANY_PAGES",
    "UNSUPPORTED_LANG", "INVALID_PSM", "READ_ERROR", "CORRUPT_FILE",
    "PDF_ENCRYPTED", "OCR_UNAVAILABLE", "OCR_FAILED",
]


# --- Заглушки и фикстуры ---------------------------------------------------------------

class FakeTranslator:
    """Детерминированный переводчик; fn можно подменять в тесте."""

    def __init__(self):
        self.calls = []  # только (src, tgt), без текстов
        self.fn = lambda text: f"DE: {text}"

    def translate(self, text, src, tgt):
        self.calls.append((src, tgt))
        return self.fn(text)


class OcrStub:
    """Заглушка extract_text: Tesseract не нужен."""

    def __init__(self):
        self.pages = list(PAGES)
        self.exception = None
        self.used_ocr = True
        self.confidence = 91.5
        self.calls = []

    def __call__(self, path, lang, psm=6):
        self.calls.append({"path": path, "lang": lang, "psm": psm, "existed": os.path.exists(path)})
        if self.exception is not None:
            raise self.exception
        return {"pages": list(self.pages), "used_ocr": self.used_ocr, "confidence": self.confidence}


@pytest.fixture
def tmp_dir(tmp_path, monkeypatch):
    path = tmp_path / "tmp"
    path.mkdir()
    monkeypatch.setattr(config, "TMP_DIR", path, raising=False)
    return path


@pytest.fixture
def ocr(monkeypatch):
    stub = OcrStub()
    monkeypatch.setattr(service, "extract_text", stub)
    return stub


@pytest.fixture
def translator(monkeypatch):
    fake = FakeTranslator()
    monkeypatch.setattr(service, "translator", fake)
    return fake


@pytest.fixture(autouse=True)
def _setup(tmp_dir, ocr, translator, monkeypatch):
    monkeypatch.setattr(config, "MAX_DOC_BYTES", 10 * 1024 * 1024, raising=False)
    monkeypatch.setattr(config, "MAX_DOC_PAGES", 3, raising=False)
    monkeypatch.setattr(config, "MAX_TEXT_CHARS", 8000, raising=False)
    monkeypatch.setattr(config, "DOC_TTL_SECONDS", 1800, raising=False)
    monkeypatch.setattr(config, "DOC_CLEANUP_INTERVAL", 60, raising=False)
    monkeypatch.setattr(storage, "_docs", {})


@pytest.fixture
def client():
    return TestClient(app)


# --- Помощники ---------------------------------------------------------------------------

def upload(client, content=PDF_BYTES, filename=SECRET_NAME, lang="ru"):
    return client.post(
        "/api/documents",
        files={"file": (filename, content, "application/octet-stream")},
        data={"source_lang": lang},
    )


def wait_done(client, doc_id, timeout=10.0):
    """Опрашивает GET, пока статус не перестанет быть processing."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = client.get(f"/api/documents/{doc_id}").json()["data"]
        if data["status"] != "processing":
            return data
        time.sleep(0.02)
    pytest.fail("обработка не завершилась вовремя")


def make_ready(client) -> str:
    response = upload(client)
    assert response.status_code == 200
    doc_id = response.json()["data"]["id"]
    assert wait_done(client, doc_id)["status"] == "ready"
    return doc_id


def err_code(response) -> str:
    return response.json()["error"]["code"]


def assert_no_leak(response):
    for marker in LEAK_MARKERS:
        assert marker not in response.text


# --- Отклонение загрузок ------------------------------------------------------------------

def test_file_larger_than_limit_is_rejected(client, tmp_dir, ocr):
    content = b"%PDF" + b"0" * config.MAX_DOC_BYTES  # на 4 байта больше лимита
    response = upload(client, content)
    assert response.status_code == 413
    assert err_code(response) == "FILE_TOO_LARGE"
    assert_no_leak(response)
    assert list(tmp_dir.iterdir()) == []
    assert storage._docs == {}
    assert ocr.calls == []


def test_unsupported_type_is_rejected(client, tmp_dir):
    # Двоичные данные неизвестного формата (обычный текст теперь принимается как TXT).
    response = upload(client, b"\x00\x01\x02SECRET-CONTENT-MARKER", filename="notes.txt")
    assert response.status_code == 415
    assert err_code(response) == "UNSUPPORTED_TYPE"
    assert_no_leak(response)
    assert list(tmp_dir.iterdir()) == []
    assert storage._docs == {}


def test_empty_file_is_rejected(client, tmp_dir):
    response = upload(client, b"")
    assert response.status_code == 422
    assert err_code(response) == "EMPTY_FILE"
    assert_no_leak(response)
    assert list(tmp_dir.iterdir()) == []
    assert storage._docs == {}


def test_invalid_source_lang_is_rejected(client, tmp_dir):
    response = upload(client, lang="xx")
    assert response.status_code == 422
    assert err_code(response) == "VALIDATION_ERROR"
    assert_no_leak(response)
    assert list(tmp_dir.iterdir()) == []
    assert storage._docs == {}


# --- Полный цикл ----------------------------------------------------------------------------

def test_full_cycle(client, tmp_dir, ocr, translator, caplog, capsys):
    caplog.set_level(logging.DEBUG)

    response = upload(client, lang="ky")
    assert response.status_code == 200
    doc_id = response.json()["data"]["id"]
    assert len(doc_id) == 32 and set(doc_id) <= set("0123456789abcdef")

    data = wait_done(client, doc_id)
    assert data["status"] == "ready"
    assert data["error_code"] is None
    assert data["source_text"] == SOURCE_TEXT  # страницы склеены через "\n\n"
    assert data["translated_text"] == f"DE: {SOURCE_TEXT}"
    assert data["used_ocr"] is True
    assert data["confidence"] == 91.5
    assert data["mismatches"] == {"missing": [], "extra": []}

    highlights = data["highlights"]
    values = {(h["type"], h["value"]) for h in highlights}
    assert ("date", "12.03.1995") in values
    assert ("number", "AN 1234567") in values
    for h in highlights:
        assert data["source_text"][h["start"]:h["end"]] == h["value"]

    # OCR получил путь вида tmp/<id>.pdf (не имя от пользователя), файл тогда существовал.
    assert len(ocr.calls) == 1
    call = ocr.calls[0]
    assert Path(call["path"]).parent == tmp_dir
    assert Path(call["path"]).name == f"{doc_id}.pdf"
    assert "secret_passport" not in call["path"]
    assert call["existed"] is True
    assert call["lang"] == "ky"
    assert translator.calls == [("ky", "de")]

    # Загруженный файл удалён сразу после OCR.
    assert list(tmp_dir.iterdir()) == []

    # Ни логи приложения, ни stdout/stderr не содержат имени файла и текста.
    own_logs = " ".join(r.getMessage() for r in caplog.records if r.name.startswith("src"))
    captured = capsys.readouterr()
    for text in (own_logs, captured.out, captured.err):
        assert "secret_passport" not in text
        assert "Иванов" not in text


@pytest.mark.parametrize(
    "content,ext",
    [
        (b"%PDF-1.7\n" + b"0" * 50, ".pdf"),
        (b"\x89PNG\r\n\x1a\n" + b"0" * 50, ".png"),
        (b"\xff\xd8\xff\xe0" + b"0" * 50, ".jpg"),
    ],
)
def test_extension_comes_from_signature_not_filename(client, ocr, content, ext):
    response = upload(client, content, filename="whatever.pdf")
    doc_id = response.json()["data"]["id"]
    assert wait_done(client, doc_id)["status"] == "ready"
    assert ocr.calls[0]["path"].endswith(f"{doc_id}{ext}")


def test_mismatches_are_reported(client, translator):
    translator.fn = lambda text: text.replace("1234567", "1234576")  # «ошибка» переводчика
    doc_id = make_ready(client)
    data = client.get(f"/api/documents/{doc_id}").json()["data"]
    assert data["mismatches"] == {
        "missing": [{"type": "number", "value": "AN 1234567"}],
        "extra": [{"type": "number", "value": "AN 1234576"}],
    }


def test_get_unknown_id_returns_404(client):
    response = client.get("/api/documents/" + "0" * 32)
    assert response.status_code == 404
    assert err_code(response) == "NOT_FOUND"


# --- PATCH -------------------------------------------------------------------------------------

def test_patch_recomputes_translation_without_ocr(client, ocr):
    doc_id = make_ready(client)
    new_text = "Петров Пётр\nДата рождения: 01.02.2000"

    response = client.patch(f"/api/documents/{doc_id}/text", json={"source_text": new_text})
    assert response.status_code == 200
    assert response.json() == {"data": {"status": "processing"}}

    data = wait_done(client, doc_id)
    assert data["status"] == "ready"
    assert data["source_text"] == new_text
    assert data["translated_text"] == f"DE: {new_text}"
    assert ("date", "01.02.2000") in {(h["type"], h["value"]) for h in data["highlights"]}
    for h in data["highlights"]:
        assert new_text[h["start"]:h["end"]] == h["value"]
    assert len(ocr.calls) == 1  # OCR при пересчёте не запускается


def test_patch_validation(client):
    doc_id = make_ready(client)
    url = f"/api/documents/{doc_id}/text"

    response = client.patch(url, json={"source_text": ""})
    assert response.status_code == 422 and err_code(response) == "EMPTY_TEXT"

    response = client.patch(url, json={"source_text": "  \n "})
    assert response.status_code == 422 and err_code(response) == "EMPTY_TEXT"

    response = client.patch(url, json={"source_text": "a" * (config.MAX_TEXT_CHARS + 1)})
    assert response.status_code == 413 and err_code(response) == "TEXT_TOO_LONG"

    response = client.patch(f"/api/documents/{'0' * 32}/text", json={"source_text": "текст"})
    assert response.status_code == 404 and err_code(response) == "NOT_FOUND"

    assert client.patch(url, json={}).status_code == 422  # нет поля source_text

    # Документ не изменился.
    data = client.get(f"/api/documents/{doc_id}").json()["data"]
    assert data["status"] == "ready" and data["source_text"] == SOURCE_TEXT


def test_patch_while_processing_returns_busy(client, translator):
    gate = threading.Event()
    translator.fn = lambda text: (gate.wait(5), f"DE: {text}")[1]  # держим рабочий поток
    try:
        doc_id = upload(client).json()["data"]["id"]
        response = client.patch(f"/api/documents/{doc_id}/text", json={"source_text": "текст"})
        assert response.status_code == 409
        assert err_code(response) == "BUSY"
    finally:
        gate.set()
    data = wait_done(client, doc_id)
    assert data["status"] == "ready"
    assert data["source_text"] == SOURCE_TEXT  # отклонённый PATCH ничего не изменил


# --- DELETE и автоочистка -------------------------------------------------------------------------

def test_delete_removes_record_and_files(client, tmp_dir):
    doc_id = make_ready(client)
    other_id = make_ready(client)
    (tmp_dir / f"{doc_id}.pdf").write_bytes(b"x")
    (tmp_dir / f"{doc_id}.part").write_bytes(b"x")
    other_file = tmp_dir / f"{other_id}.pdf"
    other_file.write_bytes(b"x")

    response = client.delete(f"/api/documents/{doc_id}")
    assert response.status_code == 200
    assert response.json() == {"data": {"deleted": True}}

    response = client.get(f"/api/documents/{doc_id}")
    assert response.status_code == 404 and err_code(response) == "NOT_FOUND"
    assert list(tmp_dir.glob(f"{doc_id}.*")) == []
    assert other_file.exists()  # чужие файлы не тронуты
    assert client.get(f"/api/documents/{other_id}").status_code == 200
    assert client.delete(f"/api/documents/{doc_id}").status_code == 404


def test_delete_with_wildcard_id_touches_nothing(client, tmp_dir):
    canary = tmp_dir / "canary.txt"
    canary.write_bytes(b"x")
    response = client.delete("/api/documents/*")
    assert response.status_code == 404
    assert canary.exists()


def test_cleanup_expired_removes_old_documents(client, tmp_dir):
    old_id = make_ready(client)
    fresh_id = make_ready(client)
    (tmp_dir / f"{old_id}.pdf").write_bytes(b"x")

    assert storage.update(old_id, last_access=time.time() - config.DOC_TTL_SECONDS - 10)
    assert storage.cleanup_expired() == 1

    assert client.get(f"/api/documents/{old_id}").status_code == 404
    assert list(tmp_dir.glob(f"{old_id}.*")) == []
    assert client.get(f"/api/documents/{fresh_id}").status_code == 200


def test_purge_tmp_clears_directory_but_keeps_it(tmp_dir):
    (tmp_dir / "a.pdf").write_bytes(b"x")
    sub = tmp_dir / "sub"
    sub.mkdir()
    (sub / "b.png").write_bytes(b"x")

    storage.purge_tmp()

    assert tmp_dir.is_dir()
    assert list(tmp_dir.iterdir()) == []


# --- Ошибки обработки -------------------------------------------------------------------------------

@pytest.mark.parametrize("code", DOCUMENT_ERROR_CODES)
def test_document_error_makes_status_failed(client, tmp_dir, ocr, code):
    ocr.exception = DocumentError(code)
    doc_id = upload(client).json()["data"]["id"]
    data = wait_done(client, doc_id)
    assert data["status"] == "failed"
    assert data["error_code"] == code
    assert data["source_text"] is None
    assert data["translated_text"] is None
    assert data["highlights"] is None
    assert data["mismatches"] is None
    assert list(tmp_dir.iterdir()) == []  # файл удалён и при ошибке


def test_corrupt_file_gives_failed_status(client, ocr):
    ocr.exception = DocumentError("CORRUPT_FILE")
    doc_id = upload(client).json()["data"]["id"]
    response = client.get(f"/api/documents/{doc_id}")
    data = wait_done(client, doc_id)
    assert data["status"] == "failed"
    assert data["error_code"] == "CORRUPT_FILE"
    assert_no_leak(response)


def test_empty_ocr_text_fails_with_empty_text(client, ocr):
    ocr.pages = ["  ", ""]
    doc_id = upload(client).json()["data"]["id"]
    data = wait_done(client, doc_id)
    assert data["status"] == "failed" and data["error_code"] == "EMPTY_TEXT"


def test_too_long_text_is_not_truncated(client, ocr, translator):
    ocr.pages = ["a" * (config.MAX_TEXT_CHARS + 1)]
    doc_id = upload(client).json()["data"]["id"]
    data = wait_done(client, doc_id)
    assert data["status"] == "failed" and data["error_code"] == "TEXT_TOO_LONG"
    assert data["source_text"] is None
    assert translator.calls == []


def test_unexpected_errors_do_not_leak_details(client, ocr, translator):
    def boom(text):
        raise RuntimeError("SECRET-CONTENT-MARKER")

    translator.fn = boom
    doc_id = upload(client).json()["data"]["id"]
    response_data = wait_done(client, doc_id)
    assert response_data["status"] == "failed"
    assert response_data["error_code"] == "TRANSLATION_FAILED"
    assert_no_leak(client.get(f"/api/documents/{doc_id}"))

    translator.fn = lambda text: f"DE: {text}"
    ocr.exception = RuntimeError("SECRET-CONTENT-MARKER")
    doc_id = upload(client).json()["data"]["id"]
    data = wait_done(client, doc_id)
    assert data["status"] == "failed" and data["error_code"] == "INTERNAL_ERROR"
    assert_no_leak(client.get(f"/api/documents/{doc_id}"))


def test_error_responses_do_not_echo_input(client):
    marker = "SECRET-CONTENT-MARKER"
    responses = [
        upload(client, b"\x00\x01" + marker.encode(), filename="secret_passport_ivanov.txt"),
        upload(client, lang=marker),
        client.post("/api/documents", data={"source_lang": marker}),  # нет файла
        client.patch(f"/api/documents/{'0' * 32}/text", json={"source_text": marker}),
        client.patch(
            f"/api/documents/{'0' * 32}/text",
            json={"source_text": marker + "a" * (config.MAX_TEXT_CHARS + 1)},
        ),
        client.get(f"/api/documents/{marker}"),
        client.delete(f"/api/documents/{marker}"),
    ]
    for response in responses:
        assert response.status_code >= 400
        assert_no_leak(response)