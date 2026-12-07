"""Every place that shows the version agrees, CHANGELOG.md describes it, and tools/versions.py can move them all."""
import shutil
import subprocess
import sys

import versions


def test_every_place_has_the_same_version(launcher):
    found = versions.spots()
    assert all(v for _, _, v in found), [(rel, pat) for rel, pat, v in found if not v]
    assert {v for _, _, v in found} == {launcher.VERSION}
    assert versions.problems() == []


def test_the_changelog_describes_the_current_version(launcher):
    top, body = versions.changelog_sections()[0]
    assert top == launcher.VERSION and body.strip()
    assert versions.notes(launcher.VERSION) == body
    assert versions.notes("v" + launcher.VERSION) == body


def test_bumping_moves_every_place_together(tmp_path, root, config):
    copy = tmp_path / "repo"
    files = {rel for rel, _ in config["version_spots"]} | {"CHANGELOG.md", "tools/release.json", "tools/versions.py"}
    for rel in files:
        (copy / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, copy / rel)
    before = {rel: (copy / rel).read_bytes() for rel in files}
    run = lambda *a: subprocess.run([sys.executable, str(copy / "tools" / "versions.py"), *a], capture_output=True)
    # no CHANGELOG section for 9.8.7 yet: the numbers move, the check says what is missing
    r = run("9.8.7")
    assert r.returncode == 1 and "CHANGELOG.md" in r.stdout.decode("utf-8")
    text = (copy / "CHANGELOG.md").read_text(encoding="utf-8")
    (copy / "CHANGELOG.md").write_text(text.replace("\n## v", "\n## v9.8.7\n\n- 測試用的一版\n\n## v", 1), encoding="utf-8")
    assert run("--check", "9.8.7").returncode == 0
    for rel in files - {"CHANGELOG.md", "tools/release.json", "tools/versions.py"}:
        new = (copy / rel).read_bytes()
        assert new != before[rel], rel
        # only the number changed: same length difference, same line endings, BOM kept
        assert new.count(b"\r\n") == before[rel].count(b"\r\n") and new[:3] == before[rel][:3], rel
    assert run("--notes", "9.8.7").stdout.decode("utf-8").strip() == "- 測試用的一版"
    # the release workflow passes the tag itself ("v9.8.7"); that must find the same notes
    assert run("--notes", "v9.8.7").stdout.decode("utf-8").strip() == "- 測試用的一版"
