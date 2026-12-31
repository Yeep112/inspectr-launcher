# Inspectr — desktop launcher for plottr-inspectr (Windows + macOS)

A small Windows and macOS launcher that turns [plottr](https://github.com/toolsforexperiments/plottr)'s
`plottr-inspectr` (QCoDeS dataset inspector) into a normal desktop app:
double-click to open, its own icon in the Start menu and taskbar, drag & drop `.db` files.

> **Unofficial.** This project is not affiliated with plottr. It does **not** include plottr;
> it starts the plottr that is already installed on your computer.

[繁體中文說明](#繁體中文)

## Features

- Double-click `Inspectr.exe` — no console window, no `.bat`, no `conda activate`
- Finds a Python/conda environment that has plottr **automatically on every computer**
  (conda `environments.txt`, registry, `PATH`, common install folders); asks if there are several
- Start menu, Desktop and *Send to* shortcuts; listed in *Settings → Apps* for clean uninstall
- Pin to taskbar with the Inspectr icon (not Python)
- Open a database directly: drag a `.db` onto the icon, or right-click → *Send to* → *Inspectr*
- Clear error messages, e.g. a missing package comes with the exact `pip install` command;
  errors while running (e.g. a `.db` that cannot be opened) are reported too
- `DLL load failed while importing ...` (e.g. matplotlib `ft2font`): finds the missing DLL and
  offers a fix — the Microsoft Visual C++ runtime download, or a one-click reinstall of the
  broken package (conda or pip). A failed start also checks for a newer Inspectr.
- `No Qt bindings could be found` (plottr installed with pip comes without Qt): offers to install
  PyQt5 (or the Qt package plottr asks for), or to reinstall it when it is installed but broken.
- A start that fails only because a file could not be read for a moment ("partially initialized module") is retried once.
- `disk I/O error` / `database is locked` while opening a `.db`: explains the likely cause and, for a file on Google Drive,
  SynologyDrive, OneDrive or a network drive, offers to copy it to this computer and open the copy.
- Datasets with a single-point axis fall back to plottr's "No grid" instead of an empty plot.
- Error log: `%LOCALAPPDATA%\Inspectr\inspectr_error.log` (a repeated error is written once, then counted)
- **Updates itself** from this repository's latest GitHub Release (auto / ask / off)
- **One-click install** of missing packages (plottr, pyvisa, …) into the chosen environment
- **Double-click `.db` files** to open them in Inspectr (optional, in Settings)
- Settings window: environment, packages, updates, file association

**Privacy:** no account, no statistics; it only contacts GitHub (updates) and the package index when you agree to install something. What is stored, and how to delete everything: [docs/隱私.md](docs/隱私.md) (Traditional Chinese).

## Requirements

- Windows 10 / 11 (64-bit), or macOS 10.13 or newer (Intel or Apple silicon)
- A Python or conda environment with plottr installed (`pip install plottr`)

## Install (Windows)

1. Download `Inspectr-windows.zip` from [Releases](../../releases) and unzip it
   to a permanent folder (e.g. `D:\Tools\Inspectr`).
2. Double-click `Inspectr.exe`.
   Windows SmartScreen may warn because the file is not code-signed:
   click *More info* → *Run anyway*.
3. Answer **Yes** to create the shortcuts.
4. Inspectr looks for an environment with plottr. If it finds several, it asks which one;
   if it finds none, choose the environment folder (e.g. `E:\Anaconda\envs\qcodes`).
   The choice is saved per computer.

## Usage

| Task | How |
|---|---|
| Open | Start menu / Desktop / taskbar → *Inspectr* |
| Open a `.db` | Drag it onto the Inspectr icon, or right-click → *Send to* → *Inspectr* |
| Settings (environment, packages, updates, `.db` association) | Start menu → *Inspectr 設定* |
| Change environment quickly | Hold **Shift** while opening Inspectr |
| Double-click `.db` files | Settings → tick the file-association box, then confirm once in Windows: right-click a `.db` → *Open with* → *Choose another app* → *Inspectr* → *Always* |
| See errors live | Double-click `Inspectr_debug.bat` |
| Uninstall | *Settings → Apps → Installed apps → Inspectr → Uninstall*, then delete the folder |

Command line: `Inspectr.exe [file.db] [--settings] [--choose-env] [--debug] [--install] [--uninstall]`

### Updates

Inspectr checks this repository's latest release at most once a day. Default: download and
install automatically (takes effect the next time Inspectr starts). Change it in
*Settings → Updates*: automatic / ask first / off. Only `https://github.com` downloads are
accepted, the release zip must contain `Inspectr.exe` and `inspectr_launcher.py`, and a failed
update is rolled back.

**Publishing an update:** see [發佈與更新.md](發佈與更新.md). In short: set the version with `python tools/versions.py X.Y.Z`, add a `## vX.Y.Z` section to `CHANGELOG.md` and push to the `pending` branch. When the cloud tests (real Windows + Mac) pass, double-click `收更新.bat`: it moves `main` and pushes the tag `vX.Y.Z`, and GitHub Actions publishes the release with the tested `Inspectr-windows.zip` and `Inspectr-macos.zip`, which every installed copy picks up.

## macOS

1. Download `Inspectr-macos.zip` from [Releases](../../releases), unzip, and drag **Inspectr.app** to *Applications*.
2. The app is not notarized by Apple, so the first start is blocked: right-click → *Open* → *Open*
   (macOS 15+: try once, then *System Settings → Privacy & Security → Open Anyway*).
   If macOS says the app is "damaged": `xattr -dr com.apple.quarantine /Applications/Inspectr.app`
3. Inspectr finds a conda environment with plottr (prefers one named `qcodes`) or asks you to pick one,
   and offers to install plottr if it is missing.
4. **Keep in Dock:** right-click the Inspectr icon in the Dock → *Options* → *Keep in Dock*.
   The Dock shows Inspectr's own icon (the Python process runs through a link inside the app bundle).
5. Settings and update check: the **Inspectr** menu in plottr's menu bar. Open databases with *File → Open*.
6. Logs: `~/Library/Application Support/Inspectr/`

The `.app` is built from `macos/` with `python macos/make_app.py` (GitHub Actions does it for every release).

## Build from source

`Inspectr.exe` is built from `src/` with [zig](https://ziglang.org/) as a C compiler
(GitHub Actions does this automatically for every release, see `.github/workflows/release.yml`):

```
pip install ziglang
cd src
python -m ziglang cc -target x86_64-windows-gnu -O2 -municode "-Wl,--subsystem,windows" ^
    inspectr.c inspectr.rc -o ../Inspectr.exe -lole32 -lshell32 -luuid -ladvapi32 -luser32
```

Release folder contents: `Inspectr.exe`, `inspectr_launcher.py`, `inspectr.ico`,
`Inspectr_debug.bat`, `LICENSE`, `使用說明.txt`.

## License and credits

- Inspectr: [MIT License](LICENSE)
- [plottr](https://github.com/toolsforexperiments/plottr): MIT License © Wolfgang Pfaff and contributors.
  Not included here; installed separately by the user.

---

## 繁體中文

plottr-inspectr 的 Windows 桌面啟動器（**非官方**，不包含 plottr，只啟動你電腦上已安裝的 plottr）。

**安裝**
1. 到 [Releases](../../releases) 下載 `Inspectr-windows.zip`，解壓縮到固定位置。
2. 雙擊 `Inspectr.exe`（SmartScreen 擋下時：「其他資訊」→「仍要執行」），按「是」建立捷徑。
3. 自動尋找有安裝 plottr 的環境；找不到時選擇環境資料夾（例如 `E:\Anaconda\envs\qcodes`）。每台電腦各自記住。

**使用**
- 開始功能表 / 桌面 / 工作列點 Inspectr；把 `.db` 拖到圖示上或右鍵「傳送到」直接開啟。
- 設定（環境、套件、更新、雙擊 .db 開啟）：開始功能表「Inspectr 設定」；快速換環境：按住 Shift 開啟。
- 自動更新：每天最多檢查一次 GitHub 最新版本，預設自動下載安裝（下次開啟生效），可改成「先詢問」或「不檢查」。
- 缺少套件（plottr、pyvisa…）時會詢問並一鍵安裝；plottr 找不到 Qt 套件（No Qt bindings could be found）時會詢問安裝 PyQt5。
- 雙擊 .db 開啟：在設定勾選後，依提示在 Windows 確認一次（右鍵 .db →「開啟檔案」→「選擇其他應用程式」→ Inspectr →「一律」）。
- 錯誤紀錄：`%LOCALAPPDATA%\Inspectr\inspectr_error.log`；即時訊息：`Inspectr_debug.bat`。
- 出現「DLL load failed while importing ft2font」等錯誤：會找出缺少的 DLL，
  提供 Visual C++ 執行階段下載或一鍵重新安裝壞掉的套件；啟動失敗時也會檢查新版。
- 打開 .db 出現「disk I/O error」：會說明原因；檔案在 Google Drive、SynologyDrive、OneDrive 或網路磁碟上時，可以一鍵複製到本機再打開。
- 移除：設定 → 應用程式 → Inspectr → 解除安裝，再刪掉 `%LOCALAPPDATA%\Inspectr`（紀錄、資料庫的副本在裡面）。
- 會連到哪裡、怎麼全部刪掉：[誰看得到你的資料](docs/隱私.md)。

**Mac**
- 下載 `Inspectr-macos.zip`，解壓縮後把 Inspectr.app 拖到「應用程式」。第一次打開：右鍵 →「打開」（macOS 15 以上到「系統設定 → 隱私權與安全性」按「強制打開」）。
- 固定在 Dock：Dock 圖示按右鍵 →「選項」→「保留在 Dock 中」。
- 設定與檢查更新：plottr 視窗選單列的「Inspectr」選單。
