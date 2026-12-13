# -*- coding: utf-8 -*-
"""
Режим документов: загрузка, статус/результат, правка текста, удаление.

Роутер без prefix, main.py подключает его с prefix="/api".
Успех: {"data": ...}. Ошибка: ApiError -> {"error": {"code", "message"}}.
Сообщения об ошибках фиксированные, без имён файлов и без содержимого документов.
"""
import os
from typing import Literal, Optional

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel

from src import config
from src.api import storage
from src.api.errors import ApiError
from src.documents import service

router = APIRouter()

_CHUNK_SIZE = 64 * 1024
_TARGET_LANGS = ("ky", "ru", "en", "de")
_SOURCE_LANGS = _TARGET_LANGS + ("auto",)

# Фиксированные тексты сообщений (правьте при необходимости).
_MESSAGES = {
    "VALIDATION_ERROR": "Некорректные параметры запроса.",
    "FILE_TOO_LARGE": "Файл слишком большой.",
    "UNSUPPORTED_TYPE": "Неподдерживаемый тип файла.",
    "EMPTY_FILE": "Файл пуст.",
    "NOT_FOUND": "Документ не найден.",
    "EMPTY_TEXT": "Текст пуст.",
    "TEXT_TOO_LONG": "Текст слишком длинный.",
    "BUSY": "Документ ещё обрабатывается.",
}

_TEXT_ERROR_STATUS = {"EMPTY_TEXT": 422, "TEXT_TOO_LONG": 413}


def _error(status: int, code: str) -> ApiError:
    # Единственное место, где создаётся ApiError(status, code, message).
    return ApiError(status, code, _MESSAGES[code])


class TextBody(BaseModel):
    source_text: str
    source_lang: Optional[Literal["ky", "ru", "en", "de"]] = None   # сменить язык оригинала
    target_lang: Optional[Literal["ky", "ru", "en", "de"]] = None   # сменить язык перевода


async def _receive_file(file: UploadFile, doc_id: str) -> str:
    """
    Читает загрузку частями по 64 КБ в tmp/<id>.part. Прерывает при превышении
    MAX_DOC_BYTES. Возвращает расширение, определённое по первым байтам.
    Имя файла от пользователя не читается и не используется.
    """
    head = await file.read(_CHUNK_SIZE)
    if not head:
        raise _error(422, "EMPTY_FILE")
    ext = storage.detect_ext(head)
    if ext is None:
        raise _error(415, "UNSUPPORTED_TYPE")

    total = 0
    chunk = head
    with open(storage.part_path(doc_id), "wb") as out:
        while chunk:
            total += len(chunk)
            if total > config.MAX_DOC_BYTES:
                raise _error(413, "FILE_TOO_LARGE")
            out.write(chunk)
            chunk = await file.read(_CHUNK_SIZE)
    return ext


@router.post("/documents")
async def upload_document(file: UploadFile = File(...), source_lang: str = Form("auto"),
                          target_lang: str = Form("de")):
    if source_lang not in _SOURCE_LANGS or target_lang not in _TARGET_LANGS or source_lang == target_lang:
        raise _error(422, "VALIDATION_ERROR")

    doc_id = storage.create(source_lang, target_lang)
    accepted = False
    try:
        ext = await _receive_file(file, doc_id)
        final = storage.final_path(doc_id, ext)
        os.replace(storage.part_path(doc_id), final)
        service.submit_upload(doc_id, str(final), source_lang, target_lang)
        accepted = True
    finally:
        await file.close()
        if not accepted:
            # Любая ошибка: убираем запись и частично записанный файл (tmp/<id>.*).
            storage.delete(doc_id)
    return {"data": {"id": doc_id}}


@router.get("/documents/{doc_id}")
def get_document(doc_id: str):
    record = storage.get(doc_id)
    if record is None:
        raise _error(404, "NOT_FOUND")
    return {
        "data": {
            "status": record.status,
            "source_lang": record.source_lang,
            "target_lang": record.target_lang,
            "detected": record.detected,
            "source_text": record.source_text,
            "translated_text": record.translated_text,
            "highlights": record.highlights,
            "mismatches": record.mismatches,
            "confidence": record.confidence,
            "used_ocr": record.used_ocr,
            "error_code": record.error_code,
        }
    }


@router.patch("/documents/{doc_id}/text")
def patch_document_text(doc_id: str, body: TextBody):
    if storage.get(doc_id) is None:
        raise _error(404, "NOT_FOUND")

    code = service.check_text(body.source_text)
    if code is not None:
        raise _error(_TEXT_ERROR_STATUS[code], code)

    state = service.recompute(doc_id, body.source_text, body.source_lang, body.target_lang)
    if state == "missing":
        raise _error(404, "NOT_FOUND")
    if state == "busy":
        raise _error(409, "BUSY")
    return {"data": {"status": "processing"}}


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: str):
    if not storage.delete(doc_id):
        raise _error(404, "NOT_FOUND")
    return {"data": {"deleted": True}}