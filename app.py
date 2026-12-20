import os
import queue
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from study.config import ROOT, VOICES, REVISIONS, LANGS, dump, load, validate
from study.engine import Session
from study.extract import read_text, save_copy
from study.render import Cancelled, conflicts, render
from study.speech import Track, prepare

INK, MUTED, BG, ACCENT = "#152e42", "#4d6576", "#f0f4f7", "#056b63"
FONT = "Segoe UI"


def guard(func):
    def protected(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as exc:
            messagebox.showerror("Проверьте данные", str(exc))
    return protected


def open_path(path):
    if os.name == "nt":
        os.startfile(str(path))
    else:
        import subprocess
        subprocess.Popen(["xdg-open", str(path)])


def fresh(base):
    return base / datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")


class App:
    def __init__(self, root):
        self.root = root
        root.title("Конспект  ·  Локальная озвучка")
        root.configure(bg=BG)
        root.geometry("1050x735")
        root.minsize(910, 645)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.session = Session()
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.busy = False
        self.config_path = ROOT / "config.yaml"
        self.base = ROOT
        self.fields = {}
        self.files = []
        self.tracks = []
        self.make_style()
        top = ttk.Frame(root, padding=(22, 12))
        top.pack(fill="x")
        ttk.Label(top, text="Конспект", font=(FONT, 18, "bold")).pack(side="left")
        self.voice = ttk.Label(top, foreground=ACCENT)
        self.voice.pack(side="left", padx=22)
        self.btn(top, "Открыть YAML", self.pick_config).pack(side="right")
        self.btn(top, "Сохранить как…", self.save).pack(side="right", padx=6)
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(expand=True, fill="both", padx=20)
        self.main, self.settings, self.results = [ttk.Frame(self.tabs, padding=14) for _ in range(3)]
        for tab, name in zip((self.main, self.settings, self.results),
                             ("1   Материал", "2   Настройки", "3   Аудиофайлы")):
            self.tabs.add(tab, text=name)
        self.material_tab()
        self.settings_tab()
        self.result_tab()
        bar = ttk.Frame(root, padding=(22, 10))
        bar.pack(fill="x")
        self.status = ttk.Label(bar, text="Готово", width=64)
        self.status.pack(side="left", fill="x", expand=True)
        self.progress = ttk.Progressbar(bar, length=150)
        self.progress.pack(side="left", padx=10)
        self.cancel = self.btn(bar, "Остановить", self.request_stop)
        self.cancel.pack(side="right")
        self.cancel.state(["disabled"])
        self.apply_config(self.config_path)
        self.root.after(120, self.poll)

    def make_style(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure(".", font=(FONT, 10), background=BG, foreground=INK)
        s.configure("TNotebook", borderwidth=0)
        s.configure("TNotebook.Tab", padding=(18, 8), background="#e2eaf0")
        s.map("TNotebook.Tab", background=[("selected", "white")], foreground=[("selected", ACCENT)])
        s.configure("TButton", background="white", padding=(9, 6), borderwidth=1)
        s.map("TButton", background=[("active", "#dcefe9")])
        s.configure("Go.TButton", foreground="white", background=ACCENT, borderwidth=0, padding=(14, 8))
        s.map("Go.TButton", background=[("active", "#09564f"), ("disabled", MUTED)])
        s.configure("TProgressbar", background=ACCENT)
        s.configure("TEntry", padding=5, fieldbackground="white")
        s.configure("TCombobox", padding=4)
        s.map("TCombobox", fieldbackground=[("readonly", "white")])
        s.configure("Treeview", rowheight=31, background="white", fieldbackground="white")
        s.map("Treeview", background=[("selected", ACCENT)])

    def btn(self, frame, text, cmd, primary=False):
        return ttk.Button(frame, text=text, command=guard(cmd), style="Go.TButton" if primary else "TButton")

    def row(self, frame):
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=4)
        return row

    def field(self, parent, key, values=None, check=None, width=20):
        var = tk.BooleanVar() if check else tk.StringVar()
        self.fields[key] = var
        if check:
            return ttk.Checkbutton(parent, text=check, variable=var)
        if values:
            return ttk.Combobox(parent, textvariable=var, values=tuple(values), state="readonly", width=width)
        return ttk.Entry(parent, textvariable=var, width=width)

    def material_tab(self):
        row = self.row(self.main)
        self.btn(row, "Извлечь текст…", self.extract).pack(side="left")
        self.btn(row, "Выбрать TXT / MD", self.pick_text).pack(side="left", padx=6)
        self.field(row, "input.prepared_file").pack(side="left", fill="x", expand=True)
        self.btn(row, "Править", self.edit_text).pack(side="left", padx=(6, 0))
        row = self.row(self.main)
        self.field(row, "scenario", ("exam_material", "plain_text"), width=17).pack(side="left")
        self.field(row, "legacy_format.enabled", check="Старый формат").pack(side="left", padx=8)
        self.btn(row, "Проверить текст", self.refresh).pack(side="left")
        self.count = ttk.Label(row, foreground=MUTED)
        self.count.pack(side="right")
        self.warning = ttk.Label(self.main, foreground="#994615", wraplength=850)
        self.warning.pack(anchor="w", pady=3)
        row = self.row(self.main)
        self.choice = ttk.Combobox(row, state="readonly")
        self.choice.pack(fill="x", expand=True)
        self.choice.bind("<<ComboboxSelected>>", self.show_track)
        self.preview = ScrolledText(self.main, height=5, wrap="word", font=(FONT, 11),
                                    relief="flat", fg=INK, padx=16, pady=10, spacing3=4)
        self.preview.pack(expand=True, fill="both", pady=6)
        row = self.row(self.main)
        self.segment = ttk.Combobox(row, state="readonly")
        self.segment.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn(row, "Проба фразы", lambda: self.start("test")).pack(side="left")
        row = self.row(self.main)
        self.destination = ttk.Label(row, foreground=MUTED, width=38)
        self.destination.pack(side="left", expand=True, fill="x")
        self.btn(row, "Только выбранное", lambda: self.start("one")).pack(side="left", padx=8)
        self.btn(row, "Озвучить всё", lambda: self.start("all"), True).pack(side="left")

    def settings_tab(self):
        panel = self.settings
        row = self.row(panel)
        self.cfg_label = ttk.Label(row, width=45)
        self.cfg_label.pack(side="left", expand=True, fill="x")
        self.btn(row, "Править YAML", lambda: self.edit(self.config_path)).pack(side="left")
        self.btn(row, "Перечитать", lambda: self.apply_config(self.config_path)).pack(side="left", padx=6)
        row = self.row(panel)
        for label, key, choices, width in (
                ("Qwen3", "model_variant", REVISIONS, 20), ("Голос", "speaker_id", VOICES, 12),
                ("Язык", "language", LANGS, 7), ("Темп", "speed", None, 6), ("", "device", ("cuda", "cpu"), 7)):
            ttk.Label(row, text=label).pack(side="left", padx=(0, 5))
            self.field(row, "tts." + key, choices, width=width).pack(side="left", padx=(0, 10))
        row = self.row(panel)
        ttk.Label(row, text="Стиль  ·  1.7B").pack(side="left", padx=(0, 12))
        self.field(row, "tts.style").pack(side="left", fill="x", expand=True)
        ttk.Label(panel, text="Паузы в миллисекундах", font=(FONT, 11, "bold")).pack(anchor="w", pady=(12, 4))
        row = self.row(panel)
        for key, title in (("after_module_question_header_ms", "После номера"),
                           ("after_question_text_ms", "До ответа"), ("between_paragraphs_ms", "Абзацы"),
                           ("between_questions_ms", "Вопросы"), ("explicit_ms", "Метка pause")):
            col = ttk.Frame(row)
            col.pack(side="left", expand=True, fill="x", padx=(0, 8))
            ttk.Label(col, text=title).pack(anchor="w")
            self.field(col, "pauses." + key, width=9).pack(fill="x")
        ttk.Label(panel, text="Сохранение", font=(FONT, 11, "bold")).pack(anchor="w", pady=(12, 2))
        row = self.row(panel)
        self.field(row, "output.directory").pack(side="left", fill="x", expand=True)
        self.btn(row, "Папка…", self.pick_folder).pack(side="left", padx=6)
        self.field(row, "output.format", ("wav", "mp3", "both"), width=7).pack(side="left")
        ttk.Label(row, text="Совпадения").pack(side="left", padx=8)
        self.field(row, "output.overwrite", ("ask", "new", "stop", "replace"), width=10).pack(side="left")
        row = self.row(panel)
        for key, label in (("question_files", "Вопросы"), ("block_files", "Блоки"),
                           ("plain_parts", "Части текста"), ("plain_join", "Весь текст"), ("cache", "Кэш")):
            self.field(row, "output." + key, check=label).pack(side="left", padx=(0, 14))
        ttk.Label(panel, text="Словарь произношений и названия старых разделов меняются в YAML. После правок нажмите «Перечитать».",
                  wraplength=800, foreground=MUTED).pack(anchor="w", pady=10)
        self.btn(panel, "Применить и проверить", self.refresh, True).pack(anchor="w")

    def result_tab(self):
        self.tree = ttk.Treeview(self.results, columns=("duration", "file"), show="headings", height=5)
        self.tree.heading("duration", text="Длина")
        self.tree.heading("file", text="Файл")
        self.tree.column("duration", width=90, stretch=False, anchor="center")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", guard(self.play))
        row = self.row(self.results)
        self.btn(row, "Воспроизвести", self.play, True).pack(side="left")
        self.btn(row, "Открыть папку", lambda: open_path(self.selected().parent)).pack(side="left", padx=8)
        self.log = ScrolledText(self.results, height=7, wrap="word", font=(FONT, 10), relief="flat",
                                padx=10, pady=8, fg=MUTED, state="disabled")
        self.log.pack(fill="x", pady=6)

    def selected(self):
        if not self.tree.selection():
            raise ValueError("Выберите файл.")
        return self.files[int(self.tree.selection()[0])]

    def play(self, event=None):
        path = self.selected()
        if path.is_file():
            open_path(path)
        else:
            raise ValueError(f"Файл не найден — {path}")

    def edit(self, path):
        if os.name == "nt":
            import subprocess
            subprocess.Popen(["notepad.exe", str(path)])
        else:
            open_path(path)

    def edit_text(self):
        self.edit(self.base / self.fields["input.prepared_file"].get())

    def pick_folder(self):
        if path := filedialog.askdirectory():
            self.fields["output.directory"].set(path)

    def pick_text(self):
        if path := filedialog.askopenfilename(filetypes=[("Текст", "*.txt *.md *.markdown")]):
            self.fields["input.prepared_file"].set(path)
            self.refresh()

    def extract(self):
        formats = self.cfg.input.extraction.formats
        patterns = " ".join("*." + ext for ext in formats)
        path = filedialog.askopenfilename(filetypes=[("Документы", patterns)])
        if path:
            if Path(path).suffix.lower()[1:] not in formats:
                raise ValueError("Формат отключён в input.extraction.formats")
            copy, warnings = save_copy(Path(path), self.base / "prepared")
            self.fields["input.prepared_file"].set(str(copy))
            self.clear()
            messagebox.showinfo("Текст извлечён", f"Копия для правок\n{copy}\n\n" + "\n".join(warnings[:15]) +
                                "\nПроверьте текст и сохраните изменения, затем нажмите «Проверить текст».")
            self.edit(copy)

    def pick_config(self):
        if path := filedialog.askopenfilename(filetypes=[("YAML", "*.yaml *.yml")]):
            self.apply_config(Path(path))

    @guard
    def apply_config(self, path):
        cfg = load(path)
        self.config_path, self.base, self.cfg = path, path.parent, cfg
        self.cfg_label.configure(text=str(path))
        data = cfg.model_dump()
        for key, var in self.fields.items():
            value = data
            for part in key.split("."):
                value = value[part]
            var.set(value)
        self.refresh()

    def read(self):
        data = self.cfg.model_dump()
        for key, var in self.fields.items():
            path = key.split(".")
            group = data if len(path) == 1 else data[path[0]]
            value = var.get()
            try:
                if key.startswith("pauses."):
                    value = int(value)
                if key == "tts.speed":
                    value = float(value.replace(",", "."))
            except ValueError as exc:
                raise ValueError(f"{key} — введите число.") from exc
            group[path[-1]] = value
        return validate(data)

    def save(self):
        cfg = self.read()
        name = filedialog.asksaveasfilename(initialdir=self.base, defaultextension=".yaml",
                                            filetypes=[("YAML", "*.yaml *.yml")])
        if name:
            path = Path(name)
            if path.suffix.lower() not in (".yaml", ".yml"):
                raise ValueError("Сохраняйте настройки в .yaml или .yml")
            if path.parent != self.base:
                cfg.input.prepared_file = str(self.base / cfg.input.prepared_file)
                cfg.output.directory = str(self.base / cfg.output.directory)
            path.write_text(dump(cfg), encoding="utf-8")
            self.apply_config(path)

    def clear(self):
        self.tracks = []
        self.choice.configure(values=())
        self.choice.set("")
        self.segment.configure(values=())
        self.segment.set("")
        self.count.configure(text="")
        self.warning.configure(text="")
        self.display("")

    def display(self, text):
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", text)
        self.preview.configure(state="disabled")

    def refresh(self):
        old = self.choice.current(), self.segment.current()
        self.clear()
        c = self.read()
        self.tabs.select(self.main)
        self.voice.configure(text=f"Qwen3-TTS   /   {c.tts.model_variant[:4]}   ·   {c.tts.speaker_id}   ·   {c.tts.speed:g}×   ·   {c.tts.language}")
        self.destination.configure(text="Запись в " + str(self.base / c.output.directory))
        path = self.base / c.input.prepared_file
        try:
            self.tracks, self.warnings = prepare(read_text(path), c)
        except Exception as exc:
            self.display(str(exc))
            raise
        modules = {t.item.module for t in self.tracks if t.item.module}
        blocks = {(t.item.module, t.item.block) for t in self.tracks if t.item.block}
        counts = (f"Модулей {len(modules)}   ·   Блоков {len(blocks)}   ·   Вопросов {len(self.tracks)}"
                  if modules else f"Частей {len(self.tracks)}")
        self.count.configure(text=counts)
        self.warning.configure(text="   ·   ".join(self.warnings)[:185])
        self.choice.configure(values=[t.item.label for t in self.tracks])
        self.choice.current(max(0, min(old[0], len(self.tracks)-1)))
        self.show_track()
        if 0 <= old[1] < len(self.tracks[self.choice.current()].segments):
            self.segment.current(old[1])
        return c

    def show_track(self, event=None):
        t = self.tracks[self.choice.current()]
        self.display(t.preview())
        self.segment.configure(values=[f"{n}   [{s.lang}]   {s.text[:100]}" for n, s in enumerate(t.segments, 1)])
        self.segment.current(1 if len(t.segments) > 1 and t.item.header else 0)

    def start(self, mode):
        if self.busy:
            raise ValueError("Дождитесь завершения текущей задачи.")
        prior = self.tracks
        cfg = self.refresh()
        if prior != self.tracks:
            messagebox.showinfo("Материал обновлён", "Проверьте новый предпросмотр и повторите запуск.")
            return
        tracks = self.tracks
        dest = self.base / cfg.output.directory
        overwrite = False
        if mode == "test":
            t = tracks[self.choice.current()]
            tracks = [Track(t.item, [t.segments[self.segment.current()]], [])]
            dest = fresh(dest / "previews")
        elif mode == "one":
            tracks = [tracks[self.choice.current()]]
            dest = fresh(dest / "selected")
            cfg.output.question_files = cfg.output.plain_parts = True
            cfg.output.block_files = cfg.output.plain_join = False
            cfg.output.cache = False
        elif conflicts(cfg, tracks, dest):
            action = cfg.output.overwrite
            if action == "ask":
                answer = messagebox.askyesnocancel("Совпадение имён",
                    "Да — заменить одноимённые аудиофайлы.\nНет — создать новую папку.\nОтмена — остановиться.")
                if answer is None:
                    return
                action = "replace" if answer else "new"
            if action == "stop":
                raise ValueError("Файлы уже существуют. Измените output.directory или output.overwrite.")
            if action == "new":
                dest = fresh(dest)
            overwrite = action == "replace"
        if self.warnings and not messagebox.askokcancel("Проверка перед озвучкой",
                "\n".join(self.warnings[:9]) + "\n\nПродолжить с этими настройками?"):
            return
        self.tabs.select(self.results)
        self.busy = True
        self.stop.clear()
        self.progress["value"] = 0
        self.cancel.state(["!disabled"])
        self.status.configure(text="Подготовка модели…")
        singles = cfg.output.question_files if cfg.scenario == "exam_material" else cfg.output.plain_parts
        groups = cfg.output.block_files if cfg.scenario == "exam_material" else cfg.output.plain_join
        if mode == "one":
            self.note("Только выбранный фрагмент. Остальные файлы и сборки не изменятся.")
        elif mode == "all":
            if not singles:
                self.note("Отдельные файлы отключены в настройках.")
            if not groups:
                self.note("Объединение отключено в настройках.")
        self.note(f"{cfg.tts.model_variant} · {cfg.tts.speaker_id} · {cfg.tts.device} · {cfg.tts.speed:g}×\n{dest}")
        threading.Thread(target=self.worker, args=(cfg, tracks, dest, overwrite, mode == "test"),
                         daemon=True).start()

    def worker(self, cfg, tracks, dest, overwrite, test):
        start = time.perf_counter()
        def send(key, value):
            self.events.put((key, value))
        try:
            render(cfg, tracks, dest, self.session.get, self.stop, send, overwrite, test)
            info = self.session.engine.stats() if self.session.engine else "Модель не загружалась"
            send("info", f"{time.perf_counter()-start:.1f} с   ·   {info}")
            send("done", "Проба готова" if test else "Готово")
        except Cancelled:
            send("done", "Остановлено. Завершённые файлы сохранены.")
        except Exception as exc:
            error = str(exc)
            if isinstance(exc, MemoryError) or "out of memory" in error.lower():
                error = "Не хватает памяти. Закройте другие программы, перезапустите приложение или выберите 0.6B."
            self.session.release()
            send("error", error or type(exc).__name__)

    def note(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def poll(self):
        while not self.events.empty():
            kind, data = self.events.get()
            if kind == "progress":
                self.progress["value"] = data[0] * 100
                if not self.stop.is_set():
                    self.status.configure(text=data[1])
            elif kind == "file":
                path, duration = data
                index = str(len(self.files))
                self.files.append(path)
                self.tree.insert("", "end", iid=index, values=(f"{duration:.1f} с", str(path)))
                self.tree.selection_set(index)
                self.tree.see(index)
            elif kind == "info":
                self.note(data)
            else:
                self.busy = False
                self.cancel.state(["disabled"])
                self.note(data)
                self.status.configure(text="Ошибка" if kind == "error" else data)
                if kind == "error":
                    messagebox.showerror("Не удалось озвучить", data)
        self.root.after(120, self.poll)

    def request_stop(self):
        self.stop.set()
        self.status.configure(text="Остановка после текущей операции…")

    def close(self):
        if self.busy:
            self.request_stop()
            messagebox.showinfo("Остановка", "Дождитесь завершения текущей фразы и закройте окно.")
        else:
            self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
