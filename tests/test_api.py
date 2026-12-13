from fastapi.testclient import TestClient
from src.api.main import app

client = TestClient(app)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["data"]["mock"] is True


def test_translate_to_all_other_languages():
    r = client.post("/api/translate-text", json={"text": "Привет", "source_lang": "ru"})
    assert r.status_code == 200
    tr = r.json()["data"]["translations"]
    assert set(tr) == {"ky", "en", "de"} and tr["de"]["status"] == "ok"


def test_selected_targets_only():
    r = client.post("/api/translate-text", json={"text": "Hi", "source_lang": "en", "target_langs": ["de"]})
    assert list(r.json()["data"]["translations"]) == ["de"]


def test_too_long_text():
    r = client.post("/api/translate-text", json={"text": "а" * 8001, "source_lang": "ru"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "TEXT_TOO_LONG"


def test_empty_text():
    r = client.post("/api/translate-text", json={"text": "   ", "source_lang": "ru"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "EMPTY_TEXT"


def test_validation_error_does_not_echo_input():
    r = client.post("/api/translate-text", json={"text": "СЕКРЕТНЫЙ ПАСПОРТ", "source_lang": "xx"})
    assert r.status_code == 422 and "СЕКРЕТНЫЙ" not in r.text


def test_unknown_document_returns_404():
    assert client.get("/api/documents/abc").status_code == 404
