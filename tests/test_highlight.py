# -*- coding: utf-8 -*-
"""Тесты src/checks/highlight.py."""
import pytest

from src.checks.highlight import find_fields, select_spans


def _pairs(fields):
    return [(f["type"], f["value"]) for f in fields]


# --- Даты ----------------------------------------------------------------------------

DATE_CASES = [
    "12.03.1995",
    "12/03/1995",
    "1995-03-12",
    "12 марта 1995 г.",
    "12 марта 1995 года",
    "12 МАРТА 1995",
    "1 января 2000 г.",
    "5 июля 2019г.",
]


@pytest.mark.parametrize("raw", DATE_CASES)
def test_date_formats(raw):
    text = f"Дата: {raw} (конец)"
    fields = find_fields(text)
    assert _pairs(fields) == [("date", raw)]
    assert text[fields[0]["start"]:fields[0]["end"]] == raw


@pytest.mark.parametrize("raw", ["31.02.2020", "12.13.1995", "00.01.2020", "1995-13-40"])
def test_invalid_dates_are_not_dates(raw):
    fields = find_fields(f"Дата: {raw}")
    assert [f for f in fields if f["type"] == "date"] == []


# --- Номера --------------------------------------------------------------------------

NUMBER_CASES = [
    "AN 1234567",       # серия + цифры
    "AN1234567",        # без пробела
    "КР 7654321",       # кириллические буквы серии
    "21203199500123",   # длинная последовательность цифр
    "123456",           # ровно 6 цифр
    "1 500,50 сом",     # сумма с валютой
    "1.500,50",         # сумма с разделителями
    "1500,50",          # сумма с копейками
    "$100",             # валюта перед числом
    "15 000",           # число с разделителем разрядов
]


@pytest.mark.parametrize("raw", NUMBER_CASES)
def test_number_formats(raw):
    text = f"Номер: {raw} (конец)"
    fields = find_fields(text)
    assert _pairs(fields) == [("number", raw)]
    assert text[fields[0]["start"]:fields[0]["end"]] == raw


def test_short_numbers_are_ignored():
    assert find_fields("дом 12, кв. 5, индекс 12345") == []


def test_series_wins_over_plain_digits():
    # И «AN 1234567», и «1234567» подходят, остаётся более длинное поле.
    assert _pairs(find_fields("паспорт AN 1234567")) == [("number", "AN 1234567")]


# --- Имена ---------------------------------------------------------------------------

NAME_CASES = [
    "Иванов Иван",
    "Иванов Иван Иванович",
    "Петров-Водкин Иван",
    "Сергеевич",          # отчество само по себе
    "Ивановна",
    "Бакыт Асан уулу",
    "Асан уулу Бакыт",
    "Айгүл кызы",
]


@pytest.mark.parametrize("raw", NAME_CASES)
def test_names(raw):
    assert _pairs(find_fields(f"выдана {raw}, конец")) == [("name", raw)]


def test_name_labels():
    text = "Фамилия: Иванов\nИмя: Иван\nАты: Бакыт"
    assert _pairs(find_fields(text)) == [
        ("name", "Иванов"),
        ("name", "Иван"),
        ("name", "Бакыт"),
    ]


def test_label_header_is_not_a_name():
    assert find_fields("Фамилия Имя Отчество") == []


def test_long_capitalized_run_is_not_a_name():
    # 4 слова с заглавной подряд - скорее заголовок, чем имя.
    assert find_fields("Кыргыз Республикасынын Билим Берүү министрлиги") == []


# --- Приоритеты и общий результат ----------------------------------------------------

def test_number_has_priority_over_name():
    # Слово «AN» подходит и как имя после метки, и как часть серии: остаётся номер.
    assert _pairs(find_fields("Фамилия: AN 1234567")) == [("number", "AN 1234567")]


def test_select_spans_prefers_longer_and_respects_taken():
    taken = [(5, 6)]  # уже занято полем с более высоким приоритетом
    chosen = select_spans([(0, 10), (20, 25), (22, 24)], taken)
    assert chosen == [(20, 25)]


def test_empty_text():
    assert find_fields("") == []


def test_realistic_document_is_sorted_and_consistent():
    text = (
        "Справка\n"
        "Иванов Иван Иванович, дата рождения 12.03.1995, паспорт AN 1234567,\n"
        "выдан 5 июля 2019 г. Сумма: 1 500,50 сом."
    )
    fields = find_fields(text)

    assert _pairs(fields) == [
        ("name", "Иванов Иван Иванович"),
        ("date", "12.03.1995"),
        ("number", "AN 1234567"),
        ("date", "5 июля 2019 г."),
        ("number", "1 500,50 сом"),
    ]
    assert [f["start"] for f in fields] == sorted(f["start"] for f in fields)
    for f in fields:
        assert text[f["start"]:f["end"]] == f["value"]

def test_kyrgyz_dates_and_som_cases():
    from src.checks.compare import compare
    text = "Бул маалымкат 2024-жылдын 12-мартында берилди. Айлык акысы 40000 сомду түзөт. 2022-жылдын 31-майы, № 288"
    fields = find_fields(text)
    values = {(f["type"], f["value"]) for f in fields}
    assert ("date", "2024-жылдын 12-мартында") in values
    assert ("date", "2022-жылдын 31-майы") in values
    assert ("number", "40000 сомду") in values
    tr = "Diese Bescheinigung wurde am 12. März 2024 ausgestellt. Das Gehalt beträgt 40.000 Som. 31. Mai 2022, Nr. 288"
    assert compare(fields, tr) == {"missing": [], "extra": []}
