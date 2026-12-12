"""The "starting" window (Tk, in a child process). Tests that open a real window are skipped
where Tk has no display (Linux: run with  xvfb-run -a python -m pytest -q -rs tests).
Nothing here starts plottr / Inspectr."""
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
