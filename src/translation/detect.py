"""Определение языка текста (ky / ru / en / de) без внешних сервисов.

Основной способ: свой классификатор на символьных n-граммах (TF-IDF + логистическая регрессия),
обучается скриптом scripts/train_langid.py и лежит в models/langid.joblib.
Если файла нет (например, в тестах), работает простое правило по буквам и частым словам
с заниженной уверенностью. Тексты пользователей нигде не сохраняются и не логируются.
"""
from __future__ import annotations

import re
import threading

from src import config
from .languages import LANGUAGES

# Буквы, которых нет в русском, но есть в кыргызском.
KY_LETTERS = set("ңөүҢӨҮ")
DE_LETTERS = set("äöüßÄÖÜ")

# Частые короткие слова: для запасного правила и для очень коротких текстов.
_KY_WORDS = {"жана", "менен", "бул", "ал", "үчүн", "деп", "эмес", "бар", "жок", "мен", "сен",
             "биз", "алар", "болуп", "болот", "берилди", "кыргыз", "республикасынын", "жылы", "ушул"}
_RU_WORDS = {"и", "в", "не", "на", "что", "с", "по", "это", "как", "для", "от", "из", "года",
             "он", "она", "выдана", "справка", "республики", "который", "или"}
_EN_WORDS = {"the", "and", "of", "to", "is", "in", "that", "for", "it", "with", "was", "on", "are",
             "this", "be", "by", "issued", "certificate"}
_DE_WORDS = {"der", "die", "das", "und", "ist", "nicht", "ein", "eine", "zu", "mit", "von", "den",
             "für", "auf", "sich", "wurde", "bescheinigung", "im"}

_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)

_lock = threading.Lock()
_model = None          # обученный классификатор или False, если файла нет
_ORDER = list(LANGUAGES)


def _load():
    global _model
    with _lock:
        if _model is None:
            path = config.LANGID_MODEL
            if path.exists():
                import joblib
                _model = joblib.load(path)
            else:
                _model = False
    return _model


def _rule_scores(text: str) -> dict[str, float]:
    """Запасное правило: письменность, особые буквы, частые слова."""
    words = [w.lower() for w in _WORD_RE.findall(text)]
    letters = [c for c in text if c.isalpha()]
    cyr = sum("Ѐ" <= c <= "ӿ" for c in letters)
    lat = sum("a" <= c.lower() <= "z" or c in DE_LETTERS for c in letters)
    scores = dict.fromkeys(_ORDER, 0.0)
    if cyr >= lat:
        ky = sum(w in _KY_WORDS for w in words) + 3 * sum(c in KY_LETTERS for c in text)
        ru = sum(w in _RU_WORDS for w in words)
        scores["ky"], scores["ru"] = ky + 0.1, ru + 0.2
    else:
        de = sum(w in _DE_WORDS for w in words) + 2 * sum(c in DE_LETTERS for c in text)
        en = sum(w in _EN_WORDS for w in words)
        scores["de"], scores["en"] = de + 0.1, en + 0.2
    total = sum(scores.values())
    # Правило грубое: уверенность не выше 0.7, чтобы интерфейс предложил выбрать язык вручную.
    return {k: 0.7 * v / total for k, v in scores.items()}


def detect(text: str) -> dict:
    """Возвращает {"lang", "confidence", "confident", "candidates": [{"lang", "prob"}, ...]}.

    confident = False означает: интерфейс должен попросить пользователя выбрать язык.
    """
    sample = " ".join(text.split())[:2000]
    if not _WORD_RE.search(sample):
        probs = dict.fromkeys(_ORDER, 0.0)
    else:
        model = _load()
        if model:
            row = model.predict_proba([sample])[0]
            probs = {lang: float(p) for lang, p in zip(model.classes_, row)}
            # Буквы ң/ө/ү в русском, английском и немецком не встречаются.
            if any(c in KY_LETTERS for c in sample) and probs.get("ky", 0) < 0.9:
                probs = {k: (0.95 if k == "ky" else v * 0.05) for k, v in probs.items()}
        else:
            probs = _rule_scores(sample)
    ranked = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)
    lang, conf = ranked[0]
    words = len(_WORD_RE.findall(sample))
    confident = conf >= config.LANGID_MIN_CONFIDENCE and words >= 2
    return {
        "lang": lang,
        "confidence": round(conf, 3),
        "confident": confident,
        "candidates": [{"lang": k, "prob": round(v, 3)} for k, v in ranked],
    }
