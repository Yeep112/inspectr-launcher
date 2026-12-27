# 更新紀錄

每一版改了什麼，最新的放最上面。發佈時（收更新.bat → GitHub Actions）最新一段會變成 GitHub Release 的說明，
同事收到更新時看到的就是這段。格式：「## vX.Y.Z」標題，下面條列。

## v1.6.5

- 功能沒有改變：只更新開發用的規則（測試通過的不重跑，被打斷只補跑剩下的）

## v1.6.4

- 功能沒有改變（開發者收更新時多一道檢查）：只更新開發用的規則（分享出去的一律是使用者介面，和擁有者分開）

## v1.6.3

- 功能沒有改變：只更新開發用的規則（隱私要從技術上擋住，不需要的資料從源頭就不給）

## v1.6.2

- 功能沒有改變：只更新開發用的規則（要改的東西會涉及使用者隱私時，一定先問、沒同意就不做）

## v1.6.1

- 啟動時偶爾出現「cannot import name … partially initialized module」（電腦一時讀不到檔案，例如防毒軟體正在掃描）：Inspectr 會自動再試一次，不再跳出錯誤視窗
- 打開 .db 出現「disk I/O error」「database is locked」時，錯誤視窗會說明可能的原因；檔案在 Google Drive、SynologyDrive、OneDrive 或網路磁碟上時，可以一鍵「複製到這台電腦再打開」（原本的檔案不會改動）
- 某個軸只有一個點的量測（例如 2D 掃描剛開始），plottr 的 Grid 會自動改用「No grid」，圖可以正常畫出來
- 錯誤紀錄裡重複的錯誤只寫一次，後面只記出現幾次，紀錄檔不會再被同一個錯誤塞滿

## v1.6.0

- Yeep Hub 的 Inspectr 卡片多「最近打開」的 .db 名稱（只有檔名）
- Yeep Hub 可以「用 Inspectr 打開（P038_RT）」：例如在 LowTempAnalysis 的卡片「⋯」選它，Inspectr 會在你最近開過的 .db 裡找同名的打開；找不到會說一聲、照平常打開

## v1.5.7

- 收更新（開發者用）：多個 Claude 對話同時改時用來佔版本號的 claim 分支，推上 pending 之後由 GitHub 自動刪掉，不用再手動刪；Inspectr 本身沒有改變

## v1.5.6

- 收更新（開發者用）：收完把最後幾行記下來，在資料夾雙擊收的那次沒發佈，Yeep Hub 也說得出原因；從 Yeep Hub 收時（Yeep Hub 已經問過你）不再問「收下並發佈？」，Yeep Hub 可以在背景收
- 安裝資料夾多一個 `yeep.json`：Yeep Hub 可以用「加入既有資料夾」或自動找到 Inspectr 裝在哪裡
- Mac：`Inspectr.app` 裡也放了 `yeep.json`（Contents/Resources），Mac 上的 Yeep Hub 選 .app 或它所在的資料夾都認得
- 收更新（開發者用）查 GitHub 時借用這台電腦 GitHub Desktop／Git 已經登入的帳號；GitHub 查詢次數用完時會說幾點恢復、等到那時候，不會直接停
- 收更新（開發者用）：在資料夾雙擊收更新.bat 和從 Yeep Hub 收互相提醒——一邊正在收另一邊不會同時開始；開始時會說上次是誰、幾點收了哪一版

## v1.5.5

- 開啟時先出現「正在啟動 Inspectr…」小視窗，Inspectr 視窗出現時自己關掉（以前載入 plottr 的那幾秒什麼都看不到，容易以為沒反應又多按幾次）

## v1.5.4

- plottr 找不到 Qt 圖形介面套件時（用 pip 安裝的 plottr 不會附帶 Qt），會詢問要不要安裝 PyQt5（或 plottr 指定的 Qt 套件），裝好自動重新開啟
- Qt 套件已經裝了卻載入失敗（檔案損壞或版本衝突）時，會詢問要不要重新安裝
- 不想讓 Inspectr 安裝也可以按「否」，會顯示可以自己輸入的指令

## v1.5.3

- 目前的版本（更早的版本請看 GitHub 的 Releases 頁）
