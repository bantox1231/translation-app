"""Скачивание результата перевода. Текст приходит от фронтенда и сразу возвращается файлом,
на сервере не сохраняется и не логируется."""
from typing import Literal, Optional

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel

from src import config
from src.documents.export import to_docx, to_txt
from .errors import ApiError

router = APIRouter()

_TYPES = {
    "txt": "text/plain; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class ExportRequest(BaseModel):
    translated_text: str
    source_text: Optional[str] = None            # если передан, добавляется после перевода
    source_lang: Optional[Literal["ky", "ru", "en", "de"]] = None
    target_lang: Optional[Literal["ky", "ru", "en", "de"]] = None
    format: Literal["txt", "docx"] = "docx"
    ui_lang: Optional[Literal["ru", "ky"]] = None   # язык подписей в файле (язык интерфейса)


@router.post("/export")
def export(req: ExportRequest):
    if not req.translated_text.strip():
        raise ApiError(422, "EMPTY_TEXT", "Текст пустой")
    if len(req.translated_text) > 4 * config.MAX_TEXT_CHARS or len(req.source_text or "") > config.MAX_TEXT_CHARS:
        raise ApiError(413, "TEXT_TOO_LONG", "Текст слишком длинный")
    build = to_docx if req.format == "docx" else to_txt
    content = build(req.translated_text, req.source_text, req.source_lang, req.target_lang, req.ui_lang)
    name = f"translation_{req.source_lang or 'src'}-{req.target_lang or 'tgt'}.{req.format}"
    return Response(content, media_type=_TYPES[req.format],
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
