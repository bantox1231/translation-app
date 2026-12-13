"""Сравнение base / sft / ppo на FLORES-200 devtest (независимый эталон, не связан с вашими данными).
Главный вопрос: помог ли адаптер на KY<->RU и что лучше для KY->DE и KY->EN: прямой перевод или через русский.

Запуск из корня проекта:  python scripts/eval_flores.py
Первый запуск скачает FLORES-200 (около 25 МБ) в data/flores200_dataset/. Переменная N задаёт число предложений (по умолчанию 500).
Результаты: results/eval_flores_results.csv и results/eval_flores_examples.csv
"""
import gc
from contextlib import nullcontext
import os
import sys
import tarfile
import urllib.request
from pathlib import Path

import pandas as pd
import sacrebleu
import torch
from peft import PeftModel
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src import config  # noqa: E402
from src.translation.languages import LANGUAGES  # noqa: E402

URL = "https://dl.fbaipublicfiles.com/nllb/flores200_dataset.tar.gz"
FLORES = ROOT / "data" / "flores200_dataset" / "devtest"
N = int(os.getenv("N", "500"))
device = "cuda" if torch.cuda.is_available() else "cpu"
dtype = torch.float16 if device == "cuda" else torch.float32


def ensure_flores():
    if FLORES.exists():
        return
    archive = ROOT / "data" / "flores200_dataset.tar.gz"
    print("Скачиваю FLORES-200...")
    urllib.request.urlretrieve(URL, archive)
    with tarfile.open(archive) as t:
        try:
            t.extractall(ROOT / "data", filter="data")
        except TypeError:           # старый Python без filter
            t.extractall(ROOT / "data")


def read(lang):
    code = LANGUAGES[lang]
    lines = (FLORES / f"{code}.devtest").read_text(encoding="utf-8").splitlines()
    return lines[:N]


def translate(model, tok, texts, src, tgt):
    tok.src_lang = LANGUAGES[src]
    tgt_id = tok.convert_tokens_to_ids(LANGUAGES[tgt])
    out = []
    for i in range(0, len(texts), config.BATCH_SIZE):
        enc = tok(texts[i:i + config.BATCH_SIZE], return_tensors="pt", padding=True,
                  truncation=True, max_length=128).to(device)
        with torch.no_grad():
            gen = model.generate(**enc, forced_bos_token_id=tgt_id, max_new_tokens=128,
                                 num_beams=config.NUM_BEAMS)
        out += tok.batch_decode(gen, skip_special_tokens=True)
    return out


def load(adapter):
    local = config.BASE_MODEL_LOCAL.exists()
    base = str(config.BASE_MODEL_LOCAL) if local else config.BASE_MODEL_HF
    model = AutoModelForSeq2SeqLM.from_pretrained(base, torch_dtype=dtype, local_files_only=local)
    if adapter is not None:
        model = PeftModel.from_pretrained(model, str(adapter))
    return model.to(device).eval()

 
def main():
    os.makedirs(ROOT / "results", exist_ok=True)
    ensure_flores()
    local = config.BASE_MODEL_LOCAL.exists()
    tok = AutoTokenizer.from_pretrained(str(config.BASE_MODEL_LOCAL) if local else config.BASE_MODEL_HF,
                                        local_files_only=local)
    data = {l: read(l) for l in LANGUAGES}
    only = os.getenv("MODELS")          # например "base,sft"; пусто = все
    rows, examples = [], {"ky (оригинал)": data["ky"][:30]}
    for name, adapter in config.ADAPTERS.items():
        if only and name not in only.split(","):
            continue
        if adapter is not None and not Path(adapter).exists():
            print(f"[!] нет папки {adapter}, вариант {name} пропущен")
            continue
        print(f"\n=== {name} ===")
        model = load(adapter)
        ky_ru = translate(model, tok, data["ky"], "ky", "ru")      # первое звено для pivot, считаем один раз
        # de->ru и en->ru без адаптера: в сервисе для пар без ky адаптер отключён
        no_adapter = model.disable_adapter() if adapter is not None else nullcontext()
        with no_adapter:
            de_ru = translate(model, tok, data["de"], "de", "ru")
            en_ru = translate(model, tok, data["en"], "en", "ru")
        tasks = [
            ("ky->ru",          ky_ru),
            ("ru->ky",          translate(model, tok, data["ru"], "ru", "ky")),
            ("ky->de прямой",   translate(model, tok, data["ky"], "ky", "de")),
            ("ky->de через ru", translate(model, tok, ky_ru, "ru", "de")),
            ("ky->en прямой",   translate(model, tok, data["ky"], "ky", "en")),
            ("ky->en через ru", translate(model, tok, ky_ru, "ru", "en")),
            ("ru->de",          translate(model, tok, data["ru"], "ru", "de")),
            ("ru->en",          translate(model, tok, data["ru"], "ru", "en")),
            ("de->ky прямой",   translate(model, tok, data["de"], "de", "ky")),
            ("de->ky через ru", translate(model, tok, de_ru, "ru", "ky")),
            ("en->ky прямой",   translate(model, tok, data["en"], "en", "ky")),
            ("en->ky через ru", translate(model, tok, en_ru, "ru", "ky")),
        ]
        refs_by_task = {"ky->ru": "ru", "ru->ky": "ky", "ky->de прямой": "de", "ky->de через ru": "de",
                        "ky->en прямой": "en", "ky->en через ru": "en", "ru->de": "de", "ru->en": "en",
                        "de->ky прямой": "ky", "de->ky через ru": "ky",
                        "en->ky прямой": "ky", "en->ky через ru": "ky"}
        for task, hyp in tasks:
            refs = [data[refs_by_task[task]]]
            chrf = sacrebleu.corpus_chrf(hyp, refs).score
            bleu = sacrebleu.corpus_bleu(hyp, refs).score
            print(f"{task:18s} chrF={chrf:5.1f}  BLEU={bleu:5.1f}")
            rows.append({"model": name, "task": task, "n": len(hyp), "chrF": round(chrf, 1), "BLEU": round(bleu, 1)})
            examples[f"{name}: {task}"] = hyp[:30]
        del model
        gc.collect()
        if device == "cuda":
            torch.cuda.empty_cache()
    res = pd.DataFrame(rows)
    res.to_csv(ROOT / "results" / "eval_flores_results.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(examples).to_csv(ROOT / "results" / "eval_flores_examples.csv", index=False, encoding="utf-8-sig")
    print("\nСводка chrF (строки = задачи, столбцы = модели):")
    print(res.pivot(index="task", columns="model", values="chrF"))


if __name__ == "__main__":
    main()