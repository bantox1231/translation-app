"""
Сравнение трёх вариантов модели на данных, которых не было в обучении:
  base = NLLB-200-distilled-600M без адаптера
  sft  = ./nllb-my-finetuned-model
  ppo  = ./nllb-ppo-final-model

Запуск из папки проекта (где лежат data/processed/ и папки моделей):
    python scripts/eval_opus.py

Что делает:
  1. Берёт строки CSV начиная с 50001-й (01_models.ipynb обучал на df[:50000]).
  2. Выкидывает из теста всё, что встречается в обучающих 50 000 строках
     (в том числе дубликаты и обратные направления).
  3. Переводит тест тремя моделями, считает chrF и BLEU.
  4. Сохраняет eval_results.csv (метрики) и eval_examples.csv (примеры для чтения глазами).
"""
import os
import gc
import pandas as pd
import torch
import sacrebleu
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
from peft import PeftModel

BASE = "facebook/nllb-200-distilled-600M"
VARIANTS = {"base": None, "sft": "models/nllb-sft", "ppo": "models/nllb-ppo"}
CODES = {"KY": "kir_Cyrl", "RU": "rus_Cyrl", "EN": "eng_Latn", "DE": "deu_Latn", "DA": "dan_Latn"}
DIRECTIONS = [("KY", "RU"), ("RU", "KY"), ("RU", "DE"), ("RU", "EN")]
TRAIN_ROWS = 50000   # столько первых строк брал 01_models.ipynb
N_TEST = 200         # сколько предложений на направление
BATCH = 16
os.makedirs("results", exist_ok=True)
device = "cuda" if torch.cuda.is_available() else "cpu"
dtype = torch.float16 if device == "cuda" else torch.float32


def find_csv(src, tgt):
    for p in (f"data/processed/{src}_to_{tgt}_clean.csv", f"data/processed/{src}_to_{tgt}.csv"):
        if os.path.exists(p):
            return p
    return None


def build_test_sets():
    tests = {}
    for src, tgt in DIRECTIONS:
        path = find_csv(src, tgt)
        if path is None:
            print(f"[!] нет файла для {src}->{tgt}, пропускаю")
            continue
        df = pd.read_csv(path).dropna().reset_index(drop=True)
        train, pool = df.iloc[:TRAIN_ROWS], df.iloc[TRAIN_ROWS:]
        # любые предложения, встречавшиеся в обучении (в любой роли), в тест не берём
        seen = set(train["src_text"]) | set(train["tgt_text"])
        pool = pool[~pool["src_text"].isin(seen) & ~pool["tgt_text"].isin(seen)]
        pool = pool.drop_duplicates()
        pool = pool[pool["src_text"].str.split().str.len().between(3, 60)]
        print(f"{src}->{tgt}: всего строк {len(df)}, чистых тестовых кандидатов {len(pool)}")
        if len(pool) == 0:
            print(f"[!] для {src}->{tgt} нет данных вне обучения, направление пропущено")
            continue
        tests[(src, tgt)] = pool.sample(min(N_TEST, len(pool)), random_state=42).reset_index(drop=True)
    return tests


def load_model(adapter):
    model = AutoModelForSeq2SeqLM.from_pretrained(BASE, torch_dtype=dtype)
    if adapter:
        model = PeftModel.from_pretrained(model, adapter)
    return model.to(device).eval()


def translate(model, tokenizer, texts, src, tgt):
    tokenizer.src_lang = CODES[src]
    tgt_id = tokenizer.convert_tokens_to_ids(CODES[tgt])
    out = []
    for i in range(0, len(texts), BATCH):
        batch = texts[i:i + BATCH]
        enc = tokenizer(batch, return_tensors="pt", padding=True, truncation=True, max_length=128).to(device)
        with torch.no_grad():
            gen = model.generate(**enc, forced_bos_token_id=tgt_id, max_new_tokens=128, num_beams=4)
        out += tokenizer.batch_decode(gen, skip_special_tokens=True)
    return out


def main():
    tokenizer = AutoTokenizer.from_pretrained(BASE)
    tests = build_test_sets()
    if not tests:
        print("Нет тестовых данных. Проверьте пути к data/processed/.")
        return
    results, examples = [], {k: t.copy() for k, t in tests.items()}
    for name, adapter in VARIANTS.items():
        if adapter and not os.path.isdir(adapter):
            print(f"[!] папка {adapter} не найдена, вариант {name} пропущен")
            continue
        print(f"\n=== {name} ===")
        model = load_model(adapter)
        for (src, tgt), test in tests.items():
            hyp = translate(model, tokenizer, test["src_text"].tolist(), src, tgt)
            refs = [test["tgt_text"].tolist()]
            chrf = sacrebleu.corpus_chrf(hyp, refs).score
            bleu = sacrebleu.corpus_bleu(hyp, refs).score
            print(f"{src}->{tgt}: chrF={chrf:.1f}  BLEU={bleu:.1f}  (n={len(test)})")
            results.append({"model": name, "direction": f"{src}->{tgt}", "n": len(test),
                            "chrF": round(chrf, 1), "BLEU": round(bleu, 1)})
            examples[(src, tgt)][name] = hyp
        del model
        gc.collect()
        if device == "cuda":
            torch.cuda.empty_cache()
    pd.DataFrame(results).to_csv("results/eval_opus_results.csv", index=False, encoding="utf-8-sig")
    ex = []
    for (src, tgt), t in examples.items():
        t = t.head(30).copy()
        t.insert(0, "direction", f"{src}->{tgt}")
        ex.append(t)
    pd.concat(ex).to_csv("results/eval_opus_examples.csv", index=False, encoding="utf-8-sig")
    print("\nГотово: папка results/")


if __name__ == "__main__":
    main()
