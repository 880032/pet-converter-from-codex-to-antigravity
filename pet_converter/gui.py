"""Desktop UI. Conversion and file I/O run off the Tk thread."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from . import wlaeg
from .conversion import ACTIONS, export_zip, preview_frames, target_id
from .i18n import LANGUAGE_LABELS, TITLE, set_language, tr
from .install import Conflict, Entry, InstallStore, Result
from .preferences import Preferences, settings_file
from .source import Pet, PetError, SIZES, codex_roots, discover, load_folder
from .windows import FileDrop, dark_caption

ASSETS = Path(__file__).resolve().parents[1] / "assets"
BG = "#11141d"
PANEL = "#1b2130"
INSET = "#151a26"
LINE = "#2b3449"
TEXT = "#eef1fa"
MUTED = "#aab6ce"
ACCENT = "#b5a5ff"
DARK_ACCENT = "#242048"
GREEN = "#9fe9c4"
AMBER = "#ffd184"
FONT = "Yu Gothic UI"
OP_LABELS = {"installed": "導入しました", "overwritten": "上書きしました",
             "skipped": "同一内容のためスキップしました", "removed": "削除しました"}


@dataclass
class Row:
    pet: Pet | None
    installed: list[Entry]
    original: bool = True
    matching: bool = False

    @property
    def key(self):
        return self.pet.source if self.original else self.installed[0].path

    @property
    def name(self):
        return self.pet.name if self.pet else self.installed[0].id

    @property
    def status(self):
        if self.matching or not self.original:
            return "導入済み"
        if self.installed:
            return "ID 重複"
        return "未導入"


def load_rows(store, inputs, roots=None):
    pets, errors = discover(inputs, roots=roots)
    try:
        entries = store.entries()
    except (OSError, PetError) as error:
        entries = []
        errors.append(str(error))
    rows = []
    linked = set()
    for pet in pets:
        installed = [entry for entry in entries if entry.matches(target_id(pet.id)) or entry.source_id == pet.id]
        rows.append(Row(pet, installed, matching=store.matching_pack(pet, installed) is not None))
        linked.update(installed)
    for entry in entries:
        if entry.source_id and entry not in linked:
            try:
                pet = load_folder(entry.path)
            except (OSError, ValueError, TypeError) as error:
                errors.append(f"{entry.id} — {error}")
                pet = None
            rows.append(Row(pet, [entry], original=False))
    return rows, errors


class App:
    def __init__(self, root, paths=(), store=None, config_path=None):
        self.root = root
        self.config_path = config_path if config_path is not None else settings_file()
        self.preferences = Preferences.load(self.config_path)
        self.language = set_language(self.preferences.language)
        self.translated_widgets = []
        self.store_override = store
        self.store = store or InstallStore(root=self.preferences.custom_root())
        self.overlay_exe = None
        self.inputs = list(paths)
        self.rows = []
        self.visible = {}
        self.checked = set()
        self.photos = {}
        self.log = []
        self.batch = []
        self.atlas = None
        self.preview_key = None
        self.preview_images = []
        self.preview_index = 0
        self.preview_timer = None
        self.fallback_msg = ""
        self.busy = False
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pet-converter")
        self.root.title(TITLE)
        self.root.geometry("1100x760")
        self.root.minsize(960, 695)
        self.root.configure(bg=BG)
        self.root.option_add("*Font", (FONT, 10))
        self.root.option_add("*TCombobox*Listbox.background", INSET)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", DARK_ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
        if (ASSETS / "converter.ico").is_file():
            self.root.iconbitmap(default=str(ASSETS / "converter.ico"))
        self.style()
        self.build()
        self.root.update_idletasks()
        dark_caption(root)
        self.drop = FileDrop(root, self.add_paths)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.reload_list()

    def style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=PANEL, foreground=TEXT, font=(FONT, 10),
                        bordercolor=LINE, darkcolor=PANEL, lightcolor=PANEL, troughcolor=INSET)
        style.configure("TButton", background="#293248", foreground=TEXT, bordercolor=LINE, padding=(10, 7))
        style.map("TButton", background=[("disabled", "#222838"), ("active", "#36425c")],
                  foreground=[("disabled", "#78839b")])
        style.configure("Primary.TButton", background=ACCENT, foreground="#18112d",
                        font=(FONT, 10, "bold"), lightcolor=ACCENT, darkcolor=ACCENT)
        style.map("Primary.TButton", background=[("disabled", "#222838"), ("active", "#d0c6ff")],
                  foreground=[("disabled", "#78839b")])
        style.configure("TEntry", fieldbackground=INSET, foreground=TEXT, insertcolor=TEXT, padding=7)
        style.map("TEntry", fieldbackground=[("readonly", INSET)], foreground=[("readonly", MUTED)])
        style.configure("TCombobox", fieldbackground=INSET, background="#293248", arrowcolor=TEXT, padding=5)
        style.map("TCombobox", fieldbackground=[("readonly", INSET)], foreground=[("readonly", TEXT)],
                  selectbackground=[("readonly", INSET)], selectforeground=[("readonly", TEXT)])
        style.configure("Treeview", background=INSET, fieldbackground=INSET, rowheight=48, borderwidth=0)
        style.map("Treeview", background=[("selected", DARK_ACCENT)], foreground=[("selected", TEXT)])
        style.configure("Treeview.Heading", background="#242d40", font=(FONT, 9, "bold"), relief="flat")
        style.map("Treeview.Heading", background=[("active", "#313c55")])
        style.configure("TScrollbar", background="#303a50", arrowcolor=MUTED)

    def label(self, parent, text="", *, color=TEXT, bg=PANEL, size=10, bold=False, **options):
        widget = tk.Label(parent, text=tr(text), bg=bg, fg=color, font=(FONT, size, "bold" if bold else "normal"),
                          anchor="w", **options)
        if text:
            self.translated_widgets.append((widget, text))
        return widget

    def button(self, parent, title, command, primary=False, tooltip=None):
        widget = ttk.Button(parent, text=tr(title), command=command,
                            style="Primary.TButton" if primary else "TButton")
        self.translated_widgets.append((widget, title))
        if tooltip:
            self.tooltip(widget, tooltip)
        return widget

    def tooltip(self, widget, message):
        timer = None
        popup = None

        def show():
            nonlocal timer, popup
            timer = None
            popup = tk.Toplevel(widget)
            popup.overrideredirect(True)
            popup.attributes("-topmost", True)
            x = min(widget.winfo_rootx(), widget.winfo_screenwidth() - 340)
            popup.geometry(f"+{max(0, x)}+{widget.winfo_rooty() + widget.winfo_height() + 3}")
            tk.Label(popup, text=tr(message), bg=LINE, fg=TEXT, padx=8, pady=5,
                     justify="left", wraplength=310, font=(FONT, 9)).pack()

        def enter(_):
            nonlocal timer
            timer = widget.after(550, show)

        def leave(_):
            nonlocal timer, popup
            if timer is not None:
                widget.after_cancel(timer)
                timer = None
            if popup is not None:
                popup.destroy()
                popup = None

        widget.bind("<Enter>", enter, add=True)
        widget.bind("<Leave>", leave, add=True)
        widget.bind("<Destroy>", leave, add=True)

    def build(self):
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(1, weight=1)
        header = tk.Frame(self.root, bg=BG)
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(13, 10))
        if (ASSETS / "converter.png").is_file():
            with Image.open(ASSETS / "converter.png") as logo:
                self.logo = ImageTk.PhotoImage(logo.resize((45, 45), Image.Resampling.LANCZOS))
            tk.Label(header, image=self.logo, bg=BG).grid(row=0, column=0, rowspan=2, padx=(0, 11))
        self.label(header, TITLE, bg=BG, size=18, bold=True).grid(row=0, column=1, sticky="w")
        self.label(header, "Codex Pets を Wlaeg 版のデスクトップPetに変換", bg=BG, color=MUTED, size=9).grid(row=1, column=1, sticky="w")
        header.columnconfigure(2, weight=1)
        self.language_picker = ttk.Combobox(header, values=list(LANGUAGE_LABELS.values()),
                                           state="readonly", width=9)
        self.language_picker.set(LANGUAGE_LABELS[self.language])
        self.language_picker.grid(row=0, column=3, rowspan=2, padx=(8, 6))
        self.language_picker.bind("<<ComboboxSelected>>", self.switch_language)
        self.tooltip(self.language_picker, "表示言語を切り替えます。")
        self.settings_button = self.button(header, "設定", self.choose_locations,
                                           tooltip="Codex Pets と Wlaeg 版の場所を設定します。")
        self.settings_button.grid(row=0, column=4, rowspan=2)

        body = tk.Frame(self.root, bg=BG)
        body.grid(row=1, column=0, sticky="nsew", padx=20)
        body.columnconfigure(0, weight=1, minsize=340)
        body.columnconfigure(1, weight=3, minsize=540)
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=PANEL, highlightbackground=LINE, highlightthickness=1, padx=13, pady=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(3, weight=1)
        right = tk.Frame(body, bg=PANEL, highlightbackground=LINE, highlightthickness=1, padx=15, pady=12)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1, minsize=158)
        self.build_list(left)
        self.build_details(right)

        footer = tk.Frame(self.root, bg=BG)
        footer.grid(row=2, column=0, sticky="ew", padx=20, pady=(8, 11))
        footer.columnconfigure(0, weight=1)
        self.status_text = tk.StringVar(value=tr('Pet を読み込んでいます…'))
        self.label(footer, bg=BG, color=MUTED, textvariable=self.status_text).grid(row=0, column=0, sticky="ew")
        self.button(footer, "処理履歴", self.show_log).grid(row=0, column=1, padx=(10, 0))

    def build_list(self, left):
        toolbar = tk.Frame(left, bg=PANEL)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        toolbar.columnconfigure(0, weight=1)
        self.label(toolbar, "Codex Pets", size=13, bold=True).grid(row=0, column=0, sticky="w")
        self.refresh_button = self.button(toolbar, "再読み込み", self.reload_list)
        self.refresh_button.grid(row=0, column=1)

        search_bar = tk.Frame(left, bg=PANEL)
        search_bar.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        search_bar.columnconfigure(1, weight=1)
        self.label(search_bar, "名前で検索", color=MUTED, size=9).grid(row=0, column=0, padx=(0, 8))
        self.search = tk.StringVar()
        ttk.Entry(search_bar, textvariable=self.search).grid(row=0, column=1, sticky="ew")
        self.search.trace_add("write", lambda *_: self.fill_list())

        import_bar = tk.Frame(left, bg=PANEL)
        import_bar.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.folder_button = self.button(import_bar, "Pet フォルダを追加", self.choose_folder)
        self.folder_button.pack(side="left", padx=(0, 6))
        self.zip_button = self.button(import_bar, "ZIP を追加", self.choose_zip)
        self.zip_button.pack(side="left")

        table = tk.Frame(left, bg=PANEL)
        table.grid(row=3, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=("check", "version", "status"), selectmode="browse",
                                 show="tree headings", height=6)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.columns = {"#0": "キャラクター", "check": "選択", "version": "元版", "status": "導入状況"}
        self.translate_headings()
        self.tree.heading("#0", anchor="w")
        self.tree.column("#0", width=160, minwidth=100, stretch=True)
        self.tree.column("check", width=44, minwidth=44, stretch=False, anchor="center")
        self.tree.column("version", width=57, minwidth=57, stretch=False, anchor="center")
        self.tree.column("status", width=95, minwidth=95, stretch=False, anchor="center")
        self.tree.tag_configure("installed", foreground=GREEN)
        self.tree.tag_configure("conflict", foreground=AMBER)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.select_row())
        self.tree.bind("<Button-1>", self.toggle_click)
        self.tree.bind("<space>", self.toggle_space)

        self.count = tk.StringVar()
        self.label(left, color=MUTED, textvariable=self.count, size=9).grid(row=4, column=0, sticky="w", pady=(7, 2))
        self.label(left, "ZIP や Pet フォルダをウィンドウにドロップ", color=MUTED, size=9).grid(
            row=5, column=0, sticky="w", pady=(0, 9))
        actions = tk.Frame(left, bg=PANEL)
        actions.grid(row=6, column=0, sticky="ew")
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        self.batch_button = self.button(actions, "チェックした Pet を一括導入", self.install_checked)
        self.batch_button.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.all_button = self.button(actions, "全 Pet を導入", self.install_all)
        self.all_button.grid(row=0, column=1, sticky="ew")

    def build_details(self, right):
        name_bar = tk.Frame(right, bg=PANEL)
        name_bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        name_bar.columnconfigure(0, weight=1)
        self.name = self.label(name_bar, "Pet を選択", size=17, bold=True)
        self.name.grid(row=0, column=0, sticky="w")
        self.badge = self.label(name_bar, "", color=ACCENT, bg=DARK_ACCENT, padx=9, pady=3, size=9)
        self.badge.grid(row=0, column=1, sticky="e")

        self.stage = tk.Canvas(right, bg=INSET, highlightthickness=1, highlightbackground=LINE, height=200)
        self.stage.grid(row=1, column=0, sticky="nsew")
        self.stage.bind("<Configure>", self.draw_stage)
        self.stage_image = None
        preview_bar = tk.Frame(right, bg=PANEL)
        preview_bar.grid(row=2, column=0, sticky="ew", pady=(8, 8))
        self.label(preview_bar, "アニメーション", color=MUTED, size=9).pack(side="left", padx=(0, 8))
        self.action = ttk.Combobox(preview_bar, state="readonly", values=[tr(item[0]) for item in ACTIONS], width=19)
        self.action.current(0)
        self.action.pack(side="left")
        self.action.bind("<<ComboboxSelected>>", lambda _: self.set_animation())
        self.frame_text = self.label(preview_bar, color=ACCENT, size=9)
        self.frame_text.pack(side="left", padx=(9, 0))

        info = tk.Frame(right, bg=PANEL)
        info.grid(row=3, column=0, sticky="ew")
        info.columnconfigure(1, weight=1)
        self.fields = {}
        for row, title in enumerate(("ID", "説明", "元画像", "変換後", "インストール先")):
            self.label(info, title, color=MUTED, size=9, width=12).grid(row=row, column=0, sticky="nw", pady=2)
            if title == "インストール先":
                self.destination = tk.StringVar()
                ttk.Entry(info, textvariable=self.destination, state="readonly").grid(row=row, column=1, sticky="ew", pady=2)
            elif title == "説明":
                description = tk.Frame(info, bg=PANEL)
                description.grid(row=row, column=1, sticky="ew", pady=2)
                self.description = tk.Text(description, width=1, height=2, bg=PANEL, fg=TEXT, wrap="word",
                                           relief="flat", highlightthickness=0, padx=0, pady=1)
                self.description.pack(side="left", fill="x", expand=True)
                scroll = ttk.Scrollbar(description, orient="vertical", command=self.description.yview)
                scroll.pack(side="right", fill="y")
                self.description.configure(yscrollcommand=scroll.set, state="disabled")
            else:
                field = self.label(info, size=10, justify="left", wraplength=460)
                field.grid(row=row, column=1, sticky="ew", pady=2)
                self.fields[title] = field

        placement = tk.Frame(right, bg=PANEL)
        placement.grid(row=4, column=0, sticky="ew", pady=(4, 6))
        self.label(placement, "導入済み ID", color=MUTED, size=9, width=12).pack(side="left")
        self.installed_id = ttk.Combobox(placement, state="disabled", width=23)
        self.installed_id.pack(side="left")
        self.installed_id.bind("<<ComboboxSelected>>", lambda _: self.update_destination())
        self.result_label = self.label(placement, color=MUTED, size=9)
        self.result_label.pack(side="left", padx=(9, 0))

        actions = tk.Frame(right, bg=PANEL)
        actions.grid(row=5, column=0, sticky="ew")
        self.install_button = self.button(actions, "選択した Pet を導入", self.install_selected, primary=True,
                                          tooltip="選択中の Pet を変換して導入します。")
        self.export_button = self.button(actions, "Antigravity 用 ZIP を保存", self.export_selected,
                                         tooltip="別の PC に持ち運べる Wlaeg 版の ZIP を保存します。")
        self.remove_button = self.button(actions, "導入済み Pet を削除", self.remove_selected,
                                         tooltip="このツールで導入した Pet をバックアップに移動します。")
        self.open_button = self.button(actions, "インストール先を開く", self.open_destination)
        self.sync_button = self.button(actions, "Antigravity Pet を再読み込み", self.sync_overlay)
        for index, button in enumerate((self.install_button, self.export_button, self.remove_button,
                                         self.open_button, self.sync_button)):
            row, column = divmod(index, 3)
            button.grid(row=row, column=column, sticky="ew", padx=(0, 6 if column < 2 else 0), pady=(0, 5))
            actions.columnconfigure(column, weight=1)

    def report(self, message, detail=None):
        self.status_text.set(message)
        self.log.append((message, detail))

    def show_log(self):
        window = tk.Toplevel(self.root, bg=PANEL)
        window.title(tr('処理履歴'))
        window.geometry("690x400")
        frame = tk.Frame(window, bg=PANEL, padx=12, pady=12)
        frame.pack(fill="both", expand=True)
        view = tk.Text(frame, bg=INSET, fg=TEXT, insertbackground=TEXT, wrap="word", relief="flat", padx=10, pady=10)
        view.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=view.yview)
        scroll.pack(side="right", fill="y")
        view.configure(yscrollcommand=scroll.set)
        view.insert("end", "\n\n".join(message + (f"\n{detail}" if detail else "") for message, detail in self.log))
        view.configure(state="disabled")
        view.see("end")

    def run_job(self, message, function, done, failed=None):
        self.busy = True
        self.update_buttons()
        self.status_text.set(message)
        future = self.worker.submit(function)

        def poll():
            if not future.done():
                self.root.after(55, poll)
                return
            self.busy = False
            self.update_buttons()
            try:
                result = future.result()
            except Exception as error:
                if failed:
                    failed(error)
                else:
                    self.report(tr('処理に失敗しました。'), str(error))
                    messagebox.showerror(TITLE, str(error), parent=self.root)
            else:
                done(result)

        self.root.after(55, poll)

    def reload_list(self, summary=None):
        if self.busy:
            return

        def done(result):
            self.store, self.overlay_exe, (self.rows, errors) = result
            self.checked.intersection_update(row.key for row in self.rows if row.original)
            self.preview_key = None
            self.fill_list()
            self.report(summary or tr('{0} 件の Pet を読み込みました。', len(self.rows)))
            if errors:
                self.report(tr('{0} 件を読み込めませんでした。詳細は処理履歴を確認してください。', len(errors)), "\n".join(errors))

        inputs = tuple(self.inputs)
        preferences = self.preferences

        def scan():
            executable = wlaeg.overlay_executable(preferences.antigravity_exe)
            store = self.store_override or InstallStore(root=preferences.custom_root(),
                                                        built_ins=wlaeg.bundled_pets(executable))
            return store, executable, load_rows(store, inputs, codex_roots(preferences.codex_root()))

        self.run_job(tr('Pet を読み込んでいます…'), scan, done)

    def choose_folder(self):
        folder = filedialog.askdirectory(parent=self.root, title=tr('pet.json のあるフォルダを選択'))
        if folder:
            self.add_paths([Path(folder)])

    def choose_zip(self):
        files = filedialog.askopenfilenames(parent=self.root, title=tr('Codex Pets の ZIP を選択'),
                                           filetypes=[(tr('ZIP ファイル'), "*.zip")])
        if files:
            self.add_paths([Path(file) for file in files])

    def add_paths(self, paths):
        self.inputs = list(dict.fromkeys([*self.inputs, *paths]))
        if self.busy:
            self.root.after(200, self.finish_add)
        else:
            self.reload_list()

    def finish_add(self):
        if self.busy:
            self.root.after(200, self.finish_add)
        else:
            self.reload_list()

    def selected(self):
        selected = self.tree.selection()
        return self.visible.get(selected[0]) if selected else None

    def fill_list(self):
        old = self.selected()
        old_key = old.key if old else None
        self.tree.delete(*self.tree.get_children())
        self.visible.clear()
        self.photos.clear()
        query = self.search.get().strip().casefold()
        target = None
        for row in self.rows:
            identifier = row.pet.id if row.pet else row.installed[0].id
            if query and query not in f"{row.name} {identifier}".casefold():
                continue
            item = f"pet-{len(self.visible)}"
            self.visible[item] = row
            tags = ("installed",) if row.status == "導入済み" else ("conflict",) if row.installed else ()
            mark = ("☑" if row.key in self.checked else "☐") if row.original else "—"
            if row.pet:
                image = row.pet.thumbnail.copy()
                image.thumbnail((40, 42), Image.Resampling.NEAREST)
                self.photos[item] = ImageTk.PhotoImage(image)
            self.tree.insert("", "end", iid=item, text=f" {row.name}", image=self.photos.get(item, ""),
                             values=(mark, f"v{row.pet.version}" if row.original else "—", tr(row.status)), tags=tags)
            if row.key == old_key:
                target = item
        target = target or next(iter(self.visible), None)
        if target:
            self.tree.selection_set(target)
            self.tree.focus(target)
            self.tree.see(target)
        self.select_row()
        self.update_buttons()

    def toggle_click(self, event):
        if self.tree.identify_column(event.x) != "#1":
            return None
        item = self.tree.identify_row(event.y)
        if item in self.visible:
            self.tree.selection_set(item)
            self.tree.focus(item)
            self.toggle(item)
            return "break"
        return None

    def toggle_space(self, _):
        item = self.tree.focus()
        if item in self.visible:
            self.toggle(item)
        return "break"

    def toggle(self, item):
        row = self.visible[item]
        if self.busy or not row.original:
            return
        if row.key in self.checked:
            self.checked.remove(row.key)
        else:
            self.checked.add(row.key)
        self.tree.set(item, "check", "☑" if row.key in self.checked else "☐")
        self.update_buttons()

    def select_row(self):
        row = self.selected()
        pet = row.pet if row else None
        key = row.key if row else None
        self.name.configure(text=row.name if row else tr('Pet を選択'))
        self.badge.configure(text=tr(row.status) if row else tr('選択なし'),
                             fg=GREEN if row and row.status == "導入済み" else ACCENT)
        self.fields["ID"].configure(text=pet.id if pet else (row.installed[0].id if row else "—"))
        self.description.configure(state="normal")
        self.description.delete("1.0", "end")
        self.description.insert("1.0", (pet.description if pet else "") or "—")
        self.description.configure(state="disabled")
        original = f"{pet.image_format}  /  {SIZES[pet.version][0]} × {SIZES[pet.version][1]} px  /  Codex v{pet.version}" if pet and row.original else "—"
        self.fields["元画像"].configure(text=original)
        self.fields["変換後"].configure(text="PNG RGBA 32 bit  /  1536 × 2288 px  /  Wlaeg v3" if pet else "—")
        ids = [entry.id for entry in row.installed if not entry.built_in] if row else []
        previous = self.installed_id.get()
        self.installed_id.configure(values=ids, state="readonly" if ids else "disabled")
        self.installed_id.set(previous if previous in ids else next(iter(ids), ""))
        if self.preview_key != key:
            self.preview_key = key
            self.atlas = pet.open_image() if pet else None
            self.set_animation()
        self.update_destination()

    def chosen_entry(self):
        row = self.selected()
        return next((entry for entry in row.installed if entry.id == self.installed_id.get() and not entry.built_in), None) if row else None

    def update_destination(self):
        row = self.selected()
        entry = self.chosen_entry()
        directory = entry.path if entry else self.store.root
        if row and row.original and not entry:
            directory /= target_id(row.pet.id)
        self.destination.set(str(directory))
        self.result_label.configure(text=(tr('このツールで導入') if entry.source_id else tr('既存の導入')) if entry else "")
        self.update_buttons()

    def set_animation(self):
        if self.preview_timer:
            self.root.after_cancel(self.preview_timer)
            self.preview_timer = None
        self.preview_index = 0
        self.preview_images = []
        self.fallback_msg = ""
        _, row, self.interval = ACTIONS[max(0, self.action.current())]
        if self.atlas:
            frames, self.fallback_msg = preview_frames(self.atlas, row)
            self.preview_images = frames
        self.draw_stage()
        if len(self.preview_images) > 1:
            self.preview_timer = self.root.after(self.interval, self.advance_frame)

    def advance_frame(self):
        self.preview_index = (self.preview_index + 1) % len(self.preview_images)
        self.draw_frame()
        self.preview_timer = self.root.after(self.interval, self.advance_frame)

    def draw_stage(self, _=None):
        self.stage.delete("all")
        width, height = self.stage.winfo_width(), self.stage.winfo_height()
        x, y = width // 2, height // 2
        for radius in (83, 115, 147):
            self.stage.create_oval(x - radius, y - radius, x + radius, y + radius, outline="#252d42")
        self.stage.create_line(x - 25, height - 14, x + 25, height - 14, fill="#394664", width=2)
        self.stage_sprite = self.stage.create_image(x, y)
        self.draw_frame()

    def draw_frame(self):
        if self.preview_images:
            frame = self.preview_images[self.preview_index].copy()
            frame.thumbnail((300, max(1, self.stage.winfo_height() - 13)), Image.Resampling.NEAREST)
            self.stage_image = ImageTk.PhotoImage(frame)
            self.stage.itemconfigure(self.stage_sprite, image=self.stage_image)
            count = len(self.preview_images)
            self.frame_text.configure(text=self.fallback_msg or tr('フレーム {0} / {1}', self.preview_index + 1, count))
        else:
            self.stage_image = None
            self.stage.create_text(self.stage.winfo_width() // 2, self.stage.winfo_height() // 2,
                                   text=tr('Pet を選ぶとプレビューを表示します'), fill=MUTED, font=(FONT, 10))
            self.frame_text.configure(text="")

    def update_buttons(self):
        row = self.selected()
        entry = self.chosen_entry()
        self.language_picker.configure(state="disabled" if self.busy else "readonly")
        self.count.set(tr('{0} / {1} 件を表示  ·  {2} 件をチェック', len(self.visible), len(self.rows), len(self.checked)))
        for button, enabled in (
            (self.settings_button, True), (self.refresh_button, True), (self.folder_button, True), (self.zip_button, True),
            (self.batch_button, bool(self.checked)), (self.all_button, any(item.original for item in self.rows)),
            (self.install_button, row and row.original), (self.export_button, row and row.pet),
            (self.remove_button, entry and entry.source_id), (self.open_button, True), (self.sync_button, True),
        ):
            button.configure(state="normal" if enabled and not self.busy else "disabled")

    def protected_sources(self):
        roots = (self.preferences.codex_root(),) if self.preferences.codex_pets else ()
        return (*roots, *(row.pet.source.path for row in self.rows if row.original))

    def install_selected(self):
        row = self.selected()
        if row and row.original:
            self.start_batch([row.pet])

    def install_checked(self):
        self.start_batch([row.pet for row in self.rows if row.original and row.key in self.checked])

    def install_all(self):
        self.start_batch([row.pet for row in self.rows if row.original])

    def start_batch(self, pets):
        if not pets or self.busy:
            return
        self.batch = list(pets)
        self.batch_counts = {"導入": 0, "スキップ": 0, "取り消し": 0, "失敗": 0}
        self.batch_changes = {}
        self.next_pet()

    def next_pet(self):
        if self.batch:
            self.install_one(self.batch.pop(0))
            return
        summary = "  ·  ".join(tr('{0} {1} 件', tr(label), count) for label, count in self.batch_counts.items())
        self.sync_changes(self.batch_changes, summary)

    def install_one(self, pet, strategy="ask", approval=None):
        sources = self.protected_sources()

        def done(result):
            self.batch_counts["スキップ" if result.action == "skipped" else "導入"] += 1
            if result.action != "skipped":
                self.batch_changes[result.identifier] = True
            self.record_result(pet.name, result)
            self.next_pet()

        def failed(error):
            if isinstance(error, Conflict):
                choice = self.ask_conflict(pet, error)
                if choice:
                    self.install_one(pet, choice, error.signature)
                    return
                self.batch_counts["取り消し"] += 1
                self.report(tr('{0} の導入を取り消しました。', pet.name))
            else:
                self.batch_counts["失敗"] += 1
                self.report(tr('{0} の導入に失敗しました。', pet.name), str(error))
            self.next_pet()

        self.run_job(tr('{0} を変換・導入しています…', pet.name),
                     lambda: self.store.install(pet, strategy, approval, sources), done, failed)

    def ask_conflict(self, pet, error):
        window = tk.Toplevel(self.root, bg=PANEL)
        window.title(tr('Pet の ID が重複しています'))
        window.transient(self.root)
        window.resizable(False, False)
        frame = tk.Frame(window, bg=PANEL, padx=17, pady=16)
        frame.pack(fill="both", expand=True)
        self.label(frame, f"{pet.name}（{pet.id}）", size=12, bold=True).pack(anchor="w")
        message = tr('別の ID で保存するか、既存の Pet をバックアップして上書きできます。') if error.can_overwrite else tr('別の ID で保存できます。')
        self.label(frame, message, color=MUTED, wraplength=495, justify="left").pack(anchor="w", pady=(5, 4))
        self.label(frame, "\n".join(str(entry.path) for entry in error.entries), color=MUTED,
                   wraplength=495, justify="left", size=9).pack(anchor="w", pady=(0, 12))
        buttons = tk.Frame(frame, bg=PANEL)
        buttons.pack(fill="x")
        choice = []

        def choose(value):
            choice.append(value)
            window.destroy()

        self.button(buttons, "別の ID で保存", lambda: choose("copy"), primary=True).pack(side="left")
        if error.can_overwrite:
            self.button(buttons, "バックアップして上書き", lambda: choose("overwrite")).pack(side="left", padx=6)
        self.button(buttons, "キャンセル", window.destroy).pack(side="right", padx=(6, 0))
        window.bind("<Escape>", lambda _: window.destroy())
        window.grab_set()
        self.root.wait_window(window)
        return choice[0] if choice else None

    def record_result(self, name, result: Result):
        detail = str(result.path)
        if result.backup:
            detail += tr('\nバックアップ {0}', result.backup)
        self.report(tr('{0}（{1}）を{2}。', name, result.identifier, tr(OP_LABELS[result.action])), detail)

    def sync_changes(self, changes, summary):
        if not changes:
            self.reload_list(summary)
            return

        def done(health):
            suffix = tr('  ·  Wlaeg 版を再読み込みしました。') if health else tr('  ·  Wlaeg 版の次回起動時に反映されます。')
            self.reload_list(summary + suffix)

        def failed(error):
            self.report(tr('Wlaeg 版の再読み込みを確認できませんでした。'), str(error))
            self.reload_list(summary + tr('  ·  再読み込みの詳細は処理履歴を確認してください。'))

        self.run_job(tr('Wlaeg 版の一覧を更新しています…'), lambda: wlaeg.reload_pets(expected=changes), done, failed)

    def export_selected(self):
        row = self.selected()
        if not row or not row.pet:
            return
        pet = row.pet
        filename = filedialog.asksaveasfilename(parent=self.root, title=tr('Antigravity 用 ZIP を保存'),
                                               initialfile=f"{target_id(pet.id)}.zip", defaultextension=".zip",
                                               filetypes=[(tr('ZIP ファイル'), "*.zip")])
        if filename:
            destination = Path(filename)

            def export():
                self.store.protect_sources(destination, protected)
                export_zip(pet, destination)

            protected = self.protected_sources()
            self.run_job(tr('Antigravity 用 ZIP を作成しています…'), export,
                         lambda _: self.report(tr('ZIP を保存しました。'), str(destination)))

    def remove_selected(self):
        entry = self.chosen_entry()
        if not entry or not entry.source_id:
            return
        if not messagebox.askyesno(TITLE, tr('{0} を導入先から削除しますか？\nバックアップに移動します。', entry.id), parent=self.root):
            return
        sources = self.protected_sources()

        def done(result):
            self.record_result(entry.id, result)
            self.sync_changes({entry.id: False}, tr('{0} を削除しました。', entry.id))

        self.run_job(tr('Pet を削除しています…'), lambda: self.store.remove(entry.id, sources), done)

    def open_destination(self):
        destination = Path(self.destination.get())
        try:
            if not destination.is_dir():
                destination = self.store.root
                destination.mkdir(parents=True, exist_ok=True)
            os.startfile(destination)
        except OSError as error:
            self.report(tr('インストール先を開けませんでした。'), str(error))
            messagebox.showerror(TITLE, str(error), parent=self.root)

    def sync_overlay(self):
        self.run_job(tr('Antigravity Pet を再読み込みしています…'),
                     lambda: wlaeg.reload_pets(start_if_stopped=True, executable=self.overlay_exe),
                     lambda health: self.report(tr('Antigravity Pet を再読み込みしました（キャラクター {0} 件）。', len(health['availablePets']))))

    def translate_headings(self):
        for column, title in self.columns.items():
            self.tree.heading(column, text=tr(title))

    def save_preferences(self, preferences):
        try:
            preferences.save(self.config_path)
        except OSError as error:
            messagebox.showerror(TITLE, tr("設定を保存できませんでした。") + f"\n\n{error}", parent=self.root)
            return False
        self.preferences = preferences
        return True

    def switch_language(self, _=None):
        language = next(key for key, label in LANGUAGE_LABELS.items() if label == self.language_picker.get())
        if not self.save_preferences(replace(self.preferences, language=language)):
            self.language_picker.set(LANGUAGE_LABELS[self.language])
            return
        self.language = set_language(language)
        self.translated_widgets = [(widget, title) for widget, title in self.translated_widgets if widget.winfo_exists()]
        for widget, title in self.translated_widgets:
            widget.configure(text=tr(title))
        self.translate_headings()
        action = self.action.current()
        self.action.configure(values=[tr(item[0]) for item in ACTIONS])
        self.action.current(max(0, action))
        self.fill_list()
        self.set_animation()
        self.report(tr("表示言語を変更しました。"))

    def choose_locations(self):
        window = tk.Toplevel(self.root, bg=PANEL)
        window.title(tr("保存先の設定"))
        window.transient(self.root)
        window.resizable(False, False)
        frame = tk.Frame(window, bg=PANEL, padx=16, pady=14)
        frame.pack(fill="both", expand=True)
        self.label(frame, "空欄には自動検出先を使用します。", color=MUTED).grid(row=0, column=0, columnspan=3, sticky="w")
        fields = {}
        locations = (
            ("codex_pets", tr('Codex Pets フォルダ'), str(codex_roots()[0])),
            ("antigravity_exe", tr('Wlaeg 版の実行ファイル'), str(self.overlay_exe or "")),
            ("antigravity_pets", tr('Wlaeg 版のカスタム Pet フォルダ'), str(InstallStore().root)),
        )

        def browse(key, label):
            if key == "antigravity_exe":
                path = filedialog.askopenfilename(parent=window, title=tr(label),
                                                  filetypes=[(tr("実行ファイル"), "*.exe")])
            else:
                path = filedialog.askdirectory(parent=window, title=tr(label))
            if path:
                fields[key].set(path)

        for row, (key, label, detected) in enumerate(locations, start=1):
            self.label(frame, label).grid(row=row * 2 - 1, column=0, columnspan=3, sticky="w", pady=(9, 0))
            fields[key] = tk.StringVar(value=getattr(self.preferences, key))
            ttk.Entry(frame, textvariable=fields[key], width=65).grid(row=row * 2, column=0, sticky="ew")
            self.button(frame, "参照", lambda k=key, title=label: browse(k, title)).grid(row=row * 2, column=1, padx=(5, 0))
            self.button(frame, "自動", lambda k=key: fields[k].set("")).grid(row=row * 2, column=2, padx=(5, 0))
            if detected:
                self.tooltip(frame.grid_slaves(row=row * 2, column=0)[0], detected)

        def save():
            values = {}
            for key, var in fields.items():
                value = var.get().strip()
                if value:
                    path = Path(os.path.expandvars(value)).expanduser()
                    if (not path.is_absolute() or
                        (key == "antigravity_exe" and (not path.is_file() or path.suffix.lower() != ".exe")) or
                        (key == "codex_pets" and not path.is_dir()) or
                        (key == "antigravity_pets" and path.exists() and not path.is_dir())):
                        messagebox.showerror(TITLE, tr("有効な場所を指定してください。") + f"\n\n{path}", parent=window)
                        return
                    value = str(path)
                values[key] = value
            if self.save_preferences(replace(self.preferences, **values)):
                window.destroy()
                self.reload_list()

        controls = tk.Frame(frame, bg=PANEL)
        controls.grid(row=7, column=0, columnspan=3, sticky="e", pady=(12, 0))
        self.button(controls, "キャンセル", window.destroy).pack(side="left", padx=(0, 6))
        self.button(controls, "保存", save, primary=True).pack(side="left")
        window.bind("<Escape>", lambda _: window.destroy())
        window.grab_set()

    def close(self):
        if self.busy:
            self.root.bell()
            return
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.drop.close()
        self.root.destroy()
