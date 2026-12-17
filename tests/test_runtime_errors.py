"""v1.6.1: what the measurement PC's log showed (2026-12-17).
A transient import failure is retried, a failing .db is explained (and copied to this computer when it is on a
cloud / synced / network drive), repeated errors are written once, plottr's grid falls back to No grid."""
import os
import shutil
import sqlite3
import types

import pytest

TRANSIENT = ("cannot import name 'QtCore' from partially initialized module 'pyqtgraph.Qt' "
             "(most likely due to a circular import) (C:\\env\\lib\\site-packages\\pyqtgraph\\Qt\\__init__.py)")


# ---------------------------------------------------------------- startup import retried once
@pytest.fixture
def no_wait(launcher, monkeypatch):
    calls = {"sleep": [], "invalidate": 0}
    monkeypatch.setattr(launcher.time, "sleep", lambda s: calls["sleep"].append(s))
    real = launcher.importlib.invalidate_caches

    def invalidate():
        calls["invalidate"] += 1
        real()
    monkeypatch.setattr(launcher.importlib, "invalidate_caches", invalidate)
    return calls


def test_a_transient_import_failure_is_retried_once(launcher, no_wait, monkeypatch):
    monkeypatch.setitem(launcher.sys.modules, "pyqtgraph", types.ModuleType("pyqtgraph"))
    monkeypatch.setitem(launcher.sys.modules, "pyqtgraph.Qt", types.ModuleType("pyqtgraph.Qt"))
    monkeypatch.setitem(launcher.sys.modules, "PyQt5_fake_binding", types.ModuleType("PyQt5_fake_binding"))
    attempts = []

    def importer():
        attempts.append(1)
        if len(attempts) == 1:
            raise ImportError(TRANSIENT)
        return "script"

    assert launcher.import_inspectr_script(importer) == "script"
    assert len(attempts) == 2 and no_wait["sleep"] == [launcher.IMPORT_RETRY_WAIT] and no_wait["invalidate"] == 1
    assert "pyqtgraph" not in launcher.sys.modules and "pyqtgraph.Qt" not in launcher.sys.modules
    assert "PyQt5_fake_binding" in launcher.sys.modules          # the Qt binding itself is kept


def test_it_gives_up_after_the_second_failure(launcher, no_wait):
    def importer():
        raise ImportError(TRANSIENT)
    with pytest.raises(ImportError):
        launcher.import_inspectr_script(importer)
    assert len(no_wait["sleep"]) == 1


@pytest.mark.parametrize("exc", [ModuleNotFoundError("No module named 'plottr'", name="plottr"),
                                 ImportError("DLL load failed while importing ft2font"),
                                 ValueError("not an import problem")])
def test_other_errors_are_not_retried(launcher, no_wait, exc):
    def importer():
        raise exc
    with pytest.raises(type(exc)):
        launcher.import_inspectr_script(importer)
    assert no_wait["sleep"] == []


# ---------------------------------------------------------------- repeated errors written once
@pytest.fixture
def fresh_log(launcher, monkeypatch, tmp_path):
    log = tmp_path / "inspectr_error.log"
    monkeypatch.setattr(launcher, "LOG_PATH", str(log))
    monkeypatch.setattr(launcher, "_log_seen", {})
    return log


def test_the_same_error_is_written_in_full_once(launcher, fresh_log):
    body = "Traceback ...\nValueError: zero-size array to reduction operation maximum which has no identity"
    for _ in range(12):
        launcher.log_text("log ERROR (plottr.node.grid.DataGridder.Grid)", body)
    launcher.log_text("runtime error", "something else")
    text = fresh_log.read_text(encoding="utf-8")
    assert text.count("ValueError: zero-size array") == 1
    assert "同樣的錯誤第 2 次" in text and "同樣的錯誤第 10 次" in text and "第 3 次" not in text
    assert "something else" in text
    launcher.log_repeat_summary()
    text = fresh_log.read_text(encoding="utf-8")
    assert "這次開啟重複出現的錯誤" in text and "12 次  log ERROR (plottr.node.grid.DataGridder.Grid)" in text
    launcher.log_repeat_summary()                                   # nothing new: no second summary
    assert fresh_log.read_text(encoding="utf-8").count("這次開啟重複出現的錯誤") == 1


# ---------------------------------------------------------------- a .db that cannot be read
def _db_error():
    """The chain qcodes raises: RuntimeError from sqlite3.OperationalError."""
    try:
        try:
            raise sqlite3.OperationalError("disk I/O error")
        except sqlite3.OperationalError as low:
            raise RuntimeError("Rolling back due to unhandled exception") from low
    except RuntimeError as exc:
        return exc


class _Loader:
    def __init__(self, path):
        self.path = path

    def loadDB(self):                     # like plottr.apps.inspectr: the .db is self.path
        raise _db_error()


def test_the_sqlite_problem_and_the_db_are_found(launcher):
    assert launcher.sqlite_problem(_db_error()) == "disk I/O error"
    assert launcher.sqlite_problem(RuntimeError("other")) is None
    try:
        _Loader(r"G:\My Drive\data\P038.db").loadDB()
    except RuntimeError as exc:
        assert launcher.db_path_from_traceback(exc.__traceback__) == r"G:\My Drive\data\P038.db"


@pytest.mark.parametrize("path, drive, where", [
    (r"G:\My Drive\meas\a.db", None, "Google Drive"),
    (r"G:\我的雲端硬碟\a.db", None, "Google Drive"),
    (r"G:\a.db", "Google Drive", "Google Drive"),
    (r"C:\Users\admin\OneDrive\data\a.db", None, "OneDrive"),
    (r"C:\Users\admin\SynologyDrive\00 Samples\a.db", None, "SynologyDrive"),
    (r"\\nas\lab\a.db", None, "網路磁碟"),
    (r"Z:\a.db", "network", "網路磁碟"),
    (r"D:\data\a.db", "Data", None),
])
def test_where_the_db_is(launcher, path, drive, where):
    assert launcher.db_location(path, kind_of_drive=lambda p: drive) == where


def test_the_db_is_copied_with_its_wal(launcher, monkeypatch, tmp_path):
    data = tmp_path / "data"
    monkeypatch.setattr(launcher, "DATA_DIR", str(data))
    src = tmp_path / "P038.db"
    src.write_bytes(b"main")
    (tmp_path / "P038.db-wal").write_bytes(b"recent rows")
    old = data / launcher.LOCAL_COPIES / "old_copy.db"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"x")
    os.utime(old, (1, 1))                                            # older than LOCAL_COPY_DAYS
    copy = launcher.copy_db_to_local(str(src))
    assert open(copy, "rb").read() == b"main" and open(copy + "-wal", "rb").read() == b"recent rows"
    assert os.path.dirname(copy) == str(data / launcher.LOCAL_COPIES) and not old.exists()
    assert src.read_bytes() == b"main"                               # the original is untouched


@pytest.fixture
def dialogs(launcher, monkeypatch, tmp_path):
    seen = {"asked": [], "shown": [], "opened": [], "answer": True}
    monkeypatch.setattr(launcher, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(launcher, "ask_yes_no", lambda t: seen["asked"].append(t) or seen["answer"])
    monkeypatch.setattr(launcher, "show_message", lambda t: seen["shown"].append(t))
    monkeypatch.setattr(launcher, "open_db_in_new_window", lambda p: seen["opened"].append(p))
    monkeypatch.setattr(launcher, "_db_offered", set())
    monkeypatch.setattr(launcher, "_popups_shown", 0)
    monkeypatch.setattr(launcher, "log_exception", lambda *a: "LOG")
    return seen


def test_a_db_on_google_drive_offers_a_local_copy(launcher, dialogs, tmp_path, monkeypatch):
    folder = tmp_path / "My Drive"
    folder.mkdir()
    db = folder / "P038.db"
    db.write_bytes(b"main")
    try:
        _Loader(str(db)).loadDB()
    except RuntimeError as exc:
        launcher.report_runtime_error(type(exc), exc, exc.__traceback__)
    assert len(dialogs["asked"]) == 1 and "Google Drive" in dialogs["asked"][0] and "disk I/O error" in dialogs["asked"][0]
    copy = dialogs["opened"][0]
    assert open(copy, "rb").read() == b"main" and copy != str(db)
    launcher.handle_db_problem("disk I/O error", str(db), "LOG")      # asked once per file and run
    assert len(dialogs["asked"]) == 1 and len(dialogs["shown"]) == 1


def test_saying_no_copies_nothing(launcher, dialogs, tmp_path):
    dialogs["answer"] = False
    launcher.handle_db_problem("disk I/O error", str(tmp_path / "OneDrive" / "a.db"), "LOG")
    assert dialogs["opened"] == [] and not os.path.exists(os.path.join(launcher.DATA_DIR, launcher.LOCAL_COPIES))


def test_a_local_db_gets_an_explanation(launcher, dialogs, monkeypatch):
    monkeypatch.setattr(launcher, "drive_kind", lambda p: "Data")
    launcher.handle_db_problem("database is locked", r"D:\data\a.db", "LOG")
    assert dialogs["asked"] == [] and "常見原因" in dialogs["shown"][0] and "D:\\data\\a.db" in dialogs["shown"][0]


# ---------------------------------------------------------------- plottr grid falls back to No grid
def _fake_plottr(error):
    class GriddingError(ValueError):
        pass

    def datadict_to_meshgrid(data):
        raise error
    dd = types.SimpleNamespace(GriddingError=GriddingError, datadict_to_meshgrid=datadict_to_meshgrid)
    return types.SimpleNamespace(dd=dd, GriddingError=GriddingError)


def test_a_single_point_axis_becomes_a_gridding_error(launcher, fresh_log):
    grid = _fake_plottr(ValueError("zero-size array to reduction operation maximum which has no identity"))
    assert launcher.patch_plottr_grid(grid) is True
    with pytest.raises(grid.GriddingError):          # plottr catches this and switches to No grid
        grid.dd.datadict_to_meshgrid({})
    with pytest.raises(grid.GriddingError):
        grid.dd.datadict_to_meshgrid({})
    assert fresh_log.read_text(encoding="utf-8").count("自動改用 No grid") == 1
    wrapped = grid.dd.datadict_to_meshgrid
    assert launcher.patch_plottr_grid(grid) is True and grid.dd.datadict_to_meshgrid is wrapped   # once only


def test_other_grid_errors_are_left_alone(launcher):
    grid = _fake_plottr(ValueError("Malformed data: x is expected to be 0th axis"))
    launcher.patch_plottr_grid(grid)
    with pytest.raises(ValueError) as info:
        grid.dd.datadict_to_meshgrid({})
    assert not isinstance(info.value, grid.GriddingError)
