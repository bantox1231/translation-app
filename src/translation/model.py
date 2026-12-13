"""Единственное место, где живёт модель. Gradio и API только вызывают translator.translate()."""
import threading
from contextlib import nullcontext

from src import config
from .languages import LANGUAGES
from .splitter import split_text, join_text


def needs_adapter(src: str, tgt: str) -> bool:
    """Нужен ли адаптер для пары: да, если в паре есть кыргызский.
    Если ADAPTER_ONLY_FOR_KY выключен, адаптер используется для всех пар."""
    if not config.ADAPTER_ONLY_FOR_KY:
        return True
    return "ky" in (src, tgt)


class Translator:
    def __init__(self):
        self._lock = threading.Lock()   # одна видеокарта: переводим по одному запросу
        self._model = None
        self._tok = None
        self._device = "cpu"
        self._has_adapter = False       # True, только если реально загружен адаптер

    # ---------- загрузка ----------
    def load(self):
        if config.USE_MOCK or self._model is not None:
            return
        import torch
        from transformers import AutoTokenizer, AutoModelForSeq2SeqLM

        local = config.BASE_MODEL_LOCAL.exists()
        base = str(config.BASE_MODEL_LOCAL) if local else config.BASE_MODEL_HF
        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        dtype = torch.float16 if self._device == "cuda" else torch.float32

        tok = AutoTokenizer.from_pretrained(base, local_files_only=local)
        model = AutoModelForSeq2SeqLM.from_pretrained(base, torch_dtype=dtype, local_files_only=local)
        adapter = config.ADAPTERS.get(config.ACTIVE_MODEL)
        if adapter is not None:
            from peft import PeftModel
            model = PeftModel.from_pretrained(model, str(adapter))
            self._has_adapter = True
        self._tok, self._model = tok, model.to(self._device).eval()

    # ---------- публичный метод ----------
    def translate(self, text: str, src: str, tgt: str) -> str:
        if src not in LANGUAGES or tgt not in LANGUAGES:
            raise ValueError("unsupported language")
        if src == tgt or not text.strip():
            return text
        if config.USE_MOCK:
            return f"[{tgt}] {text}"
        self.load()
        route = [(src, "ru"), ("ru", tgt)] if (src, tgt) in config.PIVOT_PAIRS else [(src, tgt)]
        for s, t in route:
            text = self._translate_direct(text, s, t)
        return text

    # ---------- внутреннее ----------
    def _adapter_context(self, src: str, tgt: str):
        """Для пар без кыргызского временно отключаем адаптер (память не растёт).
        Если адаптера нет (ACTIVE_MODEL = "base"), ничего не делаем."""
        if self._has_adapter and not needs_adapter(src, tgt):
            return self._model.disable_adapter()
        return nullcontext()

    def _translate_direct(self, text: str, src: str, tgt: str) -> str:
        import torch
        paragraphs = split_text(text, config.MAX_SEGMENT_WORDS)
        flat = [(pi, ci, seg) for pi, p in enumerate(paragraphs) for ci, seg in enumerate(p)]
        flat.sort(key=lambda x: len(x[2]))          # похожая длина в одном батче = быстрее
        results = {}
        with self._lock:
            self._tok.src_lang = LANGUAGES[src]
            tgt_id = self._tok.convert_tokens_to_ids(LANGUAGES[tgt])
            with self._adapter_context(src, tgt):
                for i in range(0, len(flat), config.BATCH_SIZE):
                    batch = flat[i:i + config.BATCH_SIZE]
                    enc = self._tok([b[2] for b in batch], return_tensors="pt", padding=True,
                                    truncation=True, max_length=128).to(self._device)
                    with torch.no_grad():
                        out = self._model.generate(**enc, forced_bos_token_id=tgt_id,
                                                   max_new_tokens=config.MAX_NEW_TOKENS,
                                                   num_beams=config.NUM_BEAMS)
                    for (pi, ci, _), hyp in zip(batch, self._tok.batch_decode(out, skip_special_tokens=True)):
                        results[(pi, ci)] = hyp
        translated = [[results[(pi, ci)] for ci in range(len(p))] for pi, p in enumerate(paragraphs)]
        return join_text(translated)


translator = Translator()