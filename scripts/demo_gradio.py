"""Бывший app.py. Только для ваших локальных проверок; в сервис не входит.
Запуск из корня проекта:  python -m scripts.demo_gradio"""
import gradio as gr
from src.translation.model import translator
from src.translation.languages import LANGUAGES, LANGUAGE_NAMES

choices = [(f"{LANGUAGE_NAMES[c]} ({c})", c) for c in LANGUAGES]


def run(text, src, tgt):
    return translator.translate(text, src, tgt) if text and text.strip() else ""


with gr.Blocks(analytics_enabled=False) as demo:
    gr.Markdown("# Translation App (локальная демонстрация)")
    inp = gr.Textbox(label="Текст", lines=5)
    src = gr.Dropdown(choices, value="ru", label="С языка")
    tgt = gr.Dropdown(choices, value="de", label="На язык")
    out = gr.Textbox(label="Перевод", lines=5)
    gr.Button("Перевести").click(run, [inp, src, tgt], out)

if __name__ == "__main__":
    translator.load()
    demo.launch(share=False, server_name="127.0.0.1")   # share=True ЗАПРЕЩЁН правилом проекта
