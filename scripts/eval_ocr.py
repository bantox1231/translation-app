# -*- coding: utf-8 -*-
"""
Оценка OCR на наборе data/samples/ocr/eval (готовится scripts/make_ocr_samples.py).

Метрики по каждому образцу:
  CER     - доля ошибочных символов (расстояние Левенштейна / длина эталона), меньше - лучше;
            переносы строк и повторные пробелы не считаются, линии "____" убираются;
  WordF1  - совпадение слов без учёта порядка (важно для страниц в две колонки), больше - лучше;
  KyF1    - насколько верно распознаны буквы ө ү ң (F1 по количеству), больше - лучше.

Запуск:  python scripts/eval_ocr.py [имя_файла_результата.csv]
Результаты: results/<имя>.csv и распознанные тексты в results/ocr_<имя>/.
"""
from __future__ import annotations

import csv
import re
import sys
import time
from collections import Counter
from pathlib import Path

from rapidfuzz.distance import Levenshtein

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.ocr.ocr import DocumentError, extract_text  # noqa: E402

EVAL = ROOT / "data" / "samples" / "ocr" / "eval"
KY_LETTERS = "өүңӨҮҢ"
_QUOTES = str.maketrans({"“": '"', "”": '"', "«": '"', "»": '"', "„": '"', "–": "-", "—": "-"})


def norm(text: str) -> str:
    text = text.translate(_QUOTES)
    text = re.sub(r"_+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def words(text: str) -> Counter:
    return Counter(re.findall(r"\w+", norm(text).lower()))


def f1(gold: Counter, pred: Counter) -> float:
    tp = sum((gold & pred).values())
    if not gold and not pred:
        return 1.0
    p = tp / max(1, sum(pred.values()))
    r = tp / max(1, sum(gold.values()))
    return 0.0 if p + r == 0 else 2 * p * r / (p + r)


def score(gt: str, hyp: str) -> dict:
    g, h = norm(gt), norm(hyp)
    ky_g = Counter(c for c in gt.lower() if c in KY_LETTERS)
    ky_h = Counter(c for c in hyp.lower() if c in KY_LETTERS)
    return {
        "cer": Levenshtein.distance(g, h) / max(1, len(g)),
        "word_f1": f1(words(gt), words(hyp)),
        "ky_f1": f1(ky_g, ky_h),
    }


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "ocr_eval"
    out_dir = ROOT / "results" / f"ocr_{name}"
    out_dir.mkdir(parents=True, exist_ok=True)

    with open(EVAL / "manifest.csv", encoding="utf-8") as f:
        items = list(csv.DictReader(f))

    rows = []
    for it in items:
        path = (EVAL / it["file"]).resolve()
        gt = (EVAL / it["gt"]).resolve().read_text(encoding="utf-8")
        t0 = time.perf_counter()
        try:
            res = extract_text(str(path), it["lang"])
            hyp = "\n\n".join(res["pages"])
        except DocumentError as e:
            hyp = f"[{e.code}]"
        sec = time.perf_counter() - t0
        s = score(gt, hyp)
        (out_dir / f"{path.stem}.txt").write_text(hyp, encoding="utf-8")
        rows.append({"file": path.name, **{k: round(v, 4) for k, v in s.items()}, "sec": round(sec, 1)})
        print(f"{path.name:34s} CER {s['cer']:.3f}  WordF1 {s['word_f1']:.3f}  KyF1 {s['ky_f1']:.3f}  {sec:5.1f}s",
              flush=True)

    groups = {"synthetic": [r for r in rows if r["file"].startswith("syn_")],
              "real": [r for r in rows if not r["file"].startswith("syn_")],
              "all": rows}
    for g, rs in groups.items():
        if rs:
            avg = {k: sum(r[k] for r in rs) / len(rs) for k in ("cer", "word_f1", "ky_f1", "sec")}
            print(f"== {g:9s} ({len(rs)}): CER {avg['cer']:.3f}  WordF1 {avg['word_f1']:.3f}  "
                  f"KyF1 {avg['ky_f1']:.3f}  {avg['sec']:.1f}s/стр")

    res_path = ROOT / "results" / f"{name}.csv"
    with open(res_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("->", res_path)


if __name__ == "__main__":
    main()
