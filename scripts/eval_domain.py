"""Оценка на своих фразах: data/samples/domain_test.csv (столбцы lang, src, ref_de).
Запуск:  python scripts/eval_domain.py [имя_файла.csv]
Результат: results/domain_results.csv или results/<имя_файла.csv> (с переводами, откройте в Excel)."""
import re
import sys
from pathlib import Path

import pandas as pd
import sacrebleu

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.translation.model import translator  # noqa: E402


def digits(s):
    """Числа из текста; пробелы/точки/запятые внутри тысяч убираем: 45 000 = 45.000 = 45000."""
    s = re.sub(r"(?<=\d)[ .,](?=\d{3}\b)", "", s)
    return sorted(re.findall(r"\d+", s))


def main():
    df = pd.read_csv(ROOT / "data" / "samples" / "domain_test.csv", encoding="utf-8-sig")
    translator.load()
    df["hyp_de"] = [translator.translate(t, l, "de") for t, l in zip(df.src, df.lang)]
    df["chrF"] = [round(sacrebleu.sentence_chrf(h, [r]).score, 1) for h, r in zip(df.hyp_de, df.ref_de)]
    df["digits_ok"] = [digits(s) == digits(h) for s, h in zip(df.src, df.hyp_de)]
    out_name = sys.argv[1] if len(sys.argv) > 1 else "domain_results.csv"
    df.to_csv(ROOT / "results" / out_name, index=False, encoding="utf-8-sig")

    print(f"Фраз: {len(df)}, chrF всего = {sacrebleu.corpus_chrf(list(df.hyp_de), [list(df.ref_de)]).score:.1f}")
    for lang, g in df.groupby("lang"):
        score = sacrebleu.corpus_chrf(list(g.hyp_de), [list(g.ref_de)]).score
        print(f"{lang}->de: фраз {len(g)}, chrF = {score:.1f}, числа сохранены в {g.digits_ok.sum()} из {len(g)}")
    print("Фразы с потерянными или изменёнными числами (номера строк в CSV):")
    print([i + 2 for i in df.index[~df.digits_ok]])


if __name__ == "__main__":
    main()