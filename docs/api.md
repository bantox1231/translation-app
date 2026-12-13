# API сервиса перевода

Все ответы: успех `{"data": ...}`, ошибка `{"error": {"code", "message"}}`. Ошибки не повторяют введённый текст.
Языки: `ky`, `ru`, `en`, `de`. Интерактивная документация: http://127.0.0.1:8000/docs

## Общие

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/health` | `{"data": {"status": "ok", "mock", "model"}}` |
| GET | `/api/languages` | `{"data": [{"code", "name"}, ...]}` |

## Определение языка

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/detect` | тело `{"text"}`. Ответ: `{"data": {"lang", "confidence", "confident", "candidates": [{"lang", "prob"}]}}` |

`confident = false` (короткий текст или уверенность ниже 0.8): интерфейс должен предложить пользователю выбрать язык вручную.

## Перевод текста

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/translate-text` | тело `{"text", "source_lang", "target_langs"}` |

* `source_lang`: `ky`/`ru`/`en`/`de` или `"auto"` (по умолчанию `"auto"`, язык определяется автоматически).
* `target_langs`: список языков или `null` (все остальные).
* Ответ: `{"data": {"source_lang", "detected", "translations": {"<lang>": {"status": "ok"|"failed", "text"}}}}`.
  `detected` - результат определения языка (как у `/api/detect`), если был `"auto"`, иначе `null`.
* Ошибки: `EMPTY_TEXT` (422), `TEXT_TOO_LONG` (413, больше 8000 символов), `VALIDATION_ERROR` (422).

## Документы

Форматы: PDF (с текстовым слоем - без OCR, сканы - через OCR; скан с невидимым «чужим» OCR-слоем распознаётся заново), PNG, JPEG (OCR), DOCX и TXT (без OCR).
Тип определяется по содержимому файла, имя файла не используется.
Обработка в фоне: распознавание, определение языка (если `auto`), перевод, поиск дат/номеров/имён, сверка чисел и дат.
Статусы: `processing`, `ready`, `failed`. Документы хранятся только в памяти, неиспользуемые удаляются через сутки (24 часа),
загруженный файл удаляется сразу после распознавания.

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/documents` | multipart: `file`, `source_lang` (`ky`/`ru`/`en`/`de`/`auto`, по умолчанию `auto`), `target_lang` (по умолчанию `de`). Ответ: `{"data": {"id"}}` |
| GET | `/api/documents/{id}` | `{"data": {"status", "source_lang", "target_lang", "detected", "source_text", "translated_text", "highlights", "mismatches", "confidence", "used_ocr", "error_code"}}`; поля, которых ещё нет, равны `null` |
| PATCH | `/api/documents/{id}/text` | тело `{"source_text", "source_lang"?, "target_lang"?}`: пересчёт без OCR по исправленному тексту, можно сменить языки. Ответ: `{"data": {"status": "processing"}}` |
| DELETE | `/api/documents/{id}` | `{"data": {"deleted": true}}`; повторный GET даёт 404 |

`highlights`: список `{"type": "date"|"number"|"name", "start", "end", "value"}` по `source_text`.
`mismatches`: `{"missing": [{"type","value"}], "extra": [{"type","value"}]}`.
`confidence`: средняя уверенность OCR 0..100 (`null`, если OCR не применялся).

### Ошибки запроса (HTTP)

| Код | HTTP | Когда |
|---|---|---|
| `VALIDATION_ERROR` | 422 | неизвестный язык, `source_lang` = `target_lang` или некорректный запрос |
| `FILE_TOO_LARGE` | 413 | файл больше 10 МБ |
| `UNSUPPORTED_TYPE` | 415 | не PDF/PNG/JPEG/DOCX/TXT |
| `EMPTY_FILE` | 422 | пустой файл |
| `NOT_FOUND` | 404 | неизвестный id |
| `EMPTY_TEXT` | 422 | PATCH с пустым текстом |
| `TEXT_TOO_LONG` | 413 | PATCH с текстом длиннее 8000 символов |
| `BUSY` | 409 | PATCH, пока документ в статусе `processing` |

### Коды `error_code` при `status = "failed"`

Коды чтения/OCR: `UNSUPPORTED_TYPE`, `EMPTY_FILE`, `FILE_TOO_LARGE`, `TOO_MANY_PAGES`, `UNSUPPORTED_LANG`, `INVALID_PSM`,
`READ_ERROR`, `CORRUPT_FILE`, `PDF_ENCRYPTED`, `OCR_UNAVAILABLE`, `OCR_FAILED`.

Коды обработки: `EMPTY_TEXT` (текст не распознан), `TEXT_TOO_LONG` (обрезать нельзя), `SAME_LANGUAGE`
(определённый язык совпал с языком перевода - выберите другой через PATCH), `TRANSLATION_FAILED`, `INTERNAL_ERROR`.

## Скачивание результата

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/export` | тело `{"translated_text", "source_text"?, "source_lang"?, "target_lang"?, "format": "docx"|"txt", "ui_lang"?: "ru"|"ky"}`. Ответ - файл, подписи в нём на языке `ui_lang` (по умолчанию русский). На сервере ничего не сохраняется |

История переводов хранится только в браузере пользователя (IndexedDB/localStorage), сервер её не видит.
