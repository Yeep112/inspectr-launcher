"""The "starting" window (Tk, in a child process). Tests that open a real window are skipped
where Tk has no display (Linux: run with  xvfb-run -a python -m pytest -q -rs tests).
Nothing here starts plottr / Inspectr."""
import os
import subprocess
import threading
import time

import pytest


def _tk_works():
    try:
        import tkinter as tk
        root = tk.Tk()
        root.destroy()
        return True
    except Exception:
        return False


needs_display = pytest.mark.skipif(not _tk_works(), reason="Tk 沒有可用的顯示器（Linux 請用 xvfb-run）")


@needs_display
def test_the_startup_window_shows_and_closes_when_inspectr_is_ready(launcher):
    process = subprocess.Popen(launcher.splash_command(), stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        line = _read_line(process, timeout=20)
        assert line == "shown", process.stderr.read() if process.poll() is not None else line
        assert process.poll() is None
        process.stdin.close()                       # Inspectr's window is up (or the launcher ended)
        assert process.wait(timeout=10) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


@needs_display
def test_a_fast_start_shows_no_startup_window(launcher):
    process = subprocess.Popen(launcher.splash_command(), stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = process.communicate(timeout=20)      # stdin closes at once: ready before SPLASH_DELAY
    assert process.returncode == 0, err
    assert b"shown" not in out


@needs_display
def test_the_startup_window_closes_itself_after_its_lifetime(launcher):
    process = subprocess.Popen(launcher.splash_command(lifetime=1), stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert process.wait(timeout=20) == 0       # stdin still open: the lifetime ends it
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdin.close()


@needs_display
def test_start_and_stop_splash(launcher, monkeypatch):
    monkeypatch.setattr(launcher, "_splash", None)
    if not launcher.IS_WINDOWS:
        assert launcher.start_splash() is None     # only Windows needs it
    process = launcher.start_splash(force=True)
    assert process is not None and launcher.start_splash(force=True) is process
    time.sleep(1.0)
    launcher.stop_splash()
    assert launcher._splash is None
    assert process.poll() is not None
    launcher.stop_splash()                          # twice is fine


def test_no_startup_window_when_switched_off(launcher, monkeypatch):
    monkeypatch.setattr(launcher, "_splash", None)
    monkeypatch.setattr(launcher, "IS_WINDOWS", True)
    monkeypatch.setenv("INSPECTR_NO_SPLASH", "1")
    assert launcher.start_splash() is None


def test_a_startup_error_closes_the_startup_window_first(launcher, monkeypatch):
    order = []
    monkeypatch.setattr(launcher, "stop_splash", lambda: order.append("splash closed"))
    monkeypatch.setattr(launcher, "show_message", lambda text: order.append("message"))
    monkeypatch.setattr(launcher, "offer_update_after_failure", lambda: order.append("update check"))
    launcher.report_startup_error(ValueError("bad"))
    assert order[0] == "splash closed" and "message" in order


def test_the_splash_runs_the_launcher_itself(launcher):
    command = launcher.splash_command(lifetime=7)
    assert command[1].endswith("inspectr_launcher.py") and command[2:] == [launcher.SPLASH_ARG, "7"]


def _read_line(process, timeout):
    box = []
    reader = threading.Thread(target=lambda: box.append(process.stdout.readline()), daemon=True)
    reader.start()
    reader.join(timeout)
    return box[0].decode().strip() if box else ""


def test_the_settings_window_works_with_the_keyboard_only(launcher, monkeypatch):
    """Every button, box and check box is in the Tab order (real Qt window; skipped without PyQt5)."""
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    qtwidgets = pytest.importorskip("PyQt5.QtWidgets")
    from PyQt5 import QtCore, QtGui
    import sys
    import types
    plottr = types.ModuleType("plottr")
    plottr.QtGui, plottr.QtWidgets, plottr.QtCore = QtGui, qtwidgets, QtCore
    monkeypatch.setitem(sys.modules, "plottr", plottr)
    monkeypatch.setattr(launcher, "package_status", lambda: [("plottr", True, "1.0"), ("pyvisa", False, "")])
    seen = {}

    def walk(dialog):
        dialog.show()
        want = {w for w in dialog.findChildren(qtwidgets.QWidget)
                if isinstance(w, (qtwidgets.QPushButton, qtwidgets.QComboBox, qtwidgets.QCheckBox)) and w.isEnabled() and w.isVisible()}
        reached, w = set(), dialog.nextInFocusChain()
        while w is not dialog:
            if w.focusPolicy() & QtCore.Qt.TabFocus:
                reached.add(w)
            w = w.nextInFocusChain()
        seen["missed"] = [getattr(w, "text", lambda: "box")() for w in want - reached]
        seen["count"] = len(want)
        dialog.close()
        return 0
    monkeypatch.setattr(qtwidgets.QDialog, "exec", walk, raising=False)
    monkeypatch.setattr(qtwidgets.QDialog, "exec_", walk, raising=False)
    launcher.run_settings_dialog()
    assert seen["missed"] == [] and seen["count"] >= 5, seen


# ---------------------------------------------------------------- before giving it to other people
def _contrast(a, b):
    def lum(color):
        parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        parts = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((lum(a), lum(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_small_print_is_readable(launcher):
    for background in ("#ffffff", "#f0f0f0", "#ececec", "#d9d9d9"):        # Windows, macOS, Linux windows
        assert _contrast(launcher.SMALL_TEXT, background) >= 4.5, background


def test_the_privacy_page_names_every_site_the_launcher_contacts(launcher):
    import pathlib
    import re
    root = pathlib.Path(launcher.__file__).resolve().parent
    page = (root / "docs" / "隱私.md").read_text(encoding="utf-8")
    source = pathlib.Path(launcher.__file__).read_text(encoding="utf-8")
    for host in set(re.findall(r"https?://([A-Za-z0-9.-]+\.[a-z]{2,})", source)):
        assert host in page, f"{host} is not in docs/隱私.md"
    assert os.path.basename(launcher.DATA_DIR) and "怎麼全部刪掉" in page
