from src.translation.splitter import split_text, join_text


def test_sentences_are_split():
    p = split_text("Привет. Как дела? Хорошо!")
    assert p == [["Привет.", "Как дела?", "Хорошо!"]]


def test_dates_are_not_broken():
    p = split_text("Родилась 12.03.1995 в Бишкеке.")
    assert len(p[0]) == 1 and "12.03.1995" in p[0][0]


def test_long_sentence_is_cut_by_words():
    p = split_text(" ".join(["слово"] * 100), max_words=40)
    assert [len(c.split()) for c in p[0]] == [40, 40, 20]


def test_paragraphs_survive_roundtrip():
    text = "Первый абзац.\n\nВторой абзац."
    assert join_text(split_text(text)) == text
