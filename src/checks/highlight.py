# -*- coding: utf-8 -*-
"""
Поиск полей в тексте документа: даты, номера, имена.

Только re и стандартная библиотека. Функции чистые: без логов, без ввода-вывода,
тексты нигде не сохраняются.

Публичный интерфейс для сервиса: find_fields(text).
Остальные публичные имена (iter_dates, number_spans, select_spans, build_word_date_re,
NUMERIC_DATE_RE, ISO_DATE_RE, to_valid_date) нужны compare.py, чтобы даты и числа
в оригинале и в переводе искались по одним и тем же правилам.

Приоритет при пересечении: дата > номер > имя. Поле с меньшим приоритетом,
пересекающееся с уже принятым, отбрасывается.
"""
import datetime
import re

# --- Настраиваемые словари ---------------------------------------------------------

# Названия месяцев в родительном падеже («12 марта 1995 г.») -> номер месяца.
# ПОКА ТОЛЬКО РУССКИЕ. Допишите кыргызские названия по образцам документов:
# ключ строчными буквами, допускается название из нескольких слов.
# Словарь читается при импорте модуля: после правки перезапустите сервис.
KY_MONTHS = {
    "января": 1,
    "февраля": 2,
    "марта": 3,
    "апреля": 4,
    "мая": 5,
    "июня": 6,
    "июля": 7,
    "августа": 8,
    "сентября": 9,
    "октября": 10,
    "ноября": 11,
    "декабря": 12,
}

# Метки, после которых идёт имя («Фамилия: Иванов»). Регистр не важен.
NAME_LABELS = ("Фамилия", "Фамилиясы", "Имя", "Отчество", "Аты")

# Кыргызские частицы в именах: «Асан уулу Бакыт», «Айгүл кызы».
KY_PARTICLES = ("уулу", "кызы")

# --- Общие куски регулярных выражений ----------------------------------------------

_L_BEFORE = r"(?<![^\W\d_])"   # слева нет буквы
_L_AFTER = r"(?![^\W\d_])"     # справа нет буквы
_SP = r"[ \t\u00a0]"           # горизонтальный пробел (без перевода строки)

# --- Даты --------------------------------------------------------------------------

# 12.03.1995 и 12/03/1995 (день, месяц, год; разделитель в дате один и тот же).
NUMERIC_DATE_RE = re.compile(
    r"(?<![0-9])([0-9]{1,2})([./])([0-9]{1,2})\2([0-9]{4})(?![0-9])"
)
# 1995-03-12
ISO_DATE_RE = re.compile(r"(?<![0-9])([0-9]{4})-([0-9]{2})-([0-9]{2})(?![0-9])")


def build_word_date_re(month_names) -> "re.Pattern":
    """
    Регулярка для дат вида «12 марта 1995 г.» / «12. März 1995».
    Группы: 1 - день, 2 - название месяца, 3 - год.
    Необязательный хвост «г.» / «года» входит в найденный фрагмент.
    """
    names = sorted({" ".join(n.lower().split()) for n in month_names}, key=len, reverse=True)
    alternatives = "|".join(r"\s+".join(re.escape(part) for part in n.split()) for n in names)
    return re.compile(
        r"(?<![0-9])([0-9]{1,2})\.?\s*(" + alternatives + r")\s+([0-9]{4})(?![0-9])"
        + r"(?:" + _SP + r"*(?:года" + _L_AFTER + r"|г" + _L_AFTER + r"\.?))?",
        re.IGNORECASE,
    )


_WORD_DATE_RE = build_word_date_re(KY_MONTHS)


# Кыргызские даты: «2024-жылдын 12-мартында», «2022-жылдын 31-майы», «2024-ж. 5-сентябрда».
# Месяц - основа русского названия с любым кыргызским окончанием.
KY_MONTH_STEMS = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "май": 5, "июн": 6,
    "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
}
KY_DATE_RE = re.compile(
    r"(?<![0-9])([0-9]{4})" + _SP + r"*-?" + _SP + r"*ж(?:ылдын|ылы|ыл|\.)"
    + r"\s*([0-9]{1,2})" + _SP + r"*-?" + _SP + r"*("
    + "|".join(sorted(KY_MONTH_STEMS, key=len, reverse=True))
    + r")[а-яөүң]*",
    re.IGNORECASE,
)


def to_valid_date(day: int, month: int, year: int):
    """Возвращает (день, месяц, год), если такая дата существует, иначе None."""
    try:
        datetime.date(year, month, day)
    except ValueError:
        return None
    return (day, month, year)


def iter_dates(text: str, word_re, months: dict):
    """
    Все существующие даты в тексте: (start, end, (день, месяц, год)).
    word_re - регулярка из build_word_date_re, months - словарь «название -> номер».
    Несуществующие даты (31.02.2020, 12.13.1995) пропускаются.
    """
    lookup = {" ".join(k.lower().split()): v for k, v in months.items()}

    for m in NUMERIC_DATE_RE.finditer(text):
        date = to_valid_date(int(m.group(1)), int(m.group(3)), int(m.group(4)))
        if date:
            yield m.start(), m.end(), date

    for m in ISO_DATE_RE.finditer(text):
        date = to_valid_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if date:
            yield m.start(), m.end(), date

    for m in KY_DATE_RE.finditer(text):
        date = to_valid_date(int(m.group(2)), KY_MONTH_STEMS[m.group(3).lower()], int(m.group(1)))
        if date:
            yield m.start(), m.end(), date

    for m in word_re.finditer(text):
        month = lookup.get(" ".join(m.group(2).lower().split()))
        if month is None:
            continue
        date = to_valid_date(int(m.group(1)), month, int(m.group(3)))
        if date:
            yield m.start(), m.end(), date


# --- Номера ------------------------------------------------------------------------

# Длинные последовательности цифр (от 6 цифр).
_LONG_DIGITS_RE = re.compile(r"(?<![0-9])[0-9]{6,}(?![0-9])")

# Серия: две заглавные буквы (латиница или кириллица) + 5 и больше цифр: AN 1234567.
_SERIES_RE = re.compile(
    _L_BEFORE + r"[A-ZА-ЯЁӨҮҢ]{2}[ \t\u00a0]?[0-9]{5,}(?![0-9])"
)

# Суммы. Число: «1500», «1 500», «1.500,50», «1,500.50».
_GROUP_SEP = r"[ \u00a0\u202f.,]"
_AMOUNT = r"(?:[0-9]{1,3}(?:" + _GROUP_SEP + r"[0-9]{3})+|[0-9]+)(?:[.,][0-9]{1,2})?"
# Валюта: русский/кыргызский, немецкий (для переводов), коды.
_CURRENCY_WORD = (
    r"(?:сом(?:ов|а|у|ы|ом|ду|дун|го|дон|дук)?|руб(?:лей|ля|ль|\.)?|тенге|долл(?:аров|ара|ар|\.)?|евро"
    r"|som|euro|rubel|dollar|usd|eur|kgs|rub|kzt)"
)
# Число + валюта: «1 500,50 сом», «1.500,50 Som», «100 €».
_SUM_AFTER_RE = re.compile(
    r"(?<![0-9.,])" + _AMOUNT + _SP + r"*(?:" + _CURRENCY_WORD + _L_AFTER + r"|[$€₽₸])",
    re.IGNORECASE,
)
# Валюта + число: «$100», «EUR 1.500,50».
_SUM_BEFORE_RE = re.compile(
    r"(?:[$€₽₸]|" + _L_BEFORE + r"(?:usd|eur|kgs|rub|kzt))" + _SP + r"*" + _AMOUNT + r"(?![0-9])",
    re.IGNORECASE,
)
# Число с разделителями разрядов без валюты: «1 500», «1.500,50».
_SUM_GROUPED_RE = re.compile(
    r"(?<![0-9.,])[0-9]{1,3}(?:" + _GROUP_SEP + r"[0-9]{3})+(?:[.,][0-9]{1,2})?(?![0-9])"
)
# Число с двумя знаками после запятой без валюты: «1500,50».
_SUM_DECIMAL_RE = re.compile(r"(?<![0-9.,])[0-9]+[.,][0-9]{2}(?![0-9]|[.,][0-9])")

_NUMBER_REGEXES = (
    _SERIES_RE,
    _LONG_DIGITS_RE,
    _SUM_AFTER_RE,
    _SUM_BEFORE_RE,
    _SUM_GROUPED_RE,
    _SUM_DECIMAL_RE,
)


def number_spans(text: str) -> list:
    """Все кандидаты в номера как (start, end). Пересечения здесь не разрешаются."""
    spans = []
    for regex in _NUMBER_REGEXES:
        spans.extend(m.span() for m in regex.finditer(text))
    return spans


# --- Имена -------------------------------------------------------------------------

_UP = "А-ЯЁӨҮҢ"
_LOW = "а-яёөүң"
# Слово с заглавной буквы (допускается дефис: Петров-Водкин).
_CAPWORD = "[" + _UP + "][" + _LOW + "]+(?:-[" + _UP + "][" + _LOW + "]+)?"

_LABELS_ALT = "|".join(re.escape(x) for x in sorted(NAME_LABELS, key=len, reverse=True))
# Само слово-метка («Имя», «Фамилия») именем не считается.
_NOT_LABEL = r"(?!(?i:" + _LABELS_ALT + r")" + _L_AFTER + r")"

# 1) 2-3 слова с заглавной буквы подряд (в одной строке). Длиннее (4+) - скорее заголовок.
_RUN_WORD = _NOT_LABEL + _CAPWORD
_NAME_RUN_RE = re.compile(
    _L_BEFORE + _RUN_WORD + r"(?:" + _SP + r"+" + _RUN_WORD + r")+" + _L_AFTER
)

# 2) Слово после метки: «Фамилия: Иванов», «Аты - Бакыт» (до трёх слов).
_LABEL_WORD = "[" + _UP + "A-Z][^\\W\\d_]*(?:-[" + _UP + "A-Z][^\\W\\d_]*)?"
_LABEL_VALUE_WORD = _NOT_LABEL + _LABEL_WORD
_NAME_LABEL_RE = re.compile(
    _L_BEFORE + r"(?i:" + _LABELS_ALT + r")" + _L_AFTER
    + r"(?:" + _SP + r"*[:\-–—]" + _SP + r"*|" + _SP + r"+)"
    + r"(?P<val>" + _LABEL_VALUE_WORD + r"(?:" + _SP + r"+" + _LABEL_VALUE_WORD + r"){0,2})"
)

# 3) Отчества: -ович, -евич, -овна, -евна.
_PATRONYMIC_RE = re.compile(
    _L_BEFORE
    + r"(?:[" + _UP + r"][" + _LOW + r"]*(?:ович|евич|овна|евна)"
    + r"|[" + _UP + r"]+(?:ОВИЧ|ЕВИЧ|ОВНА|ЕВНА))"
    + _L_AFTER
)

# 4) Кыргызские «уулу»/«кызы»: «Бакыт Асан уулу», «Асан уулу Бакыт», «Айгүл кызы».
_KY_NAME_RE = re.compile(
    _L_BEFORE + r"(?:" + _CAPWORD + _SP + r"+){1,2}"
    + r"(?i:" + "|".join(re.escape(p) for p in KY_PARTICLES) + r")" + _L_AFTER
    + r"(?:" + _SP + r"+" + _CAPWORD + r")?"
)


def _merge_overlapping(spans: list) -> list:
    """Склеивает пересекающиеся отрезки в один (для имён: правила дополняют друг друга)."""
    merged = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


# Слова названий органов и документов: цепочка с ними - не имя («Кыргыз Республикасынын Эмгек»).
_NOT_NAME_WORDS = {
    "кыргыз", "кыргызской", "кыргызская", "республикасынын", "республикасы", "республики", "республика",
    "министрлер", "кабинетинин", "кабинети", "кабинета", "кабинет", "министров", "министерство",
    "министрлиги", "министрлигинин", "мамлекеттик", "президентинин", "президенти", "жогорку", "кеңеш",
    "кеңешинин", "эмгек", "кодекс", "кодекси", "кодексинин", "закон", "закона", "мыйзамы", "мыйзамынын",
    "бишкек", "ош", "чүй", "банк", "университет", "университети",
}

# Инициалы и фамилия: «А.А. Асанов», «Асанов А.А.».
_INITIALS_NAME_RE = re.compile(
    _L_BEFORE + r"(?:[" + _UP + r"]\.[ \t ]?){1,2}" + _CAPWORD + _L_AFTER
    + r"|" + _L_BEFORE + _CAPWORD + _SP + r"+[" + _UP + r"]\.[ \t ]?[" + _UP + r"]\."
)


def _name_spans(text: str) -> list:
    spans = []
    for m in _NAME_RUN_RE.finditer(text):
        words = m.group().split()
        if 2 <= len(words) <= 3 and not any(w.lower() in _NOT_NAME_WORDS for w in words):
            spans.append(m.span())
    for m in _INITIALS_NAME_RE.finditer(text):
        spans.append(m.span())
    for m in _NAME_LABEL_RE.finditer(text):
        spans.append(m.span("val"))
    for m in _PATRONYMIC_RE.finditer(text):
        spans.append(m.span())
    for m in _KY_NAME_RE.finditer(text):
        spans.append(m.span())
    return _merge_overlapping(spans)


# --- Разрешение пересечений и главная функция ----------------------------------------

def select_spans(spans, taken: list) -> list:
    """
    Жадно выбирает непересекающиеся отрезки: сначала длинные, при равной длине левее.
    Отрезки, пересекающиеся с уже занятыми (taken), отбрасываются.
    Выбранные отрезки добавляются в taken (список изменяется на месте).
    """
    chosen = []
    for start, end in sorted(set(spans), key=lambda se: (-(se[1] - se[0]), se[0])):
        if any(start < t_end and t_start < end for t_start, t_end in taken):
            continue
        chosen.append((start, end))
        taken.append((start, end))
    return chosen


def find_fields(text: str) -> list[dict]:
    """
    Ищет в тексте даты, номера и имена.

    Возвращает список {"type": "date"|"number"|"name", "start": int, "end": int, "value": str},
    отсортированный по start. text[start:end] == value.
    Точность у имён неидеальна (простые правила), у дат и номеров выше.
    """
    if not text:
        return []

    dates = [(s, e) for s, e, _ in iter_dates(text, _WORD_DATE_RE, KY_MONTHS)]

    taken: list = []
    fields = []
    # Порядок важен: это и есть приоритет (дата > номер > имя).
    for kind, spans in (
        ("date", dates),
        ("number", number_spans(text)),
        ("name", _name_spans(text)),
    ):
        for start, end in select_spans(spans, taken):
            fields.append({"type": kind, "start": start, "end": end, "value": text[start:end]})

    fields.sort(key=lambda f: (f["start"], f["end"]))
    return fields