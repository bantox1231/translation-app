## Режим документов — РЕАЛИЗОВАНО

Загруженный документ обрабатывается в фоне: OCR (для PDF без текстового слоя и для изображений), перевод на немецкий, поиск дат/номеров/имён, сверка чисел и дат с переводом. Статусы: `processing`, `ready`, `failed`. Документы хранятся только в памяти, неиспользуемые удаляются через `DOC_TTL_SECONDS` (30 минут), загруженный файл удаляется сразу после OCR.

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/documents` | multipart: `file`, `source_lang` (`ky` или `ru`). Ответ: `{"data": {"id"}}` |
| GET | `/api/documents/{id}` | `{"data": {"status", "source_text", "translated_text", "highlights", "mismatches", "confidence", "used_ocr", "error_code"}}`; поля, которых ещё нет, равны `null` |
| PATCH | `/api/documents/{id}/text` | тело `{"source_text": "..."}`; пересчёт без OCR. Ответ: `{"data": {"status": "processing"}}` |
| DELETE | `/api/documents/{id}` | `{"data": {"deleted": true}}`; повторный GET даёт 404 |

`highlights`: список `{"type": "date"|"number"|"name", "start", "end", "value"}` по `source_text`. `mismatches`: `{"missing": [{"type","value"}], "extra": [{"type","value"}]}`.

### Ошибки запроса (HTTP)

Формат: `{"error": {"code", "message"}}`.

| Код | HTTP | Когда |
|---|---|---|
| `VALIDATION_ERROR` | 422 | `source_lang` не `ky`/`ru` или некорректный запрос |
| `FILE_TOO_LARGE` | 413 | файл больше `MAX_DOC_BYTES` |
| `UNSUPPORTED_TYPE` | 415 | тип по первым байтам не PDF/PNG/JPEG |
| `EMPTY_FILE` | 422 | пустой файл |
| `NOT_FOUND` | 404 | неизвестный id |
| `EMPTY_TEXT` | 422 | PATCH с пустым текстом |
| `TEXT_TOO_LONG` | 413 | PATCH с текстом длиннее `MAX_TEXT_CHARS` |
| `BUSY` | 409 | PATCH, пока документ в статусе `processing` |

### Коды `error_code` при `status = "failed"`

Коды OCR: `UNSUPPORTED_TYPE`, `EMPTY_FILE`, `FILE_TOO_LARGE`, `TOO_MANY_PAGES`, `UNSUPPORTED_LANG`, `INVALID_PSM`, `READ_ERROR`, `CORRUPT_FILE`, `PDF_ENCRYPTED`, `OCR_UNAVAILABLE`, `OCR_FAILED`.

Коды обработки: `EMPTY_TEXT` (текст не распознан), `TEXT_TOO_LONG` (текст длиннее `MAX_TEXT_CHARS`, обрезать нельзя), `TRANSLATION_FAILED` (ошибка переводчика), `INTERNAL_ERROR` (прочие ошибки).