"""推 pending 之前的檢查（tools/prepush.py，從 yeep-core 複製的 tools/prepush_core.py）：launcher 同版號可以（只更新 main），tag 在了就不行。"""
import importlib.util
import json
import shutil
import subprocess

import pytest

GIT = shutil.which("git")
pytestmark = pytest.mark.skipif(not GIT, reason="needs git")


def load(root):
    spec = importlib.util.spec_from_file_location("launcher_prepush", str(root / "tools" / "prepush.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def g(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main", *args], cwd=cwd,
                   check=True, capture_output=True)


def test_same_version_ok_but_not_a_released_tag(tmp_path, root):
    mod = load(root)
    P = mod.P
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    g(tmp_path, "init", "--bare", "-q", str(origin))
    g(tmp_path, "init", "-q", str(work))
    vf = work / mod.VERSION_FILE
    vf.parent.mkdir(parents=True, exist_ok=True)
    vf.write_text('VERSION = "1.2.3"\n', encoding="utf-8")
    g(work, "add", "-A")
    g(work, "commit", "-q", "-m", "v1.2.3")
    g(work, "remote", "add", "origin", str(origin))
    g(work, "push", "-q", "origin", "HEAD:main")
    (work / "note.txt").write_text("x", encoding="utf-8")
    g(work, "add", "-A")
    g(work, "commit", "-q", "-m", "only main")
    read = lambda ref: P.regex_file(str(work), ref, mod.VERSION_FILE)  # noqa: E731
    quiet = dict(log=lambda *_: None, read_version=read)
    assert P.check(str(work), same_version_ok=True, tag_prefix="v", **quiet) == []
    g(work, "tag", "v1.2.3")
    g(work, "push", "-q", "origin", "v1.2.3")
    assert any("已經發佈過" in x for x in P.check(str(work), same_version_ok=True, tag_prefix="v", **quiet))
    assert json.loads((root / "tools" / "release.json").read_text(encoding="utf-8"))["version_file"] == mod.VERSION_FILE
