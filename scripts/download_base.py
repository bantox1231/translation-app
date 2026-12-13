"""Один раз скачивает базовую NLLB в models/nllb-base, чтобы дальше сервис работал БЕЗ интернета.
Запуск из корня:  python -m scripts.download_base"""
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
from src import config

AutoTokenizer.from_pretrained(config.BASE_MODEL_HF).save_pretrained(config.BASE_MODEL_LOCAL)
AutoModelForSeq2SeqLM.from_pretrained(config.BASE_MODEL_HF).save_pretrained(config.BASE_MODEL_LOCAL)
print("Готово:", config.BASE_MODEL_LOCAL)
