"""Files that Windows reads in a particular way stay in that form."""
import os
import py_compile
import zipfile

import pytest


def test_bat_files_are_plain_ascii_with_windows_line_endings(root):
    bats = sorted(root.glob("*.bat"))
    assert bats
    for bat in bats:
        data = bat.read_bytes()
        data.decode("ascii")                       # cmd.exe reads them in the console code page (cp950 …)
        assert b"\n" not in data.replace(b"\r\n", b""), bat.name


def test_the_receiver_script_has_a_bom(root):
    # Windows PowerShell 5.1 reads a script without a BOM in the ANSI code page and garbles the Chinese text
    assert (root / "tools" / "receive_update.ps1").read_bytes().startswith(b"\xef\xbb\xbf")


def test_the_receive_bat_runs_in_one_line(root):
    # the bat must not need to read more of itself after PowerShell returns: while receiving, the folder
    # can switch branches, and an older branch may not have the bat at all
    lines = [l for l in (root / "收更新.bat").read_text(encoding="ascii").splitlines()
             if l.strip() and not l.lower().startswith(("rem", "@echo"))]
    assert len(lines) == 1 and "receive_update.ps1" in lines[0] and "& pause" in lines[0]


def test_python_files_compile(root, tmp_path):
    for path in [*root.glob("*.py"), *root.glob("tools/*.py"), *root.glob("macos/*.py")]:
        py_compile.compile(str(path), cfile=str(tmp_path / (path.name + "c")), doraise=True)


def test_the_user_guide_keeps_its_bom_for_notepad(root):
    for txt in root.glob("docs/*.txt"):
        assert txt.read_bytes().startswith(b"\xef\xbb\xbf"), txt.name


def test_the_ai_rules_exist_and_agents_md_matches_claude_md(root):
    # CLAUDE.md (Claude) and AGENTS.md (other AI tools) carry the same rules; docs/README.md is the maintainer guide
    claude = (root / "CLAUDE.md").read_text(encoding="utf-8")
    assert (root / "AGENTS.md").read_text(encoding="utf-8") == claude
    assert "pending" in claude and "Python 3.9" in claude
    assert (root / "docs" / "README.md").is_file()
    # every chat working on this repo reads and updates the development log
    assert (root / "docs" / "worklog.md").is_file() and "docs/worklog.md" in claude


def test_every_cloud_test_the_receiver_waits_for_is_in_the_workflow(root, config):
    workflow = (root / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert "test-windows-py39" in config["checks"]                     # the measurement PCs run Python 3.9
    for check in config["checks"]:
        assert f"    name: {check}\n" in workflow, check
    assert 'python-version: "3.9"' in workflow


@pytest.mark.skipif(not os.environ.get("PACKAGE_ZIP"), reason="CI only: the zip that will be published")
def test_the_zip_has_no_developer_documents():
    names = [n.replace("\\", "/").rsplit("/", 1)[-1] for n in zipfile.ZipFile(os.environ["PACKAGE_ZIP"]).namelist()]
    for dev_file in ("CLAUDE.md", "AGENTS.md", "README.md"):
        assert dev_file not in names, dev_file


def test_the_release_never_publishes_empty_notes(root):
    workflow = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert 'tr -d \'[:space:]\' < notes.md' in workflow and "exit 1" in workflow


def test_the_shared_rules_are_written_down(root):
    claude = (root / "CLAUDE.md").read_text(encoding="utf-8")
    assert "游標放在文字最後" in claude                     # 2026-12-11: cursor at the end of text boxes
    assert "點整列都可以" in claude                         # 2026-12-11: expand / collapse rows
    assert "## 好幾個對話同時更新" in claude and "claim/" in claude
    worklog = (root / "docs" / "worklog.md").read_text(encoding="utf-8")
    assert "## 進行中" in worklog.split("\n## 20", 1)[0]      # the "in progress" section stays on top


def test_yeep_json_for_yeep_hub(root):
    """yeep.json：Yeep Hub 認得這個資料夾（YeepHub docs/integration.md）；也要被包進 zip。"""
    import json
    import re
    data = json.loads((root / "yeep.json").read_text(encoding="utf-8"))
    assert data["yeep"] == 1 and data["id"] == "inspectr" and data["name"]
    assert "Inspectr.exe" in data["launch"]
    for path in data["launch"] + [data["version"]["file"]]:
        assert not path.startswith(("/", "\\")) and ".." not in path
    source = (root / data["version"]["file"]).read_text(encoding="utf-8")
    assert re.search(data["version"]["regex"], source, re.M), "yeep.json 讀不到版本號"
    workflow = (root / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert workflow.count('"LICENSE", "yeep.json" $dest') == 2
    package = os.environ.get("PACKAGE_ZIP", "")
    if package and "windows" in os.path.basename(package).lower():
        names = [n.replace("\\", "/").rsplit("/", 1)[-1] for n in zipfile.ZipFile(package).namelist()]
        assert "yeep.json" in names
    elif package:                                   # Mac：放在 .app 的 Contents/Resources（Yeep Hub v0.9.0 認得）
        names = [n.replace("\\", "/") for n in zipfile.ZipFile(package).namelist()]
        assert any(n.endswith(".app/Contents/Resources/yeep.json") for n in names), names


def test_mac_yeep_json_inside_app(root, tmp_path):
    """macos/yeep.json：路徑相對於 .app（Yeep Hub 從 Contents/Resources 讀），和 Windows 那份 id 一樣、版本號讀得到。"""
    import json
    import re
    import sys
    win = json.loads((root / "yeep.json").read_text(encoding="utf-8"))
    mac = json.loads((root / "macos" / "yeep.json").read_text(encoding="utf-8"))
    assert mac["id"] == win["id"] == "inspectr" and mac["name"] == win["name"]
    sys.path.insert(0, str(root / "macos"))
    try:
        import make_app
    finally:
        sys.path.pop(0)
    app, _zip = make_app.build(tmp_path)
    assert (app / "Contents" / "Resources" / "yeep.json").is_file()
    for rel in mac["launch"] + [mac["version"]["file"]]:
        assert not rel.startswith("/") and ".." not in rel
    assert (app / mac["launch"][0]).is_file()
    src = (app / mac["version"]["file"]).read_text(encoding="utf-8")
    assert re.search(mac["version"]["regex"], src, re.M)


def test_no_cloud_job_can_hang_for_hours(root):
    """notebook-launcher v1.3.4 was never released: one Mac test hung until GitHub's own six-hour limit."""
    for path in sorted((root / ".github" / "workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        assert text.count("\n    runs-on:") == text.count("\n    timeout-minutes:"), path.name
