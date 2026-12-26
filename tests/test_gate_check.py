"""tools/gate_check.py：收更新時由現在這一版檢查新版。git repo 是編的，不開視窗、不連網。"""
import json
import subprocess
import sys

import pytest


@pytest.fixture
def gate(root, monkeypatch):
    monkeypatch.syspath_prepend(str(root / "tools"))
    for m in ("gate_check", "yeep_core", "yeep_core.updategate"):
        monkeypatch.delitem(sys.modules, m, raising=False)
    import gate_check
    monkeypatch.setattr(gate_check.updategate, "_tty", lambda: False)
    monkeypatch.setattr(gate_check.updategate.sys, "platform", "win32")
    gate_check.asked = []
    gate_check.answer = False
    monkeypatch.setattr(gate_check.updategate, "ask_window", lambda text, title, **k: gate_check.asked.append(text) or gate_check.answer)
    yield gate_check
    for m in ("gate_check", "yeep_core", "yeep_core.updategate"):
        sys.modules.pop(m, None)


def _repo(tmp_path, root, change):
    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false", *a], cwd=tmp_path, check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout.strip()
    git("init", "-q")
    (tmp_path / "tools").mkdir()
    for f in ("gate.json", "receive_update.ps1"):
        (tmp_path / "tools" / f).write_bytes((root / "tools" / f).read_bytes())
    (tmp_path / "app.py").write_text("X = 1\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "a")
    old = git("rev-parse", "HEAD")
    for name, data in change.items():
        (tmp_path / name).write_bytes(data)
    git("add", "-A")
    git("commit", "-qm", "b")
    return [str(tmp_path), old, git("rev-parse", "HEAD"), "Demo", "9.9.9", "git"]


def test_ordinary_changes_are_not_asked_about(gate, tmp_path, root):
    assert gate.main(_repo(tmp_path, root, {"app.py": b"X = 2\n"})) == gate.OK and gate.asked == []


@pytest.mark.parametrize("change,words", [
    ({"app.py": b"import urllib.request\nurllib.request.urlopen(u)\n"}, "會連到網路"),
    ({"new.py": b"import subprocess\nsubprocess.Popen(['x'])\n"}, "會叫別的程式"),
    ({"tools/receive_update.ps1": b"exit 0\n"}, "改到收更新或檢查本身"),
    ({"tools/gate.json": b"{}\n"}, "改到收更新或檢查本身"),
])
def test_more_than_that_needs_a_yes(gate, tmp_path, root, monkeypatch, change, words):
    monkeypatch.setenv("YEEP_RECEIVE_CONFIRMED", "1")
    args = _repo(tmp_path, root, change)
    assert gate.main(args) != gate.OK
    assert words in gate.asked[0] and "Demo v9.9.9" in gate.asked[0]
    gate.answer = True
    assert gate.main(args) == gate.OK


def test_not_being_able_to_look_is_not_a_yes(gate, tmp_path, root):
    args = _repo(tmp_path, root, {"app.py": b"X = 2\n"})
    args[2] = "0" * 40
    assert gate.main(args) != gate.OK and "檢查不了" in gate.asked[0]
    assert gate.main([]) != gate.OK


def test_the_list_and_the_copy(root):
    g = json.loads((root / "tools" / "gate.json").read_text(encoding="utf-8"))
    for p in g["watch"]:
        assert (root / p).is_file(), p
    for p, line in g["keep"]:
        assert line in (root / p).read_text(encoding="utf-8-sig"), (p, line)
    r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); from yeep_core import vendor; print(vendor.verify(sys.argv[2]))",
                        str(root / "tools"), str(root / "tools" / "yeep_core")], capture_output=True, text=True, encoding="utf-8")
    assert r.stdout.strip() == "[]", r.stdout + r.stderr                     # 從 yeep-core 複製來的，不能直接改
