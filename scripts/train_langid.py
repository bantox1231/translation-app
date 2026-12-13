"""Обучает определитель языка (ky / ru / en / de) и сохраняет его в models/langid.joblib.

Запуск из корня:  python scripts/train_langid.py      (1-3 минуты на процессоре, видеокарта не нужна)

Данные:
  * FLORES-200 dev (по ~1000 предложений на язык) - для обучения, devtest - для проверки;
  * кыргызские строки из data/processed/KY_to_RU.csv. В этом файле есть узбекские и казахские
    строки, поэтому берём только строки с ң/ө/ү и без букв ҳ қ ғ ў ҷ ә і ұ һ;
  * русские, английские и немецкие строки из data/processed/*_to_RU.csv.
Проверка печатает точность на полных предложениях и на коротких отрывках (первые 3 слова).
"""
import csv
import random
import sys
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src import config  # noqa: E402

FLORES = config.DATA_DIR / "flores200_dataset"
FLORES_CODES = {"ky": "kir_Cyrl", "ru": "rus_Cyrl", "en": "eng_Latn", "de": "deu_Latn"}
PER_LANG_EXTRA = 20000            # строк из корпусов на язык
KY_REQUIRED = set("ңөүҢӨҮ")
NOT_KY = set("ҳқғўҷәіұһҲҚҒЎҶӘІҰҺ")
csv.field_size_limit(10_000_000)


def flores(split: str, lang: str) -> list[str]:
    path = FLORES / split / f"{FLORES_CODES[lang]}.{split}"
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def corpus_lines(file: str, column: str, keep, limit: int, scan: int = 400_000) -> list[str]:
    """Читает начало CSV, перемешивает и отбирает подходящие строки."""
    path = config.DATA_DIR / "processed" / file
    rows = []
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        for i, row in enumerate(csv.DictReader(f)):
            if i >= scan:
                break
            text = (row.get(column) or "").strip()
            if 15 <= len(text) <= 300 and "�" not in text and keep(text):
                rows.append(text)
    random.Random(0).shuffle(rows)
    return rows[:limit]


def is_ky(text: str) -> bool:
    return any(c in KY_REQUIRED for c in text) and not any(c in NOT_KY for c in text)


def no_ky_letters(text: str) -> bool:
    return not any(c in KY_REQUIRED or c in NOT_KY for c in text)


def main():
    train_x, train_y = [], []
    for lang in FLORES_CODES:
        for s in flores("dev", lang):
            train_x.append(s)
            train_y.append(lang)

    extra = {
        "ky": corpus_lines("KY_to_RU.csv", "src_text", is_ky, PER_LANG_EXTRA),
        "ru": corpus_lines("KY_to_RU.csv", "tgt_text", no_ky_letters, PER_LANG_EXTRA // 2)
        + corpus_lines("DE_to_RU.csv", "tgt_text", no_ky_letters, PER_LANG_EXTRA // 2),
        "en": corpus_lines("EN_to_RU.csv", "src_text", lambda t: True, PER_LANG_EXTRA),
        "de": corpus_lines("DE_to_RU.csv", "src_text", lambda t: True, PER_LANG_EXTRA),
    }
    for lang, lines in extra.items():
        print(f"{lang}: из корпусов {len(lines)} строк")
        train_x += lines
        train_y += [lang] * len(lines)

    # Короткие отрывки, чтобы модель училась и на 2-5 словах (поле ввода часто короткое).
    rnd = random.Random(1)
    for text, lang in list(zip(train_x, train_y)):
        words = text.split()
        if len(words) > 4 and rnd.random() < 0.3:
            n = rnd.randint(2, 5)
            start = rnd.randint(0, len(words) - n)
            train_x.append(" ".join(words[start:start + n]))
            train_y.append(lang)

    model = make_pipeline(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(1, 4), lowercase=True,
                        sublinear_tf=True, min_df=2, max_features=300_000),
        LogisticRegression(max_iter=2000, C=5.0),
    )
    print(f"Обучение на {len(train_x)} строках...")
    model.fit(train_x, train_y)

    test_x, test_y = [], []
    for lang in FLORES_CODES:
        for s in flores("devtest", lang):
            test_x.append(s)
            test_y.append(lang)
    labels = list(FLORES_CODES)
    pred = model.predict(test_x)
    print(f"\nFLORES devtest, полные предложения: точность {accuracy_score(test_y, pred):.4f}")
    print("Матрица ошибок (строки = правильный язык, столбцы = ответ):", labels)
    print(confusion_matrix(test_y, pred, labels=labels))

    short = [" ".join(s.split()[:3]) for s in test_x]
    pred_short = model.predict(short)
    print(f"FLORES devtest, первые 3 слова: точность {accuracy_score(test_y, pred_short):.4f}")
    print(confusion_matrix(test_y, pred_short, labels=labels))

    config.LANGID_MODEL.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, config.LANGID_MODEL, compress=3)
    print("\nСохранено:", config.LANGID_MODEL)


if __name__ == "__main__":
    main()
