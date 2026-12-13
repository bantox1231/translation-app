# -*- coding: utf-8 -*-
"""Тесты src/checks/compare.py."""
import pytest

from src.checks.compare import DE_MONTHS, compare
from src.checks.highlight import find_fields

NO_DIFF = {"missing": [], "extra": []}


def _check(original: str, translation: str) -> dict:
    """Интеграционный путь: поля из оригинала -> сверка с переводом."""
    return compare(find_fields(original), translation)


# --- Всё верно: расхождений нет (даты и номера в разных форматах) ---------------------

OK_CASES = [
    # даты
    ("Дата рождения: 12.03.1995", "Geburtsdatum: 12. März 1995"),
    ("Дата: 12/03/1995", "Datum: 12.03.1995"),
    ("Дата: 1995-03-12", "Datum: 12. März 1995"),
    ("Дата: 12 марта 1995 г.", "Datum: 12.03.1995"),
    ("Выдан 5 июля 2019 года", "Ausgestellt am 5. Juli 2019"),
    ("Дата: 1 января 2000 г.", "Datum: 1. Januar 2000"),
    ("Дата: 12 августа 2001", "Datum: 12. August 2001"),
    ("Дата: 15 мая 2010 г.", "Datum: 15. Mai 2010"),
    ("Дата: 03.03.2003", "Datum: 3. März 2003"),
    ("Дата: 10.10.2010", "Datum: 10. Oktober 2010"),
    # номера
    ("Паспорт AN 1234567", "Reisepass AN 1234567"),
    ("ИНН 21203199500123", "Steuernummer 21203199500123"),
    # суммы: «1 500,50» и «1.500,50» равны (сравниваем только цифры)
    ("Сумма 1 500,50 сом", "Betrag 1.500,50 Som"),
    ("Сумма: 1500,50", "Betrag: 1 500,50"),
    # дата и номер вместе
    (
        "Выдан 30 декабря 2020 г., паспорт AN 7654321",
        "Ausgestellt am 30. Dezember 2020, Reisepass AN 7654321",
    ),
]


@pytest.mark.parametrize("original,translation", OK_CASES)
def test_everything_matches(original, translation):
    assert _check(original, translation) == NO_DIFF


# --- Расхождения -----------------------------------------------------------------------

def test_changed_series_number_is_detected():
    result = _check("Паспорт AN 1234567", "Reisepass AN 1234576")
    assert result["missing"] == [{"type": "number", "value": "AN 1234567"}]
    assert result["extra"] == [{"type": "number", "value": "AN 1234576"}]


def test_changed_date_is_detected():
    result = _check("Дата рождения: 12.03.1995", "Geburtsdatum: 13. März 1995")
    assert result["missing"] == [{"type": "date", "value": "12.03.1995"}]
    assert result["extra"] == [{"type": "date", "value": "13. März 1995"}]


def test_changed_sum_is_detected():
    result = _check("Сумма: 1 500,50 сом", "Betrag: 1.500,00 Som")
    assert result["missing"] == [{"type": "number", "value": "1 500,50 сом"}]
    assert result["extra"] == [{"type": "number", "value": "1.500,00 Som"}]


def test_number_missing_in_translation():
    result = _check("Паспорт AN 1234567", "Reisepass")
    assert result["missing"] == [{"type": "number", "value": "AN 1234567"}]
    assert result["extra"] == []


def test_invented_number_in_translation():
    result = _check("Сумма 100 сом", "Betrag 100 Som, Kontonummer 12345678")
    assert result["missing"] == []
    assert result["extra"] == [{"type": "number", "value": "12345678"}]


def test_small_numbers_in_translation_are_not_suspicious():
    # «3 Kinder», «Wohnung 12» - не номера и не суммы, в extra не попадают.
    assert _check("Паспорт AN 1234567", "Reisepass AN 1234567, 3 Kinder, Wohnung 12") == NO_DIFF


def test_duplicates_are_reported_once():
    result = _check("Паспорт AN 1234567 и снова AN 1234567", "Reisepass")
    assert result["missing"] == [{"type": "number", "value": "AN 1234567"}]


# --- Особые случаи -----------------------------------------------------------------------

@pytest.mark.parametrize(
    "translation",
    ["12. März 1995", "12. MÄRZ 1995", "12 Maerz 1995", "12.März 1995", "12. Ma\u0308rz 1995"],
)
def test_german_march_spellings(translation):
    assert _check("Дата: 12.03.1995", translation) == NO_DIFF


@pytest.mark.parametrize("name,number", sorted(DE_MONTHS.items()))
def test_all_german_months(name, number):
    original = f"Дата: 2020-{number:02d}-05"
    assert _check(original, f"Datum: 5. {name.title()} 2020") == NO_DIFF


def test_number_inside_date_is_not_counted_separately():
    # Поле-число пересекается с полем-датой: отдельным числом оно не считается.
    fields = [
        {"type": "date", "start": 0, "end": 10, "value": "12.03.1995"},
        {"type": "number", "start": 0, "end": 5, "value": "12.03"},
    ]
    assert compare(fields, "12.03.1995") == NO_DIFF


def test_names_do_not_participate():
    fields = [{"type": "name", "start": 0, "end": 20, "value": "Иванов Иван Иванович"}]
    assert compare(fields, "Hans Müller") == NO_DIFF


def test_unparseable_date_goes_to_missing():
    fields = [{"type": "date", "start": 0, "end": 3, "value": "foo"}]
    assert compare(fields, "irgendein Text") == {
        "missing": [{"type": "date", "value": "foo"}],
        "extra": [],
    }


def test_empty_input():
    assert compare([], "") == NO_DIFF


# --- Целый документ -------------------------------------------------------------------------

ORIGINAL_DOC = (
    "Справка\n"
    "Иванов Иван Иванович\n"
    "Дата рождения: 12 марта 1995 г.\n"
    "Паспорт: AN 1234567, выдан 5 июля 2019 г.\n"
    "ИНН 21203199500123\n"
    "Сумма: 1 500,50 сом\n"
)
TRANSLATION_DOC = (
    "Bescheinigung\n"
    "Iwanow Iwan Iwanowitsch\n"
    "Geburtsdatum: 12. März 1995\n"
    "Reisepass: AN 1234567, ausgestellt am 5. Juli 2019\n"
    "Steuernummer 21203199500123\n"
    "Betrag: 1.500,50 Som\n"
)


def test_whole_document_is_consistent():
    assert _check(ORIGINAL_DOC, TRANSLATION_DOC) == NO_DIFF


def test_whole_document_with_one_changed_digit():
    broken = TRANSLATION_DOC.replace("21203199500123", "21203199500132")
    result = _check(ORIGINAL_DOC, broken)
    assert result["missing"] == [{"type": "number", "value": "21203199500123"}]
    assert result["extra"] == [{"type": "number", "value": "21203199500132"}]

def test_date_range_shares_year():
    from src.checks.highlight import find_fields
    src = "2024-жылдын 18-июнунан тартып 15-июль күндөрү узактыгы 28 календардык күн"
    tr = "vom 18. Juni bis zum 15. Juli 2024, 28 Kalendertage"
    assert compare(find_fields(src), tr, source_text=src) == {"missing": [], "extra": []}
