"""Оконный демонстрационный интерфейс. Запуск: python app.py."""
import json
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from summarizer import MODEL, ROOT, normalize, readable, summarize


def main():
    root = tk.Tk()
    root.title("Сводка переписки перед эскалацией")
    root.geometry("1100x780")
    root.minsize(800, 600)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(2, weight=1)
    root.rowconfigure(5, weight=1)
    events = queue.Queue()
    result = None
    status = tk.StringVar(value="Загрузи TXT-файл или вставь переписку. Модель работает локально.")
    model = tk.StringVar(value=MODEL)
    count = tk.StringVar(value="0")

    controls = ttk.Frame(root, padding=10)
    controls.grid(row=0, column=0, sticky="ew")
    ttk.Label(controls, text="Модель:").pack(side="left")
    ttk.Entry(controls, textvariable=model, width=24).pack(side="left", padx=5)
    ttk.Label(controls, text="Примеров (0 = zero-shot):").pack(side="left", padx=5)
    ttk.Combobox(controls, textvariable=count, values=("0", "1", "2", "5"), state="readonly", width=4).pack(side="left")
    ttk.Label(root, text="Переписка (до 12 000 символов в первой версии)").grid(row=1, column=0, sticky="w", padx=10)
    transcript = tk.Text(root, wrap="word", height=14, undo=True)
    transcript.grid(row=2, column=0, sticky="nsew", padx=10)
    buttons = ttk.Frame(root, padding=10)
    buttons.grid(row=3, column=0, sticky="ew")
    ttk.Label(root, textvariable=status, wraplength=1000).grid(row=4, column=0, sticky="w", padx=10)
    output = tk.Text(root, wrap="word", height=14, state="disabled")
    output.grid(row=5, column=0, sticky="nsew", padx=10, pady=10)

    def set_output(text):
        output.configure(state="normal")
        output.delete("1.0", "end")
        output.insert("1.0", text)
        output.configure(state="disabled")

    def load(path=None):
        if path is None:
            chosen = filedialog.askopenfilename(filetypes=[("Текст UTF-8", "*.txt")])
            if not chosen:
                return
            from pathlib import Path
            path = Path(chosen)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            messagebox.showerror("Не удалось открыть файл", str(exc))
            return
        transcript.delete("1.0", "end")
        transcript.insert("1.0", text)

    def run():
        nonlocal result
        try:
            text = normalize(transcript.get("1.0", "end"))
        except ValueError as exc:
            messagebox.showerror("Проверь переписку", str(exc))
            return
        selected_model, selected_count = model.get().strip(), int(count.get())
        if not selected_model:
            messagebox.showerror("Выбери модель", "Укажи имя скачанной модели Ollama.")
            return
        result = None
        save_button.configure(state="disabled")
        run_button.configure(state="disabled")
        set_output("")
        status.set("Модель составляет сводку. Первый запуск может занять несколько минут…")

        def worker():
            try:
                events.put((True, summarize(text, selected_model, selected_count)))
            except Exception as exc:
                events.put((False, str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def poll():
        nonlocal result
        try:
            ok, value = events.get_nowait()
        except queue.Empty:
            pass
        else:
            run_button.configure(state="normal")
            if ok:
                result = value
                set_output(readable(value["summary"]))
                save_button.configure(state="normal")
                status.set("Сводка готова. Проверь факты по исходной переписке перед использованием.")
            else:
                status.set("Сводка не получена.")
                messagebox.showerror("Ошибка", value)
        root.after(150, poll)

    def save():
        if result is None:
            return
        chosen = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Результат JSON", "*.json")])
        if chosen:
            try:
                from pathlib import Path
                Path(chosen).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("Не удалось сохранить", str(exc))

    ttk.Button(buttons, text="Загрузить TXT", command=load).pack(side="left")
    ttk.Button(buttons, text="Открыть учебный пример", command=lambda: load(ROOT / "data" / "demo_chat.txt")).pack(side="left", padx=5)
    run_button = ttk.Button(buttons, text="Подготовить сводку", command=run)
    run_button.pack(side="left", padx=5)
    save_button = ttk.Button(buttons, text="Сохранить результат", command=save, state="disabled")
    save_button.pack(side="left", padx=5)
    root.after(150, poll)
    root.mainloop()


if __name__ == "__main__":
    main()
