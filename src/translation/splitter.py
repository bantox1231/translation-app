"""Разбиение текста на короткие сегменты и обратная склейка.
Модель обучалась на коротких фразах, поэтому длинный текст нужно резать.
Ограничение: сокращения вида «г. Бишкек» могут дать лишний разрыв, это нормально для MVP."""
import re

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def split_text(text: str, max_words: int = 40) -> list[list[str]]:
    """Возвращает список абзацев; абзац = список сегментов. Пустой абзац = []."""
    paragraphs = []
    for para in text.replace("\r\n", "\n").split("\n"):
        para = para.strip()
        chunks: list[str] = []
        if para:
            for sentence in _SENTENCE_END.split(para):
                words = sentence.split()
                for i in range(0, len(words), max_words):
                    chunks.append(" ".join(words[i:i + max_words]))
        paragraphs.append(chunks)
    return paragraphs


def join_text(paragraphs: list[list[str]]) -> str:
    return "\n".join(" ".join(p) for p in paragraphs)
