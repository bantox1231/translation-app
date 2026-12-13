"""Единственное место, где живёт модель. Gradio и API только вызывают translator.translate()."""
import re
import threading
from contextlib import nullcontext

from src import config
from . import doc_rules
from .languages import LANGUAGES
from .splitter import split_text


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
        layout = layout_text(text, config.MAX_SEGMENT_WORDS)
        segments = [seg for line in layout for _, segs in line for seg in segs]
        done = {}
        to_model = []
        for i, seg in enumerate(segments):
            if doc_rules.no_letters(seg):
                done[i] = doc_rules.passthrough(seg, tgt)          # «00.00.0000», «№ ____»
            elif (g := doc_rules.glossary_lookup(seg, tgt)) is not None:
                done[i] = g                                        # «БУЙРУК», «(колу)», «Негизи:»
            else:
                prepared = seg
                if src == "ky" and tgt in ("de", "en"):
                    prepared = doc_rules.protect_names(prepared)   # ФИО латиницей, как в паспорте
                to_model.append((i, doc_rules.prepare_source(prepared, tgt)))
        if to_model:
            outputs = self._generate([seg for _, seg in to_model], src, tgt)
            for (i, _), out in zip(to_model, outputs):
                done[i] = doc_rules.normalize_output(out, tgt)
        it = iter(done[i] for i in range(len(segments)))
        out_lines, prev_src, prev_out = [], None, None
        for line in layout:
            src_line = "".join(sep + " ".join(segs) for sep, segs in line)
            out_line = "".join(sep + " ".join(next(it) for _ in segs) for sep, segs in line)
            # Двуязычная шапка «БУЙРУК / ПРИКАЗ» даёт два одинаковых перевода подряд - оставляем один.
            if out_line.strip() and out_line == prev_out and src_line != prev_src:
                continue
            out_lines.append(out_line)
            prev_src, prev_out = src_line, out_line
        return "\n".join(out_lines)

    def _generate(self, segments: list[str], src: str, tgt: str) -> list[str]:
        import torch
        paragraphs = [[seg] for seg in segments]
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
                                    truncation=True, max_length=256).to(self._device)
                    # длина ответа от длины входа: короткий сегмент не «растекается» в галлюцинацию
                    max_new = min(config.MAX_NEW_TOKENS, int(enc["input_ids"].shape[1] * 2) + 10)
                    k = config.NUM_CANDIDATES
                    with torch.no_grad():
                        out = self._model.generate(**enc, forced_bos_token_id=tgt_id,
                                                   max_new_tokens=max_new,
                                                   num_beams=max(config.NUM_BEAMS, k),
                                                   num_return_sequences=k,
                                                   no_repeat_ngram_size=config.NO_REPEAT_NGRAM)
                    hyps = self._tok.batch_decode(out, skip_special_tokens=True)
                    for j, (pi, ci, seg) in enumerate(batch):
                        results[(pi, ci)] = choose_candidate(seg, hyps[j * k:(j + 1) * k])
        return [results[(pi, 0)] for pi in range(len(paragraphs))]


def _expand_labels(segments: list[str]) -> list[str]:
    """«Негизи: А.А. Асановдун арызы» -> ["Негизи:", "А.А. Асановдун арызы"], если метка есть в словаре."""
    out = []
    for seg in segments:
        m = re.match(r"^([^:\n]{2,40}:)\s+(\S.*)$", seg, re.S)
        if m and doc_rules.glossary_lookup(m.group(1), "de") is not None:
            out += [m.group(1), m.group(2)]
        else:
            out.append(seg)
    return out


def layout_text(text: str, max_words: int) -> list[list[tuple[str, list[str]]]]:
    """
    Текст -> строки; строка -> поля (разделитель перед полем, сегменты поля).
    Обычные строки идут через split_text (склейка переносов, предложения);
    строка-форма с табуляцией делится на поля, и каждое поле переводится отдельно.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list = []
    plain: list[str] = []

    def flush():
        if plain:
            for segs in split_text("\n".join(plain), max_words):
                out.append([("", _expand_labels(segs))])
            plain.clear()

    for line in lines:
        if doc_rules.has_fields(line):
            flush()
            fields = []
            for sep, field in doc_rules.split_fields(line):
                segs = [s for p in split_text(field, max_words) for s in p]
                fields.append((sep, _expand_labels(segs)))
            out.append(fields)
        else:
            plain.append(line)
    flush()
    return out


def digits(text: str) -> list[str]:
    """Числа из текста; разделители тысяч убираем: 45 000 = 45.000 = 45000."""
    text = re.sub(r"(?<=\d)[ ., ](?=\d{3}\b)", "", text)
    return sorted(re.findall(r"\d+", text))


def _looks_broken(src: str, hyp: str) -> bool:
    """Явная галлюцинация: пустой перевод или длина сильно не та."""
    if not hyp.strip():
        return True
    ratio = len(hyp) / max(len(src), 1)
    return ratio > 3.0 or (len(src) > 20 and ratio < 0.3)


def choose_candidate(src: str, candidates: list[str]) -> str:
    """Из вариантов перевода (лучший по модели - первый) берём первый, где числа совпадают
    с оригиналом и длина правдоподобна. Если такого нет - первый с правдоподобной длиной."""
    want = digits(src)
    sane = [c for c in candidates if not _looks_broken(src, c)] or candidates
    for c in sane:
        if digits(c) == want:
            return c
    return sane[0]


translator = Translator()