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

# --- Определение языка (scripts/train_langid.py создаёт файл модели) ---
LANGID_MODEL = MODELS_DIR / "langid.joblib"
# Ниже этой уверенности интерфейс просит пользователя выбрать язык вручную.
LANGID_MIN_CONFIDENCE = 0.80

# --- Пары, которые идут через русский ---
# По FLORES прямой перевод лучше, чем через русский, поэтому пока пусто.
# После этапа 2 (de->ky, en->ky) возможно добавим ("de","ky") и ("en","ky").
PIVOT_PAIRS = set()

# --- Генерация ---
NUM_BEAMS = 4
# Сколько вариантов перевода сегмента рассматривать: берётся лучший, где числа совпадают с оригиналом.
NUM_CANDIDATES = 4
# Запрет повторять одну и ту же последовательность из N токенов (против зацикливания).
NO_REPEAT_NGRAM = 4
MAX_NEW_TOKENS = 200
BATCH_SIZE = 16
MAX_SEGMENT_WORDS = 40   # обучали на коротких фразах (64 токена), поэтому режем

# --- Лимиты из ТЗ ---
MAX_TEXT_CHARS = 8000
MAX_DOC_PAGES = 3
MAX_DOC_BYTES = 10 * 1024 * 1024

# --- Режим заглушки: сервис отвечает без модели (для фронтенда и тестов) ---
USE_MOCK = os.getenv("MOCK_TRANSLATOR") == "1"

# Путь к tesseract.exe. Сначала переносная копия в проекте (tools/tesseract, её кладёт install.bat),
# потом переменная окружения TESSERACT_CMD, потом обычная установка.
_TESSERACT_LOCAL = ROOT / "tools" / "tesseract" / "tesseract.exe"
TESSERACT_CMD = (str(_TESSERACT_LOCAL) if _TESSERACT_LOCAL.exists()
                 else os.getenv("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe"))

# Максимум пикселей изображения для OCR; большие картинки (и отрисованные страницы PDF) уменьшаются.
MAX_IMAGE_PIXELS = 25_000_000

# Режим сегментации страницы Tesseract: 3 - автоматический разбор макета (колонки, блоки).
OCR_PSM = 3
# Словари для исправления кыргызских букв после OCR (создаёт scripts/build_ocr_vocab.py).
OCR_VOCAB_KY = MODELS_DIR / "ocr_vocab_ky.tsv.gz"
OCR_VOCAB_RU = MODELS_DIR / "ocr_vocab_ru.tsv.gz"
# Слова, распознанные с уверенностью ниже этой и похожие на мусор (печать, подпись), отбрасываются.
OCR_MIN_WORD_CONF = 30

# Сколько секунд хранить документ без обращений, потом он удаляется автоочисткой (сутки).
# Документы живут только в памяти: после перезапуска сервера их нет.
DOC_TTL_SECONDS = 24 * 60 * 60
# Как часто фоновый поток проверяет и удаляет просроченные документы.
DOC_CLEANUP_INTERVAL = 60