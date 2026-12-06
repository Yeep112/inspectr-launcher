"""The self-update that every installed copy runs: version compare, which downloads are trusted,
and replacing the program files from a release zip (with roll-back when something goes wrong).
In CI the real zip that will be published is tested too (PACKAGE_ZIP)."""
import os
import pathlib
import shutil
import stat
import sys
import zipfile

import pytest


def test_versions_compare_as_numbers(launcher):
    p = launcher.parse_version
    assert p("v1.5.10") > p("v1.5.9") > p("1.5") == (1, 5, 0)
    assert p("") == (0, 0, 0) and p("v2") == (2, 0, 0)


@pytest.mark.parametrize("url,ok", [
    ("https://github.com/Yeep112/x/releases/download/v1/a.zip", True),
    ("https://objects.githubusercontent.com/a.zip", True),
    ("http://github.com/a.zip", False),
    ("https://github.com.evil.example/a.zip", False),
    ("https://evilgithub.com/a.zip", False),
    ("", False),
])
def test_only_github_downloads_are_trusted(launcher, url, ok):
    assert launcher.is_trusted_download(url) is ok


def exe_name(launcher, config):
    return getattr(launcher, "EXE_NAME", None) or config["exe"]


def make_windows_zip(path, launcher, config, extra=None, drop=None):
    folder = config["package_folder"]
    files = {exe_name(launcher, config): b"MZ new exe", launcher.LAUNCHER_FILE: b"VERSION = 'new'\n", "LICENSE": b"new license"}
    files.update(extra or {})
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            if name != drop:
                z.writestr(f"{folder}/{name}", data)
    return path


def test_an_update_replaces_the_program_files(tmp_path, launcher, config):
    app = tmp_path / "app"
    app.mkdir()
    (app / exe_name(launcher, config)).write_bytes(b"MZ old exe")
    (app / launcher.LAUNCHER_FILE).write_bytes(b"old")
    (app / "settings.ini").write_text("mine")                 # not in the zip: left alone
    zp = make_windows_zip(tmp_path / "u.zip", launcher, config,
                          extra={"../evil.txt": b"x", "sub/inner.txt": b"x"})
    changed = launcher.apply_update(str(zp), str(app))
    assert set(changed) == {exe_name(launcher, config), launcher.LAUNCHER_FILE, "LICENSE"}
    assert (app / exe_name(launcher, config)).read_bytes() == b"MZ new exe"
    assert (app / "settings.ini").read_text() == "mine"
    assert not (tmp_path / "evil.txt").exists() and not (app / "sub").exists()
    assert any(n.endswith(".old") for n in os.listdir(app))   # the running exe is renamed, cleaned up on next start


@pytest.mark.parametrize("missing", ["exe", "launcher"])
def test_a_zip_without_the_program_changes_nothing(tmp_path, launcher, config, missing):
    app = tmp_path / "app"
    app.mkdir()
    (app / launcher.LAUNCHER_FILE).write_bytes(b"old")
    drop = exe_name(launcher, config) if missing == "exe" else launcher.LAUNCHER_FILE
    zp = make_windows_zip(tmp_path / "u.zip", launcher, config, drop=drop)
    with pytest.raises(ValueError):
        launcher.apply_update(str(zp), str(app))
    assert sorted(os.listdir(app)) == [launcher.LAUNCHER_FILE] and (app / launcher.LAUNCHER_FILE).read_bytes() == b"old"


def test_a_failure_halfway_puts_every_file_back(tmp_path, launcher, config, monkeypatch):
    app = tmp_path / "app"
    app.mkdir()
    (app / exe_name(launcher, config)).write_bytes(b"MZ old exe")
    (app / launcher.LAUNCHER_FILE).write_bytes(b"old")
    zp = make_windows_zip(tmp_path / "u.zip", launcher, config)
    real, calls = shutil.copy2, []

    def flaky(src, dst, *a, **k):
        calls.append(dst)
        if len(calls) == 2:
            raise OSError("disk full")
        return real(src, dst, *a, **k)
    monkeypatch.setattr(launcher.shutil, "copy2", flaky)
    with pytest.raises(OSError):
        launcher.apply_update(str(zp), str(app))
    assert (app / exe_name(launcher, config)).read_bytes() == b"MZ old exe"
    assert (app / launcher.LAUNCHER_FILE).read_bytes() == b"old"
    assert not [n for n in os.listdir(app) if n.endswith(".old")] and "LICENSE" not in os.listdir(app)


def make_app_zip(path, app_name, launcher_file, with_launcher=True):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{app_name}/Contents/Info.plist", "<plist/>")
        info = zipfile.ZipInfo(f"{app_name}/Contents/MacOS/run")
        info.external_attr = 0o100755 << 16
        z.writestr(info, "#!/bin/bash\n")
        if with_launcher:
            z.writestr(f"{app_name}/Contents/Resources/{launcher_file}", "new")
        z.writestr("../outside.txt", "x")
    return path


@pytest.mark.skipif(os.name == "nt", reason="macOS app bundles")
def test_a_mac_update_swaps_the_whole_app(tmp_path, launcher, config):
    bundle = tmp_path / config["mac_app"]
    (bundle / "Contents" / "Resources").mkdir(parents=True)
    (bundle / "Contents" / "Resources" / launcher.LAUNCHER_FILE).write_text("old")
    (bundle / "Contents" / "stale.txt").write_text("gone after the update")
    zp = make_app_zip(tmp_path / "m.zip", config["mac_app"], launcher.LAUNCHER_FILE)
    launcher.apply_update_mac(str(zp), str(bundle))
    assert (bundle / "Contents" / "Resources" / launcher.LAUNCHER_FILE).read_text() == "new"
    assert not (bundle / "Contents" / "stale.txt").exists() and not (tmp_path / "outside.txt").exists()
    assert os.stat(bundle / "Contents" / "MacOS" / "run").st_mode & stat.S_IXUSR
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".old")] == []


@pytest.mark.skipif(os.name == "nt", reason="macOS app bundles")
def test_a_mac_zip_without_the_launcher_keeps_the_old_app(tmp_path, launcher, config):
    bundle = tmp_path / config["mac_app"]
    (bundle / "Contents" / "Resources").mkdir(parents=True)
    (bundle / "Contents" / "Resources" / launcher.LAUNCHER_FILE).write_text("old")
    zp = make_app_zip(tmp_path / "m.zip", config["mac_app"], launcher.LAUNCHER_FILE, with_launcher=False)
    with pytest.raises(ValueError):
        launcher.apply_update_mac(str(zp), str(bundle))
    assert (bundle / "Contents" / "Resources" / launcher.LAUNCHER_FILE).read_text() == "old"


PACKAGE_ZIP = os.environ.get("PACKAGE_ZIP")


@pytest.mark.skipif(not PACKAGE_ZIP, reason="CI only: the zip that will be published")
def test_the_real_release_zip_installs(tmp_path, launcher, config, root):
    zp = pathlib.Path(PACKAGE_ZIP)
    assert zp.name in config["assets"], zp.name
    names = zipfile.ZipFile(zp).namelist()
    if zp.name.endswith("-windows.zip"):
        app = tmp_path / "app"
        app.mkdir()
        (app / exe_name(launcher, config)).write_bytes(b"MZ old")
        changed = launcher.apply_update(str(zp), str(app))
        assert exe_name(launcher, config) in changed and launcher.LAUNCHER_FILE in changed
        exe = (app / exe_name(launcher, config)).read_bytes()
        assert exe[:2] == b"MZ" and len(exe) > 20_000                    # a real Windows program
        assert (app / launcher.LAUNCHER_FILE).read_bytes() == (root / launcher.LAUNCHER_FILE).read_bytes()
        assert any(n.endswith(".txt") for n in names)                     # the user guide is in the zip
    else:
        bundle = tmp_path / config["mac_app"]
        (bundle / "Contents").mkdir(parents=True)
        launcher.apply_update_mac(str(zp), str(bundle))
        res = bundle / "Contents" / "Resources" / launcher.LAUNCHER_FILE
        assert res.read_bytes() == (root / launcher.LAUNCHER_FILE).read_bytes()
        runner = bundle / "Contents" / "MacOS" / config["mac_executable"]
        assert os.stat(runner).st_mode & stat.S_IXUSR and b"\r\n" not in runner.read_bytes()
        assert f"<string>{launcher.VERSION}</string>" in (bundle / "Contents" / "Info.plist").read_text()
