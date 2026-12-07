"""Startup errors are recognised and fixed with the user's consent: plottr without a Qt package."""
import pytest


class QtBindingsNotFoundError(ImportError):          # the name qtpy 2.x uses
    pass


class PythonQtError(RuntimeError):                    # older qtpy
    pass


@pytest.mark.parametrize("exc, expected", [
    (QtBindingsNotFoundError("No Qt bindings could be found"), True),
    (PythonQtError("No Qt bindings could be found"), True),
    (ModuleNotFoundError("No module named 'plottr'", name="plottr"), False),
    (ImportError("DLL load failed while importing ft2font: 找不到指定的模組。"), False),
    (ValueError("bad .db"), False),
])
def test_a_missing_qt_binding_is_recognised(launcher, exc, expected):
    assert launcher.is_qt_binding_problem(exc) is expected


@pytest.mark.parametrize("requirements, package", [
    (["qtpy>=2.0", "pyside6>=6.5; python_version >= '3.9'"], "PySide6"),
    (["PyQt6==6.4.2"], "PyQt6"),
    (["pyqt5 (>=5.15)"], "PyQt5"),
    (["PySide6 ; extra == 'pyside'", "qtpy"], "PyQt5"),      # only an optional extra: fall back to PyQt5
    ([], "PyQt5"),
])
def test_the_qt_package_follows_what_plottr_asks_for(launcher, requirements, package):
    assert launcher.qt_package_for_plottr(requirements) == package


@pytest.fixture
def qt(launcher, monkeypatch):
    """Stub everything handle_missing_qt touches; record what happened."""
    seen = {"asked": [], "pip": [], "message": [], "relaunched": 0}
    state = {"installed": None, "answer": True, "pip_ok": True, "available": True}
    monkeypatch.setattr(launcher, "qt_package_for_plottr", lambda: "PyQt5")
    monkeypatch.setattr(launcher, "package_version", lambda name: state["installed"])
    monkeypatch.setattr(launcher, "ask_yes_no", lambda text: seen["asked"].append(text) or state["answer"])
    monkeypatch.setattr(launcher, "pip_install", lambda args: seen["pip"].append(list(args)) or state["pip_ok"])
    monkeypatch.setattr(launcher, "module_available", lambda name: state["available"])
    monkeypatch.setattr(launcher, "relaunch", lambda: seen.__setitem__("relaunched", seen["relaunched"] + 1))
    monkeypatch.setattr(launcher, "show_message", lambda text: seen["message"].append(text))
    monkeypatch.setenv("INSPECTR_PIP_ROUND", "0")
    return seen, state


def test_qt_is_installed_only_after_asking_and_inspectr_restarts(launcher, qt):
    seen, state = qt
    assert launcher.handle_missing_qt() is True
    assert len(seen["asked"]) == 1 and "PyQt5" in seen["asked"][0]
    assert seen["pip"] == [["PyQt5"]] and seen["relaunched"] == 1 and not seen["message"]


def test_saying_no_installs_nothing_and_shows_the_command(launcher, qt):
    seen, state = qt
    state["answer"] = False
    assert launcher.handle_missing_qt() is False
    assert seen["pip"] == [] and seen["relaunched"] == 0
    assert "pip install PyQt5" in seen["message"][0]


def test_a_broken_qt_package_is_reinstalled(launcher, qt):
    seen, state = qt
    state["installed"] = "5.15.9"
    assert launcher.handle_missing_qt() is True
    assert "5.15.9" in seen["asked"][0] and seen["pip"] == [["--force-reinstall", "PyQt5"]]


def test_a_failed_install_does_not_restart(launcher, qt):
    seen, state = qt
    state["pip_ok"] = False
    assert launcher.handle_missing_qt() is False
    assert seen["relaunched"] == 0 and seen["message"]


def test_no_endless_install_loop(launcher, qt, monkeypatch):
    seen, state = qt
    monkeypatch.setenv("INSPECTR_PIP_ROUND", str(launcher.MAX_PIP_ROUNDS))
    assert launcher.handle_missing_qt() is False
    assert seen["asked"] == [] and seen["pip"] == []


def test_a_qt_error_at_startup_goes_to_the_qt_fix(launcher, monkeypatch):
    calls = []
    monkeypatch.setattr(launcher, "handle_missing_qt", lambda: calls.append("qt") or False)
    monkeypatch.setattr(launcher, "handle_missing_module", lambda exc: calls.append("module"))
    monkeypatch.setattr(launcher, "show_message", lambda text: calls.append("generic"))
    monkeypatch.setattr(launcher, "offer_update_after_failure", lambda: calls.append("update"))
    launcher.report_startup_error(QtBindingsNotFoundError("No Qt bindings could be found"))
    assert calls == ["qt", "update"]                  # not fixed: a newer Inspectr may help
