# -*- coding: utf-8 -*-
"""
Тесты src/ocr/ocr.py.

Тесты, которым нужен Tesseract (с языками rus / kir), пропускаются, если его нет.
Остальные (типы, размеры, страницы, ошибки) работают без Tesseract.

Шрифт для генерации картинок: DejaVuSans, иначе Segoe UI / Arial / ... с буквами ү ө ң.
Свой шрифт можно задать переменной окружения OCR_TEST_FONT (путь к .ttf).
"""
import difflib
import os
import shutil
from io import BytesIO

import pymupdf
import pytesseract
import pytest
from PIL import Image, ImageDraw, ImageFont

from src import config
from src.ocr import ocr as ocr_module
from src.ocr.ocr import DocumentError, extract_text

# --- Пропуск тестов без Tesseract ---------------------------------------------


def _tesseract_found() -> bool:
    cmd = getattr(config, "TESSERACT_CMD", "") or ""
    return bool(cmd) and (os.path.isfile(cmd) or shutil.which(cmd) is not None)


def _installed_langs() -> set:
    if not _tesseract_found():
        return set()
    try:
        return set(pytesseract.get_languages(config=""))
    except Exception:
        return set()


_LANGS = _installed_langs()
needs_rus = pytest.mark.skipif(
    "rus" not in _LANGS, reason="Tesseract или языковые данные rus не найдены"
)
needs_kir = pytest.mark.skipif(
    not {"kir", "rus"} <= _LANGS, reason="Tesseract или языковые данные kir+rus не найдены"
)

# --- Тестовые данные ----------------------------------------------------------

RU_LINES = [
    "Справка о месте жительства",
    "Иванов Иван Иванович",
    "Дата рождения: 01.02.1990",
]
KY_LINES = [
    "Кыргыз Республикасы",
    "Төрөлгөн жери: Бишкек шаары",
    "Үй-бүлөлүк абалы: үйлөнгөн",
]

_FONT_CANDIDATES = [
    "DejaVuSans.ttf",
    "segoeui.ttf",
    "arial.ttf",
    "calibri.ttf",
    "times.ttf",
    "LiberationSans-Regular.ttf",
]


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    """Фиксируем лимиты, чтобы тесты не зависели от значений в боевом config.py."""
    monkeypatch.setattr(config, "MAX_DOC_BYTES", 10 * 1024 * 1024, raising=False)
    monkeypatch.setattr(config, "MAX_DOC_PAGES", 3, raising=False)
    monkeypatch.setattr(config, "MAX_IMAGE_PIXELS", 25_000_000, raising=False)


def _glyph_key(font, ch: str):
    """Рисует символ на картинке и возвращает её байты (стабильно в любых версиях Pillow)."""
    im = Image.new("L", (96, 96), 0)
    ImageDraw.Draw(im).text((8, 8), ch, font=font, fill=255)
    return im.tobytes()


def _has_glyphs(font, chars: str) -> bool:
    """Проверяет, что шрифт рисует буквы, а не 'пустой' глиф .notdef."""
    missing_key = _glyph_key(font, "\uffff")
    return all(_glyph_key(font, ch) != missing_key for ch in chars)


@pytest.fixture(scope="session")
def font_path():
    candidates = []
    from_env = os.environ.get("OCR_TEST_FONT")
    if from_env:
        candidates.append(from_env)
    candidates += _FONT_CANDIDATES
    for candidate in candidates:
        try:
            font = ImageFont.truetype(candidate, 48)
        except OSError:
            continue
        if _has_glyphs(font, "үөңҮӨҢ"):
            return candidate
    pytest.skip("Не найден шрифт с буквами ү ө ң (задайте OCR_TEST_FONT)")


def _make_image_bytes(lines, font_path, fmt="PNG") -> bytes:
    """Рисует чёрный текст на белом фоне и возвращает байты PNG/JPEG."""
    size = 48
    font = ImageFont.truetype(font_path, size)
    margin = 40
    line_height = int(size * 1.5)
    img = Image.new("RGB", (1400, margin * 2 + line_height * len(lines)), "white")
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((margin, margin + i * line_height), line, font=font, fill="black")
    buf = BytesIO()
    if fmt == "JPEG":
        img.save(buf, format="JPEG", quality=95)
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


def _pdf_with_text_pages(count: int) -> bytes:
    """PDF с текстовым слоем (латиница, больше 20 символов на странице)."""
    doc = pymupdf.open()
    for i in range(count):
        page = doc.new_page()
        page.insert_text((72, 72), f"This page has an embedded text layer, number {i + 1}.")
    data = doc.tobytes()
    doc.close()
    return data


def _pdf_scan(image_bytes: bytes) -> bytes:
    """PDF-скан: одна страница, только картинка, текстового слоя нет."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=image_bytes)
    data = doc.tobytes()
    doc.close()
    return data


def _write(tmp_path, name: str, data: bytes) -> str:
    target = tmp_path / name
    target.write_bytes(data)
    return str(target)


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _similarity(expected_lines, actual: str) -> float:
    return difflib.SequenceMatcher(None, _norm("\n".join(expected_lines)), _norm(actual)).ratio()


def _assert_code(excinfo, code: str):
    assert excinfo.value.code == code
    assert str(excinfo.value) == code  # в сообщении только код


# --- Тесты без Tesseract -------------------------------------------------------


def test_unsupported_type_by_content(tmp_path):
    # Расширение .pdf, но содержимое не PDF.
    path = _write(tmp_path, "scan.pdf", b"\x00\x01\x02 binary data, definitely not a document")
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru")
    _assert_code(ei, "UNSUPPORTED_TYPE")


def test_type_is_detected_by_magic_bytes_not_extension(tmp_path, monkeypatch):
    # PDF с текстовым слоем под расширением .txt: должен читаться как PDF без OCR.
    def _forbidden(*args, **kwargs):
        raise AssertionError("OCR не должен вызываться для PDF с текстовым слоем")

    monkeypatch.setattr(ocr_module, "_ocr_image", _forbidden)
    path = _write(tmp_path, "document.txt", _pdf_with_text_pages(1))

    result = extract_text(path, "ru")

    assert result["used_ocr"] is False
    assert result["confidence"] is None
    assert len(result["pages"]) == 1
    assert "embedded text layer" in result["pages"][0]


def test_empty_file(tmp_path):
    path = _write(tmp_path, "empty.pdf", b"")
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru")
    _assert_code(ei, "EMPTY_FILE")


def test_file_too_large(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_DOC_BYTES", 1024)
    path = _write(tmp_path, "big.png", b"\x89PNG" + b"\x00" * 2048)
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru")
    _assert_code(ei, "FILE_TOO_LARGE")


def test_file_exactly_at_size_limit_is_not_too_large(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_DOC_BYTES", 1024)
    path = _write(tmp_path, "edge.pdf", b"%PDF" + b"\x00" * 1020)  # ровно 1024 байта
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru")
    assert ei.value.code != "FILE_TOO_LARGE"  # файл битый, но лимит не превышен


def test_too_many_pages(tmp_path):
    path = _write(tmp_path, "four.pdf", _pdf_with_text_pages(4))
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru")
    _assert_code(ei, "TOO_MANY_PAGES")


def test_pages_at_limit_are_allowed(tmp_path):
    path = _write(tmp_path, "three.pdf", _pdf_with_text_pages(3))
    result = extract_text(path, "ru")
    assert len(result["pages"]) == 3
    assert result["used_ocr"] is False


def test_decompression_bomb_is_unsupported_type(tmp_path, monkeypatch):
    # Картинку создаём до понижения лимита Pillow, затем лимит делаем крошечным.
    buf = BytesIO()
    Image.new("L", (50, 50), 255).save(buf, format="PNG")
    path = _write(tmp_path, "bomb.png", buf.getvalue())

    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)  # 2500 px > 2 * 100 -> ошибка

    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru")
    _assert_code(ei, "UNSUPPORTED_TYPE")


def test_corrupt_image(tmp_path):
    path = _write(tmp_path, "broken.png", b"\x89PNG" + b"garbage" * 20)
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru")
    _assert_code(ei, "CORRUPT_FILE")


def test_unknown_language_and_bad_psm(tmp_path):
    path = _write(tmp_path, "a.pdf", _pdf_with_text_pages(1))
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "xx")
    _assert_code(ei, "UNSUPPORTED_LANG")
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru", psm=99)
    _assert_code(ei, "INVALID_PSM")


def test_missing_file_error_has_no_path(tmp_path):
    missing = str(tmp_path / "secret_passport_name.pdf")
    with pytest.raises(DocumentError) as ei:
        extract_text(missing, "ru")
    _assert_code(ei, "READ_ERROR")
    assert "secret_passport_name" not in repr(ei.value)


def test_error_message_does_not_contain_file_name(tmp_path):
    path = _write(tmp_path, "secret_passport_name.pdf", b"")
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru")
    assert "secret_passport_name" not in str(ei.value)
    assert "secret_passport_name" not in repr(ei.value)


def test_tesseract_not_found_is_mapped_to_error_code(tmp_path, monkeypatch):
    buf = BytesIO()
    Image.new("RGB", (100, 100), "white").save(buf, format="PNG")
    path = _write(tmp_path, "white.png", buf.getvalue())
    monkeypatch.setattr(
        pytesseract.pytesseract, "tesseract_cmd", os.path.join(str(tmp_path), "no_such_tesseract.exe")
    )
    with pytest.raises(DocumentError) as ei:
        extract_text(path, "ru")
    _assert_code(ei, "OCR_UNAVAILABLE")


def test_prepare_image_downscales_and_converts_to_gray(monkeypatch):
    monkeypatch.setattr(config, "MAX_IMAGE_PIXELS", 10_000)
    prepared = ocr_module._prepare_image(Image.new("RGB", (400, 400), "white"))
    assert prepared.mode == "L"
    assert prepared.size[0] * prepared.size[1] <= 10_000


def test_prepare_image_transparent_background_becomes_white():
    prepared = ocr_module._prepare_image(Image.new("RGBA", (50, 50), (0, 0, 0, 0)))
    assert prepared.mode == "L"
    assert prepared.getextrema() == (255, 255)


# --- Тесты с Tesseract -----------------------------------------------------------


@needs_rus
@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
@pytest.mark.parametrize("psm", [3, 6])
def test_russian_image(tmp_path, font_path, fmt, psm):
    path = _write(tmp_path, "ru_image.bin", _make_image_bytes(RU_LINES, font_path, fmt))
    result = extract_text(path, "ru", psm=psm)

    assert result["used_ocr"] is True
    assert len(result["pages"]) == 1
    assert isinstance(result["confidence"], float)
    assert 0.0 <= result["confidence"] <= 100.0
    assert _similarity(RU_LINES, result["pages"][0]) >= 0.85


@needs_kir
def test_kyrgyz_image(tmp_path, font_path):
    path = _write(tmp_path, "ky_image.bin", _make_image_bytes(KY_LINES, font_path))
    result = extract_text(path, "ky")

    assert result["used_ocr"] is True
    assert 0.0 <= result["confidence"] <= 100.0
    assert _similarity(KY_LINES, result["pages"][0]) >= 0.8


@needs_rus
def test_scanned_pdf_uses_ocr(tmp_path, font_path):
    pdf = _pdf_scan(_make_image_bytes(RU_LINES, font_path))
    path = _write(tmp_path, "scan.bin", pdf)
    result = extract_text(path, "ru")

    assert result["used_ocr"] is True
    assert isinstance(result["confidence"], float)
    assert _similarity(RU_LINES, result["pages"][0]) >= 0.8


@needs_rus
def test_mixed_pdf_text_page_and_scanned_page(tmp_path, font_path):
    doc = pymupdf.open()
    first = doc.new_page()
    first.insert_text((72, 72), "This page has an embedded text layer for testing.")
    second = doc.new_page()
    second.insert_image(second.rect, stream=_make_image_bytes(RU_LINES, font_path))
    pdf = doc.tobytes()
    doc.close()

    result = extract_text(_write(tmp_path, "mixed.bin", pdf), "ru")

    assert len(result["pages"]) == 2
    assert "embedded text layer" in result["pages"][0]
    assert result["used_ocr"] is True
    assert 0.0 <= result["confidence"] <= 100.0
    assert _similarity(RU_LINES, result["pages"][1]) >= 0.8

# --- Улучшения OCR: чужой OCR-слой в PDF, выравнивание фона, мусор, кыргызские буквы ---


def test_pdf_invisible_ocr_layer_is_ignored(tmp_path, monkeypatch):
    # Скан с невидимым чужим OCR-слоем (render_mode=3) должен распознаваться заново.
    calls = []

    def _fake_ocr(img, lang, psm):
        calls.append(psm)
        return "НАШ OCR", [90.0]

    monkeypatch.setattr(ocr_module, "_ocr_image", _fake_ocr)
    doc = pymupdf.open()
    page = doc.new_page()
    buf = BytesIO()
    Image.new("L", (200, 280), 255).save(buf, format="PNG")
    page.insert_image(page.rect, stream=buf.getvalue())
    page.insert_text((72, 72), "KhIPf bI3 PECTIYEJII garbage text layer from a scanner", render_mode=3)
    path = _write(tmp_path, "scan_with_layer.pdf", doc.tobytes())
    doc.close()

    result = extract_text(path, "ky")

    assert result["pages"] == ["НАШ OCR"]
    assert result["used_ocr"] is True
    assert calls == [config.OCR_PSM]


def test_visible_text_layer_is_still_used(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr_module, "_ocr_image", lambda *a: (_ for _ in ()).throw(AssertionError("OCR не нужен")))
    path = _write(tmp_path, "text.pdf", _pdf_with_text_pages(1))
    assert extract_text(path, "ky")["used_ocr"] is False


def test_flatten_background_whitens_shadow_and_keeps_text():
    # Фон от тёмно-серого к светлому (как тень на фото), посередине чёрная полоса «текста».
    # Пропорции как у страницы: ширина 1600 px, штрих буквы 8 px.
    img = Image.linear_gradient("L").resize((1600, 1200)).point(lambda v: 90 + v // 3)
    ImageDraw.Draw(img).rectangle((200, 600, 1400, 608), fill=20)
    flat = ocr_module._flatten_background(img)
    assert img.getpixel((10, 10)) < 100                                          # было: тёмная тень
    assert flat.getpixel((10, 10)) > 215 and flat.getpixel((10, 1190)) > 215    # стало: фон белый везде
    assert flat.getpixel((800, 604)) < 80                                       # текст тёмный


def test_low_confidence_junk_is_dropped(monkeypatch):
    fake = {
        "text": ["Бишкек", "&©Л48ж.", "/2-", "\\Саат", "шаары"],
        "conf": [95, 0, 21, 3, 90],
        "block_num": [1] * 5, "par_num": [1] * 5, "line_num": [1] * 5,
    }
    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", lambda *a, **k: fake)
    text, confs = ocr_module._ocr_image(Image.new("L", (10, 10), 255), "ru", 3)
    assert text == "Бишкек Саат шаары"
    assert confs == [95.0, 3.0, 90.0]


@pytest.fixture
def tiny_vocab(monkeypatch):
    from src.ocr import ky_fix
    ky = {"жөнүндө": 5000, "жөнү": 2000, "аты": 3000, "үчүн": 9000, "учун": 10, "кеп": 600, "көп": 20000,
          "кызматынын": 800, "орун": 900, "басары": 700, "колу": 500, "бекитүү": 300, "жобону": 200}
    ru = {"жену": 2600, "семенах": 50, "орун": 0}
    monkeypatch.setattr(ky_fix, "_vocab", (ky, ru))
    return ky_fix


def test_ky_fix_restores_letters_and_case(tiny_vocab):
    assert tiny_vocab.fix_text("женунде") == "жөнүндө"
    assert tiny_vocab.fix_text("ЖЕНУНДЕ") == "ЖӨНҮНДӨ"
    assert tiny_vocab.fix_text("Учун бекитуу.") == "Үчүн бекитүү."
    assert tiny_vocab.fix_text("кеп") == "кеп"                 # оба слова настоящие: не трогаем


def test_ky_fix_russian_word_depends_on_line_language(tiny_vocab):
    # «жену» - русское слово; в кыргызской строке это «жөнү».
    ky_line = "кызматынын орун басары (колу) аты-жену"
    assert tiny_vocab.fix_text(ky_line) == "кызматынын орун басары (колу) аты-жөнү"
    assert tiny_vocab.fix_text("Передайте жену и семенах") == "Передайте жену и семенах"


def test_ky_fix_without_vocab_is_noop(monkeypatch):
    from src.ocr import ky_fix
    monkeypatch.setattr(ky_fix, "_vocab", ({}, {}))
    assert ky_fix.fix_text("женунде") == "женунде"
