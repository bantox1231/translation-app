from src import config
from src.translation.model import needs_adapter


def test_pairs_with_kyrgyz_use_adapter():
    assert needs_adapter("ky", "de") is True
    assert needs_adapter("ru", "ky") is True
    assert needs_adapter("en", "ky") is True


def test_pairs_without_kyrgyz_do_not_use_adapter():
    assert needs_adapter("ru", "de") is False
    assert needs_adapter("de", "en") is False
    assert needs_adapter("en", "ru") is False


def test_flag_off_means_adapter_everywhere(monkeypatch):
    monkeypatch.setattr(config, "ADAPTER_ONLY_FOR_KY", False)
    assert needs_adapter("ru", "de") is True