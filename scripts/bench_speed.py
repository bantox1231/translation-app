"""Замер скорости и видеопамяти: русский текст ~8000 символов -> de, en, ky.
Запуск из корня проекта:  python scripts/bench_speed.py
Текст не печатается (правило приватности), выводятся только цифры."""
import sys
import time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.translation.model import translator  # noqa: E402

SENTENCES = [
    "Справка выдана гражданину для предоставления по месту требования.",
    "Заявитель проживает по адресу, указанному в паспорте, и работает по трудовому договору.",
    "Ежемесячный доход за последние шесть месяцев подтверждается выпиской из банка.",
    "Документ действителен в течение тридцати календарных дней с даты выдачи.",
    "В случае изменения персональных данных необходимо уведомить орган в письменной форме.",
    "К заявлению прилагаются копии свидетельства о рождении и свидетельства о браке.",
    "Подпись заявителя подтверждает достоверность всех сведений, указанных в анкете.",
    "Решение по заявлению будет принято в срок не более десяти рабочих дней.",
]


def build_text(limit=config.MAX_TEXT_CHARS):
    parts, size, i = [], 0, 0
    while True:
        s = SENTENCES[i % len(SENTENCES)]
        if size + len(s) + 1 > limit:
            break
        parts.append(s)
        size += len(s) + 1
        i += 1
    return " ".join(parts)


def main():
    text = build_text()
    print(f"Длина текста: {len(text)} символов")
    print(f"Модель: {config.ACTIVE_MODEL}, beams={config.NUM_BEAMS}, batch={config.BATCH_SIZE}")

    t0 = time.perf_counter()
    translator.load()
    print(f"Загрузка модели: {time.perf_counter() - t0:.1f} с")

    translator.translate("Прогрев модели.", "ru", "de")   # прогрев
    if torch.cuda.is_available():
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        print(f"GPU: {torch.cuda.get_device_name(0)}")

    for tgt in ["de", "en", "ky"]:
        t0 = time.perf_counter()
        out = translator.translate(text, "ru", tgt)
        if torch.cuda.is_available():
            torch.cuda.synchronize()
        dt = time.perf_counter() - t0
        print(f"ru->{tgt}: {dt:.1f} с, результат {len(out)} символов")

    if torch.cuda.is_available():
        print(f"Пик памяти (занято): {torch.cuda.max_memory_allocated() / 1024**2:.0f} МБ")
        print(f"Пик памяти (зарезервировано): {torch.cuda.max_memory_reserved() / 1024**2:.0f} МБ")


if __name__ == "__main__":
    main()