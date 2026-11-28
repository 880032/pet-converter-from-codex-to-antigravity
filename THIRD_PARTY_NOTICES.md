# Third-party notices

The converter source and its original icon are available under the MIT license in [LICENSE](LICENSE). Each bundled dependency retains its own license. The portable ZIP includes the license texts under `licenses/`.

| Component | Use | License |
| --- | --- | --- |
| [CPython](https://github.com/python/cpython/blob/v3.13.18/LICENSE) | Windows runtime, standard library and Tkinter bindings | Python Software Foundation License and the additional notices in the Python distribution |
| [Tcl/Tk](https://www.tcl-lang.org/software/tcltk/license.html) | GUI toolkit distributed with CPython | Tcl/Tk permissive license |
| [Pillow](https://github.com/python-pillow/Pillow/blob/13.0.0/LICENSE) | Image decoding, conversion and preview | MIT-CMU. The wheel's license texts and embedded library notices apply to the bundled codecs. |
| [PyInstaller](https://pyinstaller.org/en/stable/license.html) | Portable executable bootloader | GPL-2.0-or-later with the PyInstaller bootloader exception, and the accompanying third-party notices |
| Microsoft Visual C++ Runtime | Windows DLLs supplied with the Python distribution | Microsoft terms for the redistributable runtime. See the Python distribution notices. |

The build uses the pinned Windows distribution from [Python Build Standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261124). The build tool versions are recorded in [requirements-build.txt](requirements-build.txt).

The screenshot uses an original demonstration pet created for this project. The releases do not include Codex community pets, Wlaeg-bundled pets, or either upstream application. Imported pet credits and license files remain part of their respective pet packs.
