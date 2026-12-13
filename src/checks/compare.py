# -*- coding: utf-8 -*-
"""
Сверка найденных в оригинале полей с переводом: нет ли потерянных или выдуманных
дат и чисел.

Только re и стандартная библиотека (плюс общие правила поиска из highlight.py).
Имена в сверке не участвуют.

Семантика: сравнивается наличие значения, а не количество вхождений.
  * даты приводятся к виду (день, месяц, год);
  * числа сравниваются только по цифрам («1 500,50» и «1.500,50» равны);
  * числа, входящие в найденную дату, как отдельные числа не считаются.
"""
import re
import unicodedata

from src.checks.highlight import (
    KY_MONTH_STEMS,
    KY_MONTHS,
    build_word_date_re,
    iter_dates,
    number_spans,
    select_spans,
    to_valid_date,
)

# Немецкие названия месяцев (в переводе: «12. März 1995»). Ключи строчными.
DE_MONTHS = {
    "januar": 1,
    "jänner": 1,
    "februar": 2,
    "märz": 3,
    "maerz": 3,
    "april": 4,
    "mai": 5,
    "juni": 6,
    "juli": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "dezember": 12,
}

# Названия месяцев и из оригинала (ru/ky), и из перевода (de): даты ищутся по одним правилам.
_MONTHS = {**KY_MONTHS, **DE_MONTHS}
_WORD_DATE_RE = build_word_date_re(_MONTHS)


def _digits(value: str) -> str:
    """Оставляет только цифры."""
    return re.sub(r"[^0-9]", "", value)


def _find_dates(text: str) -> list:
    """Непересекающиеся даты в тексте: [(start, end, (день, месяц, год)), ...] по порядку."""
    found = {(s, e): date for s, e, date in iter_dates(text, _WORD_DATE_RE, _MONTHS)}
    chosen = sorted(select_spans(list(found), []))
    return [(s, e, found[(s, e)]) for s, e in chosen]


# Дата без года внутри диапазона: «vom 18. Juni bis zum 15. Juli 2024»,
# «2024-жылдын 18-июнунан тартып 15-июль». Год берётся у ближайшей полной даты.
_MONTH_ALT = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_PARTIAL_WORD_RE = re.compile(r"(?<![0-9])([0-9]{1,2})\.?\s*(" + _MONTH_ALT + r")(?![^\W\d_])", re.IGNORECASE)
_PARTIAL_KY_RE = re.compile(
    r"(?<![0-9])([0-9]{1,2})-(" + "|".join(sorted(KY_MONTH_STEMS, key=len, reverse=True)) + r")[а-яөүң]*",
    re.IGNORECASE,
)
_RANGE_DISTANCE = 60     # символов до полной даты, у которой берём год


def _partial_dates(text: str, full: list) -> set:
    """Даты без года рядом с полной датой -> {(день, месяц, год)}."""
    out = set()
    lookups = ((_PARTIAL_WORD_RE, lambda m: _MONTHS.get(m.lower())),
               (_PARTIAL_KY_RE, lambda m: KY_MONTH_STEMS.get(m.lower())))
    for rx, month_of in lookups:
        for m in rx.finditer(text):
            if any(_overlap(m.span(), (s, e)) for s, e, _ in full):
                continue
            month = month_of(m.group(2))
            near = [(min(abs(m.start() - e), abs(s - m.end())), date) for s, e, date in full]
            near = [x for x in near if x[0] <= _RANGE_DISTANCE]
            if month is None or not near:
                continue
            year = min(near)[1][2]
            date = to_valid_date(int(m.group(1)), month, year)
            if date:
                out.add(date)
    return out


def _parse_date_value(value: str):
    """Значение поля-даты -> (день, месяц, год) или None, если разобрать не удалось."""
    dates = _find_dates(value)
    return dates[0][2] if dates else None


def _span(field: dict):
    start, end = field.get("start"), field.get("end")
    if isinstance(start, int) and isinstance(end, int):
        return (start, end)
    return None


def _overlap(a: tuple, b: tuple) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def compare(fields: list[dict], translation: str, source_text: str | None = None) -> dict:
    """
    Сверяет поля оригинала (результат find_fields) с текстом перевода.

    Возвращает {"missing": [...], "extra": [...]}, элементы {"type", "value"}:
      missing - дата или число есть в оригинале, но его нет в переводе;
      extra   - дата или число есть в переводе, но нет в оригинале
                (подозрение на выдуманное значение).
    В missing значение берётся из оригинала, в extra - из перевода.
    Одинаковые значения не повторяются. Поле-дату, которую не удалось разобрать,
    сверить нельзя: оно попадает в missing (пусть проверит человек).
    Поля типа "name" и любые другие игнорируются.
    Дата без года внутри диапазона («18. Juni bis 15. Juli 2024») получает год соседней даты;
    source_text (оригинал целиком) нужен, чтобы так же понять «15-июль» в оригинале.
    """
    # Единый вид символов (составное и разложенное «ä» считаются одним и тем же).
    text = unicodedata.normalize("NFC", translation or "")

    # --- Что есть в переводе ---
    tr_dates = _find_dates(text)
    date_spans = [(s, e) for s, e, _ in tr_dates]
    tr_date_values = {}      # (д, м, г) -> текст в переводе
    for s, e, date in tr_dates:
        tr_date_values.setdefault(date, text[s:e])
    for date in _partial_dates(text, tr_dates):
        tr_date_values.setdefault(date, "")
    # «18. Juni» без года - часть диапазона, а не отдельное число 18.
    # Числа, пересекающиеся с датами, отбрасываются (initial taken = даты).
    date_spans += [m.span() for m in _PARTIAL_WORD_RE.finditer(text)]
    tr_numbers = select_spans(number_spans(text), list(date_spans))

    tr_number_values = {}    # цифры -> текст в переводе
    for s, e in sorted(tr_numbers):
        digits = _digits(text[s:e])
        if digits:
            tr_number_values.setdefault(digits, text[s:e])

    # --- Что есть в оригинале ---
    orig_date_spans = [
        span for f in fields if f.get("type") == "date" and (span := _span(f)) is not None
    ]
    orig_dates = set()
    if source_text:
        orig_dates |= _partial_dates(source_text, _find_dates(source_text))
    orig_numbers = set()
    seen = set()
    missing = []

    for f in fields:
        kind = f.get("type")
        value = f.get("value") or ""

        if kind == "date":
            date = _parse_date_value(value)
            ident = ("date", date if date is not None else value)
            if ident in seen:
                continue
            seen.add(ident)
            if date is not None:
                orig_dates.add(date)
            if date is None or date not in tr_date_values:
                missing.append({"type": "date", "value": value})

        elif kind == "number":
            span = _span(f)
            # Число, которое входит в найденную дату, отдельным числом не считаем.
            if span is not None and any(_overlap(span, d) for d in orig_date_spans):
                continue
            digits = _digits(value)
            if not digits:
                continue
            ident = ("number", digits)
            if ident in seen:
                continue
            seen.add(ident)
            orig_numbers.add(digits)
            if digits not in tr_number_values:
                missing.append({"type": "number", "value": value})

    # --- Лишнее в переводе (в порядке появления в тексте) ---
    candidates = []
    for s, e, date in tr_dates:
        if date not in orig_dates:
            candidates.append((s, "date", date, text[s:e]))
    for s, e in tr_numbers:
        digits = _digits(text[s:e])
        if digits and digits not in orig_numbers:
            candidates.append((s, "number", digits, text[s:e]))

    extra = []
    seen_extra = set()
    for _, kind, key, value in sorted(candidates, key=lambda c: c[0]):
        if (kind, key) in seen_extra:
            continue
        seen_extra.add((kind, key))
        extra.append({"type": kind, "value": value})

    return {"missing": missing, "extra": extra}