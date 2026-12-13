# -*- coding: utf-8 -*-
"""
OCR и извлечение текста из документов (PDF, PNG, JPEG).

Безопасность:
  * тип файла определяется по первым байтам, расширение и имя файла не используются;
  * файл читается один раз в память (с ограничением размера), дальше работаем с байтами;
  * тексты, имена файлов и пути не попадают ни в логи, ни в сообщения исключений:
    DocumentError несёт только код ошибки;
  * защита Pillow от decompression bomb не отключается (Image.MAX_IMAGE_PIXELS не трогаем).
"""
from __future__ import annotations

import io
import math

import pymupdf
import pytesseract
from PIL import Image, ImageOps

from src import config

# Путь к tesseract.exe берём из конфига (один раз при импорте модуля).
pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD

# --- Константы модуля --------------------------------------------------------

# Сигнатуры файлов (первые байты).
_PDF_MAGIC = b"%PDF"
_PNG_MAGIC = b"\x89PNG"
_JPEG_MAGIC = b"\xff\xd8\xff"

# Если на странице PDF меньше стольких непробельных символов, считаем, что текстового слоя нет.
_MIN_TEXT_CHARS = 20

# Разрешение, в котором отрисовываются страницы PDF без текстового слоя.
_PDF_RENDER_DPI = 300

# Наш код языка -> языки Tesseract.
_TESS_LANGS = {"ky": "kir+rus", "ru": "rus"}

# Допустимые режимы сегментации страницы Tesseract (0 - только OSD, 2 - не реализован).
_ALLOWED_PSM = frozenset(range(1, 14)) - {2}


class DocumentError(Exception):
    """
    Ошибка обработки документа.

    В сообщении исключения только код (например, "EMPTY_FILE"): никакого
    пользовательского текста, имён файлов и содержимого документов.
    """

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# --- Чтение и проверка файла --------------------------------------------------

def _read_limited(path: str) -> bytes:
    """Читает файл целиком, но не больше MAX_DOC_BYTES + 1 байт; проверяет пустоту и размер."""
    limit = int(config.MAX_DOC_BYTES)
    try:
        with open(path, "rb") as f:
            data = f.read(limit + 1)
    except OSError:
        # Сообщение OSError содержит путь, поэтому подавляем цепочку исключений.
        raise DocumentError("READ_ERROR") from None

    if len(data) == 0:
        raise DocumentError("EMPTY_FILE")
    if len(data) > limit:
        raise DocumentError("FILE_TOO_LARGE")
    return data


def _detect_type(data: bytes) -> str:
    """Определяет тип по первым байтам: 'pdf' или 'image'."""
    if data.startswith(_PDF_MAGIC):
        return "pdf"
    if data.startswith(_PNG_MAGIC) or data.startswith(_JPEG_MAGIC):
        return "image"
    raise DocumentError("UNSUPPORTED_TYPE")


# --- Подготовка изображения ---------------------------------------------------

def _prepare_image(img: Image.Image) -> Image.Image:
    """
    Подготовка к OCR: поворот по EXIF, прозрачность на белый фон, серое,
    уменьшение до MAX_IMAGE_PIXELS, автоконтраст.
    """
    # Фото с телефона часто хранят поворот в EXIF.
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass  # битый EXIF не повод отказывать в обработке

    # Прозрачные пиксели иначе станут чёрными после перевода в серое.
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(background, rgba)

    img = img.convert("L")

    # Слишком большую картинку уменьшаем (по числу пикселей, пропорции сохраняем).
    width, height = img.size
    limit = int(config.MAX_IMAGE_PIXELS)
    if width * height > limit:
        scale = math.sqrt(limit / (width * height))
        new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
        img = img.resize(new_size, Image.Resampling.LANCZOS)

    return ImageOps.autocontrast(img)


def _open_image(data: bytes) -> Image.Image:
    """Открывает и декодирует картинку из байтов."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Image.DecompressionBombError:
        # Защиту Pillow не отключаем: слишком большая картинка считается неподдерживаемой.
        raise DocumentError("UNSUPPORTED_TYPE") from None
    except Exception:
        # UnidentifiedImageError, OSError, SyntaxError и т.п. (битый файл).
        raise DocumentError("CORRUPT_FILE") from None
    return img


# --- OCR ---------------------------------------------------------------------

def _ocr_image(img: Image.Image, lang: str, psm: int) -> tuple[str, list[float]]:
    """
    Распознаёт подготовленное изображение одним вызовом image_to_data.

    Возвращает (текст, список уверенностей по словам). Текст собирается из тех же
    данных (строки и абзацы), чтобы не запускать Tesseract второй раз.
    """
    try:
        data = pytesseract.image_to_data(
            img,
            lang=_TESS_LANGS[lang],
            config=f"--psm {psm}",
            output_type=pytesseract.Output.DICT,
        )
    except pytesseract.TesseractNotFoundError:
        raise DocumentError("OCR_UNAVAILABLE") from None
    except Exception:
        # Сообщение pytesseract/Tesseract не пробрасываем наружу.
        raise DocumentError("OCR_FAILED") from None

    confs: list[float] = []
    lines: list[tuple[tuple[int, int, int], list[str]]] = []
    current_key = None

    for i, raw_word in enumerate(data["text"]):
        word = str(raw_word).strip()
        if not word:
            continue  # служебные строки (блок/абзац/строка) без текста

        # Уверенность: conf = -1 игнорируем.
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf >= 0:
            confs.append(conf)

        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        if key != current_key:
            lines.append((key, []))
            current_key = key
        lines[-1][1].append(word)

    # Слова в строку, строки через \n, между абзацами и блоками пустая строка.
    out: list[str] = []
    prev_key = None
    for key, words in lines:
        if prev_key is not None and key[:2] != prev_key[:2]:
            out.append("")
        out.append(" ".join(words))
        prev_key = key

    return "\n".join(out), confs


# --- PDF ---------------------------------------------------------------------

def _count_non_space(text: str) -> int:
    return len("".join(text.split()))


def _render_page(page) -> Image.Image:
    """
    Отрисовывает страницу PDF в серое изображение (300 dpi).
    Если страница огромная, dpi снижается, чтобы не превысить MAX_IMAGE_PIXELS.
    """
    rect = page.rect
    dpi = float(_PDF_RENDER_DPI)
    pixels = (rect.width / 72.0 * dpi) * (rect.height / 72.0 * dpi)
    limit = float(config.MAX_IMAGE_PIXELS)
    if pixels > limit:
        dpi = max(dpi * math.sqrt(limit / pixels), 10.0)

    pix = page.get_pixmap(dpi=int(dpi), colorspace=pymupdf.csGRAY, alpha=False)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    del pix
    return img


def _extract_pdf(data: bytes, lang: str, psm: int) -> tuple[list[str], bool, list[float]]:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise DocumentError("CORRUPT_FILE") from None

    try:
        if doc.needs_pass:
            raise DocumentError("PDF_ENCRYPTED")

        count = doc.page_count
        if count == 0:
            raise DocumentError("CORRUPT_FILE")
        if count > int(config.MAX_DOC_PAGES):
            raise DocumentError("TOO_MANY_PAGES")

        pages: list[str] = []
        confs: list[float] = []
        used_ocr = False

        for index in range(count):
            page = doc.load_page(index)

            # 1) Сначала текстовый слой.
            text = page.get_text()
            if _count_non_space(text) >= _MIN_TEXT_CHARS:
                pages.append(text)
                continue

            # 2) Текстового слоя нет (скан): рисуем страницу и распознаём.
            used_ocr = True
            img = _render_page(page)
            page_text, page_confs = _ocr_image(_prepare_image(img), lang, psm)
            pages.append(page_text)
            confs.extend(page_confs)

        return pages, used_ocr, confs
    except DocumentError:
        raise
    except Exception:
        raise DocumentError("CORRUPT_FILE") from None
    finally:
        doc.close()


def _extract_image(data: bytes, lang: str, psm: int) -> tuple[list[str], bool, list[float]]:
    img = _open_image(data)
    try:
        prepared = _prepare_image(img)
    except Exception:
        raise DocumentError("CORRUPT_FILE") from None
    text, confs = _ocr_image(prepared, lang, psm)
    return [text], True, confs


# --- Публичная функция -------------------------------------------------------

def extract_text(path: str, lang: str, psm: int = 6) -> dict:
    """
    Извлекает текст из PDF / PNG / JPEG.

    lang: "ky" (kir+rus) или "ru" (rus).
    psm:  режим сегментации страницы Tesseract (по умолчанию 6).

    Возвращает:
      {"pages": [str, ...],
       "used_ocr": bool,           # True, если хотя бы одна страница распознавалась
       "confidence": float | None} # 0..100, среднее по словам со всех OCR-страниц;
                                   # None, если OCR не применялся (PDF с текстовым слоем);
                                   # 0.0, если OCR применялся, но слов не нашёл

    Бросает DocumentError(code): UNSUPPORTED_LANG, INVALID_PSM, READ_ERROR, EMPTY_FILE,
    FILE_TOO_LARGE, UNSUPPORTED_TYPE, CORRUPT_FILE, PDF_ENCRYPTED, TOO_MANY_PAGES,
    OCR_UNAVAILABLE, OCR_FAILED.
    """
    if lang not in _TESS_LANGS:
        raise DocumentError("UNSUPPORTED_LANG")
    if psm not in _ALLOWED_PSM:
        raise DocumentError("INVALID_PSM")

    data = _read_limited(path)
    kind = _detect_type(data)

    if kind == "pdf":
        pages, used_ocr, confs = _extract_pdf(data, lang, psm)
    else:
        pages, used_ocr, confs = _extract_image(data, lang, psm)

    if not used_ocr:
        confidence = None
    elif confs:
        confidence = sum(confs) / len(confs)
    else:
        confidence = 0.0

    return {"pages": pages, "used_ocr": used_ocr, "confidence": confidence}