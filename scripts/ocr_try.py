# -*- coding: utf-8 -*-
"""
Сравнение режимов psm 3 и psm 6 на файлах из data/samples/.

Запуск из корня проекта:
    python scripts/ocr_try.py --lang ru
    python scripts/ocr_try.py --lang ky --names

По умолчанию имена файлов не печатаются (только номер), см. правила безопасности.
Флаг --names включает вывод имён. Используйте только синтетические образцы:
скрипт печатает первые 200 символов распознанного текста.
"""
import argparse
import sys
from pathlib import Path

# Корень проекта в sys.path, иначе `from src...` не сработает при запуске из scripts/.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.ocr.ocr import DocumentError, extract_text  # noqa: E402

PSM_MODES = (3, 6)
PREVIEW_CHARS = 200


def main() -> int:
    # Консоль Windows (cp866/cp1251) не умеет ү ө ң: переключаем вывод на UTF-8.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Сравнение psm 3 и psm 6 для OCR")
    parser.add_argument("--lang", choices=("ky", "ru"), default="ru", help="язык документов")
    parser.add_argument("--dir", default=str(ROOT / "data" / "samples"), help="каталог с образцами")
    parser.add_argument("--names", action="store_true", help="печатать имена файлов")
    args = parser.parse_args()

    samples_dir = Path(args.dir)
    if not samples_dir.is_dir():
        print("Каталог с образцами не найден.")
        return 1

    files = sorted(p for p in samples_dir.iterdir() if p.is_file())
    if not files:
        print("В каталоге нет файлов.")
        return 1

    for number, file_path in enumerate(files, start=1):
        label = file_path.name if args.names else f"файл №{number}"
        print(f"=== {label} ===")
        for psm in PSM_MODES:
            try:
                result = extract_text(str(file_path), args.lang, psm=psm)
            except DocumentError as error:
                print(f"  psm={psm}: ошибка {error.code}")
                continue

            confidence = result["confidence"]
            confidence_text = "—" if confidence is None else f"{confidence:.1f}"
            text = " ".join("\n".join(result["pages"]).split())
            print(
                f"  psm={psm}: OCR={'да' if result['used_ocr'] else 'нет'}, "
                f"уверенность={confidence_text}, страниц={len(result['pages'])}"
            )
            print(f"    {text[:PREVIEW_CHARS]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())