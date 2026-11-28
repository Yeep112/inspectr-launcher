# -*- coding: utf-8 -*-
"""Inspectr launcher v1.3.0

Started by Inspectr.exe (pythonw.exe, no console). Runs plottr-inspectr and:
  * shows the Inspectr icon / name in the taskbar (pinning pins Inspectr.exe)
  * reports startup errors (e.g. a missing package) in a message box
  * reports errors while running (e.g. a .db that cannot be opened)
  * writes everything to %LOCALAPPDATA%\\Inspectr\\inspectr_error.log

Unofficial launcher, not affiliated with plottr.
https://github.com/Yeep112/inspectr-launcher  (MIT License)
"""
import datetime
import logging
import os
import sys
import threading
import traceback

VERSION = "1.3.0"
APP_ID = "Yeep.Inspectr"           # same as Inspectr.exe / Start-menu shortcut
HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "inspectr.ico")
EXE = os.environ.get("INSPECTR_EXE") or os.path.join(HERE, "Inspectr.exe")
DEBUG = bool(os.environ.get("INSPECTR_DEBUG"))
LOG_NAME = "inspectr_error.log"
MAX_LOG_BYTES = 1_000_000
MAX_POPUPS = 3                      # runtime error pop-ups per session

# import name -> pip package name, where they differ
PIP_NAMES = {
    "yaml": "pyyaml", "win32api": "pywin32", "win32com": "pywin32", "PIL": "pillow",
    "sklearn": "scikit-learn", "cv2": "opencv-python", "serial": "pyserial",
}

_popups_shown = 0


# ------------------------------------------------------------------ helpers
def log_dir():
    candidates = [os.environ.get("INSPECTR_DATA_DIR"),
                  os.path.join(os.environ.get("LOCALAPPDATA", ""), "Inspectr"),
                  HERE, os.environ.get("TEMP")]
    for path in candidates:
        if not path:
            continue
        try:
            os.makedirs(path, exist_ok=True)
            return path
        except OSError:
            continue
    return HERE


LOG_PATH = os.path.join(log_dir(), LOG_NAME)


def console_python():
    """python.exe of this environment (we usually run as pythonw.exe)."""
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":
        candidate = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(candidate):
            return candidate
    return exe


def show_message(text, title="Inspectr"):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10 | 0x10000)  # error, foreground
    except Exception:
        pass


def write_log(text):
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > MAX_LOG_BYTES:
            os.replace(LOG_PATH, LOG_PATH + ".old")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(text)
        return LOG_PATH
    except OSError:
        return None


def versions():
    parts = [f"Inspectr {VERSION}", f"Python {sys.version.split()[0]}"]
    for name in ("plottr", "qcodes"):
        module = sys.modules.get(name)
        if module is not None:
            parts.append(f"{name} {getattr(module, '__version__', '?')}")
    return ", ".join(parts)


def log_exception(kind, exc_type, exc, tb):
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    path = write_log(f"\n===== {stamp}  {kind} =====\n{versions()}\n"
                     f"python : {sys.executable}\nargs   : {sys.argv[1:]}\n{text}")
    if sys.stderr is not None:
        print(text, file=sys.stderr)
    return path


def missing_package_hint(exc):
    module = (exc.name or "").split(".")[0]
    package = PIP_NAMES.get(module, module)
    python = console_python()
    return (f"這個環境缺少套件：{module}\n\n"
            f"環境：{sys.prefix}\n\n"
            f"請打開「命令提示字元」或 Anaconda Prompt，輸入：\n"
            f"    \"{python}\" -m pip install {package}\n\n"
            f"裝好後再開一次 Inspectr。\n"
            f"（建議再輸入 \"{python}\" -m pip check 檢查其他缺少的套件）")


# ------------------------------------------------------- error reporting
def report_startup_error(exc):
    path = log_exception("startup error", type(exc), exc, exc.__traceback__)
    if isinstance(exc, ModuleNotFoundError) and exc.name:
        message = missing_package_hint(exc)
    else:
        message = f"Inspectr 啟動失敗：\n\n{type(exc).__name__}: {exc}"
    if path:
        message += f"\n\n完整錯誤記錄在：\n{path}"
    show_message(message)


def report_runtime_error(exc_type, exc, tb, where="runtime error"):
    global _popups_shown
    path = log_exception(where, exc_type, exc, tb)
    if _popups_shown >= MAX_POPUPS:
        return
    _popups_shown += 1
    if isinstance(exc, ModuleNotFoundError) and exc.name:
        message = missing_package_hint(exc)
    else:
        message = (f"Inspectr 執行時發生錯誤：\n\n{exc_type.__name__}: {exc}\n\n"
                   f"常見原因：\n"
                   f"• .db 檔是用較新版的 qcodes 建立的 → 更新這台電腦的 qcodes\n"
                   f"• 檔案正被其他程式使用，或還在同步中")
    if path:
        message += f"\n\n完整錯誤記錄在：\n{path}"
    show_message(message)


def install_error_hooks():
    """Errors inside Qt callbacks / threads would otherwise vanish under pythonw."""
    def excepthook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        report_runtime_error(exc_type, exc, tb)

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        report_runtime_error(args.exc_type, args.exc_value, args.exc_traceback,
                             f"error in thread {getattr(args.thread, 'name', '?')}")

    sys.excepthook = excepthook
    threading.excepthook = thread_hook

    class LogFileHandler(logging.Handler):      # plottr logs load errors instead of raising
        def emit(self, record):
            try:
                stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                write_log(f"\n===== {stamp}  log {record.levelname} ({record.name}) =====\n"
                          f"{self.format(record)}\n")
            except Exception:
                pass

    handler = LogFileHandler(level=logging.ERROR)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logging.getLogger().addHandler(handler)


# ------------------------------------------------------ taskbar identity
def set_app_identity():
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def tag_window(hwnd):
    """Tell the taskbar this window belongs to Inspectr: pinning it pins
    Inspectr.exe with the Inspectr icon instead of pythonw.exe."""
    import ctypes
    import uuid
    from ctypes import POINTER, Structure, byref, c_ubyte, c_uint32, c_ulong, c_ushort, c_void_p, wintypes

    class GUID(Structure):
        _fields_ = [("Data1", c_uint32), ("Data2", c_ushort), ("Data3", c_ushort),
                    ("Data4", c_ubyte * 8)]

    class PROPERTYKEY(Structure):
        _fields_ = [("fmtid", GUID), ("pid", c_uint32)]

    class PROPVARIANT(Structure):        # VT_LPWSTR only; 24 bytes on x64
        _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort),
                    ("pwszVal", c_void_p), ("pad", c_void_p)]

    def make_guid(text):
        return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)

    appmodel = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"
    values = []
    if os.path.exists(EXE):
        values += [(2, f'"{EXE}"'),          # RelaunchCommand
                   (3, f"{EXE},0"),          # RelaunchIconResource
                   (4, "Inspectr")]          # RelaunchDisplayNameResource
    values.append((5, APP_ID))               # AppUserModel ID last

    store = c_void_p()
    hr = ctypes.windll.shell32.SHGetPropertyStoreForWindow(
        wintypes.HWND(hwnd), byref(make_guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")),
        byref(store))
    if hr != 0 or not store:
        return
    vtable = ctypes.cast(ctypes.cast(store, POINTER(c_void_p))[0], POINTER(c_void_p))
    set_value = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, POINTER(PROPERTYKEY),
                                   POINTER(PROPVARIANT))(vtable[6])
    commit = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p)(vtable[7])
    release = ctypes.WINFUNCTYPE(c_ulong, c_void_p)(vtable[2])
    try:
        for pid, text in values:
            buffer = ctypes.create_unicode_buffer(text)
            value = PROPVARIANT(vt=31, pwszVal=ctypes.cast(buffer, c_void_p))  # VT_LPWSTR
            set_value(store, byref(PROPERTYKEY(make_guid(appmodel), pid)), byref(value))
        commit(store)
    finally:
        release(store)


def use_inspectr_identity():
    """plottr creates its QApplication inside main(); hook it to set the window
    icon and tag every top-level window for the taskbar."""
    try:
        from plottr import QtCore, QtGui, QtWidgets
        original = QtWidgets.QApplication
        show_event = getattr(QtCore.QEvent, "Show", None) or QtCore.QEvent.Type.Show

        class WindowTagger(QtCore.QObject):
            def __init__(self):
                super().__init__()
                self.done = set()

            def eventFilter(self, obj, event):
                try:
                    if (event.type() == show_event and isinstance(obj, QtWidgets.QWidget)
                            and obj.isWindow()):
                        hwnd = int(obj.winId())
                        if hwnd not in self.done:
                            self.done.add(hwnd)
                            tag_window(hwnd)
                except Exception:
                    pass
                return False

        class InspectrApplication(original):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                try:
                    if os.path.exists(ICON):
                        self.setWindowIcon(QtGui.QIcon(ICON))
                    self.setApplicationName("Inspectr")
                    self._inspectr_tagger = WindowTagger()
                    self.installEventFilter(self._inspectr_tagger)
                except Exception:
                    pass

        QtWidgets.QApplication = InspectrApplication
    except Exception:
        pass


# --------------------------------------------------------------------- main
def main():
    sys.argv[0] = "plottr-inspectr"
    set_app_identity()
    try:
        from plottr.apps.inspectr import script
        use_inspectr_identity()
        install_error_hooks()
        script()
    except SystemExit:
        raise
    except KeyboardInterrupt:
        raise
    except BaseException as exc:      # noqa: BLE001 - every startup error must be reported
        report_startup_error(exc)
        return 1
    return 0


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    finally:
        if DEBUG:
            try:
                input("\n[Inspectr] 按 Enter 關閉這個視窗 ...")
            except Exception:
                pass
    sys.exit(code)
