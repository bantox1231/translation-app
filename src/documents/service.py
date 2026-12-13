# -*- coding: utf-8 -*-
"""
Обработка документов: OCR -> перевод -> подсветка -> сверка.

Все тяжёлые задачи идут через один рабочий поток (видеокарта одна).
Ошибки записываются в запись документа только кодом: без текста исключения
и без содержимого документа. Тексты и имена файлов не логируются.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

from src import config
from src.api import storage
from src.checks.compare import compare
from src.checks.highlight import find_fields
from src.ocr.ocr import DocumentError, extract_text
from src.translation.detect import detect
from src.translation.model import translator

# Один рабочий поток: задачи выполняются строго по очереди.
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="doc-worker")


class _JobError(Exception):
    """Внутренняя ошибка обработки: несёт только код."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _error_code(exc: Exception) -> str:
    """Код ошибки для записи документа. Текст исключения не используется."""
    if isinstance(exc, (DocumentError, _JobError)):
        return str(exc.code)
    return "INTERNAL_ERROR"


def _remove_file(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def check_text(text: str) -> str | None:
    """Проверка текста: "EMPTY_TEXT", "TEXT_TOO_LONG" или None. Обрезать текст нельзя."""
    if not text.strip():
        return "EMPTY_TEXT"
    if len(text) > config.MAX_TEXT_CHARS:
        return "TEXT_TOO_LONG"
    return None


def _analyze(text: str, source_lang: str, target_lang: str = "de") -> tuple[str, list, dict]:
    """Перевод, подсветка полей по исходному тексту, сверка с переводом."""
    if source_lang == target_lang:
        raise _JobError("SAME_LANGUAGE")
    try:
        translation = translator.translate(text, source_lang, target_lang)
    except Exception:
        raise _JobError("TRANSLATION_FAILED") from None
    fields = find_fields(text)
    mismatches = compare(fields, translation, source_text=text)
    return translation, fields, mismatches


def process_upload(doc_id: str, path: str, source_lang: str, target_lang: str = "de") -> None:
    """Выполняется в рабочем потоке: OCR -> перевод -> подсветка -> сверка."""
    try:
        # Документ могли удалить, пока задача стояла в очереди: не тратим время на OCR.
        if storage.get(doc_id) is None:
            _remove_file(path)
            return

        try:
            result = extract_text(path, source_lang)
        finally:
            # Загруженный файл больше не нужен ни при успехе, ни при ошибке.
            _remove_file(path)

        text = "\n\n".join(result["pages"])
        code = check_text(text)
        if code is not None:
            raise _JobError(code)

        detected = None
        if source_lang == "auto":
            detected = detect(text)
            source_lang = detected["lang"]
            # Язык и распознанный текст сохраняем сразу: при ошибке перевода пользователь
            # увидит текст и сможет поправить язык через PATCH.
            storage.update(doc_id, source_lang=source_lang, detected=detected, source_text=text,
                           confidence=result["confidence"], used_ocr=result["used_ocr"])

        translation, fields, mismatches = _analyze(text, source_lang, target_lang)
        storage.update(
            doc_id,
            status="ready",
            source_text=text,
            translated_text=translation,
            highlights=fields,
            mismatches=mismatches,
            confidence=result["confidence"],
            used_ocr=result["used_ocr"],
            error_code=None,
        )
    except Exception as exc:
        storage.update(doc_id, status="failed", error_code=_error_code(exc))


def submit_upload(doc_id: str, path: str, source_lang: str, target_lang: str = "de") -> None:
    """Ставит обработку загруженного файла в очередь рабочего потока."""
    _executor.submit(process_upload, doc_id, path, source_lang, target_lang)


def _run_recompute(doc_id: str, new_text: str) -> None:
    try:
        record = storage.get(doc_id)
        if record is None:
            return
        code = check_text(new_text)
        if code is not None:
            raise _JobError(code)
        source_lang = record.source_lang
        if source_lang == "auto":            # OCR упал до определения языка - определяем по тексту
            detected = detect(new_text)
            source_lang = detected["lang"]
            storage.update(doc_id, source_lang=source_lang, detected=detected)
        translation, fields, mismatches = _analyze(new_text, source_lang, record.target_lang)
        storage.update(
            doc_id,
            status="ready",
            translated_text=translation,
            highlights=fields,
            mismatches=mismatches,
            error_code=None,
        )
    except Exception as exc:
        storage.update(doc_id, status="failed", error_code=_error_code(exc))


def recompute(doc_id: str, new_text: str, source_lang: str | None = None,
              target_lang: str | None = None) -> str:
    """
    Пересчёт по новому тексту без OCR (перевод -> подсветка -> сверка) в рабочем потоке.
    Можно сменить язык оригинала и/или перевода.
    Статус сразу становится "processing". Возвращает "ok" | "missing" | "busy".
    confidence и used_ocr остаются от исходного OCR.
    """
    state = storage.begin_reprocess(doc_id, new_text, source_lang, target_lang)
    if state == "ok":
        try:
            _executor.submit(_run_recompute, doc_id, new_text)
        except Exception:
            storage.update(doc_id, status="failed", error_code="INTERNAL_ERROR")
    return state