"""Build Inspectr.app and Inspectr-macos.zip for macOS.

Runs on any OS (also used by GitHub Actions):  python macos/make_app.py [output-folder]
The zip stores Unix permissions, so the app's launcher stays executable after unzipping.
"""
import pathlib
import shutil
import sys
import time
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
MACOS = ROOT / "macos"
APP = "Inspectr.app"
EXECUTABLE = "Inspectr"
ZIP_NAME = "Inspectr-macos.zip"
RESOURCES = [ROOT / "inspectr_launcher.py", ROOT / "inspectr.ico", MACOS / "inspectr.icns", ROOT / "LICENSE", MACOS / "yeep.json"]
# macos/yeep.json：放在 .app 的 Contents/Resources，Yeep Hub 選 .app 或它所在的資料夾都認得（路徑相對於 .app）
EXTRAS = [ROOT / "docs" / "使用說明.txt", ROOT / "LICENSE"]       # next to the app in the zip


def build(out_dir):
    out_dir = pathlib.Path(out_dir)
    app = out_dir / APP
    if app.exists():
        shutil.rmtree(app)
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Resources").mkdir(parents=True)
    shutil.copy2(MACOS / "Info.plist", app / "Contents" / "Info.plist")
    (app / "Contents" / "PkgInfo").write_text("APPL????", encoding="ascii")
    launcher = app / "Contents" / "MacOS" / EXECUTABLE
    launcher.write_bytes((MACOS / EXECUTABLE).read_bytes().replace(b"\r\n", b"\n"))
    launcher.chmod(0o755)
    for path in RESOURCES:
        shutil.copy2(path, app / "Contents" / "Resources" / path.name)

    zip_path = out_dir / ZIP_NAME
    stamp = time.localtime()[:6]

    def add(archive, path, name):
        if path.is_dir():
            info = zipfile.ZipInfo(name.rstrip("/") + "/", stamp)
            info.external_attr = (0o40755 << 16) | 0x10
            info.create_system = 3                         # Unix: keep permissions
            archive.writestr(info, b"")
            for child in sorted(path.iterdir()):
                add(archive, child, f"{name.rstrip('/')}/{child.name}")
            return
        info = zipfile.ZipInfo(name, stamp)
        executable = path.parent.name == "MacOS"
        info.external_attr = ((0o100755 if executable else 0o100644) << 16)
        info.create_system = 3
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, path.read_bytes())

    with zipfile.ZipFile(zip_path, "w") as archive:
        add(archive, app, APP)
        for extra in EXTRAS:
            add(archive, extra, extra.name)
    return app, zip_path


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "dist")
    pathlib.Path(target).mkdir(parents=True, exist_ok=True)
    app, zip_path = build(target)
    print(f"built {app}\nbuilt {zip_path}")
