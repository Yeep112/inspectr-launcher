# Inspectr — desktop launcher for plottr-inspectr

A small Windows launcher that turns [plottr](https://github.com/toolsforexperiments/plottr)'s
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
- Error log: `%LOCALAPPDATA%\Inspectr\inspectr_error.log`

## Requirements

- Windows 10 / 11 (64-bit)
- A Python or conda environment with plottr installed (`pip install plottr`)

## Install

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
| Change environment | Start menu → *Inspectr 設定*, or hold **Shift** while opening Inspectr |
| See errors live | Double-click `Inspectr_debug.bat` |
| Uninstall | *Settings → Apps → Installed apps → Inspectr → Uninstall*, then delete the folder |

Command line: `Inspectr.exe [file.db] [--settings] [--debug] [--install] [--uninstall]`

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
- 換環境：開始功能表「Inspectr 設定」，或按住 Shift 開啟。
- 錯誤紀錄：`%LOCALAPPDATA%\Inspectr\inspectr_error.log`；即時訊息：`Inspectr_debug.bat`。
- 移除：設定 → 應用程式 → Inspectr → 解除安裝。
