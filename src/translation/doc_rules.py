# -*- coding: utf-8 -*-
"""
Правила для официальных документов (бланков) вокруг нейросетевого перевода.

Модель обучалась на обычных фразах и плохо переводит то, чем полны бланки:
  * короткие заголовки и подписи полей: «БУЙРУК» -> «Gläubige», «(колу)» -> «(Hand)»;
  * строки-формы с табуляцией: «00.00.0000 <табы> Бишкек ш.» -> выдуманное предложение;
  * пустые поля и знаки: «№ ______» -> «Nein ______»;
  * имена: «Асанов Асан Асановичке» -> «Asanow Asanowicz» (потеряно имя).

Поэтому:
  1) строка с табуляцией (или 4+ пробелами внутри) делится на поля, каждое переводится
     отдельно, разделители сохраняются;
  2) сегмент без букв (даты-заглушки, номера, подчёркивания) не переводится;
  3) сегмент, целиком совпавший со словарём бланков, берётся из словаря;
  4) в кыргызском тексте ФИО с отчеством или инициалами заранее пишутся латиницей
     по схеме загранпаспорта (ICAO 9303), чтобы перевод совпадал с паспортом;
  5) после перевода выравниваются варианты одного названия («Kirgistanischen Republik»).
"""
from __future__ import annotations

import re

# --- 1. Поля строки-формы -------------------------------------------------------------

_FIELD_SEP = re.compile(r"(\t[\t ]*| {4,})")


def split_fields(line: str) -> list[tuple[str, str]]:
    """«a<таб>b» -> [("", "a"), ("\t", "b")]: (разделитель перед полем, текст поля)."""
    parts = _FIELD_SEP.split(line.strip())
    fields, sep = [], ""
    for i, part in enumerate(parts):
        if i % 2:
            sep = part
        elif part:
            fields.append((sep, part))
            sep = ""
    return fields


def has_fields(line: str) -> bool:
    return bool(_FIELD_SEP.search(line.strip()))


# --- 2. Сегменты без букв ---------------------------------------------------------------

_NUMBER_SIGN = {"de": "Nr.", "en": "No.", "ru": "№", "ky": "№"}


def no_letters(segment: str) -> bool:
    return not re.search(r"[^\W\d_]", segment.replace("№", ""))


def passthrough(segment: str, tgt: str) -> str:
    return segment.replace("№", _NUMBER_SIGN.get(tgt, "№"))


def prepare_source(segment: str, tgt: str) -> str:
    """«№ 288» модель иногда переводит как «Nein 288»: заранее ставим «Nr.»/«No.»."""
    sign = _NUMBER_SIGN.get(tgt, "№")
    return segment if sign == "№" else segment.replace("№", sign)


# --- 3. Словарь бланков ---------------------------------------------------------------------
# Ключ - нормализованный текст сегмента (строчные, без лишних пробелов и конечных «:» «.»).
# Значение - перевод на каждый язык. Срабатывает только при совпадении всего сегмента.

_TERMS = [
    (("буйрук", "приказ"), {"de": "Anordnung", "en": "Order", "ru": "Приказ", "ky": "Буйрук"}),
    (("токтом", "постановление"), {"de": "Beschluss", "en": "Resolution", "ru": "Постановление", "ky": "Токтом"}),
    (("тескеме", "распоряжение"), {"de": "Verfügung", "en": "Directive", "ru": "Распоряжение", "ky": "Тескеме"}),
    (("арыз", "заявление"), {"de": "Antrag", "en": "Application", "ru": "Заявление", "ky": "Арыз"}),
    (("акт",), {"de": "Protokoll", "en": "Report", "ru": "Акт", "ky": "Акт"}),
    (("маалымкат", "справка"), {"de": "Bescheinigung", "en": "Certificate", "ru": "Справка", "ky": "Маалымкат"}),
    (("ишеним кат", "ишеним каты", "доверенность"), {"de": "Vollmacht", "en": "Power of attorney", "ru": "Доверенность", "ky": "Ишеним кат"}),
    (("мүнөздөмө", "характеристика"), {"de": "Beurteilung", "en": "Reference", "ru": "Характеристика", "ky": "Мүнөздөмө"}),
    (("түшүндүрмө кат", "объяснительная", "объяснительная записка"), {"de": "Erklärung", "en": "Explanatory note", "ru": "Объяснительная записка", "ky": "Түшүндүрмө кат"}),
    (("кызматтык кат", "служебная записка"), {"de": "Dienstliche Mitteilung", "en": "Memo", "ru": "Служебная записка", "ky": "Кызматтык кат"}),
    (("бекитем", "утверждаю"), {"de": "Genehmigt", "en": "Approved", "ru": "Утверждаю", "ky": "Бекитем"}),
    (("макулдашылды", "согласовано"), {"de": "Abgestimmt", "en": "Agreed", "ru": "Согласовано", "ky": "Макулдашылды"}),
    (("(колу)", "колу", "(подпись)", "подпись", "(кол тамгасы)"), {"de": "(Unterschrift)", "en": "(signature)", "ru": "(подпись)", "ky": "(колу)"}),
    (("аты-жөнү", "(аты-жөнү)", "ф.и.о", "фио", "(ф.и.о.)", "(фио)", "фамилиясы, аты, атасынын аты", "фамилия, имя, отчество"),
     {"de": "Vor- und Nachname", "en": "Full name", "ru": "Ф.И.О.", "ky": "Аты-жөнү"}),
    (("(дата)", "(датасы)", "дата", "датасы", "күнү"), {"de": "(Datum)", "en": "(date)", "ru": "(дата)", "ky": "(датасы)"}),
    (("негизи", "основание"), {"de": "Grundlage:", "en": "Basis:", "ru": "Основание:", "ky": "Негизи:"}),
    (("кызмат орду", "должность", "кызматы"), {"de": "Dienststellung", "en": "Position", "ru": "Должность", "ky": "Кызмат орду"}),
    (("м.о", "м.п", "мөөр орду", "место печати"), {"de": "Siegel", "en": "Seal", "ru": "М.П.", "ky": "М.О."}),
    (("бишкек ш", "бишкек шаары", "г. бишкек", "город бишкек", "гор. бишкек"), {"de": "Bischkek", "en": "Bishkek", "ru": "г. Бишкек", "ky": "Бишкек ш."}),
    (("ош ш", "ош шаары", "г. ош", "город ош", "гор. ош"), {"de": "Osch", "en": "Osh", "ru": "г. Ош", "ky": "Ош ш."}),
    (("төрага", "төрагасы", "председатель"), {"de": "Vorsitzender", "en": "Chairman", "ru": "Председатель", "ky": "Төрага"}),
    (("директор",), {"de": "Direktor", "en": "Director", "ru": "Директор", "ky": "Директор"}),
    (("башкы бухгалтер", "главный бухгалтер"), {"de": "Hauptbuchhalter", "en": "Chief accountant", "ru": "Главный бухгалтер", "ky": "Башкы бухгалтер"}),
    (("кыргыз республикасы", "кыргызская республика"), {"de": "Kirgisische Republik", "en": "Kyrgyz Republic", "ru": "Кыргызская Республика", "ky": "Кыргыз Республикасы"}),
]

GLOSSARY: dict[str, dict[str, str]] = {}
for keys, values in _TERMS:
    for key in keys:
        GLOSSARY[key] = values

_PUNCT_TAIL = re.compile(r"[\s:.;,]+$")


def _norm_key(segment: str) -> str:
    text = " ".join(segment.lower().split())
    return _PUNCT_TAIL.sub("", text)


def glossary_lookup(segment: str, tgt: str) -> str | None:
    """Перевод сегмента из словаря бланков или None. ЗАГЛАВНЫЕ в оригинале -> ЗАГЛАВНЫЕ в переводе."""
    key = _norm_key(segment)
    entry = GLOSSARY.get(key) or GLOSSARY.get(key.strip("()"))
    if not entry or tgt not in entry:
        return None
    value = entry[tgt]
    letters = [c for c in segment if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):
        value = value.upper()
    tail = segment.rstrip()[len(segment.rstrip().rstrip(":")):]  # сохранить «:» в конце
    if tail and not value.endswith(":"):
        value += ":"
    return value


# --- 4. Имена: латиница по схеме загранпаспорта (ICAO 9303) ----------------------------------

_ICAO = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
    "и": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh",
    "щ": "shch", "ъ": "ie", "ы": "y", "ь": "", "э": "e", "ю": "iu", "я": "ia",
    "ң": "n", "ө": "o", "ү": "u",
}


def transliterate(word: str) -> str:
    out = []
    for i, ch in enumerate(word):
        lat = _ICAO.get(ch.lower(), ch)
        if ch.isupper() and lat:
            lat = lat.upper() if (len(word) > 1 and word.isupper()) else lat[0].upper() + lat[1:]
        out.append(lat)
    return "".join(out)


_UP = "А-ЯЁӨҮҢ"
_LOW = "а-яёөүң"
_CAP = f"[{_UP}][{_LOW}]+"
# Кыргызские падежные окончания после фамилии или отчества: Асановичке, Асановдун, Маратовнага.
_KY_CASE_ALT = (r"(?:га|ге|го|гө|ка|ке|ко|кө|нын|нин|нун|нүн|дын|дин|дун|дүн|тын|тин|тун|түн|"
                r"ны|ни|ну|нү|ды|ди|ду|дү|ты|ти|ту|тү|дан|ден|дон|дөн|тан|тен|тон|төн|нан|нен|нон|нөн|"
                r"да|де|до|дө|та|те|то|тө)")
_KY_CASE = _KY_CASE_ALT + "?"
_PATRONYMIC = rf"[{_UP}][{_LOW}]*(?:ович|евич|овна|евна){_KY_CASE}"
_SURNAME = rf"[{_UP}][{_LOW}]*(?:ов|ев|ин|ова|ева|ина|уулу|кызы){_KY_CASE}"
_INITIAL = rf"[{_UP}]\.\s?"

_NAME_RES = [
    # Фамилия Имя Отчество(+падеж): «Асанов Асан Асановичке»
    re.compile(rf"(?<![{_UP}{_LOW}]){_CAP}\s+{_CAP}\s+{_PATRONYMIC}(?![{_LOW}])"),
    # Имя Отчество Фамилия: «Асан Асанович Асанов»
    re.compile(rf"(?<![{_UP}{_LOW}]){_CAP}\s+[{_UP}][{_LOW}]*(?:ович|евич|овна|евна)\s+{_SURNAME}(?![{_LOW}])"),
    # Инициалы + фамилия: «А.А. Асанов», «А. А. Асановдун»
    re.compile(rf"(?<![{_UP}{_LOW}.]){_INITIAL}{_INITIAL}?{_SURNAME}(?![{_LOW}])"),
    # Фамилия + инициалы: «Асанов А.А.»
    re.compile(rf"(?<![{_UP}{_LOW}]){_SURNAME}\s+[{_UP}]\.\s?[{_UP}]\.?"),
]
_CASE_TAIL = re.compile(rf"((?:ович|евич|овна|евна|ова|ева|ина|ов|ев|ин)){_KY_CASE_ALT}$")


def _strip_case(word: str) -> str:
    m = _CASE_TAIL.search(word)
    return word[: m.end(1)] if m else word


def protect_names(segment: str) -> str:
    """ФИО в кыргызском тексте -> латиница (ICAO). Нужен только для перевода на de/en."""
    def repl(m: re.Match) -> str:
        words = re.split(r"(\s+|\.)", m.group(0))
        return "".join(transliterate(_strip_case(w)) if w.strip() and w != "." else w for w in words)

    for rx in _NAME_RES:
        segment = rx.sub(repl, segment)
    return segment


# --- 5. Единообразие названий в переводе ---------------------------------------------------------

_NORMALIZE = {
    "de": [
        (re.compile(r"\b(?:Kirgischen|Kirgistanischen|Kirgisistanischen|Kyrgyzischen|Kirgizischen|Kyrgyzstanischen|Kirgiz)\s+Republik\b"),
         "Kirgisischen Republik"),
        (re.compile(r"\b(?:Kirgische|Kirgistanische|Kirgisistanische|Kyrgyzische|Kirgizische)\s+Republik\b"),
         "Kirgisische Republik"),
        (re.compile(r"\bBishkek\b"), "Bischkek"),
    ],
    "en": [
        (re.compile(r"\b(?:Kirghiz|Kirgiz|Kyrgyzstan|Kirgyz)\s+Republic\b"), "Kyrgyz Republic"),
    ],
}


def normalize_output(text: str, tgt: str) -> str:
    for rx, repl in _NORMALIZE.get(tgt, []):
        text = rx.sub(repl, text)
    return text
