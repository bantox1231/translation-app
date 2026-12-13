# -*- coding: utf-8 -*-
"""
Хранилище документов в памяти и временные файлы в TMP_DIR.

Правила безопасности:
  * файлы лежат только в TMP_DIR под именем <id><расширение>, расширение определяется
    по сигнатуре файла, имя от пользователя нигде не используется;
  * имена файлов и тексты не логируются, в сообщениях ошибок только фиксированные коды;
  * метода «список документов» нет намеренно.
"""
from __future__ import annotations

import dataclasses
import logging
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from src import config

_log = logging.getLogger(__name__)

# id всегда состоит из 32 hex-символов (uuid4().hex). Любой другой id считается чужим:
# с файлами по нему ничего не делаем (защита от подстановки "*" и "../" в URL).
_ID_RE = re.compile(r"[0-9a-f]{32}")
_ALLOWED_EXT = (".pdf", ".png", ".jpg", ".docx", ".txt")


@dataclasses.dataclass
class DocumentRecord:
    id: str
    status: str = "processing"          # "processing" | "ready" | "failed"
    source_lang: str = ""               # "auto" до распознавания, потом определённый язык
    target_lang: str = "de"
    detected: dict | None = None        # результат автоопределения языка (если был "auto")
    source_text: str | None = None
    translated_text: str | None = None
    highlights: list | None = None
    mismatches: dict | None = None
    confidence: float | None = None
    used_ocr: bool | None = None
    error_code: str | None = None       # код ошибки при status="failed"
    created_at: float = 0.0
    last_access: float = 0.0


_UPDATABLE = {f.name for f in dataclasses.fields(DocumentRecord)} - {"id"}

_lock = threading.Lock()
_docs: dict[str, DocumentRecord] = {}


# --- Пути к файлам -------------------------------------------------------------------

def _check_id(doc_id: str) -> str:
    if not isinstance(doc_id, str) or not _ID_RE.fullmatch(doc_id):
        raise ValueError("INVALID_ID")  # фиксированный текст, без содержимого
    return doc_id


def _tmp_dir() -> Path:
    path = Path(config.TMP_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def looks_like_text(head: bytes) -> bool:
    """Обычный текст в UTF-8: нет нулевых байтов и начало файла декодируется."""
    if b"\x00" in head:
        return False
    for cut in range(4):   # последний символ мог разрезаться границей блока
        try:
            head[: len(head) - cut].decode("utf-8")
            return True
        except UnicodeDecodeError:
            continue
    return False


def detect_ext(head: bytes) -> str | None:
    """Расширение по первым байтам файла: .pdf / .png / .jpg / .docx / .txt, иначе None.
    DOCX - это zip-архив; что внутри действительно документ Word, проверяет ocr.extract_text."""
    if head.startswith(b"%PDF"):
        return ".pdf"
    if head.startswith(b"\x89PNG"):
        return ".png"
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"PK\x03\x04"):
        return ".docx"
    if looks_like_text(head):
        return ".txt"
    return None


def part_path(doc_id: str) -> Path:
    """Путь временного файла во время загрузки: tmp/<id>.part."""
    return _tmp_dir() / f"{_check_id(doc_id)}.part"


def final_path(doc_id: str, ext: str) -> Path:
    """Итоговый путь файла: tmp/<id>.<ext>."""
    if ext not in _ALLOWED_EXT:
        raise ValueError("INVALID_EXT")
    return _tmp_dir() / f"{_check_id(doc_id)}{ext}"


def _delete_files(doc_id: str) -> None:
    """Удаляет tmp/<id>.* (включая .part). Чужие и некорректные id не трогаем."""
    if not isinstance(doc_id, str) or not _ID_RE.fullmatch(doc_id):
        return
    root = Path(config.TMP_DIR)
    if not root.is_dir():
        return
    for path in root.glob(f"{doc_id}.*"):
        try:
            path.unlink()
        except OSError:
            pass  # занят или уже удалён; имя файла в лог не пишем


# --- Записи ----------------------------------------------------------------------------

def create(source_lang: str, target_lang: str = "de") -> str:
    """Создаёт запись со статусом processing, возвращает id."""
    doc_id = uuid.uuid4().hex
    now = time.time()
    with _lock:
        _docs[doc_id] = DocumentRecord(
            id=doc_id, status="processing", source_lang=source_lang, target_lang=target_lang,
            created_at=now, last_access=now,
        )
    return doc_id


def get(doc_id: str) -> DocumentRecord | None:
    """Копия записи (обновляет last_access) или None для неизвестного id."""
    with _lock:
        record = _docs.get(doc_id)
        if record is None:
            return None
        record.last_access = time.time()
        return dataclasses.replace(record)


def update(doc_id: str, **fields) -> bool:
    """
    Обновляет поля записи. last_access сам не трогает (его обновляет только get).
    Возвращает False, если записи уже нет (удалена пользователем или очисткой).
    """
    unknown = set(fields) - _UPDATABLE
    if unknown:
        raise ValueError("UNKNOWN_FIELD")
    with _lock:
        record = _docs.get(doc_id)
        if record is None:
            return False
        for name, value in fields.items():
            setattr(record, name, value)
        return True


def begin_reprocess(doc_id: str, new_text: str, source_lang: str | None = None,
                    target_lang: str | None = None) -> str:
    """
    Атомарно переводит документ в processing для пересчёта по новому тексту.
    Можно заодно сменить язык оригинала и перевода (пользователь поправил автоопределение).
    Возвращает "ok" | "missing" | "busy".
    Старые результаты сбрасываются: смещения highlights относятся к source_text,
    поэтому source_text, перевод и подсветка не должны расходиться.
    """
    with _lock:
        record = _docs.get(doc_id)
        if record is None:
            return "missing"
        if record.status == "processing":
            return "busy"
        if source_lang:
            record.source_lang = source_lang
        if target_lang:
            record.target_lang = target_lang
        record.status = "processing"
        record.source_text = new_text
        record.translated_text = None
        record.highlights = None
        record.mismatches = None
        record.error_code = None
        record.last_access = time.time()
        return "ok"


def delete(doc_id: str) -> bool:
    """Удаляет запись и файлы tmp/<id>.*. True, если запись существовала."""
    with _lock:
        existed = _docs.pop(doc_id, None) is not None
    _delete_files(doc_id)
    return existed


def cleanup_expired() -> int:
    """Удаляет записи (и их файлы), к которым не обращались дольше DOC_TTL_SECONDS."""
    threshold = time.time() - config.DOC_TTL_SECONDS
    with _lock:
        expired = [i for i, rec in _docs.items() if rec.last_access < threshold]
        for doc_id in expired:
            del _docs[doc_id]
    for doc_id in expired:
        _delete_files(doc_id)
    return len(expired)


def purge_tmp() -> None:
    """Удаляет всё содержимое TMP_DIR (папка остаётся). Вызывать при старте сервера."""
    root = _tmp_dir()
    for entry in root.iterdir():
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        except OSError:
            pass


# --- Фоновая очистка -------------------------------------------------------------------

_thread_lock = threading.Lock()
_cleanup_thread: threading.Thread | None = None
_cleanup_stop = threading.Event()


def _cleanup_loop() -> None:
    while not _cleanup_stop.wait(config.DOC_CLEANUP_INTERVAL):
        try:
            cleanup_expired()
        except Exception as exc:
            _log.error("cleanup failed: %s", type(exc).__name__)  # только тип ошибки


def start_cleanup() -> None:
    """Запускает поток-демон очистки (повторный вызов ничего не делает)."""
    global _cleanup_thread
    with _thread_lock:
        if _cleanup_thread is not None and _cleanup_thread.is_alive():
            return
        _cleanup_stop.clear()
        _cleanup_thread = threading.Thread(
            target=_cleanup_loop, name="doc-cleanup", daemon=True
        )
        _cleanup_thread.start()


def stop_cleanup() -> None:
    """Останавливает поток очистки (необязательно: поток демон)."""
    _cleanup_stop.set()