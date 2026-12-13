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
import re
import zipfile

import numpy as np
import pymupdf
import pytesseract
from PIL import Image, ImageFilter, ImageOps

from src import config
from src.ocr.ky_fix import fix_text as _fix_ky_letters

# Путь к tesseract.exe берём из конфига (один раз при импорте модуля).
pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD

# --- Константы модуля --------------------------------------------------------

# Сигнатуры файлов (первые байты).
_PDF_MAGIC = b"%PDF"
_PNG_MAGIC = b"\x89PNG"
_JPEG_MAGIC = b"\xff\xd8\xff"
_ZIP_MAGIC = b"PK\x03\x04"

# Если на странице PDF меньше стольких непробельных символов, считаем, что текстового слоя нет.
_MIN_TEXT_CHARS = 20

# Разрешение, в котором отрисовываются страницы PDF без текстового слоя.
_PDF_RENDER_DPI = 300

# Наш код языка -> языки Tesseract. "auto" - язык неизвестен, распознаём всеми.
_TESS_LANGS = {"ky": "kir+rus", "ru": "rus", "en": "eng", "de": "deu", "auto": "kir+rus+eng+deu"}

# Ограничения для DOCX (это zip-архив): защита от «zip-бомбы».
_DOCX_MAX_UNPACKED = 50 * 1024 * 1024
_DOCX_MAX_ENTRIES = 2000

# Допустимые режимы сегментации страницы Tesseract (0 - только OSD, 2 - не реализован).
_ALLOWED_PSM = frozenset(range(1, 14)) - {2}

# Если на странице PDF больше этой доли символов невидимы (режим отрисовки 3), это чужой
# OCR-слой поверх скана: он часто плохого качества (без ө/ү/ң), поэтому распознаём сами.
_INVISIBLE_SHARE = 0.5

# Мусорное «слово» с низкой уверенностью: нет ни одной последовательности из 3 букв.
_LETTER_RUN = re.compile(r"[^\W\d_]{3,}")
_EDGE_JUNK = re.compile(r"^[\\|/`~^*©®&@#$%<>{}\[\]]+|[\\|/`~^*©®&@#$%<>{}\[\]]+$")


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
    """Определяет тип по первым байтам: 'pdf', 'image', 'docx' или 'txt'."""
    if data.startswith(_PDF_MAGIC):
        return "pdf"
    if data.startswith(_PNG_MAGIC) or data.startswith(_JPEG_MAGIC):
        return "image"
    if data.startswith(_ZIP_MAGIC):
        return "docx"
    if b"\x00" not in data[:65536]:
        try:
            data.decode("utf-8")
            return "txt"
        except UnicodeDecodeError:
            pass
    raise DocumentError("UNSUPPORTED_TYPE")


# --- DOCX и TXT (текст без распознавания) -----------------------------------------

def _extract_docx(data: bytes) -> list[str]:
    """Текст документа Word по порядку: абзацы и таблицы (каждая ячейка с новой строки)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            names = {i.filename for i in infos}
            if "word/document.xml" not in names:
                raise DocumentError("UNSUPPORTED_TYPE")   # другой zip, не Word
            if len(infos) > _DOCX_MAX_ENTRIES or sum(i.file_size for i in infos) > _DOCX_MAX_UNPACKED:
                raise DocumentError("FILE_TOO_LARGE")
    except DocumentError:
        raise
    except Exception:
        raise DocumentError("CORRUPT_FILE") from None

    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        document = docx.Document(io.BytesIO(data))
        lines: list[str] = []
        for child in document.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                lines.append(Paragraph(child, document).text)
            elif tag == "tbl":
                for row in Table(child, document).rows:
                    seen = set()
                    for cell in row.cells:          # объединённые ячейки повторяются - берём один раз
                        if id(cell._tc) in seen:
                            continue
                        seen.add(id(cell._tc))
                        if cell.text.strip():
                            lines.append(cell.text)
                lines.append("")
        return ["\n".join(lines).strip()]
    except Exception:
        raise DocumentError("CORRUPT_FILE") from None


def _extract_txt(data: bytes) -> list[str]:
    try:
        return [data.decode("utf-8-sig")]
    except UnicodeDecodeError:
        raise DocumentError("CORRUPT_FILE") from None


# --- Подготовка изображения ---------------------------------------------------

def _flatten_background(img: Image.Image) -> Image.Image:
    """
    Выравнивает неравномерный фон (тень и серый фон на фото, пятна на скане).

    Фон оценивается по уменьшенной копии: максимум в окрестности убирает тёмный текст,
    размытие сглаживает. Делим картинку на фон: бумага становится белой, текст остаётся тёмным.
    """
    # Масштаб относительный (~420 px по ширине, для A4 300 dpi это 1/6): окно фильтра
    # одинаково относительно букв и на скане, и на крупном фото с телефона. Мелкое окно и
    # слабое размытие нужны, чтобы граница резкой тени не оставалась тёмной полосой.
    factor = max(1.0, img.width / 420.0)
    small = img.resize((max(1, round(img.width / factor)), max(1, round(img.height / factor))),
                       Image.Resampling.BILINEAR)
    background = (small.filter(ImageFilter.MaxFilter(5))
                  .filter(ImageFilter.GaussianBlur(1))
                  .resize(img.size, Image.Resampling.BILINEAR))
    a = np.asarray(img, dtype=np.float32)
    b = np.maximum(np.asarray(background, dtype=np.float32), 1.0)
    flat = np.clip(a / b * 255.0, 0, 255)
    # Растягиваем контраст: самое тёмное (текст) -> чёрный. Нижняя граница не выше 160, иначе на
    # почти пустой странице шум бумаги растянулся бы до чёрных пятен (так делал autocontrast).
    low = min(float(np.percentile(flat, 0.5)), 160.0)
    flat = np.clip((flat - low) * (255.0 / (255.0 - low)), 0, 255).astype(np.uint8)
    return Image.fromarray(flat)


def _prepare_image(img: Image.Image) -> Image.Image:
    """
    Подготовка к OCR: поворот по EXIF, прозрачность на белый фон, серое,
    уменьшение до MAX_IMAGE_PIXELS, выравнивание фона и контраст.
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

    return _flatten_background(img)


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
    boxes: list[list[int]] = []          # [top, bottom] каждой строки
    current_key = None
    tops, heights = data.get("top"), data.get("height")

    for i, raw_word in enumerate(data["text"]):
        word = str(raw_word).strip()
        if not word:
            continue  # служебные строки (блок/абзац/строка) без текста

        # Уверенность: conf = -1 игнорируем.
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if 0 <= conf < config.OCR_MIN_WORD_CONF:
            # Печать, подпись, герб: отбрасываем мусор, у настоящих слов срезаем значки по краям.
            word = _EDGE_JUNK.sub("", word)
            if not _LETTER_RUN.search(word):
                continue
        if conf >= 0:
            confs.append(conf)

        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        if key != current_key:
            lines.append((key, []))
            boxes.append([10**9, -1])
            current_key = key
        lines[-1][1].append(word)
        if tops is not None and heights is not None:
            top, bottom = int(tops[i]), int(tops[i]) + int(heights[i])
            boxes[-1] = [min(boxes[-1][0], top), max(boxes[-1][1], bottom)]

    # Слова в строку, строки через \n. Пустая строка (граница абзаца) ставится, только если
    # Tesseract начал новый абзац/блок И строка заметно ниже обычного шага строк (отступ)
    # или выше предыдущей (новая колонка). Иначе Tesseract иногда рвёт один абзац,
    # и перевод получается кусками.
    heights_ok = sorted(b[1] - b[0] for b in boxes if b[1] > b[0])
    line_h = heights_ok[len(heights_ok) // 2] if heights_ok else 0
    steps = sorted(b[0] - a[0] for a, b in zip(boxes, boxes[1:]) if 0 < b[0] - a[0] < 3 * line_h)
    pitch = steps[len(steps) // 2] if steps else 0
    out: list[str] = []
    prev_key = prev_box = None
    for (key, words), box in zip(lines, boxes):
        if prev_key is not None and key[:2] != prev_key[:2]:
            step = box[0] - prev_box[0]
            if not pitch or step < 0 or step > 1.5 * pitch:
                out.append("")
        out.append(" ".join(words))
        prev_key, prev_box = key, box

    text = "\n".join(out)
    if lang in ("ky", "auto"):
        text = _fix_ky_letters(text)   # е/о→ө, у→ү, н→ң по словарю (русские слова не трогаются)
    return text, confs


# --- PDF ---------------------------------------------------------------------

def _count_non_space(text: str) -> int:
    return len("".join(text.split()))


def _has_ocr_layer(page) -> bool:
    """True, если текст страницы в основном невидимый: это OCR-слой поверх скана, а не настоящий текст."""
    try:
        total = invisible = 0
        for span in page.get_texttrace():
            n = len(span.get("chars", ()))
            total += n
            if span.get("type") == 3:
                invisible += n
        return total > 0 and invisible / total > _INVISIBLE_SHARE
    except Exception:
        return False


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

            # 1) Сначала текстовый слой (если это настоящий текст, а не чужой OCR поверх скана).
            text = page.get_text()
            if _count_non_space(text) >= _MIN_TEXT_CHARS and not _has_ocr_layer(page):
                pages.append(text)
                continue

            # 2) Скан (нет текста или только невидимый OCR-слой): рисуем страницу и распознаём.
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

def extract_text(path: str, lang: str, psm: int | None = None) -> dict:
    """
    Извлекает текст из PDF / PNG / JPEG / DOCX / TXT (DOCX и TXT читаются без OCR).

    lang: "ky" (kir+rus), "ru", "en", "de" или "auto" (все четыре языка Tesseract).
    psm:  режим сегментации страницы Tesseract (по умолчанию config.OCR_PSM = 3, авторазбор
          макета: колонки читаются по очереди, а не строками поперёк страницы).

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
    if psm is None:
        psm = int(config.OCR_PSM)
    if psm not in _ALLOWED_PSM:
        raise DocumentError("INVALID_PSM")

    data = _read_limited(path)
    kind = _detect_type(data)

    if kind == "pdf":
        pages, used_ocr, confs = _extract_pdf(data, lang, psm)
    elif kind == "docx":
        pages, used_ocr, confs = _extract_docx(data), False, []
    elif kind == "txt":
        pages, used_ocr, confs = _extract_txt(data), False, []
    else:
        pages, used_ocr, confs = _extract_image(data, lang, psm)

    if not used_ocr:
        confidence = None
    elif confs:
        confidence = sum(confs) / len(confs)
    else:
        confidence = 0.0

    return {"pages": pages, "used_ocr": used_ocr, "confidence": confidence}