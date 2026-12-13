import logging
from fastapi import APIRouter
from src import config
from src.translation.languages import LANGUAGES, LANGUAGE_NAMES
from src.translation.detect import detect
from src.translation.model import translator
from .errors import ApiError
from .schemas import DetectRequest, TranslateTextRequest

router = APIRouter()
log = logging.getLogger("translation")   # в логи пишем ТОЛЬКО служебное, никогда текст пользователя


@router.get("/health")
def health():
    return {"data": {"status": "ok", "mock": config.USE_MOCK, "model": config.ACTIVE_MODEL}}


@router.get("/languages")
def languages():
    return {"data": [{"code": c, "name": LANGUAGE_NAMES[c]} for c in LANGUAGES]}


def _check_text(raw: str) -> str:
    text = raw.strip()
    if not text:
        raise ApiError(422, "EMPTY_TEXT", "Текст пустой")
    if len(text) > config.MAX_TEXT_CHARS:
        raise ApiError(413, "TEXT_TOO_LONG", f"Максимум {config.MAX_TEXT_CHARS} символов")
    return text


@router.post("/detect")
def detect_language(req: DetectRequest):
    return {"data": detect(_check_text(req.text))}


@router.post("/translate-text")
def translate_text(req: TranslateTextRequest):   # обычная def: FastAPI запустит её в пуле потоков
    text = _check_text(req.text)
    detected = None
    source = req.source_lang
    if source == "auto":
        detected = detect(text)
        source = detected["lang"]
    wanted = req.target_langs or list(LANGUAGES)
    targets = [t for t in dict.fromkeys(wanted) if t != source]
    results = {}
    for t in targets:
        try:
            results[t] = {"status": "ok", "text": translator.translate(text, source, t)}
        except Exception as e:                      # один язык упал, остальные отдаём
            log.error("translation failed: %s", type(e).__name__)
            results[t] = {"status": "failed", "text": None}
    return {"data": {"source_lang": source, "detected": detected, "translations": results}}
