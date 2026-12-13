"""Разбиение текста на короткие сегменты и обратная склейка.

Модель обучалась на коротких фразах, поэтому длинный текст режется на предложения.
Что учитывается:
  * строки, разорванные переносом (OCR, PDF, копирование из документа), склеиваются
    обратно в предложение, перенос слова «зарегистри-\\nрован» убирается;
  * точка после сокращения (г., ул., д., им., т.е.) и после инициала (Ж. Баласагын)
    не считается концом предложения;
  * слишком длинное предложение делится по «;» и «,», и только если их нет - по словам.
"""
import re

# Сокращения, после которых точка не заканчивает предложение (строчными, без точки).
ABBREVIATIONS = {
    # русские
    "г", "гг", "ул", "д", "кв", "корп", "стр", "обл", "р-н", "пр", "просп", "пр-т", "пер", "пл",
    "с", "пос", "пгт", "мкр", "им", "т", "е", "тел", "п", "пп", "ст", "ч", "рис", "см", "напр",
    "руб", "коп", "тыс", "млн", "млрд", "сом", "долл", "зам", "нач", "проф", "доц", "акад",
    "англ", "нем", "рус", "кырг", "каз", "др", "рег", "св", "вып",
    # кыргызские: ш. (шаары), көч. (көчөсү), ж. (жылы), жж. (жылдары), а. (айылы)
    "ш", "көч", "ж", "жж", "а",
    # немецкие и английские
    "nr", "str", "z", "b", "bzw", "ca", "usw", "evtl", "ggf", "inkl", "vgl", "dr", "prof",
    "hr", "fr", "mr", "mrs", "ms", "no", "vs", "etc", "e.g", "i.e", "inc", "ltd", "co", "st",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "okt", "nov", "dec", "dez",
}

# Конец строки, после которого новая строка - это точно новая строка (а не продолжение).
_LINE_END = re.compile(r"[.!?…:;]['\"»”)\]]*$")
# Строка-пункт списка: «1) ...», «2. ...», «а) ...» - не приклеиваем к предыдущей.
# (Строки с заглавной буквы и так не приклеиваются: «Фамилия: Иванов».)
_LIST_ITEM = re.compile(r"^(\d+[.)]|[а-яa-z][)])\s")
# Сокращение с точками внутри: «т.е», «т.д», «г.р», «e.g».
_DOTTED_ABBR = re.compile(r"([^\W\d_]{1,3}\.)+[^\W\d_]{1,3}")

# Кандидат на границу предложения: знаки конца, затем закрывающие кавычки/скобки, затем пробел.
_BOUNDARY = re.compile(r"([.!?…]+)(['\"»”)\]]*)\s+")
_PREV_TOKEN = re.compile(r"(\S+)$")
# «г.»/«гг.»/«ж.» после года - это «год», и точка может закончить предложение.
_YEAR_ABBR = {"г", "гг", "ж", "жж"}
_YEAR = re.compile(r"(\d{1,2}[./]\d{1,2}[./])?\d{4}")


def _merge_lines(lines: list[str]) -> list[str]:
    """Склеивает строки, разорванные при вёрстке. Пустая строка остаётся разделителем абзацев."""
    out: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            out.append("")
            continue
        if out and out[-1]:
            prev = out[-1]
            starts_lower = line[0].islower() or line[0].isdigit()
            new_item = bool(_LIST_ITEM.match(line))
            if prev.endswith("-") and len(prev) > 1 and prev[-2].isalpha() and line[0].islower():
                out[-1] = prev[:-1] + line                     # «зарегистри-» + «рован»
                continue
            if not _LINE_END.search(prev) and starts_lower and not new_item:
                out[-1] = prev + " " + line
                continue
        out.append(line)
    return out


def _is_boundary(text: str, start: int, m: re.Match) -> bool:
    nxt = text[m.end():m.end() + 1]
    if nxt and (nxt.islower()):
        return False                                       # «т.д. и ...», «г. бишкек»
    if "." in m.group(1) and set(m.group(1)) == {"."}:
        token = _PREV_TOKEN.search(text[start:m.start(1)])
        if token:
            word = token.group(1).lstrip("(«\"'“").lower()
            before = text[start:token.start(1) + start].split()
            if word in _YEAR_ABBR and before and _YEAR.fullmatch(before[-1]):
                return True                                # «... с 2019 г. Справка ...» - конец
            if word.endswith(("-ж", "-жж")) and _YEAR.fullmatch(word.rsplit("-", 1)[0]):
                return True                                # «1995-ж. Ал ...»
            if word in ABBREVIATIONS or _DOTTED_ABBR.fullmatch(word):
                return False
            if len(word) == 1 and word.isalpha():
                return False                               # инициал: «Ж. Баласагын»
            if re.fullmatch(r"\d{1,2}", word) and nxt.isdigit():
                return False
    return True


def _sentences(para: str) -> list[str]:
    result, start = [], 0
    for m in _BOUNDARY.finditer(para):
        if _is_boundary(para, start, m):
            end = m.start(1) + len(m.group(1)) + len(m.group(2))
            result.append(para[start:end].strip())
            start = m.end()
    tail = para[start:].strip()
    if tail:
        result.append(tail)
    return result


def _split_long(sentence: str, max_words: int) -> list[str]:
    """Делит длинное предложение по «;» или «,» ближе к середине, иначе по словам."""
    words = sentence.split()
    if len(words) <= max_words:
        return [sentence]
    for sep in (";", ","):
        cuts = [m.end() for m in re.finditer(re.escape(sep) + r"\s", sentence)]
        if cuts:
            middle = len(sentence) / 2
            cut = min(cuts, key=lambda c: abs(c - middle))
            left, right = sentence[:cut].strip(), sentence[cut:].strip()
            if left and right:
                return _split_long(left, max_words) + _split_long(right, max_words)
    return [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]


def split_text(text: str, max_words: int = 40) -> list[list[str]]:
    """Возвращает список строк; строка = список сегментов. Пустая строка = []."""
    lines = _merge_lines(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    paragraphs = []
    for line in lines:
        chunks: list[str] = []
        for sentence in _sentences(line):
            chunks.extend(_split_long(sentence, max_words))
        paragraphs.append(chunks)
    return paragraphs


def join_text(paragraphs: list[list[str]]) -> str:
    return "\n".join(" ".join(p) for p in paragraphs)
