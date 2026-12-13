# -*- coding: utf-8 -*-
"""
Строит частотные словари для исправления кыргызских букв после OCR:
  models/ocr_vocab_ky.tsv.gz - кыргызские словоформы и их частоты;
  models/ocr_vocab_ru.tsv.gz - русские словоформы (чтобы не «исправлять» русские слова).

Источник: data/processed/KY_to_RU.csv. Кыргызские строки берутся только те, где есть ң/ө/ү
и нет узбекских/казахских букв (как в train_langid.py).

Запуск:  python scripts/build_ocr_vocab.py [число_строк]     (по умолчанию 2 000 000, ~5-10 минут)
"""
from __future__ import annotations

import csv
import gzip
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config  # noqa: E402

KY_REQUIRED = set("ңөүҢӨҮ")
NOT_KY = set("ҳқғўҷәіұһҲҚҒЎҶӘІҰҺ")
WORD = re.compile(r"[а-яёңөү]+")
MIN_COUNT = 2
csv.field_size_limit(10_000_000)


def save(counter: Counter, path: Path) -> int:
    items = [(w, c) for w, c in counter.items() if c >= MIN_COUNT and len(w) >= 2]
    items.sort(key=lambda x: -x[1])
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for w, c in items:
            f.write(f"{w}\t{c}\n")
    return len(items)


def main() -> None:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 2_000_000
    ky, ru = Counter(), Counter()
    t0 = time.time()
    path = config.DATA_DIR / "processed" / "KY_to_RU.csv"
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        for i, row in enumerate(csv.DictReader(f)):
            if i >= limit:
                break
            src = row.get("src_text") or ""
            if any(c in KY_REQUIRED for c in src) and not any(c in NOT_KY for c in src):
                ky.update(WORD.findall(src.lower()))
            tgt = (row.get("tgt_text") or "").lower()
            if not any(c in KY_REQUIRED or c in NOT_KY for c in tgt):
                ru.update(WORD.findall(tgt))
            if i and i % 500_000 == 0:
                print(f"  {i} строк, {time.time() - t0:.0f} c", flush=True)

    n_ky = save(ky, config.MODELS_DIR / "ocr_vocab_ky.tsv.gz")
    n_ru = save(ru, config.MODELS_DIR / "ocr_vocab_ru.tsv.gz")
    print(f"ky: {n_ky} словоформ, ru: {n_ru} словоформ, {time.time() - t0:.0f} c")


if __name__ == "__main__":
    main()
