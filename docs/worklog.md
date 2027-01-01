# 開發紀錄（給接手的對話 / AI 看）

每次改程式都在這裡記一段：改了什麼、改了哪些檔案、為什麼這樣做、還沒做完的。
**開始改之前先讀這份**，再到 GitHub 看 `pending` 和 `claude/*` 分支有沒有還沒發佈的工作，
新的工作要接在它們後面（不然推 pending 會蓋掉別人的）。
新的一段寫在最上面（`---` 下面）。使用者看的更新說明在 `CHANGELOG.md`；這份寫給開發的人，可以寫技術細節。

---

## 進行中

- **`claude/rules` 上等著的（2027-01-01，Yeep Hub 對話，只改規則，跟著下一版一起收）**：使用者 21:21「如果開始跑測試了 新加的任何功能都可以並進下一個版本 不要因此打斷測試 寫進所有軟體的repo中」。`CLAUDE.md`（有整份規則的 `AGENTS.md` 也是）多一節「測試跑起來以後，新加的功能併進下一版」。

開工時在這裡寫一行：誰（哪個對話／主題）、佔了哪個版本（同時推 `claim/<版本>` 分支）、正在改哪些檔案、開始時間；推上 `pending` 後移掉。

## v1.7.0（2026-12-31，Yeep Hub 對話）— 給別人用之前的 20 件事，剩下的三件補完｜狀態：已推 pending

使用者 2026-12-31 13:44「好 把沒有完成的都做完」。
- `docs/隱私.md`、README（中英文）；`SMALL_TEXT`；`tests/test_gui.py` 四個新測試（對比、網站、鍵盤）；雲端 Windows 多裝 PyQt5，開真的設定視窗。
- 寫的時候看到：解除安裝只拿掉捷徑、設定、關聯，`%LOCALAPPDATA%\Inspectr` 的紀錄和 `.db` 副本會留著。沒有改行為（不替使用者刪），寫在說明裡。
- `claude/rules` 上等著的一起合進來：
  - **`claude/rules` 分支，等下一版合進來一起收**（2026-12-29，Yeep Hub 對話；使用者 20:03 同意）：`.github/claim_cleanup.py` 多清 `claude/*`（內容全部在 main、14 天沒動、不是 `claude/rules` 才刪；有沒發佈過的就留著）。和 yeep-core 1.18.0 同一份，只動 `.github/`，程式沒有改。
  - **`claude/rules` 分支，等下一版合進來一起收**（2026-12-28，Yeep Hub 對話）：雲端工作加時間上限（`timeout-minutes`）、測試停住兩分鐘就印出停在哪一行。起因是 notebook-launcher v1.3.4 發佈時 Mac 測試停住六小時、沒有真的發佈；發佈時也改成直接用 pending 上測過的那一份（`tools/tested_run.py`，notebook-launcher v1.3.5 真的發佈過，42 秒）（詳見那邊的 worklog v1.3.5）。只動 `.github/`、`tests/`，給同事的程式沒有改，所以不單獨出一版。

## v1.6.5（2026-12-27，Tallomi 對話）— 共用規則加「測試：通過的不重跑，被打斷只補跑剩下的」（只改規則）｜狀態：已推 pending
- 使用者 2026-12-27 19:36（Tallomi 對話）：「如果之前全部通過 就不用重跑了？」「對於其他軟體也是如此 一起放入repo吧」。`CLAUDE.md`、`AGENTS.md` 加一節「測試：通過的不重跑，被打斷只補跑剩下的」（原稿在 Yeep Hub 的 `CLAUDE.md`，用它的 `tools/privacy_rule.py --write` 放）；程式沒有改。
- 同一版再加一節「只改規則，不單獨出一版」（使用者 21:58 從建議清單選的）：以後只改規則放在 `claude/rules` 分支，跟著下一個有功能的版本一起收；隱私、更新的保護這幾種照舊馬上出。這一版還沒收，所以疊在同一版，版本號不變。

## v1.6.4 再加一筆（2026-12-26，Yeep Hub 對話）— 收更新時由現在這一版先檢查新版｜狀態：已推 pending（和「只改規則」那一筆同一版，還沒收）
- 使用者 2026-12-25 的規則「舊版檢查新版」，12-26 21:50 同意接上這裡（最後兩個還沒接的）。`CLAUDE.md`、`AGENTS.md` 補上那一節。
- 新檔 `tools/gate_check.py`、`tools/gate.json`、`tools/yeep_core/`（yeep-core 1.16.0 的 updategate、vendor）。`tools/receive_update.ps1`：雲端測試過、你按過「收下」之後，改任何東西之前叫它。
  結束碼 77 才繼續；按 N、關視窗、當掉、找不到 Python、少了檔，一律停下來、什麼都不改（結果 `gate`）。`-Yes` 和 Yeep Hub 的確認都不能代替。
- 檢查那一行直接寫在主程式、不包成函式：PowerShell 會把函式裡的輸出收走，Python 就不知道自己有視窗可以問。
- 只動開發用的檔，給同事的 zip 沒有變，版本號不變。**v1.6.3 的收更新還沒有這個檢查，所以收這一版時不會問，下一版才開始。**
- 測試：`tests/test_receiver.py`、`tests/test_gate_check.py`。

## v1.6.4（2026-12-26，Yeep Hub 對話）— 隱私規則加「擁有者和使用者分開」（只改規則）｜狀態：已推 pending
- 使用者 2026-12-26 19:13（Yeep Hub 對話）：分享出去的都是使用者介面、不能從使用者介面回溯擁有者模式，寫進所有 repo。`CLAUDE.md`（有完整規則的 `AGENTS.md` 也是）隱私那一節加「擁有者和使用者分開」；程式沒有改。

## v1.6.3（2026-12-25，Yeep Hub 對話）— 隱私規則加「規則和詢問不算保障」（只改規則）｜狀態：已推 pending

使用者 00:53 要求：Daybook 的隱私規則多的那一段「規則和詢問不算保障」（使用者 2026-12-24 說的）放進每個軟體。
- `CLAUDE.md`、`AGENTS.md` 那一節多四行（原稿在 Yeep Hub 的 `CLAUDE.md`，用 `tools/privacy_rule.py --write` 放過來）。程式沒有改。這個 repo 還沒有 `docs/隱私.md`，第一次改到資料出口時再建。

## v1.6.2（2026-12-24，Yeep Hub 對話）— 會涉及使用者隱私的改動先問（只改規則）｜狀態：已推 pending

使用者 20:39 要求寫進每個 Yeep 軟體的 repo：「如果有任何對話需要更改任何東西 要涉及我的隱私的時候在那個對話提醒『這樣做會涉及我的隱私』再三跟我確認 除非我同意 不然就是忽略不做」。
- `CLAUDE.md`、`AGENTS.md` 多「會涉及使用者隱私的改動」。原稿在 Yeep Hub 的 `CLAUDE.md`，要改先改那裡，再用 Yeep Hub 的 `tools/privacy_rule.py <資料夾> --write` 放過來。程式沒有改。
- 使用者 20:48 補一條（同一節最後）：修改、優化時自己建測試檔把功能測過，用完刪掉。

## v1.6.1（2026-12-17，Inspectr 錯誤紀錄對話）— 量測電腦錯誤紀錄裡的四個問題｜狀態：已推 pending

使用者把量測電腦（admin 帳號）的 `inspectr_error.log` 貼來（12/2～12/17），再貼回改進清單四項。

- **啟動時暫時性 import 錯誤**（12/17 10:56）：`cannot import name 'QtCore' from partially initialized module 'pyqtgraph.Qt'`。
  使用者確認 pyqtgraph 檔案完好（`Qt\QtCore\__init__.py` 0 位元組、2022 年的日期，跟 pyqtgraph 0.13.1 原始碼一樣本來就是空的）、C 槽 575 GB，
  下一次就開得起來。Python 列資料夾一時失敗（防毒、磁碟）時，找不到子套件會被報成「circular import」。
  `import_inspectr_script(importer=None, retries=1)`：只對 `is_transient_import_error()`（ImportError、非 ModuleNotFoundError、訊息含 partially initialized module）
  `forget_partial_modules()`（清掉 sys.modules 裡的 plottr、pyqtgraph.*；Qt binding 不動）、`importlib.invalidate_caches()`、等 1 秒再試一次。`main()` 改用它。
- **`disk I/O error`**（12/17 08:44，qcodes `RuntimeError: Rolling back…` from `sqlite3.OperationalError`）：`report_runtime_error()` 先看
  `sqlite_problem()`（沿 `__cause__`/`__context__` 找 sqlite3.Error：disk I/O error、database is locked、unable to open、malformed）→
  `handle_db_problem()`；.db 從 `db_path_from_traceback()`（frame 的 `self.path`／`path`／`db_path`）或 `--dbpath` 拿。
  `db_location()`：路徑含 Google Drive／我的雲端硬碟／OneDrive／SynologyDrive／Dropbox、UNC、`GetDriveTypeW`=REMOTE、磁碟標籤含 Google Drive（G: 槽）。
  在這些地方 → 詢問 `copy_db_to_local()`（DATA_DIR\local_copies\<名稱>_<時間>.db，連 -wal、-shm；7 天前的複本順手刪）再 `open_db_in_new_window()`；
  同一個檔一次開啟只問一次；本機的檔 → 說明常見原因。
- **錯誤紀錄合併重複**（155 筆 plottr Grid 錯誤佔了大半個檔）：`log_text()` 用 (kind, text) 記數，同一次開啟只寫一次完整內容，
  第 2、10、100、1000 次寫一行，`atexit` 的 `log_repeat_summary()` 記總次數。原本就有 1 MB 換檔（`write_log`）。
- **plottr Grid**：`ValueError: zero-size array to reduction operation maximum`（plottr 0.13.0 `datadict.validate` 對只有一個點的軸做 `np.max(np.diff(...))`）。
  plottr 的 `DataGridder.process` 本來就會接 `GriddingError` → `data.expand()` 並把視窗切到 No grid；`patch_plottr_grid()` 包住 `grid.dd.datadict_to_meshgrid`，
  只把這個 ValueError 轉成 `GriddingError`（其他 ValueError 照舊），第一次記一筆紀錄。在 import plottr 之後、`script()` 之前裝上；裝不上只記紀錄、照常開。
- 測試：`tests/test_runtime_errors.py`（21 個，用假的 plottr 模組，不需要裝 plottr）。`tests/conftest.py` 整輪結束也刪 pytest 的 `tmp_path` 資料夾
  （pytest 預設留最近幾輪；repo 規則：測試暫存資料用完就刪）。
- 另外看到：量測電腦的 qcodes 是從 admin 的個人套件目錄（`AppData\Roaming\Python\Python39\site-packages`）載入，不是 conda 環境裡那套（docs/README.md 有寫這個規則）。
- 還沒做：沒有在裝了 plottr 0.13 的真環境實際開過（雲端只測函式）；「複製到本機再打開」只在 Windows 的磁碟類型判斷有用，Mac 只看路徑名稱。

## v1.6.0（2026-12-15，Yeep Hub 對話）— Yeep Hub 卡片的即時數據、「用 Inspectr 打開（…）」｜狀態：已推 pending

使用者 10:49 貼回 Yeep Hub 對話的改進清單第 2 項（「Magpie、Inspectr、Notebook Launcher 也寫即時數據…也能用「用 X 打開」互相帶資料」）。
同一批：yeep-core 1.7.0、Yeep Hub v0.18.0（apps.json `accepts`：Inspectr `db`）、LowTempAnalysis v2.55.0、Magic Tool v0.65.0。

- `inspectr_launcher.py` 多一段「Yeep Hub：即時數據、軟體之間」：不用 yeep-core，照 Yeep Hub `docs/integration.md` 的檔案格式自己讀寫
  （`yeep_dir`、`write_hub_status`、`yeep_announce`、`take_messages`、`find_recent`、`file_from_messages`；兩個 launcher 這一段一樣，改的時候兩邊一起改）。
- 最近開過的檔記在這台電腦的資料夾（`recent_dbs.json`，最多 15 個、只留還在的）；Yeep Hub 卡片只放檔名和 context（db、檔名開頭像樣品編號就放 sample），不放完整路徑。
- 收件匣只收 open，名字只在最近開過的檔裡比對（db 同名，大小寫不分），找不到就說一聲、照平常打開；不會拿訊息開任意路徑。拿走時記一筆 `_log.jsonl`（Yeep Hub「軟體間」的「已收到」）。
- `yeep_on_start`（`main` 在 `start_splash` 之後、import plottr 之前）：這次沒指定 .db 而收件匣有 → 加 `--dbpath`；有 .db → 記下來、寫卡片。`db_from_argv` 認 `--dbpath x`、`--dbpath=x`、單獨的 .db。
- 測試：`tests/test_yeep.py`（測試時 INSPECTR_DATA_DIR 指到暫存，沒設 Yeep 的環境變數也不碰真的 Yeep Hub）。

## 2026-12-15 v1.5.7（Yeep Hub 對話）：用完的 claim 分支由 GitHub Actions 自動刪｜狀態：已推 pending

使用者 00:10「除了 Tallomi 都加上去吧」：Claude 在雲端刪不了分支（代理擋，HTTP 403），`claim/` 分支一直留著要使用者手動刪。只加 CI，Inspectr 本身沒有改。

- `.github/workflows/claim-cleanup.yml`、`.github/claim_cleanup.py`（各 Yeep repo 同一份）：每次推 pending／發佈到 main 時，從 commit 第一行找出最大的版本號，
  `claim/<版本>` ≤ 它的刪掉，比較大的留著；只碰 `claim/x.y.z`，`claude/*`、main、pending 都不動。`tests/test_claim_cleanup.py`。
- 兩個 launcher 這次不一樣：Inspectr 1.5.6 已經發佈，所以是 1.5.7；Notebook Launcher 1.2.3 還沒發佈，併進同一版。

## 2026-12-14 v1.5.6 追加（Yeep Hub 對話）：收更新留下最後幾行、從 Yeep Hub 收時不再問｜狀態：已推 pending

使用者 22:16 貼回 Yeep Hub 的改進清單第 1、2 項。v1.5.6 還沒發佈，併進同一版。

- `tools/receive_update.ps1`：`Say` 同時把印出來的字記在 `$script:Said`；`Mark-Finish` 多寫 `tail`（最後 30 行，`Said-Tail`）到 `.git/yeep-receive.json`，
  格式和 yeep-core 1.5.0 receivemark 一樣（Yeep Hub v0.11.0 起在卡片、通知、AI 說原因）。
- `Confirmed-In-Hub`：`YEEP_RECEIVE_BY=yeephub` 而且 `YEEP_RECEIVE_CONFIRMED=1`（Yeep Hub 按「收更新」前問過你，不是 AI 叫的）→ 不再 `Read-Host`「收下並發佈？」。
  直接在資料夾雙擊沒有這個變數，照舊問。Yeep Hub 看到這個檔案裡有 `YEEP_RECEIVE_CONFIRMED`（`apps.json` 的 `owner.confirm_marker`）才在背景收。
- 兩個 launcher 的 `receive_update.ps1`、`tests/test_receiver.py` 一模一樣（`test_last_lines_kept_and_hub_confirmed`）。

## 2026-12-14 v1.5.6 yeep.json（Yeep Hub 認得這個資料夾）｜狀態：已推 pending

- 16:44 追加：推 pending 之前的檢查 `tools/prepush.py`（從 yeep-core 1.3.0 整份複製成 `tools/prepush_core.py`；launcher 同版號可以（只更新 main），那版的 tag 已經在就要改版號）：版本號要比 main 新（收過的版號不再推）、接在最新的 pending 和 main 後面。CLAUDE.md／AGENTS.md 加一條。只給 Claude 推之前用，不影響軟體本身。

- 13:15 追加：收更新等雲端測試時，要等的測試都過了也再查 `actions/runs?head_sha=`：有 workflow 還在排隊（例如之後加了 AI 審查）就繼續等（`Get-QueuedWorkflows`、`Invoke-GhApi`）。測試 `queued_workflow`（Windows CI）。

- **收更新兩邊互相提醒**（使用者 12:29、12:35）：`tools/receive_update.ps1` 加 `Mark-*`（格式和 yeep-core receivemark、Yeep Hub 一樣，寫 `.git/yeep-receive.json`）：
  另一邊正在收（pid 還在、三小時內）→ `busy` 不開始；開始時印上次收更新；`Finish` 時記結果（沒東西可收不蓋掉）。`YEEP_RECEIVE_BY=yeephub` 是 Yeep Hub 跑的。
  兩個 launcher 的 ps1、tests/test_receiver.py 一樣。PowerShell 只能在雲端 Windows 測（本機沒有 pwsh）。CLAUDE.md／AGENTS.md 加規則。

- 使用者要每個 Yeep 軟體都放一份 `yeep.json`（YeepHub v0.7.0 起的格式，見 YeepHub 的 `docs/integration.md`）：
  Yeep Hub 的「加入既有資料夾」和打開時自動找都靠它認得這是 Inspectr、怎麼打開、版本號在哪。
- `yeep.json`（新）：用 YeepHub 的 `tools/make_yeep_json.py inspectr` 產生（id 跟 YeepHub 的 apps.json 一樣，只是「這個軟體裝在這裡」）。
- 包進 zip：`.github/workflows/test.yml` 兩個 Package 步驟的 Copy-Item 加 `yeep.json`（release.yml 發佈的就是這個 zip）；`apply_update` 會把 zip 裡的檔案都放進安裝資料夾。
- 第一次推上去 test-macos 失敗：Mac 的工作也設了 `PACKAGE_ZIP`（指到 .app 的 zip，本來就不放 yeep.json），測試卻檢查裡面要有；改成只檢查 Windows 的 zip（檔名含 windows）。不是重跑碰運氣。
- `tests/test_files.py::test_yeep_json_for_yeep_hub`：格式、路徑不能跑出去、版本號 regex 讀得到、兩個 Copy-Item 都有、CI 上 zip 裡真的有。
- CLAUDE.md／AGENTS.md「打包進 zip 的只有」加 `yeep.json`。
- 不寫即時數據（使用者只要 Tallomi、LowTempAnalysis、Magic Tool 寫）。Mac 的 .app 裡還沒放。
- 追加（同一版、還沒收；使用者 12:03 收 Yeep Hub 遇到「rate limit exceeded」、同意借用已登入的 GitHub 帳號）：`tools/receive_update.ps1` 加 `Get-GhToken`（`git credential fill`，不跳視窗、只放記憶體、只用在 api.github.com；`YEEP_NO_GH_TOKEN=1` 關）、`Get-RateReset`、`Reset-Text`；`Get-CheckRuns` 借用登入、401 不借用再試；`Wait-Checks` 遇到查詢次數用完就等到恢復（超過原本的時間再多 45 分鐘才停，結果 `ci_ratelimit`），讀不到再試 5 次。`-ChecksFile` 可以寫 `rate_limited` 模擬。`tests/test_receiver.py` 一項（Windows 才跑）、ENV 設 `YEEP_NO_GH_TOKEN=1`。兩個 launcher 的 receive_update.ps1 一模一樣。
- 追加（同一版、還沒收）：Mac 的 .app 也放 yeep.json：新檔 `macos/yeep.json`（launch = Contents/MacOS 的執行檔、version = Contents/Resources 的 .py，路徑相對於 .app），`macos/make_app.py` 的 RESOURCES 加它；Yeep Hub v0.9.0 的 `localapps` 會從 `X.app/Contents/Resources/yeep.json` 讀、把「裝在哪」換成 .app 所在的資料夾。測試 `test_mac_yeep_json_inside_app`（實際 build 一個 .app 檢查）、CI 的 Mac zip 也檢查。
- 沒推 `claim/v1.5.6`：Claude 的環境刪不了 GitHub 上的分支，推了會留一個要使用者手動刪的；同一個對話一次只做一個軟體。

## 2026-12-12 v1.5.5 整合第 1 階段：「正在啟動」小視窗、共用規則（主對話的整合任務）

- 佔號：`claim/v1.5.5`（2026-12-12 11:56 UTC 開工）。推上 pending 後要刪，但 Claude 的環境刪不了 GitHub 上的分支（`git push --delete` 和 API 都被擋），請使用者在 GitHub 的 Branches 頁刪掉 `claim/v1.5.5`（`release/v1.5.1` 也還在、也可以刪）；之後的對話看到它還在、而 pending／main 已經是 v1.5.5 以上，就當作沒人佔。
- 雲端測試（test-windows、test-windows-py39、test-macos）第一次就全過（commit 5c0d853）。
- **「正在啟動」小視窗（Windows）**：以前 import plottr / qcodes / Qt 的那幾秒（第一次或硬碟慢時更久）什麼都沒有。
  `inspectr_launcher.py` 新增 `start_splash()` / `stop_splash()` / `run_splash()` / `splash_command()` / `windowless_python()`：
  另開子行程 `pythonw inspectr_launcher.py --inspectr-splash <秒數>`（Tk，標準函式庫）顯示「正在啟動 Inspectr…」＋進度條；
  超過 0.5 秒（`SPLASH_DELAY`）才出現。關掉的時機：第一個 Inspectr 視窗的 Show 事件（`use_inspectr_identity()` 的 WindowTagger）、
  QApplication 建好後 3 秒（`QTimer.singleShot`，保險）、`report_startup_error()` / `report_runtime_error()` 開頭（才不會蓋住要問使用者的訊息框）、
  `main()` 的 finally、主行程結束（子行程的 stdin 斷掉），最多 `SPLASH_LIFETIME` 120 秒。設定模式（`--inspectr-settings`）和 macOS 不開；`INSPECTR_NO_SPLASH` 可關。
  為什麼用子行程：plottr 要在主行程的主執行緒 import（Qt / DLL 搜尋），用執行緒風險大；子行程讓主行程的啟動流程完全不變。做法和 notebook-launcher v1.2.2 相同，第 3 階段合併成 Yeep Hub 時共用。
- **設定視窗在 1366×768、125% 時「關閉」跑到螢幕外**：這邊的設定視窗是 plottr 的 Qt（`run_settings_dialog()`），雲端測試和這次的環境都沒有 Qt / plottr，
  沒辦法實際開來測，**這次沒做**。做法：各 group 放進 `QScrollArea`（`setWidgetResizable(True)`），「關閉」那列留在外面的版面最下面，
  `dialog.resize()` 高度不超過 `QApplication.primaryScreen().availableGeometry()`。要測得先在 CI 裝 PyQt5（要問使用者）。
- **游標放最後（使用者 2026-12-11 規則）**：這個 launcher 自己沒有文字輸入框（設定視窗只有下拉選單、勾選框、按鈕；plottr 的視窗不是我們的），沒有要改的；
  規則寫進 CLAUDE.md，以後加 `QLineEdit` 時照做。「展開／收起」：沒有，略過。
- `CLAUDE.md` / `AGENTS.md`：固定規則加「游標放最後」「展開／收起點整列」「測試暫存資料用完就刪」；加「好幾個對話同時更新」整節；測試段落加 GUI 測試說明。這份 worklog 最上面加「## 進行中」。
- `tests/conftest.py`：測試資料夾（`launcher_test_data_…`）整輪跑完刪掉。
- 新增 `tests/test_gui.py`（7 個；開真的視窗的 4 個在沒有顯示器時略過，Linux 用 xvfb-run）：小視窗出現與關閉、快速開啟不出現、超過時間自己關、
  `start_splash` / `stop_splash`、`INSPECTR_NO_SPLASH`、啟動錯誤先關小視窗再跳訊息、子行程跑的是 launcher 自己。`tests/test_files.py`：共用規則、「進行中」。
- 版本號 1.5.5（`tools/versions.py`）、`CHANGELOG.md`、`docs/使用說明.txt`、`docs/README.md`。
- 還沒做：設定視窗可捲動（上面）；沒有在真的「有 plottr 的 Windows」實機看過小視窗換成 Inspectr 視窗的那一下（雲端只測小視窗本身）。

## 2026-12-07 Release 說明空白的 bug、刪掉舊分支（版本號不變：v1.5.4）

- **Release 說明是空的（v1.5.4 第一次遇到）**：`release.yml` 呼叫 `tools/versions.py --notes "$TAG"`，TAG 是 `v1.5.4`，
  但 `notes()` 只認 `1.5.4`，所以印出空白，`gh release create --notes-file` 就發了空白說明的 Release。
  12-06 建流程時就有，這是第一次推標籤發版才遇到。
- `tools/versions.py`：`notes()` 去掉開頭的 `v`。`tests/test_versions.py`：`--notes v9.8.7`、`notes("v" + VERSION)` 也要讀得到。
- `.github/workflows/release.yml`：說明是空的就 `exit 1`、不發佈；Release 已存在時，說明「只有空白或換行」也算空的，會補上。
  `tests/test_files.py`：`test_the_release_never_publishes_empty_notes`。
- v1.5.4 的 Release 說明要使用者在 GitHub 手動貼上（重跑 release.yml 會用 v1.5.4 那個 commit 裡舊的 versions.py，補不上）。
- 分支 `release/v1.5.1` 可以刪（Qt 修正已在 v1.5.4 移植；使用者 2026-12-07 同意）。Claude 的工作環境不能刪 GitHub 上的分支（git push --delete 和 API 都被擋），請使用者在 GitHub 的 Branches 頁刪；之後的對話看到它還在，可以再提醒。

## 2026-12-07 v1.5.4 plottr 找不到 Qt 套件時詢問安裝 PyQt5（會發 Release）

- 從分支 `release/v1.5.1`（2026-12-04，另一個對話，commit 1883b92，從沒併入 main）移植 Qt 那段到目前的 main。
  那個分支另外兩項（macOS app、整理資料夾）main 早就有了，所以只搬 Qt。分支本身沒有刪，使用者確認後可以刪。
- `inspectr_launcher.py`：新增 `QT_MODULES`、`is_qt_binding_problem()`（qtpy 的 `QtBindingsNotFoundError` 或訊息
  「No Qt bindings could be found」）、`qt_package_for_plottr(requirements=None)`（看 plottr 的相依決定 PyQt5 / PySide6 / …，
  只在 extra 裡的不算，沒寫就用 PyQt5；參數是為了測試）、`handle_missing_qt()`（沒裝 → 問要不要裝；裝了卻載入失敗 →
  問要不要 `--force-reinstall`；按「否」顯示指令；`INSPECTR_PIP_ROUND` 防止無限重裝）。
- `report_startup_error()`：Qt 問題排在最前面（qtpy 的錯誤是 ImportError，不是 ModuleNotFoundError，也不含「DLL load failed」）；
  沒修好就照舊 `offer_update_after_failure()` 檢查新版。和舊分支不同：舊分支在 `main()` 呼叫 `background_update_check`，
  目前的 main 已經有 `offer_update_after_failure`，沒有搬那段。
- 新增 `tests/test_startup_errors.py`（16 個）：判斷 Qt 問題、選 Qt 套件、問了才裝、按否不裝、重裝、裝失敗不重開、不會無限重裝、
  啟動錯誤導到 Qt 處理。
- 版本號 1.5.4（`tools/versions.py`）、`CHANGELOG.md`、README、`docs/使用說明.txt`、`docs/README.md`、`CLAUDE.md` / `AGENTS.md`
  （會改動環境的功能多了 Qt）。
- 還沒做：沒有在真的「pip 裝 plottr、沒有 Qt」的環境實際開過 Inspectr（雲端測試只測函式）。

## 2026-12-07 加入 docs/worklog.md（版本號不變：v1.5.3）

- 新增 `docs/worklog.md`（這份），規則和 Magic Tool 一樣；`CLAUDE.md`、`AGENTS.md` 固定規則第一條：
  開始改之前先讀 worklog、看 `pending` / `claude/*` 分支，改完記進 worklog。`docs/README.md` 開頭加連結。
- 往回補了到目前為止每一版的紀錄（下面）。
- `tests/test_files.py`：`docs/worklog.md` 要存在，`CLAUDE.md` 要提到它。
- 為什麼：使用者在好幾個對話改不同的軟體，每個 repo 的對話都要看得到別的對話做過什麼。
- 原本記的待決定（分支 `release/v1.5.1` 的 Qt 修正）已在 v1.5.4 移植，見最上面 v1.5.4 那段。

## 2026-12-07 收更新也等 pending 新加的雲端測試（版本號不變：v1.5.3）

- `tools/receive_update.ps1`：要等的雲端測試 = 這台電腦的 `tools/release.json` 加上 pending 裡的（`Checks-At`，取聯集，
  存在 `$script:NeedChecks`，`Summarize-Checks` 改用它）。
- 為什麼：上一版把 `test-windows-py39` 加進 `release.json`，但收更新是用電腦上舊的 release.json，
  那一次只等了 test-windows、test-macos。取聯集而不是只用 pending 的：pending 少列也不會略過電腦原本就在等的測試。
- `tests/test_receiver.py`：新加的測試還在跑 / 沒通過就不收；pending 不能拿掉電腦已經在等的測試。
  `World.pending(checks=...)` 可以改那一版的 release.json。
- `發佈與更新.md`：雲端測試的說明。

## 2026-12-07 CLAUDE.md、AGENTS.md、docs/README.md、雲端 Python 3.9（版本號不變：v1.5.3）

- 新增 `CLAUDE.md` 與 `AGENTS.md`（內容完全相同，`tests/test_files.py` 檢查）、`docs/README.md`（架構、環境、
  啟動器用哪個環境、設定與紀錄、測試、常見問題）。
- `.github/workflows/test.yml`：新增 `test-windows-py39`（量測電腦是 Python 3.9 + qcodes 0.38.1），
  步驟同 test-windows 但不上傳 zip（`release.yml` 合併 artifact 時不會撞名）；`tools/release.json` 的 `checks` 加上它。
- 打包只放 `docs/*.txt`（使用說明），`docs/README.md` 不進 zip；`test_the_zip_has_no_developer_documents` 檢查。
- 3.9 第一次就抓到：`tests/test_receiver.py` 用了 `Path.write_text(newline=)`（3.10 才有），改成 `write_bytes`。
- 使用者決定：只改文件時維持原版號，收更新只移動 main、不發 Release。
- 還沒做：3.9 的雲端測試沒有裝 qcodes 0.38.1 / plottr；「禁止安裝套件」的設定等量測電腦要用時再做。

## 2026-12-06 pending → 收更新.bat 流程（另一個對話）

- `.github/workflows/test.yml`：推到 `pending` 或 `claude/*` 時，Windows 編譯 exe、Mac 做出 app、打包 zip、跑全部測試，zip 實際安裝一次。
- `.github/workflows/release.yml`：推上版本 tag 時用測過的 zip 建 Release（說明取自 `CHANGELOG.md`）；可以 dry_run 只演練。
- `收更新.bat` + `tools/receive_update.ps1`：確認雲端測試全過 → main 移到 pending → 版本號較新才推 tag；
  等待時顯示大約還剩幾分鐘；從 pending 開的 Pull Request 不重跑測試，「略過」不算通過。
- `tools/versions.py`（所有版本號一起改、一起檢查）、`tools/release.json`、`CHANGELOG.md`、`發佈與更新.md`、`tests/`。

## 2026-12-03 v1.5.3 工作列 / 開始功能表圖示變空白

- 原因：資料夾從「下載」搬到 `D:\` 後，Windows 只更新捷徑的目標、沒更新圖示路徑，舊資料夾刪掉後圖示就空白。
- `src/inspectr.c`：每次開啟 `repair_links()` 修正自己的捷徑（開始功能表、桌面、傳送到、工作列 / 開始功能表釘選的任何 .lnk），
  圖示或目標指向不存在或舊位置的 Inspectr.exe 就改成現在的位置，`SHChangeNotify` 重新整理圖示；
  `registered_exe_gone()`：登記的 exe 不在了（資料夾搬走）就安靜地 `install(1)` 重建。
- 注意：自動更新一天只檢查一次，當天發佈的修正隔天才會到同事電腦（「立即檢查更新」不受限制）。

## 2026-12-01 v1.5.2 修正 v1.5.1 的自動修復

- `handle_dll_load_error()`：套件名稱改從 .pyd 路徑取（`matplotlib\ft2font.pyd` → matplotlib），
  ImportError 的 name 只有 `ft2font`，v1.5.1 因此去 `pip install ft2font`。
- 缺 conda 套件的 DLL（實例：同事電腦缺 `raqm-0.dll`）：從 conda 套件快取找提供它的套件，找不到查表（raqm → libraqm）；
  依序試 conda 補裝（原 channel，再 conda-forge）→ conda 重裝原套件 → pip 重裝（鎖定原版本）。
- `find_conda()` 也找得到 `~\.conda\envs` 裡的環境用的 conda（conda-meta\history、environments.txt、PATH、常見位置）。

## 2026-12-01 v1.5.1 「DLL load failed while importing ft2font」

- 啟動前 `prepare_windows_dll_search()` 用 `os.add_dll_directory` 加入環境的 DLL 資料夾（Python 3.8+ 不用 PATH 找
  .pyd 依賴的 DLL）；`Inspectr.exe` 設 `CONDA_DLL_SEARCH_MODIFICATION_ENABLE=1`。
- DLL 錯誤時讀 .pyd 匯入表（`pe_imports`、`missing_dlls`）找出缺哪個 DLL；缺 VC++ 執行階段開微軟官方下載。
- 啟動失敗時也檢查 GitHub 有沒有新版（`offer_update_after_failure`）。
- 整理 repo：之前用網頁上傳的檔案都在最外層，v1.5.0 的 exe 其實是用 `src/` 裡舊的 v1.4.0 原始碼 build 的；
  搬回 `src/`、`macos/`、`docs/`、`.github/workflows/`。
