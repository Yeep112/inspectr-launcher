# Inspectr：開發與維護說明

給維護這個 repo 的人（和 AI）看。使用者怎麼安裝、怎麼用，看 [README.md](../README.md) 與
[使用說明.txt](使用說明.txt)；發佈的操作步驟看 [發佈與更新.md](../發佈與更新.md)；AI 的工作規則看 [CLAUDE.md](../CLAUDE.md)；每次改了什麼、還沒做完的，看 [worklog.md](worklog.md)（改之前先讀、改完要記）。

## 架構

`Inspectr.exe` 找到環境 → 像 `conda activate` 一樣設定 PATH 與 DLL 搜尋 → 用 `pythonw.exe` 執行 `inspectr_launcher.py` → import plottr，開出 plottr-inspectr 視窗。
Windows 上 import plottr / qcodes / Qt 要等的那幾秒，`start_splash()` 另開一個子行程（`inspectr_launcher.py --inspectr-splash`）顯示「正在啟動…」小視窗（Tk）：超過 0.5 秒才出現；第一個 Inspectr 視窗的 Show 事件（`use_inspectr_identity()` 的 WindowTagger）、QApplication 建好 3 秒後、啟動錯誤（`report_startup_error()`）、或主行程結束（子行程的 stdin 斷掉）就關，最多 120 秒。plottr 還是在主行程的主執行緒 import，啟動流程沒變。

| 部分 | 檔案 | 做什麼 |
|---|---|---|
| Windows 啟動器 | `src/inspectr.c`、`src/inspectr.rc` | 找環境、建立與修復捷徑、登記到「應用程式」、啟動 Python；用 zig 編譯成 `Inspectr.exe` |
| 主程式 | `inspectr_launcher.py` | 啟動流程、錯誤處理、設定視窗（tkinter）、自動更新 |
| macOS app | `macos/Inspectr`、`macos/Info.plist`、`macos/make_app.py` | 做出 `Inspectr.app` 與 `Inspectr-macos.zip` |
| 版本號 | `tools/versions.py`、`tools/release.json` | 列出、修改、檢查每一處版本號；產生 Release 說明 |
| 收更新 | `收更新.bat`、`tools/receive_update.ps1` | 在使用者電腦上收下 `pending`：確認雲端測試、移動 main、需要時推 tag |
| 雲端測試 | `.github/workflows/test.yml` | 推到 `pending` 時在 Windows（Python 3.12 與 3.9）和 Mac 上打包並跑全部測試 |
| 發佈 | `.github/workflows/release.yml` | 收到版本 tag 時，用測過的 zip 建立 GitHub Release |
| 測試 | `tests/` | pytest：版本號、自動更新、收更新的每一種情況、檔案格式；`tests/test_gui.py` 開真的「正在啟動」小視窗（Linux 用 `xvfb-run -a`，沒有顯示器就略過） |

## 需要的環境

- 一個 conda 或一般 Python 環境，裡面要有 `plottr`（`plottr` 會一起帶入 qcodes、matplotlib、PyQt）。
- Python 3.9 以上。量測電腦是 Python 3.9 + qcodes 0.38.1，所以程式必須能在 3.9 執行。
- 實驗室慣例的環境名稱是 `qcodes`（例如 `E:\Anaconda\envs\qcodes`）。

## 啟動器用的是哪個環境

1. `%LOCALAPPDATA%\Inspectr\settings.ini` 裡存過、而且仍然有效的環境，就用它。
2. 沒有的話，從 conda 的 `environments.txt`、`CONDA_EXE`、登錄檔、`PATH` 和常見安裝位置收集候選，
   只留下裝了 `plottr` 的環境：
   - 只有一個：直接用。
   - 有好幾個，而且其中剛好一個叫 `qcodes`：用 `qcodes`。
   - 其他情況：逐一詢問，或讓使用者自己選資料夾。
3. 選好的環境存回 `settings.ini`，每台電腦各自記住。按住 Shift 開啟（或 `--choose-env`）可以重選。

注意：Python 除了環境本身的 `site-packages`，也會讀**目前登入的 Windows 使用者**的個人套件目錄
（`%APPDATA%\Python\Python3X\site-packages`），而且個人目錄裡的同名套件優先。所以同一個環境，
換一個 Windows 帳號開，可能用到不同版本的 qcodes。要確認實際載入的是哪一套：

```
"<環境資料夾>\python.exe" -c "import qcodes, sys; print(qcodes.__version__, qcodes.__file__, sys.version)"
```

## 設定、紀錄與更新

- 設定與紀錄：`%LOCALAPPDATA%\Inspectr\`（`settings.ini`、`inspectr_error.log`）；Mac 是 `~/Library/Application Support/Inspectr/`。
- 看即時錯誤：雙擊 `Inspectr_debug.bat`。
- 設定視窗：開始功能表「Inspectr 設定」或 `Inspectr.exe --settings`。
- 自動更新：每天最多檢查一次 GitHub 最新的 Release（自動／先詢問／關閉），下次開啟生效；
  只接受 `https://github.com` 的下載，失敗會還原。
- 會改動環境的功能：缺少套件時詢問並用 pip 安裝；plottr 找不到 Qt 套件時詢問安裝 PyQt5；啟動時出現 `DLL load failed` 時，詢問後用 conda / pip 重新安裝壞掉的套件（例如 matplotlib、libraqm）。都會先詢問。

## 測試

```
python -m pytest -q -rs tests
```

雲端測試（推到 `pending` 時自動執行，收更新.bat 會等三個都通過）：

| 名稱 | 平台 | 內容 |
|---|---|---|
| `test-windows` | Windows、Python 3.12 | 編譯 `Inspectr.exe`、打包 `Inspectr-windows.zip`、全部測試（含實際安裝 zip、收更新） |
| `test-macos` | macOS、Python 3.12 | 做出 `Inspectr.app`、打包 `Inspectr-macos.zip`、全部測試（含實際換一次 app） |
| `test-windows-py39` | Windows、Python 3.9 | 用量測電腦的 Python 版本跑全部測試 |

## 發佈

步驟在 [發佈與更新.md](../發佈與更新.md)。簡短版：改好並測過後推到 `pending` → 雲端測試全過 →
在 `D:\inspectr-launcher` 雙擊 `收更新.bat`。版本號變了，收更新會推 `vX.Y.Z` tag，`release.yml` 建立 Release，
同事的 Inspectr 會自動更新；版本號沒變，就只更新 GitHub 上的 main。

## 常見問題

| 狀況 | 原因與處理 |
|---|---|
| `DLL load failed while importing ft2font`（或其他 DLL） | `handle_dll_load_error()` 會從 .pyd 的匯入表找出缺少的 DLL：缺 Visual C++ 執行階段就打開微軟官方下載；其他情況依序試 conda 補裝提供那個 DLL 的套件 → conda 重裝原套件 → pip 重裝（鎖定原版本）。細節記在 `inspectr_error.log` 的「DLL load diagnosis」。 |
| 啟動時 `cannot import name … partially initialized module` | 多半是那一刻讀不到檔案（防毒、磁碟），不是真的循環 import：`import_inspectr_script()` 清掉半載入的 plottr / pyqtgraph 和 import 快取，1 秒後再試一次，再失敗才報錯。 |
| `sqlite3.OperationalError: disk I/O error`、`database is locked` | `report_runtime_error()` → `handle_db_problem()`：從 traceback 找出 .db（plottr `loadDB` 的 `self.path`）；在 Google Drive／SynologyDrive／OneDrive／網路磁碟上就詢問複製到 `%LOCALAPPDATA%\Inspectr\local_copies`（連 -wal、-shm，7 天後刪）再開新視窗；其他情況說明常見原因。 |
| plottr `ValueError: zero-size array to reduction operation maximum` | 某個軸只有一個點，plottr 0.13 的 guess shape 失敗、圖是空的。`patch_plottr_grid()` 把這個錯誤轉成 plottr 自己的 `GriddingError`，plottr 就改用 No grid（視窗裡的選項也會切過去）。 |
| 錯誤紀錄被同一個錯誤塞滿 | `log_text()` 同一次開啟裡相同的錯誤只寫一次完整內容，第 2、10、100… 次寫一行，關掉時（`log_repeat_summary`）記總次數；超過 1 MB 換新檔（舊的變 `.old`）。 |
| `No Qt bindings could be found` | plottr 用 pip 裝時不帶 Qt。`handle_missing_qt()` 照 plottr 的相依（`qt_package_for_plottr()`，沒寫就用 PyQt5）詢問安裝；已經裝了卻載入失敗就詢問 `--force-reinstall`。 |
| 工作列或開始功能表的圖示變成空白 | 資料夾搬走後，捷徑的圖示路徑還指向舊位置。開一次新位置的 `Inspectr.exe`，`repair_links()` 會自動修正捷徑（含工作列釘選）；還是空白就登出再登入。 |
| 搬了資料夾 | 開一次新位置的 `Inspectr.exe`：原本登記的 exe 不在了，會自動在新位置重建捷徑與「應用程式」登記。 |
| 開起來用到不對的環境 | 按住 Shift 開啟重選；或檢查 `settings.ini` 的環境路徑，以及上面「啟動器用的是哪個環境」。 |
| 雲端測試說版本號不一致 | 有地方的版本號沒改到：用 `python tools/versions.py` 列出，`python tools/versions.py X.Y.Z` 一次改齊。 |
| 收更新停下來 | 看 [發佈與更新.md](../發佈與更新.md) 的「出問題時」。 |
