"""Entry point for the console-free bundled Windows runtime."""

import ctypes
from pathlib import Path
import sys
import traceback

from pet_converter.i18n import TITLE, set_language, tr
from pet_converter.preferences import Preferences, settings_file

sys.dont_write_bytecode = True


def main():
    from pet_converter.windows import dpi_aware
    dpi_aware()

    import tkinter as tk
    from pet_converter.gui import App

    root = tk.Tk()
    app = App(root, paths=[Path(path) for path in sys.argv[1:]])
    root.mainloop()
    return app


if __name__ == "__main__":
    set_language(Preferences.load(settings_file()).language)
    try:
        main()
    except Exception as error:
        if sys.stderr is not None:
            traceback.print_exc()
        ctypes.windll.user32.MessageBoxW(
            None, tr('アプリケーションを起動できませんでした。\n\n{0}', error), TITLE, 0x10
        )
        raise SystemExit(1)
