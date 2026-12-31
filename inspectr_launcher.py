# -*- coding: utf-8 -*-
"""Inspectr launcher v1.7.0  (Windows + macOS)

Started by Inspectr.exe (Windows, pythonw.exe) or by Inspectr.app (macOS).
Runs plottr-inspectr and:
  * shows the Inspectr icon / name in the taskbar (pinning pins Inspectr.exe)
  * offers to pip-install missing packages (plottr, pyvisa, ...) with one click
  * offers to install the Qt package plottr needs (pip installs plottr without one)
  * reports errors while running (e.g. a .db that cannot be opened)
  * checks GitHub for a new release and updates itself (auto / ask / off)
  * settings window: environment, packages, updates, .db file association

Log: %LOCALAPPDATA%\\Inspectr\\inspectr_error.log  (macOS: ~/Library/Application Support/Inspectr)
Unofficial launcher, not affiliated with plottr.
https://github.com/Yeep112/inspectr-launcher  (MIT License)
"""
import atexit
import configparser
import datetime
import importlib
import importlib.util
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
import zipfile

VERSION = "1.7.0"
REPO = "Yeep112/inspectr-launcher"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
APP_ID = "Yeep.Inspectr"            # same as Inspectr.exe / Start-menu shortcut
DB_PROGID = "Yeep.Inspectr.db"      # file association
IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
PLATFORM_TAG = "macos" if IS_MAC else "windows"     # release asset: Inspectr-<tag>.zip
APP_TITLE = "Inspectr"
LAUNCHER_FILE = "inspectr_launcher.py"
HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "inspectr.ico")
# Windows: Inspectr.exe next to this file; macOS: Inspectr.app/Contents/MacOS/Inspectr
EXE = os.environ.get("INSPECTR_EXE") or os.path.join(HERE, "Inspectr.exe")
DEBUG = bool(os.environ.get("INSPECTR_DEBUG"))
LOG_NAME = "inspectr_error.log"
MAX_LOG_BYTES = 1_000_000
MAX_POPUPS = 3                      # runtime error pop-ups per session
MAX_PIP_ROUNDS = 5                  # automatic install-and-restart rounds
MAX_DOWNLOAD_BYTES = 50_000_000

# import name -> pip package name, where they differ
PIP_NAMES = {
    "yaml": "pyyaml", "win32api": "pywin32", "win32com": "pywin32", "PIL": "pillow",
    "sklearn": "scikit-learn", "cv2": "opencv-python", "serial": "pyserial",
}
CHECKED_PACKAGES = ["plottr", "qcodes", "pyvisa"]
UPDATE_MODES = [("auto", "自動下載並安裝（建議）"),
                ("ask", "有新版時先詢問"),
                ("off", "不自動檢查")]

_popups_shown = 0


# ================================================================ basics
def data_dir():
    if IS_MAC:
        default = os.path.expanduser("~/Library/Application Support/Inspectr")
    else:
        default = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Inspectr")
    for path in (os.environ.get("INSPECTR_DATA_DIR"), default, HERE, tempfile.gettempdir()):
        if not path:
            continue
        try:
            os.makedirs(path, exist_ok=True)
            return path
        except OSError:
            continue
    return HERE


DATA_DIR = data_dir()
LOG_PATH = os.path.join(DATA_DIR, LOG_NAME)
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.ini")


def console_python():
    """python(.exe) of this environment (Windows: we usually run as pythonw.exe;
    macOS: we run through a link inside the .app, so name the real one)."""
    if IS_MAC:
        candidate = os.path.join(sys.prefix, "bin", "python")
        return candidate if os.path.exists(candidate) else sys.executable
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":
        candidate = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(candidate):
            return candidate
    return exe


# Native message boxes without Qt (Windows: MessageBoxW, macOS: osascript)
# return IDYES=6, IDNO=7, IDCANCEL=2 like Windows
MB_ERROR, MB_QUESTION, MB_INFO = 0x10, 0x20, 0x40
MB_YESNO, MB_YESNOCANCEL = 0x04, 0x03
IDYES, IDNO, IDCANCEL = 6, 7, 2


def mac_dialog(text, buttons, default, cancel=None, icon="note"):
    """AppleScript dialog; returns the clicked button text, or None if cancelled.
    The text is passed as an argument, so it never needs escaping."""
    names = ", ".join(f'"{b}"' for b in buttons)
    line = (f'display dialog (item 1 of argv) with title "{APP_TITLE}" buttons {{{names}}} '
            f'default button "{default}"')
    if cancel:
        line += f' cancel button "{cancel}"'
    line += f" with icon {icon}"
    args = ["/usr/bin/osascript", "-e", "on run argv", "-e", "activate", "-e", line,
            "-e", "return button returned of result", "-e", "end run", text]
    try:
        result = subprocess.run(args, capture_output=True, text=True)
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def mac_notify(text):
    try:
        subprocess.run(["/usr/bin/osascript", "-e", "on run argv", "-e",
                        f'display notification (item 1 of argv) with title "{APP_TITLE}"',
                        "-e", "end run", text], capture_output=True)
    except OSError:
        pass


def message_box(text, flags):
    if IS_MAC:
        if flags & MB_YESNOCANCEL == MB_YESNOCANCEL:
            answer = mac_dialog(text, ["取消", "否", "是"], "是", cancel="取消")
            return {"是": IDYES, "否": IDNO}.get(answer, IDCANCEL)
        if flags & MB_YESNO:
            return IDYES if mac_dialog(text, ["否", "是"], "是") == "是" else IDNO
        mac_dialog(text, ["好"], "好", icon="stop" if flags & MB_ERROR else "note")
        return None
    try:
        import ctypes
        return ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE,
                                                flags | 0x10000 | 0x40000)  # foreground, topmost
    except Exception:
        return None


def show_message(text):
    message_box(text, MB_ERROR)


def show_info(text):
    message_box(text, MB_INFO)


def ask_yes_no(text):
    return message_box(text, MB_QUESTION | MB_YESNO) == IDYES


def ask_yes_no_cancel(text):
    return message_box(text, MB_QUESTION | MB_YESNOCANCEL)


# ================================================================ settings
# settings.ini is shared with Inspectr.exe (Windows: Win32 profile API, UTF-16 LE + BOM)
# and with the Inspectr.app launcher script (macOS: UTF-8). key=value without spaces.
def _new_config():
    config = configparser.ConfigParser(interpolation=None)
    config.optionxform = str
    return config


def _read_config():
    config = _new_config()
    try:
        with open(SETTINGS_PATH, "rb") as f:
            raw = f.read()
    except OSError:
        raw = b""
    if raw:
        encodings = ["utf-16"] if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ["utf-8-sig"]
        if IS_WINDOWS:
            encodings.append("mbcs")
        for encoding in encodings:
            try:
                config.read_string(raw.decode(encoding))
                break
            except (UnicodeError, LookupError, configparser.Error):
                config = _new_config()
    if not config.has_section("Inspectr"):
        config.add_section("Inspectr")
    return config


def read_settings():
    return dict(_read_config()["Inspectr"])


def write_setting(key, value):
    config = _read_config()
    config["Inspectr"][key] = str(value)
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-16" if IS_WINDOWS else "utf-8") as f:
            config.write(f, space_around_delimiters=False)
    except OSError:
        pass


# ================================================================ logging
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
    for name in ("plottr", "qcodes", "matplotlib"):
        module = sys.modules.get(name)
        if module is not None:
            parts.append(f"{name} {getattr(module, '__version__', '?')}")
    return ", ".join(parts)


# The same error is written in full only once per run; repeats are counted (v1.6.1).
# plottr re-logs the same failure every time a plot refreshes: 155 copies filled the measurement PC's log.
REPEAT_NOTES = (2, 10, 100, 1000)    # one short line when a repeat reaches these counts
_log_seen = {}                       # (kind, text) -> {"count", "first", "last", "noted"}
_log_lock = threading.Lock()


def log_text(kind, text):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    key = (kind, text)
    with _log_lock:
        seen = _log_seen.get(key)
        if seen is None:
            _log_seen[key] = {"count": 1, "first": stamp, "last": stamp, "noted": 1}
        else:
            seen["count"] += 1
            seen["last"] = stamp
            if seen["count"] not in REPEAT_NOTES:
                return LOG_PATH
            seen["noted"] = seen["count"]
            return write_log(f"\n===== {stamp}  同樣的錯誤第 {seen['count']} 次（{kind}；"
                             f"完整內容見 {seen['first']} 那筆）=====\n")
    return write_log(f"\n===== {stamp}  {kind} =====\n{versions()}\n"
                     f"python : {sys.executable}\nargs   : {sys.argv[1:]}\n{text}\n")


def log_repeat_summary():
    """At exit: how often each repeated error happened this run (if not already written)."""
    with _log_lock:
        lines = [f"  {v['count']} 次  {kind}（{v['first']} ～ {v['last']}）"
                 for (kind, _), v in _log_seen.items() if v["count"] > 1 and v["noted"] != v["count"]]
        for v in _log_seen.values():
            v["noted"] = v["count"]
    if lines:
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        write_log(f"\n===== {stamp}  這次開啟重複出現的錯誤 =====\n" + "\n".join(lines) + "\n")


atexit.register(log_repeat_summary)


def log_exception(kind, exc_type, exc, tb):
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    if sys.stderr is not None:
        print(text, file=sys.stderr)
    return log_text(kind, text)


# ================================================================ packages
def module_available(name):
    importlib.invalidate_caches()
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def package_version(name):
    try:
        from importlib import metadata
        return metadata.version(name)
    except Exception:
        return None


def package_status():
    return [(name, module_available(name), package_version(name)) for name in CHECKED_PACKAGES]


PIP_LOG_PATH = os.path.join(DATA_DIR, "pip_install.log")


def pip_install(packages):
    """Windows: pip in a visible console window (progress + errors).
    macOS: pip in the background with a notification; output goes to pip_install.log."""
    python = console_python()
    try:
        if IS_WINDOWS:
            inner = (f'"{python}" -m pip install {" ".join(packages)} || '
                     f'(echo. & echo Install failed - see the messages above. & pause)')
            subprocess.run(f'cmd.exe /c "{inner}"', creationflags=0x10)  # CREATE_NEW_CONSOLE
        else:
            if IS_MAC:
                mac_notify(f"正在安裝 {', '.join(packages)}，完成後會通知你（約 1～3 分鐘）")
            with open(PIP_LOG_PATH, "a", encoding="utf-8") as log:
                log.write(f"\n===== {datetime.datetime.now():%Y-%m-%d %H:%M:%S}  pip install "
                          f"{' '.join(packages)} =====\n")
                log.flush()
                result = subprocess.run([python, "-m", "pip", "install", *packages],
                                        stdout=log, stderr=subprocess.STDOUT)
            if result.returncode != 0:
                show_message(f"安裝失敗，詳細訊息在：\n{PIP_LOG_PATH}")
    except OSError as exc:
        log_text("pip install failed to start", repr(exc))
        return False
    importlib.invalidate_caches()
    return True


def app_bundle_path():
    """macOS: path of Inspectr.app (None when not running from an app bundle)."""
    marker = ".app" + os.sep + "Contents" + os.sep
    for path in (EXE, os.path.abspath(__file__)):
        path = os.path.abspath(path)
        index = path.find(marker)
        if index >= 0:
            return path[:index + 4]
    return None


def relaunch():
    """Start this launcher again with the same arguments (after installing packages)."""
    bundle = app_bundle_path() if IS_MAC else None
    if bundle:
        subprocess.Popen(["/usr/bin/open", "-n", bundle, "--args", *sys.argv[1:]])
        return
    args = [sys.executable, os.path.abspath(__file__)] + sys.argv[1:]
    subprocess.Popen(args, cwd=HERE)


def manual_install_hint(module, package):
    python = console_python()
    return (f"這個環境缺少套件：{module}\n\n"
            f"環境：{sys.prefix}\n\n"
            f"可以打開「命令提示字元」，輸入：\n"
            f"    \"{python}\" -m pip install {package}\n\n"
            f"裝好後再開一次 Inspectr。")


def handle_missing_module(exc):
    """Offer a one-click install; returns True if Inspectr was restarted."""
    module = (exc.name or "").split(".")[0]
    package = PIP_NAMES.get(module, module)
    rounds = int(os.environ.get("INSPECTR_PIP_ROUND", "0") or 0)
    if module and rounds < MAX_PIP_ROUNDS:
        if ask_yes_no(f"這個環境缺少套件：{module}\n\n環境：{sys.prefix}\n\n"
                      f"要現在幫你安裝嗎？\n（會開一個視窗顯示安裝進度，需要網路）"):
            if pip_install([package]) and module_available(module):
                os.environ["INSPECTR_PIP_ROUND"] = str(rounds + 1)
                relaunch()
                return True
            show_message(f"{package} 沒有安裝成功。\n\n" + manual_install_hint(module, package)
                         + f"\n\n完整錯誤記錄在：\n{LOG_PATH}")
            return False
    show_message(manual_install_hint(module, package) + f"\n\n完整錯誤記錄在：\n{LOG_PATH}")
    return False


# ================================================================ Qt binding
# plottr draws with Qt through qtpy; plottr from pip installs no Qt package, so plottr-inspectr fails with
# qtpy's QtBindingsNotFoundError ("No Qt bindings could be found"). Also raised when the Qt package is
# installed but cannot be loaded (qtpy tries every binding and reports that none works).
# Ported from branch release/v1.5.1 (2026-12-04, commit 1883b92), which was never merged.
QT_MODULES = {"pyqt5": "PyQt5", "pyside6": "PySide6", "pyqt6": "PyQt6", "pyside2": "PySide2"}


def is_qt_binding_problem(exc):
    """qtpy found no usable Qt binding."""
    return (type(exc).__name__ == "QtBindingsNotFoundError"
            or "No Qt bindings could be found" in str(exc))


def qt_package_for_plottr(requirements=None):
    """The Qt package this plottr version asks for; PyQt5 for older plottr that names none."""
    if requirements is None:
        try:
            from importlib import metadata
            requirements = metadata.requires("plottr") or []
        except Exception:
            requirements = []
    for requirement in requirements:
        if "extra ==" in requirement:
            continue
        name = re.split(r"[\s;<>=!~\[(]", requirement.strip(), maxsplit=1)[0].lower()
        if name in QT_MODULES:
            return QT_MODULES[name]
    return "PyQt5"


def handle_missing_qt():
    """Offer to install (or repair) the Qt package. Returns True if Inspectr was restarted."""
    package = qt_package_for_plottr()
    installed = package_version(package)
    rounds = int(os.environ.get("INSPECTR_PIP_ROUND", "0") or 0)
    progress = "會開一個視窗顯示安裝進度" if IS_WINDOWS else "完成後會通知你"
    if installed:
        question = (f"這個環境已經有 {package} {installed}，但無法載入"
                    f"（可能檔案損壞或版本衝突）。\n\n環境：{sys.prefix}\n\n"
                    f"要重新安裝 {package} 嗎？\n（{progress}，需要網路）")
        args = ["--force-reinstall", package]
    else:
        question = (f"這個環境沒有 plottr 需要的 Qt 圖形介面套件（{package}）。\n\n"
                    f"環境：{sys.prefix}\n\n要現在幫你安裝嗎？\n（{progress}，需要網路，約 1～3 分鐘）")
        args = [package]
    log_text("Qt binding missing", f"package: {package}, installed: {installed or 'no'}, environment: {sys.prefix}")
    if rounds < MAX_PIP_ROUNDS and ask_yes_no(question):
        if pip_install(args) and module_available(package):
            os.environ["INSPECTR_PIP_ROUND"] = str(rounds + 1)
            relaunch()
            return True
    terminal = "命令提示字元" if IS_WINDOWS else "終端機"
    show_message(f"缺少可用的 Qt 套件，Inspectr 無法開啟。\n\n可以打開「{terminal}」輸入：\n"
                 f"    \"{console_python()}\" -m pip install {' '.join(args)}\n\n"
                 f"完整錯誤記錄在：\n{LOG_PATH}")
    return False


# ================================================================ DLL problems (Windows)
# "ImportError: DLL load failed while importing ft2font: 找不到指定的模組" means a DLL that a
# compiled module (.pyd) needs could not be found: usually the Microsoft Visual C++ runtime
# is missing / too old, or the package (e.g. matplotlib) is broken or a conda/pip mix.
VC_REDIST_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"   # Microsoft, free
VC_RUNTIME_PREFIXES = ("msvcp140", "vcruntime140", "concrt140", "vcomp140")
_dll_dir_handles = []


def env_dll_dirs(prefix):
    """The folders `conda activate` puts on PATH (Windows)."""
    return [prefix,
            os.path.join(prefix, "Library", "mingw-w64", "bin"),
            os.path.join(prefix, "Library", "usr", "bin"),
            os.path.join(prefix, "Library", "bin"),
            os.path.join(prefix, "Scripts"),
            os.path.join(prefix, "bin")]


def prepare_windows_dll_search():
    """Python 3.8+ does not use PATH to find the DLLs of compiled modules, so
    without `conda activate` e.g. matplotlib's ft2font may miss freetype.dll."""
    if not IS_WINDOWS or not hasattr(os, "add_dll_directory"):
        return
    seen = set()
    prefixes = [sys.prefix, getattr(sys, "base_prefix", sys.prefix)]
    for folder in [os.path.dirname(sys.executable)] + sum((env_dll_dirs(p) for p in prefixes), []):
        key = os.path.normcase(os.path.abspath(folder))
        if key in seen or not os.path.isdir(folder):
            continue
        seen.add(key)
        try:
            _dll_dir_handles.append(os.add_dll_directory(folder))
        except OSError:
            pass


def is_dll_load_error(exc):
    return (IS_WINDOWS and isinstance(exc, ImportError)
            and not isinstance(exc, ModuleNotFoundError) and "DLL load failed" in str(exc))


def pe_imports(path):
    """Names of the DLLs a .pyd/.dll imports (reads the PE import table)."""
    import struct
    with open(path, "rb") as f:
        data = f.read()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        return []
    sections, opt_size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    directories = opt + (112 if magic == 0x20B else 96)
    import_rva = struct.unpack_from("<I", data, directories + 8)[0]
    table = [struct.unpack_from("<IIII", data, opt + opt_size + 40 * i + 8) for i in range(sections)]

    def offset(rva):
        for vsize, vaddr, rawsize, rawptr in table:
            if vaddr <= rva < vaddr + max(vsize, rawsize):
                return rva - vaddr + rawptr
        raise ValueError("bad RVA")

    names, pos = [], offset(import_rva) if import_rva else None
    while pos is not None and pos + 20 <= len(data):
        descriptor = struct.unpack_from("<IIIII", data, pos)
        if not any(descriptor):
            break
        start = offset(descriptor[3])
        names.append(data[start:data.index(b"\0", start)].decode("ascii", "replace"))
        pos += 20
    return names


def missing_dlls(pyd_path):
    """Which DLLs imported by pyd_path cannot be loaded here (direct dependencies only)."""
    import ctypes
    missing = []
    folder = os.path.dirname(pyd_path)
    # pip wheels keep their own DLLs next to the .pyd or in site-packages\<package>.libs
    local_dirs = [folder]
    site = folder
    while os.path.dirname(site) != site and os.path.basename(os.path.dirname(site)).lower() != "site-packages":
        site = os.path.dirname(site)
    local_dirs.append(site + ".libs")
    for name in pe_imports(pyd_path):
        lower = name.lower()
        if lower.startswith(("api-ms-win-", "ext-ms-")):
            continue
        local = next((os.path.join(d, name) for d in local_dirs
                      if os.path.exists(os.path.join(d, name))), None)
        try:
            ctypes.WinDLL(local or name)
        except OSError as exc:
            missing.append(f"{name} ({exc})")
    return missing


def vc_runtime_version():
    """Installed Visual C++ 2015-2022 x64 runtime version, or None."""
    try:
        winreg = _winreg()
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64",
                            0, winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)) as key:
            if winreg.QueryValueEx(key, "Installed")[0]:
                return str(winreg.QueryValueEx(key, "Version")[0])
    except Exception:
        pass
    return None


# DLL name (without extension, lower case, trailing -<n> removed) -> conda package
CONDA_DLL_PACKAGES = {
    "raqm": "libraqm", "freetype": "freetype", "libpng16": "libpng", "zlib": "zlib",
    "qhull_r": "qhull", "fribidi": "fribidi", "harfbuzz": "harfbuzz", "libexpat": "expat",
    "libbrotlidec": "libbrotlidec", "libbrotlicommon": "libbrotlicommon", "lcms2": "lcms2",
    "libjpeg": "libjpeg-turbo", "tiff": "libtiff", "libwebp": "libwebp", "openjp2": "openjpeg",
}


def conda_packages(prefix=None):
    """[(name, channel, set of files)] of a conda environment, [] if not conda."""
    folder = os.path.join(prefix or sys.prefix, "conda-meta")
    result = []
    try:
        names = [n for n in os.listdir(folder) if n.endswith(".json")]
    except OSError:
        return result
    for name in names:
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                meta = json.load(f)
            files = {p.replace("\\", "/").lower() for p in meta.get("files") or []}
            result.append((meta.get("name") or name.rsplit("-", 2)[0],
                           meta.get("channel") or "", files))
        except Exception:
            pass
    return result


def channel_name(channel):
    """'https://conda.anaconda.org/conda-forge/win-64' -> 'conda-forge'; defaults -> ''."""
    channel = (channel or "").rstrip("/")
    for suffix in ("/win-64", "/noarch", "/win-32", "/osx-64", "/osx-arm64", "/linux-64"):
        if channel.endswith(suffix):
            channel = channel[:-len(suffix)]
    if not channel or "pkgs/main" in channel or "pkgs/r" in channel or "repo.anaconda" in channel:
        return ""
    return channel.rsplit("/", 1)[-1] if "conda.anaconda.org" in channel else channel


def conda_roots():
    """Folders that may be a conda installation (base environment)."""
    roots = []
    parent = os.path.dirname(os.path.abspath(sys.prefix))
    if os.path.basename(parent).lower() == "envs":
        roots.append(os.path.dirname(parent))
    roots.append(sys.prefix)
    # the conda that created this environment (conda-meta\history: "# cmd: ...conda-script.py")
    try:
        with open(os.path.join(sys.prefix, "conda-meta", "history"), encoding="utf-8",
                  errors="replace") as f:
            for line in f:
                match = re.match(r"#\s*cmd:\s*\"?(.+?)[\\/](?:Scripts|condabin|bin)[\\/]"
                                 r"(?:conda|mamba)", line, re.I)
                if match:
                    roots.append(match.group(1))
    except OSError:
        pass
    home = os.path.expanduser("~")
    try:
        with open(os.path.join(home, ".conda", "environments.txt"), encoding="utf-8",
                  errors="replace") as f:
            roots += [line.strip() for line in f if line.strip()]
    except OSError:
        pass
    for base in (home, os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramData", ""),
                 "C:\\", "D:\\", "E:\\"):
        for name in ("anaconda3", "miniconda3", "miniforge3", "mambaforge", "Anaconda", "Anaconda3"):
            if base:
                roots.append(os.path.join(base, name))
    seen, result = set(), []
    for root in roots:
        key = os.path.normcase(os.path.abspath(root))
        if key not in seen and os.path.isdir(root):
            seen.add(key)
            result.append(root)
    return result


def find_conda():
    candidates = [os.environ.get("CONDA_EXE") or "", shutil.which("conda") or ""]
    for root in conda_roots():
        candidates += [os.path.join(root, "Scripts", "conda.exe"),
                       os.path.join(root, "condabin", "conda.bat")]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def conda_providers(dll_names, conda_exe):
    """conda packages that contain the given DLLs (searched in the conda package caches,
    then a table of common ones)."""
    wanted = {n.lower() for n in dll_names}
    found = {}
    caches = [p for p in os.environ.get("CONDA_PKGS_DIRS", "").split(os.pathsep) if p]
    if conda_exe:
        caches.append(os.path.join(os.path.dirname(os.path.dirname(conda_exe)), "pkgs"))
    caches += [os.path.join(os.path.expanduser("~"), ".conda", "pkgs"),
               os.path.join(os.environ.get("LOCALAPPDATA", ""), "conda", "conda", "pkgs")]
    caches += [os.path.join(r, "pkgs") for r in conda_roots()]
    for cache in dict.fromkeys(caches):
        try:
            folders = os.listdir(cache)
        except OSError:
            continue
        for folder in folders:
            files_list = os.path.join(cache, folder, "info", "files")
            try:
                with open(files_list, encoding="utf-8", errors="replace") as f:
                    hits = {line.strip().replace("\\", "/").rsplit("/", 1)[-1].lower() for line in f} & wanted
            except OSError:
                continue
            for hit in hits:
                found.setdefault(hit, folder.rsplit("-", 2)[0])
        if len(found) == len(wanted):
            break
    for name in wanted - set(found):
        stem = re.sub(r"-\d+$", "", os.path.splitext(name)[0])
        if stem in CONDA_DLL_PACKAGES:
            found[name] = CONDA_DLL_PACKAGES[stem]
    return sorted(set(found.values()))


def pip_names_for(module):
    try:
        from importlib import metadata
        dists = metadata.packages_distributions().get(module)
        if dists:
            return sorted(set(dists))
    except Exception:
        pass
    return [PIP_NAMES.get(module, module)]


def module_from_path(path):
    """(top package, dotted module) of a file inside site-packages, e.g.
    ...\\site-packages\\matplotlib\\ft2font.cp312-win_amd64.pyd -> ('matplotlib', 'matplotlib.ft2font')"""
    parts = os.path.normpath(path or "").split(os.sep)
    lower = [p.lower() for p in parts]
    if "site-packages" not in lower:
        return None, None
    rest = parts[len(lower) - lower[::-1].index("site-packages"):]
    if not rest:
        return None, None
    rest[-1] = rest[-1].split(".")[0]
    if rest[-1] == "__init__":
        rest = rest[:-1]
    return (rest[0], ".".join(rest)) if rest else (None, None)


def run_in_console(args, title):
    """Run a command in a visible console window; returns when it is closed."""
    inner = (f'title {title} & {subprocess.list2cmdline(args)} || '
             f'(echo. & echo Repair failed - see the messages above. & pause)')
    try:
        subprocess.run(f'cmd.exe /c "{inner}"', creationflags=0x10)    # CREATE_NEW_CONSOLE
        return True
    except OSError as exc:
        log_text("repair failed to start", repr(exc))
        return False


def import_works(module_name):
    """Try the import in a fresh Python (this process may hold half-loaded modules)."""
    try:
        result = subprocess.run([console_python(), os.path.abspath(__file__),
                                 "--inspectr-import-check", module_name],
                                capture_output=True, text=True, timeout=300,
                                creationflags=0x08000000)              # CREATE_NO_WINDOW
    except Exception as exc:
        log_text("import check failed", repr(exc))
        return False
    if result.returncode != 0:
        log_text(f"import check: {module_name} still fails", result.stderr[-3000:])
    return result.returncode == 0


def dll_repair_plan(top, missing_names, conda_exe):
    """[(label, command)] to try in order."""
    attempts = []
    if conda_exe:
        owners, channels = [], []
        for name, channel, files in conda_packages():
            if any(f.startswith(f"lib/site-packages/{top.lower()}/") for f in files):
                owners.append(name)
                channels.append(channel_name(channel))
        channel_args = sum((["-c", c] for c in dict.fromkeys(c for c in channels if c)), [])
        base = [conda_exe, "install", "-y", "-p", sys.prefix, *channel_args]
        providers = conda_providers(missing_names, conda_exe)
        if providers:                        # a dependency of the package is missing
            attempts.append((f"conda: {' '.join(providers)}", base + providers))
            if "conda-forge" not in channel_args:
                attempts.append((f"conda-forge: {' '.join(providers)}",
                                 base + ["-c", "conda-forge"] + providers))
        if owners:
            attempts.append((f"conda: {' '.join(owners)}", base + ["--force-reinstall", *owners]))
    # pip wheels carry their own DLLs; keep the installed version so other packages still fit
    version = package_version(top) if top else None
    pip_names = pip_names_for(top)
    specs = [f"{n}=={version}" if version and len(pip_names) == 1 else n for n in pip_names]
    attempts.append((f"pip: {' '.join(specs)}",
                     [console_python(), "-m", "pip", "install", "--force-reinstall",
                      "--no-deps", "--no-cache-dir", *specs]))
    return attempts


def handle_dll_load_error(exc):
    """Diagnose the missing DLL and offer an automatic repair.
    Returns True if Inspectr was restarted after a successful repair."""
    pyd_path = getattr(exc, "path", None) or ""
    top, module_name = module_from_path(pyd_path)
    if not module_name:
        module_name = getattr(exc, "name", None) or ""
        if not module_name:
            match = re.search(r"while importing (\w+)", str(exc))
            module_name = match.group(1) if match else ""
        if "." in module_name:
            top = module_name.split(".")[0]
        else:                          # e.g. "ft2font": find the package in the traceback
            frames = traceback.extract_tb(exc.__traceback__)
            top = next((t for t, _ in (module_from_path(f.filename) for f in reversed(frames))
                        if t and t not in ("plottr",)), None) or "matplotlib"
            module_name = f"{top}.{module_name}" if module_name and module_name != top else top

    missing = []
    if pyd_path and os.path.isfile(pyd_path):
        try:
            missing = missing_dlls(pyd_path)
        except Exception as diag_exc:
            log_text("DLL diagnosis failed", repr(diag_exc))
    missing_names = [m.split(" (")[0] for m in missing]
    vc_version = vc_runtime_version()
    vc_missing = any(m.lower().startswith(VC_RUNTIME_PREFIXES) for m in missing_names)
    conda_exe = find_conda()
    log_text("DLL load diagnosis",
             f"module : {module_name} (package {top})\nfile   : {pyd_path}\n"
             f"missing: {missing or '(unknown)'}\nVC++ runtime x64: {vc_version or 'not installed'}\n"
             f"conda-meta: {os.path.isdir(os.path.join(sys.prefix, 'conda-meta'))}, conda: {conda_exe}")

    detail = f"{type(exc).__name__}: {exc}\n\n環境：{sys.prefix}\n"
    if missing_names:
        detail += "找不到的 DLL：\n" + "\n".join(f"  • {m}" for m in missing_names) + "\n"

    if vc_missing or (not vc_version and not missing):
        if ask_yes_no(f"Inspectr 啟動失敗：\n\n{detail}\n"
                      f"這台電腦缺少（或版本太舊）Microsoft Visual C++ 執行階段。\n\n"
                      f"要打開微軟官方下載嗎？\n"
                      f"下載後執行 vc_redist.x64.exe 安裝，裝好再開一次 Inspectr。\n"
                      f"（免費；需要系統管理員權限）\n\n完整錯誤記錄在：\n{LOG_PATH}"):
            open_page(VC_REDIST_URL)
        if vc_missing:
            return False

    rounds = int(os.environ.get("INSPECTR_PIP_ROUND", "0") or 0)
    if rounds >= MAX_PIP_ROUNDS:
        show_message(f"Inspectr 啟動失敗：\n\n{detail}\n自動修復後仍然失敗。\n\n完整錯誤記錄在：\n{LOG_PATH}")
        return False

    attempts = dll_repair_plan(top, missing_names, conda_exe)
    steps = "\n".join(f"  {i}. {label}" for i, (label, _) in enumerate(attempts, 1))
    if not ask_yes_no(f"Inspectr 啟動失敗：\n\n{detail}\n"
                      f"通常是 {top} 缺少相依套件、安裝壞了，或 conda / pip 混裝。\n\n"
                      f"要現在自動修復嗎？會依序嘗試（成功就停）：\n{steps}\n"
                      f"（會開視窗顯示進度，需要網路，每一步約 1～3 分鐘）\n\n"
                      f"完整錯誤記錄在：\n{LOG_PATH}"):
        return False
    for label, command in attempts:
        log_text(f"DLL repair ({label})", subprocess.list2cmdline(command))
        if run_in_console(command, "Inspectr repair") and import_works(module_name):
            log_text("DLL repair succeeded", label)
            os.environ["INSPECTR_PIP_ROUND"] = str(rounds + 1)
            relaunch()
            return True
    conda_line = (f"   conda install -c conda-forge {' '.join(conda_providers(missing_names, None))}\n"
                  if conda_providers(missing_names, None) else "")
    show_message(f"自動修復沒有成功。\n\n{detail}\n"
                 f"可以試試：\n"
                 f"1. 安裝 Microsoft Visual C++ 執行階段：\n   {VC_REDIST_URL}\n"
                 f"2. 在「Anaconda Prompt」輸入：\n"
                 f"   conda activate \"{sys.prefix}\"\n{conda_line}"
                 f"   （或）{subprocess.list2cmdline(attempts[-1][1][1:]).replace('-m pip', 'pip', 1)}\n\n"
                 f"完整錯誤記錄在：\n{LOG_PATH}")
    return False


def offer_update_after_failure():
    """A broken start skips the normal update check; a newer version may fix it."""
    if read_settings().get("UpdateMode", "auto") == "off":
        return False
    try:
        info = fetch_latest_release(timeout=5)
    except Exception as exc:
        log_text("update check after failure skipped", repr(exc))
        return False
    if not info or info["version"] <= parse_version(VERSION) or not info["url"]:
        return False
    if not ask_yes_no(f"GitHub 上有新版本 Inspectr {info['tag']}（目前 v{VERSION}），\n"
                      f"可能已經修正這個問題。\n\n要現在更新並重新開啟嗎？"):
        return False
    if not do_update(info):
        return False
    try:
        if IS_WINDOWS and os.path.isfile(EXE):
            subprocess.Popen([EXE, *sys.argv[1:]], cwd=HERE)
        else:
            relaunch()
    except OSError:
        pass
    return True


# ================================================================ errors
def report_startup_error(exc):
    stop_splash()                      # the "starting" window must not cover the questions below
    path = log_exception("startup error", type(exc), exc, exc.__traceback__)
    if is_qt_binding_problem(exc):
        if not handle_missing_qt():
            offer_update_after_failure()
        return
    if isinstance(exc, ModuleNotFoundError) and exc.name:
        handle_missing_module(exc)
        return
    if is_dll_load_error(exc):
        if not handle_dll_load_error(exc):
            offer_update_after_failure()
        return
    message = f"Inspectr 啟動失敗：\n\n{type(exc).__name__}: {exc}"
    if path:
        message += f"\n\n完整錯誤記錄在：\n{path}"
    show_message(message)
    offer_update_after_failure()


# ================================================================ reading a .db fails (v1.6.1)
# "sqlite3.OperationalError: disk I/O error" on the measurement PC (2026-12-17). SQLite on a cloud /
# synced / network drive often fails half-way (Google Drive's G: streams files on demand).
SQLITE_PROBLEMS = ("disk i/o error", "database is locked", "unable to open database file",
                   "database disk image is malformed")
CLOUD_FOLDERS = (("google drive", "Google Drive"), ("googledrive", "Google Drive"), ("my drive", "Google Drive"),
                 ("我的雲端硬碟", "Google Drive"), ("共用雲端硬碟", "Google Drive"), ("onedrive", "OneDrive"),
                 ("synologydrive", "SynologyDrive"), ("synology drive", "SynologyDrive"), ("dropbox", "Dropbox"))
LOCAL_COPIES = "local_copies"       # in DATA_DIR; copies older than this many days are removed
LOCAL_COPY_DAYS = 7
_db_offered = set()


def sqlite_problem(exc):
    """The SQLite message behind exc (following __cause__ / __context__), or None."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, sqlite3.Error):
            text = str(exc)
            if any(p in text.lower() for p in SQLITE_PROBLEMS):
                return text
        exc = exc.__cause__ or exc.__context__
    return None


def db_path_from_traceback(tb):
    """The .db the failing code was reading (plottr's loadDB keeps it in self.path)."""
    found = None
    while tb is not None:
        local = tb.tb_frame.f_locals
        for value in (getattr(local.get("self"), "path", None), local.get("path"), local.get("db_path")):
            if isinstance(value, str) and value.lower().endswith(".db"):
                found = value
        tb = tb.tb_next
    return found


def drive_kind(path):
    """'network' or the volume label of the drive holding path (Windows only)."""
    if not IS_WINDOWS:
        return None
    try:
        import ctypes
        root = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
        if ctypes.windll.kernel32.GetDriveTypeW(root) == 4:               # DRIVE_REMOTE
            return "network"
        label = ctypes.create_unicode_buffer(261)
        if ctypes.windll.kernel32.GetVolumeInformationW(root, label, 261, None, None, None, None, 0):
            return label.value
    except Exception:
        pass
    return None


def db_location(path, kind_of_drive=drive_kind):
    """Where the .db lives when that is a cloud / synced / network place ("Google Drive", "網路磁碟"…), else None."""
    lower = os.path.abspath(path).lower().replace("\\", "/")
    if path.startswith("\\\\") or path.startswith("//"):
        return "網路磁碟"
    for marker, name in CLOUD_FOLDERS:
        if marker in lower:
            return name
    kind = kind_of_drive(path) or ""
    if kind == "network":
        return "網路磁碟"
    for marker, name in CLOUD_FOLDERS:
        if marker in kind.lower():
            return name
    return None


def copy_db_to_local(path):
    """Copy the .db (with its -wal / -shm) into DATA_DIR/local_copies; returns the copy's path."""
    folder = os.path.join(DATA_DIR, LOCAL_COPIES)
    os.makedirs(folder, exist_ok=True)
    cutoff = time.time() - LOCAL_COPY_DAYS * 86400
    for name in os.listdir(folder):                       # do not let old copies pile up
        old = os.path.join(folder, name)
        try:
            if os.path.isfile(old) and os.path.getmtime(old) < cutoff:
                os.remove(old)
        except OSError:
            pass
    stem = os.path.splitext(os.path.basename(path))[0]
    target = os.path.join(folder, f"{stem}_{datetime.datetime.now():%Y%m%d-%H%M%S}.db")
    shutil.copyfile(path, target)
    for suffix in ("-wal", "-shm"):                       # recent rows may still be in the WAL file
        if os.path.exists(path + suffix):
            shutil.copyfile(path + suffix, target + suffix)
    return target


def open_db_in_new_window(path):
    subprocess.Popen([windowless_python(), os.path.abspath(__file__), "--dbpath", path], cwd=HERE)


def handle_db_problem(problem, db, log_path):
    """Explain a failing .db; offer a local copy when it sits on a cloud / synced / network drive.
    Returns True when handled (a message was shown)."""
    where = db_location(db) if db else None
    head = f"Inspectr 讀資料庫時發生錯誤：\n\n{problem}\n"
    if db:
        head += f"\n檔案：{db}\n"
    tail = f"\n\n完整錯誤記錄在：\n{log_path}" if log_path else ""
    if db and where and db not in _db_offered:
        _db_offered.add(db)
        if ask_yes_no(head + f"\n這個檔案在 {where} 上。雲端同步或網路磁碟上的資料庫，常常讀到一半失敗"
                             f"（檔案邊用邊下載、正在同步，或被別的電腦開著）。\n\n"
                             f"要先複製一份到這台電腦再打開嗎？\n"
                             f"（複製到 {os.path.join(DATA_DIR, LOCAL_COPIES)}，原本的檔案不會改動；"
                             f"複製的是現在這一刻的內容，之後量到的新資料不會跟著更新）" + tail):
            try:
                copy = copy_db_to_local(db)
            except OSError as exc:
                log_text("local copy failed", f"{db}\n{exc!r}")
                show_message(f"複製失敗：{exc}\n\n可以自己把 {os.path.basename(db)} 複製到本機的資料夾"
                             f"（例如 D:\\），再用 Inspectr 打開那一份。")
                return True
            log_text("local copy", f"{db}\n-> {copy}")
            open_db_in_new_window(copy)
        return True
    show_message(head + "\n常見原因：\n"
                        "• 檔案在 Google Drive、SynologyDrive、OneDrive 或網路磁碟上 → 先複製到本機再打開\n"
                        "• 檔案正被量測程式或其他電腦使用 → 稍等再開，或開一份複本\n"
                        "• 硬碟讀取有問題 → 再開一次；常常發生就檢查硬碟" + tail)
    return True


def report_runtime_error(exc_type, exc, tb, where="runtime error"):
    global _popups_shown
    stop_splash()
    path = log_exception(where, exc_type, exc, tb)
    if _popups_shown >= MAX_POPUPS:
        return
    _popups_shown += 1
    problem = sqlite_problem(exc)
    if problem:
        handle_db_problem(problem, db_path_from_traceback(tb) or db_from_argv(sys.argv[1:]), path)
        return
    if isinstance(exc, ModuleNotFoundError) and exc.name:
        module = exc.name.split(".")[0]
        message = manual_install_hint(module, PIP_NAMES.get(module, module))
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
                log_text(f"log {record.levelname} ({record.name})", self.format(record))
            except Exception:
                pass

    handler = LogFileHandler(level=logging.ERROR)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logging.getLogger().addHandler(handler)


# ================================================================ updates
def parse_version(text):
    numbers = [int(n) for n in re.findall(r"\d+", text or "")[:3]]
    return tuple(numbers + [0] * (3 - len(numbers)))


def is_trusted_download(url):
    parts = urllib.parse.urlparse(url or "")
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (host == "github.com" or host.endswith(".github.com")
                                        or host.endswith(".githubusercontent.com"))


def fetch_latest_release(timeout=8):
    request = urllib.request.Request(RELEASES_API, headers={
        "User-Agent": f"Inspectr/{VERSION}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    assets = data.get("assets") or []
    wanted = f"Inspectr-{PLATFORM_TAG}.zip"
    asset = next((a for a in assets if a.get("name") == wanted), None) or next(
        (a for a in assets if (a.get("name") or "").lower().endswith(".zip")
         and PLATFORM_TAG in (a.get("name") or "").lower()), None)
    tag = data.get("tag_name") or ""
    return {"tag": tag, "version": parse_version(tag), "notes": (data.get("body") or "").strip(),
            "url": asset.get("browser_download_url") if asset else None,
            "page": data.get("html_url") or RELEASES_PAGE}


def download(url, destination):
    if not is_trusted_download(url):
        raise ValueError(f"不安全的下載網址：{url}")
    request = urllib.request.Request(url, headers={"User-Agent": f"Inspectr/{VERSION}"})
    total = 0
    with urllib.request.urlopen(request, timeout=60) as response, open(destination, "wb") as f:
        while True:
            chunk = response.read(1 << 16)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("更新檔太大，已取消")
            f.write(chunk)


def apply_update_mac(zip_path, bundle=None):
    """macOS: replace the whole Inspectr.app with the one in the release zip.
    A running app bundle can be renamed; the old one is removed afterwards
    (the running process keeps its open files). Failure restores the old app."""
    bundle = bundle or app_bundle_path()
    if not bundle:
        raise ValueError("找不到 Inspectr.app 的位置，請手動下載更新")
    staging = tempfile.mkdtemp(prefix="inspectr_update_")
    try:
        with zipfile.ZipFile(zip_path) as archive:
            names = archive.namelist()
            top = next((n.split("/")[0] for n in names if n.split("/")[0].endswith(".app")), None)
            if not top:
                raise ValueError("更新檔裡沒有 .app")
            if f"{top}/Contents/Resources/{LAUNCHER_FILE}" not in names:
                raise ValueError(f"更新檔裡沒有 {LAUNCHER_FILE}")
            for info in archive.infolist():
                parts = info.filename.split("/")
                if parts[0] != top or ".." in parts or info.filename.startswith("/"):
                    continue
                destination = os.path.join(staging, *parts)
                if info.filename.endswith("/"):
                    os.makedirs(destination, exist_ok=True)
                    continue
                if (info.external_attr >> 16) & 0o170000 == 0o120000:     # skip symlinks
                    continue
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                with archive.open(info) as src, open(destination, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                mode = (info.external_attr >> 16) & 0o777
                if mode:
                    os.chmod(destination, mode)
        new_app = os.path.join(staging, top)
        macos_dir = os.path.join(new_app, "Contents", "MacOS")
        for name in os.listdir(macos_dir):
            os.chmod(os.path.join(macos_dir, name), 0o755)
        backup = f"{bundle}.{int(time.time())}.old"
        os.replace(bundle, backup)
        try:
            shutil.move(new_app, bundle)
        except Exception:
            shutil.rmtree(bundle, ignore_errors=True)
            os.replace(backup, bundle)
            raise
        shutil.rmtree(backup, ignore_errors=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return [os.path.basename(bundle)]


def apply_update(zip_path, target_dir=None):
    """Replace the program files with the ones in the release zip.
    Running files cannot be overwritten on Windows but can be renamed, so each
    old file is renamed to *.old (Inspectr.exe deletes those on the next start).
    Any failure rolls everything back."""
    if IS_MAC and target_dir is None:
        return apply_update_mac(zip_path)
    target_dir = target_dir or HERE
    staging = tempfile.mkdtemp(prefix="inspectr_update_")
    replaced = []
    try:
        with zipfile.ZipFile(zip_path) as archive:
            names = [n for n in archive.namelist() if not n.endswith("/")]
            exe_member = next((n for n in names
                               if n.replace("\\", "/").split("/")[-1].lower() == "inspectr.exe"), None)
            if not exe_member:
                raise ValueError("更新檔裡沒有 Inspectr.exe")
            prefix = exe_member[:len(exe_member) - len("Inspectr.exe")]
            if prefix + "inspectr_launcher.py" not in names:
                raise ValueError("更新檔裡沒有 inspectr_launcher.py")
            for name in names:
                rest = name[len(prefix):]
                if not name.startswith(prefix) or not rest or "/" in rest or "\\" in rest \
                        or rest in (".", ".."):
                    continue
                with archive.open(name) as src, open(os.path.join(staging, rest), "wb") as dst:
                    shutil.copyfileobj(src, dst)

        stamp = int(time.time())
        for name in sorted(os.listdir(staging)):
            target = os.path.join(target_dir, name)
            backup = None
            if os.path.exists(target):
                backup = f"{target}.{stamp}.old"
                os.replace(target, backup)
            replaced.append((target, backup))
            shutil.copy2(os.path.join(staging, name), target)
    except Exception:
        for target, backup in reversed(replaced):        # roll back
            try:
                if os.path.exists(target):
                    os.remove(target)
                if backup:
                    os.replace(backup, target)
            except OSError:
                pass
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return [os.path.basename(t) for t, _ in replaced]


def short_notes(notes, limit=600):
    notes = notes or "（沒有提供更新說明）"
    return notes if len(notes) <= limit else notes[:limit] + " …"


def open_page(url):
    try:
        if IS_WINDOWS:
            os.startfile(url)
        elif IS_MAC:
            subprocess.Popen(["/usr/bin/open", url])
        else:
            import webbrowser
            webbrowser.open(url)
    except Exception:
        pass


def do_update(info):
    zip_path = os.path.join(tempfile.gettempdir(),
                            f"Inspectr-{info['tag'] or 'update'}-{PLATFORM_TAG}.zip")
    try:
        download(info["url"], zip_path)
        apply_update(zip_path)
    except Exception as exc:
        log_exception("update failed", type(exc), exc, exc.__traceback__)
        if ask_yes_no(f"自動更新失敗：\n{exc}\n\n要打開下載頁面，手動下載 {info['tag']} 嗎？"):
            open_page(info["page"])
        return False
    finally:
        try:
            os.remove(zip_path)
        except OSError:
            pass
    write_setting("InstalledVersion", info["tag"])
    show_info(f"Inspectr 已更新到 {info['tag']}，下次開啟時生效。\n\n"
              f"更新內容：\n{short_notes(info['notes'])}")
    return True


def handle_release(info, interactive, mode):
    """Decide what to do with the latest release info."""
    if not info or info["version"] <= parse_version(VERSION):
        if interactive:
            show_info(f"已經是最新版本（v{VERSION}）。")
        return "up-to-date"
    tag = info["tag"]
    if not interactive and mode == "ask" and read_settings().get("SkipVersion") == tag:
        return "skipped"
    if not info["url"] or not is_trusted_download(info["url"]):
        if interactive or mode == "ask":
            if ask_yes_no(f"有新版本 Inspectr {tag}（目前 v{VERSION}），\n"
                          f"但沒有可自動安裝的檔案。\n\n要打開下載頁面嗎？"):
                open_page(info["page"])
        return "no-asset"
    if mode == "auto" and not interactive:
        return "updated" if do_update(info) else "failed"
    answer = ask_yes_no_cancel(
        f"有新版本 Inspectr {tag}（目前 v{VERSION}）\n\n更新內容：\n{short_notes(info['notes'])}\n\n"
        f"是：立即更新　　否：下次再說　　取消：略過這個版本")
    if answer == IDYES:
        return "updated" if do_update(info) else "failed"
    if answer == IDCANCEL:
        write_setting("SkipVersion", tag)
        return "skipped"
    return "later"


def check_updates_interactive(mode=None):
    try:
        info = fetch_latest_release()
    except Exception as exc:
        show_message(f"無法連線到 GitHub 檢查更新：\n{exc}")
        return
    write_setting("LastUpdateCheck", datetime.date.today().isoformat())
    handle_release(info, interactive=True, mode=mode or read_settings().get("UpdateMode", "auto"))


def background_update_check(delay=3.0):
    time.sleep(delay)
    settings = read_settings()
    mode = settings.get("UpdateMode", "auto")
    if mode == "off":
        return
    today = datetime.date.today().isoformat()
    if settings.get("LastUpdateCheck") == today:
        return
    try:
        info = fetch_latest_release()
    except Exception as exc:                       # offline, GitHub down, no release yet
        log_text("update check skipped", repr(exc))
        return
    write_setting("LastUpdateCheck", today)
    handle_release(info, interactive=False, mode=mode)


def start_update_check():
    threading.Thread(target=background_update_check, name="InspectrUpdate", daemon=False).start()


# ================================================================ .db association
def _winreg():
    import winreg
    return winreg


def db_association_state():
    """'off', 'registered' (listed in Open-with, not default) or 'default'."""
    winreg = _winreg()
    hkcu = winreg.HKEY_CURRENT_USER
    try:
        winreg.CloseKey(winreg.OpenKey(hkcu, rf"Software\Classes\{DB_PROGID}"))
    except OSError:
        return "off"
    try:
        with winreg.OpenKey(hkcu, r"Software\Microsoft\Windows\CurrentVersion\Explorer"
                                  r"\FileExts\.db\UserChoice") as key:
            choice = winreg.QueryValueEx(key, "ProgId")[0]
    except OSError:
        choice = None
    if choice:
        return "default" if choice == DB_PROGID else "registered"
    try:
        default = winreg.QueryValue(hkcu, r"Software\Classes\.db")
    except OSError:
        default = ""
    return "default" if default == DB_PROGID else "registered"


def set_db_association(enable):
    winreg = _winreg()
    hkcu = winreg.HKEY_CURRENT_USER
    base = rf"Software\Classes\{DB_PROGID}"
    if enable:
        for path, value in [(base, "QCoDeS database"),
                            (base + r"\DefaultIcon", f"{EXE},0"),
                            (base + r"\shell\open\command", f'"{EXE}" "%1"')]:
            with winreg.CreateKey(hkcu, path) as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, value)
        with winreg.CreateKey(hkcu, r"Software\Classes\.db\OpenWithProgids") as key:
            winreg.SetValueEx(key, DB_PROGID, 0, winreg.REG_NONE, b"")
        with winreg.CreateKey(hkcu, r"Software\Classes\.db") as key:
            try:
                current = winreg.QueryValueEx(key, "")[0]
            except OSError:
                current = ""
            if not current:                       # never take over another program's default
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, DB_PROGID)
    else:
        for path in (base + r"\shell\open\command", base + r"\shell\open", base + r"\shell",
                     base + r"\DefaultIcon", base):
            try:
                winreg.DeleteKey(hkcu, path)
            except OSError:
                pass
        try:
            with winreg.OpenKey(hkcu, r"Software\Classes\.db\OpenWithProgids", 0,
                                winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, DB_PROGID)
        except OSError:
            pass
        try:
            with winreg.OpenKey(hkcu, r"Software\Classes\.db", 0,
                                winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
                if winreg.QueryValueEx(key, "")[0] == DB_PROGID:
                    winreg.DeleteValue(key, "")
        except OSError:
            pass
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED
    except Exception:
        pass


DB_CONFIRM_STEPS = ("Windows 規定「預設開啟程式」必須由你自己確認一次：\n\n"
                    "1. 在任何一個 .db 檔上按右鍵 →「開啟檔案」→「選擇其他應用程式」\n"
                    "2. 選「Inspectr」（沒看到的話，按「更多應用程式」）\n"
                    "3. 按「一律」（或勾選「一律使用此應用程式開啟 .db 檔」）\n\n"
                    "之後在檔案總管雙擊 .db 就會用 Inspectr 開啟。")


# ================================================================ settings window
def run_settings_dialog():
    from plottr import QtGui, QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    if os.path.exists(ICON):
        app.setWindowIcon(QtGui.QIcon(ICON))

    dialog = QtWidgets.QDialog()
    dialog.setWindowTitle(f"Inspectr 設定（v{VERSION}）")
    dialog.setMinimumWidth(560)
    root = QtWidgets.QVBoxLayout(dialog)

    def group(title):
        box = QtWidgets.QGroupBox(title)
        layout = QtWidgets.QVBoxLayout(box)
        root.addWidget(box)
        return layout

    def row(layout, *widgets):
        line = QtWidgets.QHBoxLayout()
        for w in widgets:
            line.addWidget(w)
        line.addStretch(1)
        layout.addLayout(line)

    # --- environment
    env_layout = group("Python / conda 環境")
    env_label = QtWidgets.QLabel()
    env_label.setWordWrap(True)
    env_button = QtWidgets.QPushButton("更換環境…")
    env_layout.addWidget(env_label)
    row(env_layout, env_button)

    def refresh_env():
        chosen = read_settings().get("PythonEnv") or sys.prefix
        note = "" if os.path.normcase(chosen) == os.path.normcase(sys.prefix) else \
            "\n（已更換，下次開啟 Inspectr 時生效）"
        env_label.setText(chosen + note)

    def change_env():
        if os.path.exists(EXE):
            subprocess.run([EXE, "--choose-env"])
            refresh_env()
        else:
            show_message("找不到 Inspectr.exe，無法更換環境。")

    env_button.clicked.connect(change_env)

    # --- packages
    pkg_layout = group("套件")
    pkg_label = QtWidgets.QLabel()
    pkg_button = QtWidgets.QPushButton("安裝缺少的套件")
    pkg_layout.addWidget(pkg_label)
    row(pkg_layout, pkg_button)

    def refresh_packages():
        status = package_status()
        pkg_label.setText("\n".join(
            f"{'✔' if ok else '✘'}  {name}  {version or ('已安裝' if ok else '未安裝')}"
            for name, ok, version in status))
        pkg_button.setEnabled(any(not ok for _, ok, _ in status))

    def install_missing():
        missing = [name for name, ok, _ in package_status() if not ok]
        if missing and ask_yes_no(f"要安裝這些套件嗎？\n\n{', '.join(missing)}\n\n"
                                  f"環境：{sys.prefix}\n（會開一個視窗顯示安裝進度，需要網路）"):
            pip_install(missing)
            refresh_packages()

    pkg_button.clicked.connect(install_missing)

    # --- updates
    upd_layout = group("更新")
    upd_layout.addWidget(QtWidgets.QLabel(f"目前版本：v{VERSION}"))
    mode_combo = QtWidgets.QComboBox()
    for _, text in UPDATE_MODES:
        mode_combo.addItem(text)
    current_mode = read_settings().get("UpdateMode", "auto")
    mode_combo.setCurrentIndex(next((i for i, (m, _) in enumerate(UPDATE_MODES)
                                     if m == current_mode), 0))
    check_button = QtWidgets.QPushButton("立即檢查更新")
    row(upd_layout, QtWidgets.QLabel("自動更新："), mode_combo, check_button)

    def mode_changed(index):
        write_setting("UpdateMode", UPDATE_MODES[index][0])

    def check_now():
        check_updates_interactive(UPDATE_MODES[mode_combo.currentIndex()][0])

    mode_combo.currentIndexChanged.connect(mode_changed)
    check_button.clicked.connect(check_now)

    # --- file association (Windows) / Dock hint (macOS)
    if not IS_WINDOWS:
        dock_layout = group("Dock")
        dock_label = QtWidgets.QLabel("固定在 Dock：在 Dock 的 Inspectr 圖示按右鍵 →「選項」→「保留在 Dock 中」。\n"
                                      "開啟 .db：在 Inspectr 視窗用 File → Open。")
        dock_label.setWordWrap(True)
        dock_layout.addWidget(dock_label)

    assoc_layout = group("檔案關聯") if IS_WINDOWS else QtWidgets.QVBoxLayout()
    assoc_check = QtWidgets.QCheckBox("在檔案總管雙擊 .db 檔時，用 Inspectr 開啟")
    assoc_label = QtWidgets.QLabel()
    assoc_label.setWordWrap(True)
    assoc_layout.addWidget(assoc_check)
    assoc_layout.addWidget(assoc_label)

    def refresh_assoc():
        try:
            state = db_association_state()
        except Exception:
            state = "off"
        assoc_check.blockSignals(True)
        assoc_check.setChecked(state != "off")
        assoc_check.blockSignals(False)
        assoc_label.setText({
            "off": "目前：沒有關聯",
            "registered": "目前：已加入「開啟檔案」清單，但還不是預設程式（請照提示確認一次）",
            "default": "目前：雙擊 .db 會用 Inspectr 開啟",
        }[state])

    def assoc_toggled(checked):
        try:
            set_db_association(bool(checked))
        except Exception as exc:
            show_message(f"無法設定檔案關聯：\n{exc}")
        refresh_assoc()
        if checked and db_association_state() != "default":
            show_info(DB_CONFIRM_STEPS)

    assoc_check.toggled.connect(assoc_toggled)

    # --- close
    close_button = QtWidgets.QPushButton("關閉")
    close_button.clicked.connect(dialog.accept)
    bottom = QtWidgets.QHBoxLayout()
    bottom.addStretch(1)
    bottom.addWidget(close_button)
    root.addLayout(bottom)

    refresh_env()
    refresh_packages()
    if IS_WINDOWS:
        refresh_assoc()
    run = getattr(dialog, "exec", None) or getattr(dialog, "exec_")
    run()


# ================================================================ taskbar identity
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
                self.menus = set()

            def eventFilter(self, obj, event):
                try:
                    if (event.type() == show_event and isinstance(obj, QtWidgets.QWidget)
                            and obj.isWindow()):
                        if isinstance(obj, QtWidgets.QMainWindow) and id(obj) not in self.menus:
                            self.menus.add(id(obj))
                            add_inspectr_menu(obj)
                        stop_splash()           # the first Inspectr window replaces "starting"
                        if IS_WINDOWS:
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
                    QtCore.QTimer.singleShot(3000, stop_splash)   # in case no window event arrives
                except Exception:
                    pass

        QtWidgets.QApplication = InspectrApplication
    except Exception:
        stop_splash()


def add_inspectr_menu(window):
    """An "Inspectr" menu in plottr's windows: settings, update check, about.
    (On macOS this is how the settings are reached; there is no Start menu.)"""
    try:
        menu = window.menuBar().addMenu("Inspectr")
        menu.addAction("設定…").triggered.connect(lambda *_: run_settings_dialog())
        menu.addAction("檢查更新").triggered.connect(lambda *_: check_updates_interactive())
        menu.addAction(f"關於 Inspectr v{VERSION}").triggered.connect(lambda *_: show_info(
            f"Inspectr v{VERSION}\nplottr-inspectr 的桌面啟動器（非官方）\n"
            f"https://github.com/{REPO}\n\n錯誤紀錄：\n{LOG_PATH}"))
    except Exception as exc:
        log_text("could not add Inspectr menu", repr(exc))


# ================================================================ startup window (Windows)
# Importing plottr / qcodes / Qt takes several seconds (much longer on a first start or a slow
# disk) and nothing shows meanwhile. A small "starting" window shows in a separate process, so
# this one starts exactly as before (plottr is still imported in the main thread). It appears
# only if the start takes longer than SPLASH_DELAY, and closes when the first Inspectr window
# shows (stop_splash()), on a startup error, or when this process ends (its stdin closes).
SPLASH_ARG = "--inspectr-splash"
SPLASH_TEXT = "正在啟動 Inspectr…"
SMALL_TEXT = "#505050"           # grey small print; at least 4.5:1 on a window background (tests/test_gui.py)
SPLASH_DELAY = 0.5                  # seconds before the window appears
SPLASH_LIFETIME = 120
_splash = None


def windowless_python():
    exe = sys.executable
    if IS_WINDOWS and os.path.basename(exe).lower() == "python.exe":
        candidate = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(candidate):
            return candidate
    return exe


def splash_command(lifetime=SPLASH_LIFETIME):
    return [windowless_python(), os.path.abspath(__file__), SPLASH_ARG, str(lifetime)]


def start_splash(force=False):
    """Show the "starting" window (Windows only, unless force)."""
    global _splash
    if _splash is not None:
        return _splash
    if not force and (not IS_WINDOWS or os.environ.get("INSPECTR_NO_SPLASH")):
        return None
    kwargs = {"stdin": subprocess.PIPE, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if IS_WINDOWS:
        kwargs["creationflags"] = 0x08000000          # CREATE_NO_WINDOW
    try:
        _splash = subprocess.Popen(splash_command(), **kwargs)
    except OSError as exc:
        log_text("startup window failed", repr(exc))
        _splash = None
    return _splash


def stop_splash():
    """Close the "starting" window (no-op when there is none)."""
    global _splash
    process, _splash = _splash, None
    if process is None:
        return
    try:
        process.stdin.close()
    except Exception:
        pass
    try:
        process.wait(timeout=1.5)
    except Exception:
        try:
            process.kill()
        except Exception:
            pass


def run_splash(lifetime=SPLASH_LIFETIME):
    """The "starting" window itself (child process): stays until stdin closes or `lifetime` s."""
    done = threading.Event()

    def watch_launcher():
        try:
            while os.read(0, 1024):
                pass
        except OSError:
            pass
        done.set()

    threading.Thread(target=watch_launcher, daemon=True).start()
    if done.wait(SPLASH_DELAY):
        return 0                       # fast start: no window at all
    import tkinter as tk
    from tkinter import ttk
    set_app_identity()
    root = tk.Tk()
    root.title(APP_TITLE)
    root.resizable(False, False)
    try:
        root.iconbitmap(default=ICON)
    except Exception:
        pass
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=SPLASH_TEXT, font=("Segoe UI", 11)).pack(anchor="w")
    ttk.Label(frame, text="第一次開啟可能要等十幾秒，Inspectr 視窗出現時這個會自己關掉。",
              foreground=SMALL_TEXT).pack(anchor="w", pady=(4, 10))
    bar = ttk.Progressbar(frame, mode="indeterminate", length=300)
    bar.pack(fill="x")
    bar.start(15)
    root.update_idletasks()
    width, height = root.winfo_reqwidth(), root.winfo_reqheight()
    root.geometry(f"+{max(0, (root.winfo_screenwidth() - width) // 2)}"
                  f"+{max(0, (root.winfo_screenheight() - height) // 3)}")
    if IS_WINDOWS:
        try:
            tag_window(int(root.wm_frame(), 16))
        except Exception:
            pass
    deadline = time.time() + lifetime

    def poll():
        if done.is_set() or time.time() > deadline:
            root.destroy()
            return
        root.after(100, poll)

    root.after(100, poll)
    root.after(50, lambda: print("shown", flush=True) if sys.stdout else None)
    root.mainloop()
    return 0


# ================================================================ Yeep Hub：即時數據、軟體之間（v1.6.0）
# 格式見 Yeep112/YeepHub 的 docs/integration.md（「即時數據」「軟體之間」）。這個 launcher 不用 yeep-core，照同一個檔案格式自己讀寫：
#   Yeep\status\inspectr.json          Yeep Hub 卡片上的「最近打開」（只有檔名，沒有完整路徑）
#   Yeep\inbox\inspectr\*.json         別的軟體傳來的訊息（Yeep Hub「用 Inspectr 打開（…）」）
#   Yeep\inbox\_apps\inspectr.json     認得第幾版的訊息格式（Yeep Hub 體檢比對）
#   Yeep\inbox\_log.jsonl          拿走時記一筆，Yeep Hub「動態」→「軟體間」才看得到「已收到」
# （Windows 在 %LOCALAPPDATA%，Mac 在 ~/Library/Application Support。）只收 open，而且訊息裡的名字只在自己最近開過的檔案裡比對，
# 不會拿訊息去開任意路徑或執行什麼。任何錯誤都吞掉：不能讓 Inspectr 開不起來。
YEEP_ID = "inspectr"
YEEP_MSG_FORMAT = 1
YEEP_EXPIRE_S = 7 * 86400
YEEP_KINDS = ("open", "updated", "prefs", "note")
YEEP_SAFE = re.compile(r"^[A-Za-z0-9_. -]{1,80}$")
SAMPLE_IN_NAME = re.compile(r"^([A-Za-z]{1,3}\d{2,4})(?=[_\- .]|$)")   # 檔名開頭像樣品編號（P038_RT → P038）
RECENT_NAME = "recent_dbs.json"
RECENT_MAX = 15
ACCEPTS = ("db",)                    # 和 Yeep Hub docs/apps.json 的 accepts 一樣


def yeep_dir(kind):
    """kind = "status" 或 "inbox"。測試（INSPECTR_DATA_DIR）而且沒設 Yeep 的環境變數時放在資料夾裡面，不碰這台電腦真的 Yeep Hub。"""
    status_env = os.environ.get("YEEPHUB_STATUS_DIR")
    if kind == "inbox":
        if os.environ.get("YEEP_MSG_DIR"):
            return os.environ["YEEP_MSG_DIR"]
        if status_env:
            return os.path.join(status_env, "_yeepmsg")
    elif status_env:
        return status_env
    if os.environ.get("INSPECTR_DATA_DIR"):
        return os.path.join(os.environ["INSPECTR_DATA_DIR"], "Yeep", kind)
    if IS_MAC:
        base = os.path.expanduser("~/Library/Application Support/Yeep")
    else:
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Yeep")
    return os.path.join(base, kind)


def _yeep_write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def yeep_safe(value):
    """訊息、卡片裡的名字只能有字母、數字、底線、點、減號、空白（不能有 / \\ ..）。不合就 None。"""
    v = str(value or "").strip()
    return v if v and YEEP_SAFE.match(v) and ".." not in v else None


def recent_files():
    """最近開過的檔（完整路徑，新的在前，只留還在的）。只存在這台電腦的資料夾，不進 Yeep Hub。"""
    try:
        with open(os.path.join(DATA_DIR, RECENT_NAME), encoding="utf-8") as f:
            items = json.load(f)
    except (OSError, ValueError):
        return []
    return [p for p in items if isinstance(p, str) and os.path.isfile(p)][:RECENT_MAX] if isinstance(items, list) else []


def remember_file(path):
    try:
        path = os.path.abspath(path)
        items = [path] + [p for p in recent_files() if os.path.normcase(p) != os.path.normcase(path)]
        _yeep_write(os.path.join(DATA_DIR, RECENT_NAME), items[:RECENT_MAX])
    except Exception:  # noqa: BLE001
        pass


def write_hub_status(path=None, now=None):
    """Yeep Hub 卡片的即時數據：最近開的檔名＋context（db、樣品編號）。回傳寫好的路徑，沒寫回傳 None。"""
    try:
        now = time.time() if now is None else now
        path = path or (recent_files() or [None])[0]
        n = len(recent_files())
        items = [{"label": "最近打開", "value": os.path.basename(path) if path else "—"},
                 {"label": "最近開過", "value": f"{n} 個"}]
        ctx, line = {}, ""
        if path:
            stem = os.path.splitext(os.path.basename(path))[0]
            line = f"最近打開：{os.path.basename(path)}（{time.strftime('%m/%d %H:%M', time.localtime(now))}）"
            if yeep_safe(stem):
                ctx["db"] = stem
            m = SAMPLE_IN_NAME.match(stem)
            if m:
                ctx["sample"] = m.group(1)
        data = {"updated": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), "items": items, "line": line[:80]}
        if ctx:
            data["context"] = ctx
        target = os.path.join(yeep_dir("status"), YEEP_ID + ".json")
        _yeep_write(target, data)
        return target
    except Exception:  # noqa: BLE001
        return None


def yeep_announce(now=None):
    try:
        target = os.path.join(yeep_dir("inbox"), "_apps", YEEP_ID + ".json")
        _yeep_write(target, {"msg": YEEP_MSG_FORMAT, "version": VERSION, "t": time.time() if now is None else now})
        return target
    except Exception:  # noqa: BLE001
        return None


def take_messages(now=None):
    """拿走收件匣裡給這個軟體的訊息（拿了就刪，記一筆「已收到」）：[訊息…]，舊的在前；context 只留安全的名字。"""
    now = time.time() if now is None else now
    base = yeep_dir("inbox")
    box = os.path.join(base, YEEP_ID)
    out = []
    try:
        names = sorted(n for n in os.listdir(box) if n.endswith(".json"))
    except OSError:
        return out
    for n in names:
        p = os.path.join(box, n)
        try:
            with open(p, encoding="utf-8") as f:
                m = json.load(f)
            ok = isinstance(m, dict) and m.get("to") == YEEP_ID and m.get("kind") in YEEP_KINDS
        except (OSError, ValueError):
            ok, m = False, None
        try:
            os.remove(p)
        except OSError:
            continue                              # 刪不掉就不算拿到（下次再試，不會做兩次）
        if not ok or now - float(m.get("t") or 0) > YEEP_EXPIRE_S:
            continue
        ctx = m.get("context") if isinstance(m.get("context"), dict) else {}
        m["context"] = {k: yeep_safe(v) for k, v in ctx.items() if isinstance(k, str) and yeep_safe(v)}
        out.append(m)
        try:
            os.makedirs(base, exist_ok=True)
            with open(os.path.join(base, "_log.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"id": m.get("id"), "from": m.get("from"), "to": YEEP_ID, "kind": m["kind"], "t": now,
                                    "event": "taken"}, ensure_ascii=False) + "\n")
        except OSError:
            pass
    return out


def find_recent(ctx):
    """訊息說的那個檔：只在最近開過的裡面找。db 一樣（大小寫不分）優先；不然檔名裡有樣品編號的、最近的那個。"""
    files = recent_files()
    stem = lambda p: os.path.splitext(os.path.basename(p))[0].lower()      # noqa: E731
    want = (ctx.get("db") or "").lower()
    if want:
        hit = next((p for p in files if stem(p) == want), None)
        if hit:
            return hit
    sample = (ctx.get("sample") or "").lower() if "sample" in ACCEPTS else ""
    if sample:
        return next((p for p in files if sample in stem(p)), None)
    return None


def file_from_messages(now=None):
    """收件匣裡「用 Inspectr 打開（…）」→ (要開的檔, 要跟使用者說的話)。都沒有 → (None, "")。"""
    try:
        yeep_announce(now)
        msgs = take_messages(now)
    except Exception:  # noqa: BLE001
        return None, ""
    hit, said = None, ""
    for m in msgs:
        if m.get("kind") != "open" or not m["context"]:
            continue
        found = find_recent(m["context"])
        who = {"yeephub": "Yeep Hub", "lowtempanalysis": "LowTempAnalysis", "magictool": "Magic Tool"}.get(
            m.get("from"), m.get("from") or "別的軟體")
        what = "、".join(str(v) for v in m["context"].values())
        if found:
            hit, said = found, f"{who}：打開 {os.path.basename(found)}"
        else:
            said = (f"{who} 要打開「{what}」，但 Inspectr 最近開過的檔案裡沒有（只在 Inspectr 自己開過的檔案裡找）。"
                    "這次先照平常打開，用「開啟檔案」選一次之後就找得到了。")
        log_text("Yeep Hub", said)
    return hit, said


def db_from_argv(args):
    """這次要開的 .db（Inspectr.exe 傳 --dbpath，直接用 Python 開時可能是單獨一個 .db）；沒有回傳 None。"""
    for i, a in enumerate(args):
        if a == "--dbpath" and i + 1 < len(args):
            return args[i + 1]
        if a.startswith("--dbpath="):
            return a.split("=", 1)[1]
    return next((a for a in args if not a.startswith("-") and a.lower().endswith(".db")), None)


def yeep_on_start(argv=None):
    """啟動時（v1.6.0）：收件匣有「用 Inspectr 打開（P038_RT）」而這次沒指定 .db → 在最近開過的裡找到就加 --dbpath；
    找不到就說一聲（照平常打開）。有 .db → 記進最近開過的、寫 Yeep Hub 卡片。回傳這次開的 .db（沒有 None）。"""
    argv = sys.argv if argv is None else argv
    try:
        db = db_from_argv(argv[1:])
        hit, said = file_from_messages()
        if hit and not db:
            argv += ["--dbpath", hit]
            db = hit
        elif said and not db:
            stop_splash()
            show_info(said)
        if db and os.path.isfile(db):
            remember_file(db)
            write_hub_status(db)
        return db
    except Exception:  # noqa: BLE001 - Yeep Hub 的東西不能讓 Inspectr 開不起來
        return None


# ================================================================ main
def main():
    sys.argv[0] = "plottr-inspectr"
    prepare_windows_dll_search()
    set_app_identity()
    settings_mode = "--inspectr-settings" in sys.argv
    if settings_mode:
        sys.argv.remove("--inspectr-settings")
    try:
        if settings_mode:
            use_inspectr_identity()
            install_error_hooks()
            run_settings_dialog()
            return 0
        start_splash()                 # Windows: "starting" window while plottr / Qt load
        yeep_on_start()                # Yeep Hub：「用 Inspectr 打開」、卡片上的最近打開（v1.6.0）
        script = import_inspectr_script()
        try:
            patch_plottr_grid()
        except Exception as exc:          # an unexpected plottr version: run without the fallback
            log_text("plottr grid fallback not installed", repr(exc))
        use_inspectr_identity()
        install_error_hooks()
        start_update_check()
        script()
    except SystemExit:
        raise
    except KeyboardInterrupt:
        raise
    except BaseException as exc:      # noqa: BLE001 - every startup error must be reported
        report_startup_error(exc)
        return 1
    finally:
        stop_splash()
    return 0


# ================================================================ startup import (v1.6.1)
# 2026-12-17 on the measurement PC: "cannot import name 'QtCore' from partially initialized module
# 'pyqtgraph.Qt' (most likely due to a circular import)" although pyqtgraph was intact and the next start
# worked. Python reports a folder it could not list for a moment (antivirus, disk) this way, so try once more.
IMPORT_RETRY_WAIT = 1.0
RETRY_PACKAGES = ("plottr", "pyqtgraph")


def is_transient_import_error(exc):
    return (isinstance(exc, ImportError) and not isinstance(exc, ModuleNotFoundError)
            and "partially initialized module" in str(exc))


def forget_partial_modules(packages=RETRY_PACKAGES):
    """Drop half-imported packages so the retry imports them from scratch (Qt bindings stay)."""
    for name in list(sys.modules):
        if name.split(".")[0] in packages:
            sys.modules.pop(name, None)


def import_inspectr_script(importer=None, retries=1, wait=IMPORT_RETRY_WAIT):
    """plottr-inspectr's entry point; a transient import failure is retried once."""
    if importer is None:
        def importer():
            from plottr.apps.inspectr import script
            return script
    attempt = 0
    while True:
        try:
            return importer()
        except ImportError as exc:
            if attempt >= retries or not is_transient_import_error(exc):
                raise
            attempt += 1
            log_text("startup import retried", f"{type(exc).__name__}: {exc}\n"
                     f"（暫時讀不到檔案時 Python 會這樣報錯：清掉快取，{wait:g} 秒後再試一次）")
            forget_partial_modules()
            importlib.invalidate_caches()
            time.sleep(wait)


# ================================================================ plottr: grid fallback (v1.6.1)
# plottr 0.13: a dataset with an axis of a single point (a 2D sweep that just started, a parameter swept
# over one value) makes "guess shape" gridding fail with "ValueError: zero-size array to reduction operation
# maximum" (155 times in the measurement PC's log) and the plot stays empty. plottr already falls back to
# "No grid" (and ticks it in the window) for GriddingError, so that ValueError is turned into one.
GRID_ZERO_SIZE = "zero-size array to reduction operation"


def patch_plottr_grid(grid_module=None):
    """Make plottr's gridder fall back to No grid for single-point axes. Returns True when in place."""
    if grid_module is None:
        from plottr.node import grid as grid_module
    dd = grid_module.dd
    gridding_error = getattr(dd, "GriddingError", None) or getattr(grid_module, "GriddingError")
    original = dd.datadict_to_meshgrid
    if getattr(original, "_inspectr_grid_fallback", False):
        return True
    noted = []

    def datadict_to_meshgrid(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        except ValueError as exc:
            if isinstance(exc, gridding_error) or GRID_ZERO_SIZE not in str(exc):
                raise
            if not noted:
                noted.append(True)
                log_text("plottr grid → No grid", "有一個軸只有一個點，無法排成網格：這筆量測自動改用 No grid"
                         "（plottr 視窗裡的 Grid 選項會變成 No grid，可以再手動改回）。")
            raise gridding_error("an axis has a single point: cannot guess the grid") from exc

    datadict_to_meshgrid._inspectr_grid_fallback = True
    datadict_to_meshgrid.__wrapped__ = original
    dd.datadict_to_meshgrid = datadict_to_meshgrid
    return True


def import_check(module_name):
    """Child process of import_works(): import like a real start would."""
    prepare_windows_dll_search()
    importlib.import_module(module_name)
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--inspectr-import-check":
        sys.exit(import_check(sys.argv[2]))
    if len(sys.argv) >= 2 and sys.argv[1] == SPLASH_ARG:          # the "starting" window
        sys.exit(run_splash(float(sys.argv[2]) if len(sys.argv) > 2 else SPLASH_LIFETIME))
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
