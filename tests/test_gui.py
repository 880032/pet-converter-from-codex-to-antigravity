"""Exercise the actual Tk widgets and Win32 drop handler with temporary packs."""

import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile

from pet_converter.gui import App
from pet_converter.i18n import tr
from pet_converter.install import InstallStore
from pet_converter.preferences import Preferences

from test_converter import write_pet


def send_file_drop(window, path):
    kernel = ct.windll.kernel32
    user = ct.windll.user32
    kernel.GlobalAlloc.argtypes = (wt.UINT, ct.c_size_t)
    kernel.GlobalAlloc.restype = wt.HGLOBAL
    kernel.GlobalLock.argtypes = (wt.HGLOBAL,)
    kernel.GlobalLock.restype = ct.c_void_p
    kernel.GlobalUnlock.argtypes = (wt.HGLOBAL,)
    user.SendMessageW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    user.SendMessageW.restype = ct.c_ssize_t
    data = struct.pack("<IiiII", 20, 0, 0, 0, 1) + (str(path) + "\0\0").encode("utf-16le")
    handle = kernel.GlobalAlloc(0x42, len(data))
    if not handle:
        raise OSError("GlobalAlloc failed")
    pointer = kernel.GlobalLock(handle)
    if not pointer:
        raise OSError("GlobalLock failed")
    ct.memmove(pointer, data, len(data))
    kernel.GlobalUnlock(handle)
    # The app's DragFinish frees the transferred handle.
    user.SendMessageW(window, 0x0233, handle, 0)


@skipUnless(os.environ.get("VERIFY_WINDOWS_GUI") == "1", "Windows GUI の検証は環境変数で有効化")
class GuiTests(TestCase):
    def wait_for(self, root, check):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            root.update()
            if check():
                return
            time.sleep(0.02)
        self.fail("GUI の処理が完了しませんでした。")

    def test_drop_search_preview_batch_export_and_remove(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            profile = directory / "profile"
            codex_home = directory / "codex-home"
            first = codex_home / "pets" / "one"
            second = directory / "unzipped"
            write_pet(first, identifier="one")
            write_pet(second, identifier="two", version=2)
            archive = directory / "入力の ZIP.zip"
            with ZipFile(archive, "w") as zip_file:
                for file in second.rglob("*"):
                    if file.is_file():
                        zip_file.write(file, "test/" + file.relative_to(second).as_posix())
            store = InstallStore(profile / "wlaeg" / "pets", directory / "built-in")
            root = tk.Tk()
            try:
                with patch.dict(os.environ, {"CODEX_HOME": str(codex_home), "USERPROFILE": str(profile)}), \
                     patch("pet_converter.gui.wlaeg.reload_pets", return_value=None):
                    settings = directory / "settings.json"
                    Preferences(language="en", codex_pets=str(codex_home / "pets")).save(settings)
                    app = App(root, store=store, config_path=settings)
                    self.wait_for(root, lambda: not app.busy and len(app.rows) == 1)
                    self.assertEqual(app.tree.heading("#0", "text"), "Character")
                    app.language_picker.set("日本語")
                    app.language_picker.event_generate("<<ComboboxSelected>>")
                    self.wait_for(root, lambda: app.language == "ja")
                    self.assertEqual(app.tree.heading("#0", "text"), "キャラクター")
                    self.assertEqual(app.export_button.cget("text"), "Antigravity 用 ZIP を保存")
                    self.assertEqual(Preferences.load(settings).language, "ja")
                    app.language_picker.set("English")
                    app.language_picker.event_generate("<<ComboboxSelected>>")
                    self.wait_for(root, lambda: app.language == "en")
                    self.assertEqual(app.export_button.cget("text"), "Export Wlaeg ZIP")
                    self.assertEqual(tr("Pet の ID が重複しています"), "Pet ID already exists")
                    self.assertEqual(Preferences.load(settings).language, "en")

                    send_file_drop(app.drop.handles[-1], archive)
                    self.wait_for(root, lambda: not app.busy and len(app.rows) == 2)
                    self.assertEqual(app.rows[1].pet.source.member, "test/pet.json")
                    app.search.set("two")
                    self.assertEqual(len(app.visible), 1)
                    app.action.current(10)
                    app.action.event_generate("<<ComboboxSelected>>")
                    self.wait_for(root, lambda: len(app.preview_images) == 16)
                    app.search.set("")

                    for item in app.tree.get_children():
                        app.tree.focus(item)
                        app.toggle_space(None)
                    self.assertEqual(len(app.checked), 2)
                    app.batch_button.invoke()
                    self.wait_for(root, lambda: not app.busy and all(row.matching for row in app.rows))
                    self.assertEqual(app.batch_counts, {"導入": 2, "スキップ": 0, "取り消し": 0, "失敗": 0})
                    app.all_button.invoke()
                    self.wait_for(root, lambda: not app.busy and app.batch_counts["スキップ"] == 2)

                    first_item = next(item for item, row in app.visible.items() if row.pet.id == "one")
                    app.tree.selection_set(first_item)
                    app.select_row()
                    export = directory / "export.zip"
                    with patch("pet_converter.gui.filedialog.asksaveasfilename", return_value=str(export)):
                        app.export_button.invoke()
                        self.wait_for(root, lambda: not app.busy and export.is_file())
                    with ZipFile(export) as exported:
                        self.assertIn("one/spritesheet.png", exported.namelist())

                    with patch("pet_converter.gui.messagebox.askyesno", return_value=True):
                        app.remove_button.invoke()
                        self.wait_for(root, lambda: not app.busy and not (store.root / "one").exists())
                    self.assertTrue(any(store.backups.glob("one-removed-*")))
                    self.assertTrue((store.root / "two" / "pet.json").is_file())
            finally:
                if "app" in locals():
                    app.worker.shutdown(wait=True)
                    app.drop.close()
                root.destroy()
