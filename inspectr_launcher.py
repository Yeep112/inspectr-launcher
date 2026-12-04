# -*- coding: utf-8 -*-
"""Inspectr launcher v1.5.1  (Windows + macOS)

Started by Inspectr.exe (Windows, pythonw.exe) or by Inspectr.app (macOS).
Runs plottr-inspectr and:
  * shows the Inspectr icon / name in the taskbar (pinning pins Inspectr.exe)
  * offers to pip-install missing packages (plottr, pyvisa, ...) with one click
  * reports errors while running (e.g. a .db that cannot be opened)
  * checks GitHub for a new release and updates itself (auto / ask / off)
  * settings window: environment, packages, updates, .db file association

Log: %LOCALAPPDATA%\\Inspectr\\inspectr_error.log  (macOS: ~/Library/Application Support/Inspectr)
Unofficial launcher, not affiliated with plottr.
https://github.com/Yeep112/inspectr-launcher  (MIT License)
"""
import configparser
import datetime
import importlib
import importlib.util
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
import zipfile

VERSION = "1.5.1"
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
    for name in ("plottr", "qcodes"):
        module = sys.modules.get(name)
        if module is not None:
            parts.append(f"{name} {getattr(module, '__version__', '?')}")
    return ", ".join(parts)


def log_text(kind, text):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return write_log(f"\n===== {stamp}  {kind} =====\n{versions()}\n"
                     f"python : {sys.executable}\nargs   : {sys.argv[1:]}\n{text}\n")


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
QT_MODULES = {"pyqt5": "PyQt5", "pyside6": "PySide6", "pyqt6": "PyQt6", "pyside2": "PySide2"}


def is_qt_binding_problem(exc):
    """qtpy found no usable Qt (plottr from pip does not install one)."""
    return (type(exc).__name__ == "QtBindingsNotFoundError"
            or "No Qt bindings could be found" in str(exc))


def qt_package_for_plottr():
    """The Qt package this plottr version asks for; PyQt5 for older plottr that names none."""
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
    """Offer to install (or repair) the Qt package; returns True if Inspectr was restarted."""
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


# ================================================================ errors
def report_startup_error(exc):
    """Explain (and where possible fix) a startup error. True if Inspectr was restarted."""
    path = log_exception("startup error", type(exc), exc, exc.__traceback__)
    if is_qt_binding_problem(exc):
        return handle_missing_qt()
    if isinstance(exc, ModuleNotFoundError) and exc.name:
        return handle_missing_module(exc)
    message = f"Inspectr 啟動失敗：\n\n{type(exc).__name__}: {exc}"
    if path:
        message += f"\n\n完整錯誤記錄在：\n{path}"
    show_message(message)
    return False


def report_runtime_error(exc_type, exc, tb, where="runtime error"):
    global _popups_shown
    path = log_exception(where, exc_type, exc, tb)
    if _popups_shown >= MAX_POPUPS:
        return
    _popups_shown += 1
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
                except Exception:
                    pass

        QtWidgets.QApplication = InspectrApplication
    except Exception:
        pass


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


# ================================================================ main
def main():
    sys.argv[0] = "plottr-inspectr"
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
        from plottr.apps.inspectr import script
        use_inspectr_identity()
        install_error_hooks()
        start_update_check()
        script()
    except SystemExit:
        raise
    except KeyboardInterrupt:
        raise
    except BaseException as exc:      # noqa: BLE001 - every startup error must be reported
        restarted = report_startup_error(exc)
        if not restarted:
            try:                          # a newer version may already contain the fix
                background_update_check(delay=0)
            except Exception as update_exc:
                log_text("update check after startup error failed", repr(update_exc))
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
