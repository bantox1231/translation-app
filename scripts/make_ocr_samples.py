# -*- coding: utf-8 -*-
"""
Готовит набор для оценки OCR в data/samples/ocr/eval/.

  * Синтетические страницы: эталонный текст (из DOCX-шаблонов и доменного теста)
    рисуется шрифтом Times New Roman, затем портится как «скан» и как «фото».
    Эталон известен точно.
  * Одностраничные PDF из реальных сканов (эталон набран вручную в gt/*.txt).

Запуск:  python scripts/make_ocr_samples.py
"""
from __future__ import annotations

import csv
import random
import re
import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.ocr.ocr import _extract_docx  # noqa: E402

SRC = ROOT / "data" / "samples" / "ocr"
OUT = SRC / "eval"
FONT = Path(r"C:\Windows\Fonts\times.ttf")
DPI = 300


def clean(text: str) -> str:
    """Убирает табуляции, повторные пробелы и линии подчёркиваний из текста шаблона."""
    lines = []
    for line in text.splitlines():
        line = re.sub(r"_{3,}", " ", line)
        line = re.sub(r"[ \t]+", " ", line).strip()
        lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def wrap(text: str, font, width: int, draw) -> list[str]:
    out = []
    for para in text.split("\n"):
        words, line = para.split(), ""
        if not words:
            out.append("")
            continue
        for w in words:
            cand = (line + " " + w).strip()
            if draw.textlength(cand, font=font) <= width:
                line = cand
            else:
                out.append(line)
                line = w
        out.append(line)
    return out


def render(text: str, pt: int = 14) -> tuple[Image.Image, str]:
    """Рисует текст на листе A4 (300 dpi). Возвращает картинку и эталон (строки как на листе)."""
    w, h = int(8.27 * DPI), int(11.69 * DPI)
    img = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(FONT), int(pt * DPI / 72))
    margin = int(0.9 * DPI)
    lines = wrap(text, font, w - 2 * margin, draw)
    step = int(pt * DPI / 72 * 1.45)
    y = margin
    for line in lines:
        draw.text((margin, y), line, font=font, fill=0)
        y += step
    return img, "\n".join(lines)


def as_scan(img: Image.Image, rnd: random.Random) -> Image.Image:
    """Плохой скан: 150 dpi, лёгкий наклон, шум, JPEG-сжатие."""
    small = img.resize((img.width // 2, img.height // 2), Image.Resampling.BILINEAR)
    small = small.rotate(rnd.uniform(-1.2, 1.2), fillcolor=255, resample=Image.Resampling.BICUBIC)
    noise = Image.effect_noise(small.size, 18)
    return Image.blend(small, noise, 0.12).filter(ImageFilter.GaussianBlur(0.6))


def as_photo(img: Image.Image, rnd: random.Random) -> Image.Image:
    """Фото телефоном: серый неравномерный фон, наклон, размытие, меньше пикселей."""
    small = img.resize((int(img.width * 0.55), int(img.height * 0.55)), Image.Resampling.BILINEAR)
    small = small.rotate(rnd.uniform(-2.5, 2.5), fillcolor=255, resample=Image.Resampling.BICUBIC)
    grad = Image.linear_gradient("L").resize(small.size).point(lambda v: 150 + v // 3)
    shaded = Image.composite(small.point(lambda v: v * 0.35), grad, small.point(lambda v: 255 - v))
    return shaded.filter(ImageFilter.GaussianBlur(1.0)).convert("RGB")


def as_dark(img: Image.Image, rnd: random.Random) -> Image.Image:
    """Фото при плохом свете: темно, мало контраста, шум матрицы, размытие, сильное сжатие."""
    small = img.resize((int(img.width * 0.5), int(img.height * 0.5)), Image.Resampling.BILINEAR)
    small = small.rotate(rnd.uniform(-2, 2), fillcolor=255, resample=Image.Resampling.BICUBIC)
    dim = small.point(lambda v: 35 + v * 0.30)                    # бумага ~110, текст ~35
    noise = Image.effect_noise(small.size, 40)
    return Image.blend(dim, noise, 0.18).filter(ImageFilter.GaussianBlur(1.1)).convert("RGB")


def as_shadow(img: Image.Image, rnd: random.Random) -> Image.Image:
    """Фото с резкой тенью от руки/телефона на половине листа."""
    small = img.resize((int(img.width * 0.55), int(img.height * 0.55)), Image.Resampling.BILINEAR)
    mask = Image.new("L", small.size, 0)
    ImageDraw.Draw(mask).polygon([(0, 0), (small.width * 0.7, 0), (small.width * 0.35, small.height), (0, small.height)], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(25))
    shaded = Image.composite(small.point(lambda v: v * 0.38), small, mask)
    return shaded.filter(ImageFilter.GaussianBlur(0.8)).convert("RGB")


def one_page_pdf(src: Path, page: int, dst: Path) -> None:
    doc = pymupdf.open(src)
    new = pymupdf.open()
    new.insert_pdf(doc, from_page=page, to_page=page)
    new.save(dst)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(7)

    texts = {
        "akt_jumush": ("ky", clean(_extract_docx((SRC / "akt_jumush.docx").read_bytes())[0])),
        "akt_tekshery": ("ky", clean(_extract_docx((SRC / "akt_tekshery.docx").read_bytes())[0])),
    }
    with open(ROOT / "data" / "samples" / "domain_test.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for lang in ("ru", "ky"):
        body = "\n".join(" ".join(r["src"].split()) for r in rows if r["lang"] == lang)
        texts[f"domain_{lang}"] = (lang, body)

    manifest = []
    for name, (lang, text) in texts.items():
        img, gt = render(text)
        for kind, fn in (("clean", lambda i: i), ("scan", lambda i: as_scan(i, rnd)), ("photo", lambda i: as_photo(i, rnd)),
                         ("dark", lambda i: as_dark(i, rnd)), ("shadow", lambda i: as_shadow(i, rnd))):
            jpg = kind in ("photo", "dark", "shadow")
            file = OUT / f"syn_{name}_{kind}.{'jpg' if jpg else 'png'}"
            out = fn(img)
            if jpg:
                out.save(file, quality=60 if kind == "dark" else 70)
            else:
                out.save(file)
            (OUT / f"syn_{name}_{kind}.gt.txt").write_text(gt, encoding="utf-8")
            manifest.append((file.name, lang, f"syn_{name}_{kind}.gt.txt"))

    # Реальные сканы: по одной странице (эталон в gt/, набран вручную).
    for src, page, lang, gt in (("web_kyr220302.pdf", 0, "ky", "kyr_p0.gt.txt"),
                                ("web_doc1.pdf", 0, "ky", "doc1_p0.gt.txt")):
        dst = OUT / f"real_{Path(gt).stem.split('.')[0]}.pdf"
        one_page_pdf(SRC / src, page, dst)
        if (SRC / "gt" / gt).exists():
            manifest.append((dst.name, lang, f"../gt/{gt}"))
    for img, gt in (("shot_aryz.png", "shot_aryz.gt.txt"), ("shot_akt.png", "shot_akt.gt.txt")):
        if (SRC / "gt" / gt).exists():
            manifest.append((f"../{img}", "ky", f"../gt/{gt}"))

    with open(OUT / "manifest.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "lang", "gt"])
        w.writerows(manifest)
    print(f"{len(manifest)} samples -> {OUT}")


if __name__ == "__main__":
    main()
