# Translation App

Локальный переводчик ky / ru / en / de на NLLB-200-distilled-600M (+ LoRA-адаптер из курсовой). Без внешнего интернета и облачных AI: данные не покидают сервер.

## Структура
- `src/` код сервиса: `translation/` (модель, разбиение текста), `api/` (FastAPI), позже `ocr/` и `checks/`
- `scripts/` оценка качества, скачивание базовой модели, локальная демонстрация (Gradio)
- `notebooks/` старые эксперименты (обучение SFT, подготовка данных, PPO в `archive/`)
- `data/`, `models/`: тяжёлые файлы, в Git не идут
- `docs/api.md` контракт с фронтендом, `frontend/` зона напарника

## Запуск (PowerShell, из корня проекта, в вашем .venv)
```
pip install -r requirements.txt
pip install pytest httpx
pytest                                           # тесты (идут без модели)
$env:MOCK_TRANSLATOR="1"; uvicorn src.api.main:app --reload   # сервер-заглушка для фронтенда
uvicorn src.api.main:app --host 127.0.0.1        # настоящий сервер с моделью
```

## Выбор модели
1. `python scripts/eval_flores.py` (независимый тест, включая ky->de/en прямой и через ru)
2. `python scripts/eval_opus.py` (удержанные данные OPUS)
3. Выставьте `ACTIVE_MODEL` (base / sft / ppo) и `PIVOT_PAIRS` в `src/config.py`.

## Правила
Никакого `share=True`, никаких внешних API, тексты пользователей не пишутся в логи и не сохраняются.
