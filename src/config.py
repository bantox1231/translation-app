import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
DATA_DIR = ROOT / "data"
TMP_DIR = ROOT / "tmp"
FRONTEND_DIR = ROOT / "frontend"

# --- Модель ---
BASE_MODEL_HF = "facebook/nllb-200-distilled-600M"
BASE_MODEL_LOCAL = MODELS_DIR / "nllb-base"   # создаётся scripts/download_base.py
ADAPTERS = {
    "base": None,                              # без адаптера
    "sft": MODELS_DIR / "nllb-sft",            # бывшая nllb-my-finetuned-model
    "ppo": MODELS_DIR / "nllb-ppo",            # бывшая nllb-ppo-final-model
}
# какую модель использует сервис; выберите по результатам оценки (scripts/eval_*.py)
ACTIVE_MODEL = os.getenv("ACTIVE_MODEL", "sft")
# Адаптер включается только для пар, где есть кыргызский.
# Для ru<->de, ru<->en, de<->en используются базовые веса (на них адаптер слегка ухудшал качество).
ADAPTER_ONLY_FOR_KY = True

# --- Пары, которые идут через русский ---
# По FLORES прямой перевод лучше, чем через русский, поэтому пока пусто.
# После этапа 2 (de->ky, en->ky) возможно добавим ("de","ky") и ("en","ky").
PIVOT_PAIRS = set()

# --- Генерация ---
NUM_BEAMS = 4
MAX_NEW_TOKENS = 128
BATCH_SIZE = 16
MAX_SEGMENT_WORDS = 40   # обучали на коротких фразах (64 токена), поэтому режем

# --- Лимиты из ТЗ ---
MAX_TEXT_CHARS = 8000
MAX_DOC_PAGES = 3
MAX_DOC_BYTES = 10 * 1024 * 1024

# --- Режим заглушки: сервис отвечает без модели (для фронтенда и тестов) ---
USE_MOCK = os.getenv("MOCK_TRANSLATOR") == "1"

# Путь к tesseract.exe (поправьте под свою установку).
TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# Максимум пикселей изображения для OCR; большие картинки (и отрисованные страницы PDF) уменьшаются.
MAX_IMAGE_PIXELS = 25_000_000

# Сколько секунд хранить документ без обращений, потом он удаляется автоочисткой.
DOC_TTL_SECONDS = 1800
# Как часто фоновый поток проверяет и удаляет просроченные документы.
DOC_CLEANUP_INTERVAL = 60