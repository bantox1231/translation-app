"""Запуск:  uvicorn src.api.main:app --host 127.0.0.1 --port 8000
Заглушка без модели:  $env:MOCK_TRANSLATOR="1"  (PowerShell) перед запуском.
Документация API для фронтенда открывается сама: http://127.0.0.1:8000/docs"""
import os
import tempfile

from src import config
from src.api import storage
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from src import config
from src.translation.model import translator
from . import routes_text, routes_documents, routes_export
from .errors import ApiError


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.TMP_DIR.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = os.environ["TMP"] = str(config.TMP_DIR)
    tempfile.tempdir = str(config.TMP_DIR)  # gettempdir() кэширует путь, одного env мало
    storage.purge_tmp()
    storage.start_cleanup()
    translator.load()      # грузим модель один раз при старте (в режиме заглушки ничего не делает)
    yield


app = FastAPI(title="Translation App", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,   # чтобы фронтенд на другом порту (dev-сервер) мог обращаться к API
    allow_origins=["http://localhost:3000", "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"], allow_headers=["*"],
)


@app.exception_handler(ApiError)
async def api_error(_, exc: ApiError):
    return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})


@app.exception_handler(RequestValidationError)
async def validation_error(_, __):
    # намеренно без деталей: pydantic включил бы в ответ введённый текст
    return JSONResponse(status_code=422, content={"error": {"code": "VALIDATION_ERROR", "message": "Неверный запрос"}})


app.include_router(routes_text.router, prefix="/api")
app.include_router(routes_documents.router, prefix="/api")
app.include_router(routes_export.router, prefix="/api")

if config.FRONTEND_DIR.exists():   # отдаём фронтенд с того же адреса (после всех /api маршрутов)
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
