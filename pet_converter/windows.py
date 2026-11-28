"""Small Win32 features for the Tk window."""

import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path

from .i18n import tr

user32 = ct.WinDLL("user32", use_last_error=True)
shell32 = ct.WinDLL("shell32", use_last_error=True)
comctl32 = ct.WinDLL("comctl32", use_last_error=True)
user32.GetParent.argtypes = (wt.HWND,)
user32.GetParent.restype = wt.HWND
UINT_PTR = ct.c_size_t
LRESULT = ct.c_ssize_t
SUBCLASSPROC = ct.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, UINT_PTR, UINT_PTR)
comctl32.SetWindowSubclass.argtypes = (wt.HWND, SUBCLASSPROC, UINT_PTR, UINT_PTR)
comctl32.SetWindowSubclass.restype = wt.BOOL
comctl32.RemoveWindowSubclass.argtypes = (wt.HWND, SUBCLASSPROC, UINT_PTR)
comctl32.RemoveWindowSubclass.restype = wt.BOOL
comctl32.DefSubclassProc.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
comctl32.DefSubclassProc.restype = LRESULT
shell32.DragAcceptFiles.argtypes = (wt.HWND, wt.BOOL)
shell32.DragAcceptFiles.restype = None
shell32.DragQueryFileW.argtypes = (wt.HANDLE, wt.UINT, wt.LPWSTR, wt.UINT)
shell32.DragQueryFileW.restype = wt.UINT
shell32.DragFinish.argtypes = (wt.HANDLE,)
shell32.DragFinish.restype = None


def dpi_aware():
    user32.SetProcessDPIAware()


def dark_caption(root):
    hwnd = user32.GetParent(root.winfo_id())
    dark = wt.BOOL(True)
    dwm = ct.WinDLL("dwmapi")
    dwm.DwmSetWindowAttribute.argtypes = (wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD)
    dwm.DwmSetWindowAttribute(hwnd, 20, ct.byref(dark), ct.sizeof(dark))


class FileDrop:
    def __init__(self, root, callback):
        self.root = root
        self.callback = callback
        self.proc = SUBCLASSPROC(self.dispatch)
        self.handles = []
        self.register(root)
        self.register_handle(user32.GetParent(root.winfo_id()))
        if not self.handles:
            raise OSError(tr('Windows のドラッグ＆ドロップを登録できませんでした。'))

    def register(self, widget):
        self.register_handle(widget.winfo_id())
        for child in widget.winfo_children():
            self.register(child)

    def register_handle(self, handle):
        if handle and handle not in self.handles and comctl32.SetWindowSubclass(handle, self.proc, 1, 0):
            self.handles.append(handle)
            shell32.DragAcceptFiles(handle, True)

    def dispatch(self, hwnd, message, wparam, lparam, subclass, data):
        if message == 0x0233:  # WM_DROPFILES
            paths = []
            try:
                count = shell32.DragQueryFileW(wparam, 0xFFFFFFFF, None, 0)
                for index in range(count):
                    length = shell32.DragQueryFileW(wparam, index, None, 0)
                    buffer = ct.create_unicode_buffer(length + 1)
                    shell32.DragQueryFileW(wparam, index, buffer, len(buffer))
                    paths.append(Path(buffer.value))
                if paths:
                    self.root.after_idle(self.callback, paths)
            finally:
                shell32.DragFinish(wparam)
            return 0
        if message == 0x0082:  # WM_NCDESTROY
            comctl32.RemoveWindowSubclass(hwnd, self.proc, 1)
            if hwnd in self.handles:
                self.handles.remove(hwnd)
        return comctl32.DefSubclassProc(hwnd, message, wparam, lparam)

    def close(self):
        for handle in self.handles:
            shell32.DragAcceptFiles(handle, False)
            comctl32.RemoveWindowSubclass(handle, self.proc, 1)
        self.handles.clear()


def process_image(window):
    if not isinstance(window, int) or not window:
        return None
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    user32.GetWindowThreadProcessId.argtypes = (wt.HWND, ct.POINTER(wt.DWORD))
    kernel.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
    kernel.OpenProcess.restype = wt.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD))
    kernel.CloseHandle.argtypes = (wt.HANDLE,)
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(window, ct.byref(pid))
    handle = kernel.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return None
    try:
        buffer = ct.create_unicode_buffer(32768)
        size = wt.DWORD(len(buffer))
        if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ct.byref(size)):
            return Path(buffer.value)
        return None
    finally:
        kernel.CloseHandle(handle)
