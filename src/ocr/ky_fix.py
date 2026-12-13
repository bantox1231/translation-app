# -*- coding: utf-8 -*-
"""
Исправление кыргызских букв после OCR.

Tesseract часто читает ө как е/о, ү как у, ң как н (особенно в жирном шрифте и на фото):
«женунде» вместо «жөнүндө». Для каждого слова перебираем такие замены и выбираем вариант,
который встречается в кыргызском корпусе намного чаще исходного. Русские слова (есть в
русском словаре) не трогаем, поэтому двуязычные документы не портятся.

Словари строит scripts/build_ocr_vocab.py (models/ocr_vocab_ky.tsv.gz, ocr_vocab_ru.tsv.gz).
Если их нет, текст возвращается без изменений.
"""
from __future__ import annotations

import gzip
import itertools
import re
import threading

from src import config

# OCR-буква -> кыргызская буква, которую на её месте часто теряют.
_CONFUSABLE = {"у": "ү", "е": "ө", "о": "ө", "н": "ң"}
_WORD = re.compile(r"[А-Яа-яЁёҢңӨөҮү]+")
_MAX_POSITIONS = 10        # не больше 2^10 вариантов на слово
_MIN_COUNT = 3             # вариант должен встретиться в корпусе хотя бы столько раз
_RATIO = 50                # ... и в столько раз чаще исходного слова, если оно тоже есть («кеп»/«көп» не трогаем)
_RU_MIN = 3                # слово с такой частотой в русском словаре считаем русским

_lock = threading.Lock()
_vocab: tuple[dict, dict] | None = None


def _load(path) -> dict:
    out = {}
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                word, _, count = line.rstrip("\n").partition("\t")
                out[word] = int(count)
    except OSError:
        return {}
    return out


def _vocabs() -> tuple[dict, dict]:
    global _vocab
    if _vocab is None:
        with _lock:
            if _vocab is None:
                _vocab = (_load(config.OCR_VOCAB_KY), _load(config.OCR_VOCAB_RU))
    return _vocab


def _apply_case(src: str, dst: str) -> str:
    return "".join(d.upper() if s.isupper() else d for s, d in zip(src, dst))


def fix_word(word: str, kyrgyz_context: bool = False) -> str:
    """
    kyrgyz_context=True - слово стоит в кыргызской строке: тогда совпадение с русским словом
    («жену» в «аты-жену») не мешает исправлению.
    """
    ky, ru = _vocabs()
    if not ky or len(word) < 2:
        return word
    low = word.lower()
    positions = [i for i, c in enumerate(low) if c in _CONFUSABLE]
    if not positions or len(positions) > _MAX_POSITIONS:
        return word

    base = ky.get(low, 0)
    if not kyrgyz_context and ru.get(low, 0) >= max(_RU_MIN, base):
        return word                                  # русское слово

    best, best_count = None, 0
    chars = list(low)
    for mask in itertools.product((False, True), repeat=len(positions)):
        if not any(mask):
            continue
        for pos, swap in zip(positions, mask):
            chars[pos] = _CONFUSABLE[low[pos]] if swap else low[pos]
        count = ky.get("".join(chars), 0)
        if count > best_count:
            best, best_count = "".join(chars), count

    if best is None or best_count < _MIN_COUNT or best_count < _RATIO * base:
        return word
    return _apply_case(word, best)


def _line_votes(line: str) -> tuple[int, int]:
    """Сколько слов строки явно кыргызские и сколько явно русские."""
    ky, ru = _vocabs()
    n_ky = n_ru = 0
    for m in _WORD.finditer(line):
        low = m.group(0).lower()
        if len(low) < 2:
            continue
        if any(c in "ңөү" for c in low):
            n_ky += 1
            continue
        k, r = ky.get(low, 0), ru.get(low, 0)
        if k > r * 2:
            n_ky += 1
        elif r > k * 2:
            n_ru += 1
    return n_ky, n_ru


def fix_text(text: str) -> str:
    """
    Исправляет кыргызские буквы во всех словах текста (знаки, числа, переносы не меняются).

    Язык каждой строки оценивается по её словам; короткие строки (меньше 3 «голосов»)
    наследуют язык всего текста. В кыргызских строках исправляются и слова, совпавшие с русскими.
    """
    if not _vocabs()[0]:
        return text
    lines = text.split("\n")
    votes = [_line_votes(line) for line in lines]
    page_ky = sum(v[0] for v in votes) > sum(v[1] for v in votes)
    out = []
    for line, (n_ky, n_ru) in zip(lines, votes):
        kyrgyz = n_ky > n_ru if n_ky + n_ru >= 3 else page_ky
        out.append(_WORD.sub(lambda m: fix_word(m.group(0), kyrgyz), line))
    return "\n".join(out)
