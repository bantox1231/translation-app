# Translation App

Локальный переводчик ky / ru / en / de на NLLB-200-distilled-600M (+ LoRA-адаптер из курсовой). Без внешнего интернета и облачных AI: данные не покидают сервер.

## Структура
- `src/` код сервиса: `translation/` (модель, разбиение текста, определение языка), `api/` (FastAPI), `ocr/` (PDF, сканы, DOCX, TXT), `checks/` (подсветка и сверка дат и чисел), `documents/` (обработка документов, выгрузка в DOCX/TXT)
- `scripts/` оценка качества, скачивание базовой модели, локальная демонстрация (Gradio)
- `notebooks/` старые эксперименты (обучение SFT, подготовка данных, PPO в `archive/`)
- `data/`, `models/`: тяжёлые файлы, в Git не идут
- `docs/api.md` контракт с фронтендом, `frontend/` веб-интерфейс для телефона и компьютера (см. `frontend/README.md`)

## Запуск (PowerShell, из корня проекта, в вашем .venv)
```
pip install -r requirements.txt
pip install pytest httpx
pytest                                           # тесты (идут без модели)
$env:MOCK_TRANSLATOR="1"; uvicorn src.api.main:app --reload   # сервер-заглушка для фронтенда
uvicorn src.api.main:app --host 127.0.0.1        # настоящий сервер с моделью
```

## Запуск на другом компьютере (Windows, без Git и без установки Tesseract)
1. На GitHub: Code → Download ZIP, распаковать в папку без русских букв в пути, например `C:\kotormo`.
2. Положить рядом `kotormo_files.zip` (переносной Tesseract с языками, LoRA-адаптер, модель определения языка,
   словари OCR; собирается из `models/` и папки Tesseract, в Git не идёт).
3. `install.bat` — один раз, нужен интернет: Python 3.11 через winget (если его нет), библиотеки точных версий
   из `requirements-lock.txt`, базовая NLLB с Hugging Face (2,4 ГБ), проверка тестами.
4. `start.bat` — запускает сайт и открывает браузер; в окне показан адрес для телефона.

## Определение языка
Один раз после распаковки `data/` (1-3 минуты на процессоре):
```
python scripts/train_langid.py      # создаёт models/langid.joblib и печатает точность на FLORES
```
Без этого файла работает грубое запасное правило с низкой уверенностью.

## OCR (распознавание сканов и фото)
Нужен Tesseract 5 (`C:\Program Files\Tesseract-OCR`, путь в `src/config.py`) с языками `kir`, `rus`
(лучше из `tessdata_best`), для немецкого и английского — `deu`, `eng`.

Один раз после распаковки `data/` (около 5 минут):
```
python scripts/build_ocr_vocab.py   # models/ocr_vocab_ky.tsv.gz и ocr_vocab_ru.tsv.gz
```
Что делается с картинкой и текстом:
* фон выравнивается (тень и серый фон на фото становятся белыми);
* `psm 3` — Tesseract сам разбирает макет, колонки читаются по очереди;
* невидимый «чужой» OCR-слой в отсканированных PDF игнорируется, страница распознаётся заново;
* мусор с низкой уверенностью (печать, подпись) отбрасывается;
* потерянные кыргызские буквы восстанавливаются по словарю корпуса: «женунде» → «жөнүндө»
  (русские слова не трогаются; без словарей шаг пропускается).

Оценка OCR:
```
python scripts/make_ocr_samples.py  # набор data/samples/ocr/eval: синтетика (чистый/скан/фото) + реальные сканы
python scripts/eval_ocr.py ocr_after   # CER, совпадение слов, буквы ө/ү/ң -> results/ocr_after.csv
```

## Оценка на своих фразах
```
python scripts/eval_domain.py domain_after.csv   # data/samples/domain_test.csv -> results/domain_after.csv
```

## Выбор модели
1. `python scripts/eval_flores.py` (независимый тест, включая ky->de/en прямой и через ru)
2. `python scripts/eval_opus.py` (удержанные данные OPUS)
3. Выставьте `ACTIVE_MODEL` (base / sft / ppo) и `PIVOT_PAIRS` в `src/config.py`.

## Правила
Никакого `share=True`, никаких внешних API, тексты пользователей не пишутся в логи и не сохраняются.
