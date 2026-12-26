<#
  收更新（只有開發者用）：Claude 把測試過的新版本放在 GitHub 的 pending 分支，你雙擊「收更新.bat」就會：
    1. 下載 pending
    2. 確認 GitHub 上的雲端測試（真的 Windows + Mac）全部通過；還在跑就等，沒通過就不發佈
    3. 由電腦上現在這一版檢查新版（tools\gate_check.py）：多了連網、叫別的程式，或改到收更新本身，就列給你看，按 Y 才繼續
    4. 把 main 移到 pending（只接受直接往前接，不會合併出新東西）
    5. 版本號比 GitHub 上最新的 Release 新：推上版本標籤（例如 v1.5.4），
       GitHub 就會打包 Windows、Mac 的 zip 發佈 Release，同事電腦上的程式會自己更新
       版本號沒變：只更新 GitHub 上的程式，同事不會收到更新
  任何一步沒過就停下來，GitHub 上什麼都不會改，你的資料夾也會回到原本的樣子。
  設定在 tools\release.json。要等的雲端測試 = 這台電腦的 release.json 加上 pending 裡的 release.json（取聯集），
  所以 pending 新加的測試當次就會被等，原本就有的測試也不會被略過。
#>
[CmdletBinding()]
param(
    [switch]$Yes,                       # 不問「收下並發佈？」
    [string]$ChecksFile = '',           # 測試用：用這個 JSON 當作雲端測試結果，不連 GitHub
    [int]$MaxWaitSeconds = 900,         # 雲端測試還在跑：最多等這麼久
    [int]$PollSeconds = 30,
    [switch]$NoReleaseWait,             # 推完不等 GitHub 打包
    [string]$ResultFile = ''            # 結果寫成 JSON（給測試或其他程式讀）
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Cfg = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'release.json'), [Text.Encoding]::UTF8) | ConvertFrom-Json
$Result = [ordered]@{ state = 'started'; version = $null; tag = $null; pending = $null; message = '' }
$OldOutEnc = [Console]::OutputEncoding

$script:Said = New-Object System.Collections.Generic.List[string]   # 印出來的最後幾行：收完存進 .git/yeep-receive.json（Yeep Hub 看得到沒發佈的原因）
function Say([string]$Text) {
    Write-Host $Text
    foreach ($ln in ("$Text" -split "`r?`n")) { $script:Said.Add($ln) }
    while ($script:Said.Count -gt 200) { $script:Said.RemoveAt(0) }
}

# Yeep Hub 按「收更新」前已經問過你（不是 AI 叫的）：環境變數 YEEP_RECEIVE_CONFIRMED=1，這裡就不再問「收下並發佈？」，
# Yeep Hub 才能在背景跑。直接在資料夾雙擊沒有這個變數，照舊會問。
function Confirmed-In-Hub {
    return ("$env:YEEP_RECEIVE_BY".Trim().ToLower() -eq 'yeephub') -and ("$env:YEEP_RECEIVE_CONFIRMED".Trim() -eq '1')
}

function Said-Tail {
    $lines = @($script:Said | ForEach-Object { $t = "$_".TrimEnd(); if ($t.Length -gt 300) { $t.Substring(0, 300) } else { $t } })
    $n = $lines.Count
    while ($n -gt 0 -and $lines[$n - 1] -eq '') { $n-- }
    if ($n -le 0) { return @() }
    $start = [Math]::Max(0, $n - 30)
    return @($lines[$start..($n - 1)])
}

function Save-Result([string]$State, [string]$Message) {
    $Result.state = $State
    $Result.message = $Message
    if ($ResultFile) {
        $json = $Result | ConvertTo-Json -Depth 4
        [IO.File]::WriteAllText($ResultFile, $json, (New-Object Text.UTF8Encoding $false))
    }
}

# ---- 兩邊收更新互相提醒（使用者 2026-12-14）：資料夾雙擊收更新.bat 和 Yeep Hub（同一個 bat，多設 YEEP_RECEIVE_BY=yeephub）
#      用 .git\yeep-receive.json 知道對方（格式和 yeep-core receivemark、Yeep Hub 讀的一樣）：另一邊正在收就不開始，收完記下誰收了哪一版
$script:MarkStarted = $false
$script:MarkPrev = $null
$MarkStaleSeconds = 3 * 3600

function Mark-Path {
    $git = Join-Path $Root '.git'
    if (Test-Path -LiteralPath $git -PathType Container) { return (Join-Path $git 'yeep-receive.json') }
    return (Join-Path $Root '.yeep-receive.json')
}

function Mark-Now { return [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0 }

function Mark-Read {
    try {
        $p = Mark-Path
        if (-not (Test-Path -LiteralPath $p)) { return $null }
        return ([IO.File]::ReadAllText($p, [Text.Encoding]::UTF8) | ConvertFrom-Json)
    } catch { return $null }
}

function Mark-Write($Rec) {
    try {
        $p = Mark-Path
        $tmp = "$p.tmp"
        [IO.File]::WriteAllText($tmp, ($Rec | ConvertTo-Json -Depth 4 -Compress), (New-Object Text.UTF8Encoding $false))
        Move-Item -LiteralPath $tmp -Destination $p -Force
    } catch { }
}

function Mark-Hm($Epoch) {
    try {
        $t = [DateTimeOffset]::FromUnixTimeMilliseconds([long]([double]$Epoch * 1000)).ToLocalTime()
        if ($t.Date -eq [DateTime]::Now.Date) { return $t.ToString('HH:mm') }
        return $t.ToString('MM/dd HH:mm')
    } catch { return '?' }
}

function Mark-Who($By) { if ("$By" -eq 'yeephub') { return 'Yeep Hub' } else { return '資料夾的收更新' } }

function Mark-Busy($Rec) {
    if ($null -eq $Rec -or "$($Rec.state)" -ne 'running') { return $false }
    try { if ((Mark-Now) - [double]$Rec.started -ge $MarkStaleSeconds) { return $false } } catch { return $false }
    if ("$($Rec.pid)" -eq "$PID") { return $false }
    try { return [bool](Get-Process -Id ([int]$Rec.pid) -ErrorAction Stop) } catch { return $false }
}

function Mark-Start {
    $prev = Mark-Read
    if (Mark-Busy $prev) {
        $v = if ($prev.version) { " v$($prev.version)" } else { '' }
        Finish 'busy' "$(Mark-Who $prev.by)正在收這個軟體的更新$v（$(Mark-Hm $prev.started) 開始）：等它跑完再收，不要同時收。" 1
    }
    if ($prev -and "$($prev.state)" -eq 'done') {
        $v = if ($prev.version) { " v$($prev.version)" } else { '' }
        $res = @{ published = '已發佈'; not_published = '沒有發佈' }["$($prev.result)"]
        Say "（上次收更新：$(Mark-Hm $prev.finished) 從$(Mark-Who $prev.by)收了$v$(if ($res) { "（$res）" })）"
    }
    $script:MarkPrev = $prev
    $by = if ("$env:YEEP_RECEIVE_BY".Trim().ToLower() -eq 'yeephub') { 'yeephub' } else { 'folder' }
    Mark-Write ([ordered]@{ state = 'running'; by = $by; pid = $PID; version = ''; started = (Mark-Now) })
    $script:MarkStarted = $true
}

function Mark-Finish([string]$State) {
    if (-not $script:MarkStarted) { return }
    $script:MarkStarted = $false
    if (-not $Result.version -or $State -eq 'nothing') {      # 沒有東西可收：不蓋掉上一次的紀錄
        if ($script:MarkPrev) { Mark-Write $script:MarkPrev }
        else { try { Remove-Item -LiteralPath (Mark-Path) -Force -ErrorAction Stop } catch { } }
        return
    }
    $cur = Mark-Read
    $by = if ($cur -and $cur.by) { "$($cur.by)" } else { 'folder' }
    $started = if ($cur -and $cur.started) { $cur.started } else { (Mark-Now) }
    $res = if ($State -in @('published', 'tagged', 'main_updated')) { 'published' } else { 'not_published' }
    Mark-Write ([ordered]@{ state = 'done'; by = $by; version = "$($Result.version)"; started = $started;
                            finished = (Mark-Now); result = $res; note = $State; tail = @(Said-Tail) })
}

function Finish([string]$State, [string]$Message, [int]$Code) {
    Say ''
    Say $Message
    Mark-Finish $State
    Save-Result $State $Message
    try { [Console]::OutputEncoding = $OldOutEnc } catch { }
    exit $Code
}

# ---------------------------------------------------------------- git
function Find-Git {
    if ($env:RECEIVE_GIT) { return $env:RECEIVE_GIT }
    $cmd = Get-Command git -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { return $cmd.Path }
    $cands = @()
    foreach ($name in @('ProgramFiles', 'ProgramFiles(x86)', 'ProgramW6432')) {
        $base = [Environment]::GetEnvironmentVariable($name)
        if ($base) { $cands += (Join-Path $base 'Git\cmd\git.exe') }
    }
    if ($env:LOCALAPPDATA) {
        $cands += (Join-Path $env:LOCALAPPDATA 'Programs\Git\cmd\git.exe')
        $desktop = Join-Path $env:LOCALAPPDATA 'GitHubDesktop'
        if (Test-Path -LiteralPath $desktop) {
            $apps = Get-ChildItem -LiteralPath $desktop -Directory -Filter 'app-*' -ErrorAction SilentlyContinue |
                Sort-Object -Descending { try { [version]($_.Name -replace '^app-', '') } catch { [version]'0.0' } }
            foreach ($a in $apps) { $cands += (Join-Path $a.FullName 'resources\app\git\cmd\git.exe') }
        }
    }
    foreach ($p in $cands) { if (Test-Path -LiteralPath $p) { return $p } }
    return $null
}

function G {
    # 執行 git；回傳 @{ Code; Out }。失敗會丟出錯誤，除非加 -AllowFail。
    # 刻意不用 param()：git 的 -q、--verify 這些參數要原樣傳給 git，不能被 PowerShell 當成自己的參數。
    $GitArgs = @($args | ForEach-Object { "$_" })
    $allow = $false
    if ($GitArgs -contains '-AllowFail') { $allow = $true; $GitArgs = @($GitArgs | Where-Object { $_ -ne '-AllowFail' }) }
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'            # git 寫到 stderr 的訊息不是錯誤
    try {
        $lines = & $script:GitExe @GitArgs 2>&1 | ForEach-Object { "$_" }
        $code = $LASTEXITCODE
    } finally { $ErrorActionPreference = $old }
    $out = (@($lines) -join "`n").Trim("`r", "`n")         # 只去掉前後空行，保留第一行的縮排
    if ($code -ne 0 -and -not $allow) { throw "git $($GitArgs -join ' ') 失敗（$code）：$out" }
    return @{ Code = $code; Out = $out }
}

# 檢查新版要用 Python（3.9 以上）。一個一個試，真的跑得起來才算（Windows 的 python.exe 可能只是打開商店的空殼）
function Find-Python {
    $cands = @()
    $probe = 'import sys; print(sys.executable if sys.version_info >= (3, 9) else str())'
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        foreach ($n in @('py', 'python', 'python3')) {
            foreach ($c in @(Get-Command $n -CommandType Application -ErrorAction SilentlyContinue)) { $cands += $c.Path }
        }
        if ($env:LOCALAPPDATA) {
            $cands += (Join-Path $env:LOCALAPPDATA 'Python\bin\python.exe')
            $cands += @(Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python3*\python.exe') -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
        }
        foreach ($base in @($env:USERPROFILE, $env:LOCALAPPDATA, $env:ProgramData)) {
            if ($base) { foreach ($d in @('anaconda3', 'miniconda3')) { $cands += (Join-Path $base "$d\python.exe") } }
        }
        foreach ($p in $cands) {
            if (-not (Test-Path -LiteralPath $p)) { continue }
            try {
                $lines = @(& $p -I -X utf8 -c $probe 2>$null)      # 不接 Select-Object -First：5.1 會提早停掉它，結束碼就不對
                $code = $LASTEXITCODE
                $exe = if ($lines.Count -gt 0) { "$($lines[0])".Trim() } else { '' }
                if ($code -eq 0 -and $exe -and (Test-Path -LiteralPath $exe)) { return $exe }
            } catch { }
        }
    } finally { $ErrorActionPreference = $old }
    return $null
}

function Sha([string]$Ref) {
    $r = G rev-parse --verify --quiet "$Ref^{commit}" -AllowFail
    if ($r.Code -ne 0) { return $null }
    return $r.Out
}

# ---------------------------------------------------------------- versions
function Parse-Version([string]$Text) {
    $m = [regex]::Match("$Text", '(\d+)\.(\d+)\.(\d+)')
    if (-not $m.Success) { return $null }
    return [version]("{0}.{1}.{2}" -f $m.Groups[1].Value, $m.Groups[2].Value, $m.Groups[3].Value)
}

function Version-At([string]$Ref) {
    $r = G show "$($Ref):$($Cfg.version_file)" -AllowFail
    if ($r.Code -ne 0) { return $null }
    $m = [regex]::Match($r.Out, '(?m)^VERSION\s*=\s*"(\d+\.\d+\.\d+)"')
    if (-not $m.Success) { return $null }
    return $m.Groups[1].Value
}

function Latest-Tag {
    # GitHub 上最新的版本標籤（v1.5.3 …）；沒有就回傳 $null
    $best = $null
    $r = G ls-remote --tags origin 'refs/tags/v*' -AllowFail
    if ($r.Code -ne 0) { throw "讀不到 GitHub 上的版本標籤：$($r.Out)" }
    foreach ($line in ($r.Out -split "`n")) {
        $m = [regex]::Match($line, 'refs/tags/v(\d+\.\d+\.\d+)$')
        if ($m.Success) {
            $v = [version]$m.Groups[1].Value
            if ($null -eq $best -or $v -gt $best) { $best = $v }
        }
    }
    return $best
}

function Notes-At([string]$Ref, [string]$Version) {
    $r = G show "$($Ref):CHANGELOG.md" -AllowFail
    if ($r.Code -ne 0) { return '' }
    $text = $r.Out -replace "`r", ''
    $m = [regex]::Match($text, "(?ms)^## v$([regex]::Escape($Version))[^\n]*\n(.*?)(?=^## v|\z)")
    if (-not $m.Success) { return '' }
    return $m.Groups[1].Value.Trim()
}

# ---------------------------------------------------------------- cloud tests
$script:NeedChecks = @($Cfg.checks)

function Checks-At([string]$Ref) {
    # 那一版自己的 tools/release.json 列的雲端測試（讀不到就是空的）
    $r = G show "$($Ref):tools/release.json" -AllowFail
    if ($r.Code -ne 0) { return @() }
    try { return @(($r.Out | ConvertFrom-Json).checks | Where-Object { "$_" -ne '' } | ForEach-Object { "$_" }) } catch { return @() }
}

# 查 GitHub 借用這台電腦 GitHub Desktop／Git 已經登入的帳號（2026-12-14，使用者同意；和 yeep-core 的 ghauth 一樣）：
# 沒登入的程式一小時只能查 60 次（Yeep Hub、各軟體的收更新一起算），登入的是 5000 次。
# git credential fill 不跳登入視窗（GIT_TERMINAL_PROMPT=0、GCM_INTERACTIVE=never）；token 只放在這個程式的記憶體，不寫檔、不印。
# YEEP_NO_GH_TOKEN=1 → 不借用（測試一律設）。
$script:GhTokenDone = $false
$script:GhToken = $null
$script:RateReset = $null

function Get-GhToken {
    if ($script:GhTokenDone) { return $script:GhToken }
    $script:GhTokenDone = $true
    if ($env:YEEP_NO_GH_TOKEN) { return $null }
    if ($env:GITHUB_TOKEN) { $script:GhToken = $env:GITHUB_TOKEN.Trim(); return $script:GhToken }
    if ($env:GH_TOKEN) { $script:GhToken = $env:GH_TOKEN.Trim(); return $script:GhToken }
    if (-not $script:GitExe) { return $null }
    try {
        $psi = New-Object Diagnostics.ProcessStartInfo
        $psi.FileName = $script:GitExe
        $psi.Arguments = 'credential fill'
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $psi.RedirectStandardInput = $true
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.EnvironmentVariables['GIT_TERMINAL_PROMPT'] = '0'
        $psi.EnvironmentVariables['GCM_INTERACTIVE'] = 'never'
        $psi.EnvironmentVariables['GIT_ASKPASS'] = ''
        $p = [Diagnostics.Process]::Start($psi)
        $p.StandardInput.Write("protocol=https`nhost=github.com`n`n")
        $p.StandardInput.Close()
        $out = $p.StandardOutput.ReadToEnd()
        if (-not $p.WaitForExit(10000)) { try { $p.Kill() } catch { }; return $null }
        if ($p.ExitCode -ne 0) { return $null }
        foreach ($line in ($out -split "`n")) {
            $l = $line.TrimEnd("`r")
            if ($l.StartsWith('password=') -and $l.Length -gt 9) { $script:GhToken = $l.Substring(9).Trim() }
        }
    } catch { $script:GhToken = $null }
    return $script:GhToken
}

function Get-RateReset($Err) {
    # GitHub 查詢次數用完（HTTP 403／429、X-RateLimit-Remaining = 0）→ 幾點恢復（epoch 秒）；不是 → $null
    try {
        $resp = $Err.Exception.Response
        if ($null -eq $resp) { return $null }
        $code = [int]$resp.StatusCode
        if ($code -ne 403 -and $code -ne 429) { return $null }
        $remaining = $null; $reset = $null
        try { $remaining = $resp.Headers['X-RateLimit-Remaining']; $reset = $resp.Headers['X-RateLimit-Reset'] } catch { }
        if ($null -eq $remaining) {   # PowerShell 7（HttpResponseMessage）
            try { $remaining = ($resp.Headers.GetValues('X-RateLimit-Remaining') | Select-Object -First 1) } catch { }
            try { $reset = ($resp.Headers.GetValues('X-RateLimit-Reset') | Select-Object -First 1) } catch { }
        }
        if ($code -eq 403 -and "$remaining" -ne '0') { return $null }
        if ("$reset" -match '^\d+$') { return [long]$reset }
        return [long]([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() + 3600)
    } catch { return $null }
}

function Reset-Text([long]$Epoch) {
    return [DateTimeOffset]::FromUnixTimeSeconds($Epoch).ToLocalTime().ToString('HH:mm')
}

function Get-CheckRuns([string]$Commit) {
    if ($ChecksFile) {
        $j = [IO.File]::ReadAllText($ChecksFile, [Text.Encoding]::UTF8) | ConvertFrom-Json
        if ($j.rate_limited) {   # 測試用：假裝 GitHub 說查詢次數用完
            $script:RateReset = [long]$j.rate_limited
            throw 'RATE_LIMIT'
        }
    } else {
        $j = Invoke-GhApi "https://api.github.com/repos/$($Cfg.repo)/commits/$Commit/check-runs?per_page=100"
    }
    return @($j.check_runs)
}

function Invoke-GhApi([string]$Uri) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $h = @{ 'User-Agent' = 'launcher-receive'; 'Accept' = 'application/vnd.github+json' }
    $tok = Get-GhToken
    if ($tok) { $h['Authorization'] = "Bearer $tok" }
    try {
        return (Invoke-RestMethod -Uri $Uri -TimeoutSec 20 -Headers $h)
    } catch {
        $resp = $_.Exception.Response
        if ($tok -and $resp -and [int]$resp.StatusCode -eq 401) {
            $script:GhToken = $null          # 登入過期：這次不借用，再問一次
            $h.Remove('Authorization')
            return (Invoke-RestMethod -Uri $Uri -TimeoutSec 20 -Headers $h)
        }
        $reset = Get-RateReset $_
        if ($reset) { $script:RateReset = $reset; throw 'RATE_LIMIT' }
        throw
    }
}

# 這個 commit 還沒跑完的整個 workflow（名字）。要等的測試都過了也要看：之後多了第二個 workflow（例如 AI 審查）、
# 其中一個還在排隊時 job 還沒建出來，check-runs 裡看不到（2026-12-14 Yeep Hub、Magic Tool 就碰過）
function Get-QueuedWorkflows([string]$Commit) {
    if ($ChecksFile) {
        $j = [IO.File]::ReadAllText($ChecksFile, [Text.Encoding]::UTF8) | ConvertFrom-Json
    } else {
        $j = Invoke-GhApi "https://api.github.com/repos/$($Cfg.repo)/actions/runs?head_sha=$Commit&per_page=50"
    }
    return @(@($j.workflow_runs) | Where-Object { $_ -and "$($_.status)" -ne 'completed' } | ForEach-Object { "$($_.name)" })
}

# 平常要跑多久（分鐘）：這一版已經跑完過的就用實際時間，沒有才用這個
$TypicalMinutes = @{ 'test-windows' = 4.0; 'test-windows-py39' = 4.0; 'test-macos' = 1.0 }

function To-Utc($Value) {
    # GitHub 的時間（2026-12-06T09:20:41Z）；PowerShell 7 會先轉成 DateTime，5.1 是字串
    if ($null -eq $Value -or "$Value" -eq '') { return $null }
    if ($Value -is [datetime]) { return $Value.ToUniversalTime() }
    try { return [DateTimeOffset]::Parse("$Value", [Globalization.CultureInfo]::InvariantCulture).UtcDateTime } catch { return $null }
}

function Minutes-Left($Runs, $Waiting, $Need) {
    # 還在跑的那幾台，最慢的那一台大約還要幾分鐘
    $now = (Get-Date).ToUniversalTime()
    $left = $null
    foreach ($name in $Waiting) {
        $done = @($Runs | Where-Object { $_.name -eq $name -and $_.status -eq 'completed' -and $_.conclusion -eq 'success' } | ForEach-Object {
            $a = To-Utc $_.started_at; $b = To-Utc $_.completed_at
            if ($a -and $b -and $b -gt $a) { ($b - $a).TotalMinutes } } | Sort-Object)
        if ($done.Count -gt 0) { $typ = $done[[int][math]::Floor($done.Count / 2)] }
        elseif ($TypicalMinutes.ContainsKey($name)) { $typ = $TypicalMinutes[$name] }
        else { $typ = 3.0 }
        $run = $Need[$name]
        $start = $null
        if ($run -and $run.status -eq 'in_progress') { $start = To-Utc $run.started_at }
        if ($start) { $m = $typ - ($now - $start).TotalMinutes } else { $m = $typ + 0.5 }   # 還在排隊：平常的時間再多一點
        if ($null -eq $left -or $m -gt $left) { $left = $m }
    }
    return $left
}

function Eta-Text($Minutes) {
    if ($null -eq $Minutes -or $Minutes -le 0.25) { return '快好了' }
    if ($Minutes -lt 1) { return '不到 1 分鐘' }
    return "約 $([math]::Ceiling($Minutes)) 分鐘"
}

function Summarize-Checks($Runs) {
    # 每一個必要的測試取最新的一次；回傳 @{ State = success | running | failure | none; Text }
    # 被略過（skipped）的不算：例如從 pending 開的 Pull Request 不重跑測試，那一筆不能蓋掉真正的結果
    $need = @($script:NeedChecks)
    $latest = @{}
    foreach ($r in $Runs) {
        if ($need -contains $r.name -and $r.conclusion -ne 'skipped') {
            if (-not $latest.ContainsKey($r.name) -or [long]$r.id -gt [long]$latest[$r.name].id) { $latest[$r.name] = $r }
        }
    }
    if ($latest.Count -eq 0) { return @{ State = 'none'; Text = '這一版還沒有雲端測試紀錄' } }
    $bad = @($latest.Values | Where-Object { $_.status -eq 'completed' -and @('success', 'neutral') -notcontains $_.conclusion } | ForEach-Object { $_.name })
    if ($bad.Count -gt 0) { return @{ State = 'failure'; Text = "沒有通過：$($bad -join '、')" } }
    $waiting = @($need | Where-Object { -not $latest.ContainsKey($_) -or $latest[$_].status -ne 'completed' })
    if ($waiting.Count -gt 0) {
        $eta = Eta-Text (Minutes-Left $Runs $waiting $latest)
        return @{ State = 'running'; Text = "還在跑：$($waiting -join '、')（$eta）" }
    }
    return @{ State = 'success'; Text = "全部通過：$($need -join '、')" }
}

function Wait-Checks([string]$Commit) {
    $deadline = (Get-Date).AddSeconds($MaxWaitSeconds)
    $last = ''
    $errors = 0
    while ($true) {
        try {
            $s = Summarize-Checks (Get-CheckRuns $Commit)
            if ($s.State -eq 'success') {
                $q = @(Get-QueuedWorkflows $Commit)
                if ($q.Count -gt 0) { $s = @{ State = 'running'; Text = "要等的測試都過了，但還有 workflow 在排隊：$($q -join '、')" } }
            }
        }
        catch {
            if ("$($_.Exception.Message)" -eq 'RATE_LIMIT' -and $script:RateReset) {
                $s = @{ State = 'ratelimit'; Text = "GitHub 每小時的查詢次數用完了，$(Reset-Text $script:RateReset) 恢復" }
            } else {
                $s = @{ State = 'error'; Text = "讀不到雲端測試結果（$($_.Exception.Message)）" }
            }
        }
        if ($s.State -eq 'success' -or $s.State -eq 'failure') { return $s }
        if ($s.State -eq 'ratelimit') {
            # 等得到（不超過原本最多等的時間再多 45 分鐘）就等到恢復再查，不然停下來說幾點再收
            $left = [math]::Max(5, $script:RateReset - [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() + 5)
            if ((Get-Date).AddSeconds($left) -gt $deadline.AddMinutes(45)) { return $s }
            Say "  … $($s.Text)，先等到那時候（什麼都還沒改）"
            Start-Sleep -Seconds $left
            $deadline = $deadline.AddSeconds($left)
            continue
        }
        if ($s.State -eq 'error') {
            $errors++
            if ($errors -lt 5 -and (Get-Date) -lt $deadline.AddMinutes(3)) { Start-Sleep -Seconds $PollSeconds; continue }   # 偶爾讀不到：再試幾次
        } else { $errors = 0 }
        if ((Get-Date) -ge $deadline) { return $s }
        if ($s.Text -ne $last) {
            if ($last -eq '') { Say "  每 $PollSeconds 秒看一次結果，最多等 $([math]::Round($MaxWaitSeconds / 60)) 分鐘。" }
            Say "  … $($s.Text)"
            $last = $s.Text
        }
        Start-Sleep -Seconds $PollSeconds
    }
}

# ---------------------------------------------------------------- release
function Wait-Release([string]$Tag) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $deadline = (Get-Date).AddMinutes(15)
    Say "  GitHub 正在打包 Windows、Mac 的 zip（約 5 分鐘）…"
    while ((Get-Date) -lt $deadline) {
        try {
            $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/$($Cfg.repo)/releases/tags/$Tag" -TimeoutSec 20 -Headers @{ 'User-Agent' = 'launcher-receive' }
            $names = @($rel.assets | ForEach-Object { $_.name })
            $missing = @($Cfg.assets | Where-Object { $names -notcontains $_ })
            if ($missing.Count -eq 0 -and -not $rel.draft) { return $true }
        } catch { }
        Start-Sleep -Seconds 20
    }
    return $false
}

# ================================================================ main
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }   # git 的輸出（含中文說明）用 UTF-8 讀
Say "=== 收更新：$($Cfg.name) ==="

$script:GitExe = Find-Git
if (-not $script:GitExe) { Finish 'no_git' '找不到 git。請先安裝 GitHub Desktop（或 Git for Windows）再按一次收更新。' 1 }
Set-Location -LiteralPath $Root
if ((G rev-parse --is-inside-work-tree -AllowFail).Code -ne 0) {
    Finish 'not_repo' "這個資料夾不是用 GitHub Desktop 下載（clone）的：$Root`n請用 GitHub Desktop 的 File → Clone repository 下載 $($Cfg.repo)，再從那個資料夾按收更新。" 1
}
Mark-Start
$dirty = (G status --porcelain --untracked-files=no).Out
if ($dirty) { Finish 'dirty' "資料夾裡有還沒存（commit）的修改，為了不蓋掉它們，這次先不收：`n$dirty`n請在 GitHub Desktop 存好或捨棄後再按一次。" 1 }

$startBranch = (G rev-parse --abbrev-ref HEAD).Out
$startHead = Sha 'HEAD'
Say '下載 GitHub 上的最新狀態…'
$f = G fetch --prune --tags origin -AllowFail
if ($f.Code -ne 0) { Finish 'fetch_failed' "連不上 GitHub（$($f.Out)）。確認網路後再按一次。" 1 }

$pend = Sha 'refs/remotes/origin/pending'
$main = Sha 'refs/remotes/origin/main'
if (-not $pend) { Finish 'nothing' '目前沒有待發佈的更新。' 0 }
$Result.pending = $pend
$newVer = Version-At 'refs/remotes/origin/pending'
$latest = Latest-Tag
if (-not $newVer) { Finish 'bad_version' "pending 裡的 $($Cfg.version_file) 讀不到版本號，請告訴 Claude。" 1 }
$needTag = ($null -eq $latest) -or ([version]$newVer -gt $latest)
$Result.version = $newVer
if ($pend -eq $main -and -not $needTag) { Finish 'nothing' "目前沒有待發佈的更新（GitHub 上已經是 v$newVer）。" 0 }
if ((G merge-base --is-ancestor refs/remotes/origin/main refs/remotes/origin/pending -AllowFail).Code -ne 0) {
    Finish 'diverged' 'pending 沒有接在 GitHub 上最新的 main 後面（可能 main 之後又有新的修改），所以不收。請告訴 Claude「pending 沒接在 main 後面」。' 1
}
if ($null -ne $latest -and [version]$newVer -lt $latest) {
    Finish 'version_lower' "pending 的版本 v$newVer 比 GitHub 上最新的 v$latest 還舊，所以不收。請告訴 Claude。" 1
}

Say ''
if ($needTag) {
    $was = if ($null -eq $latest) { '（還沒有發佈過）' } else { "（目前 v$latest）" }
    Say "待發佈：$($Cfg.name) v$newVer $was"
    $notes = Notes-At 'refs/remotes/origin/pending' $newVer
    if ($notes) { Say ''; Say $notes }
} else {
    Say "這次版本號沒變（v$newVer）：只更新 GitHub 上的程式，同事的電腦不會收到更新。"
}
$log = (G log "--format=  - %s" "refs/remotes/origin/main..refs/remotes/origin/pending").Out
if ($log) { Say ''; Say '包含的修改：'; Say $log }

foreach ($c in (Checks-At 'refs/remotes/origin/pending')) {
    if ($script:NeedChecks -notcontains $c) { $script:NeedChecks += $c }
}
Say ''
Say '確認 GitHub 上的雲端測試…'
$ci = Wait-Checks $pend
if ($ci.State -ne 'success') {
    $why = switch ($ci.State) {
        'failure' { "✗ $($ci.Text)，所以這次不發佈。把這段訊息告訴 Claude，修好後再按一次收更新。" }
        'running' { "雲端測試還沒跑完（$($ci.Text)），所以這次先不發佈。等幾分鐘再按一次收更新就好。" }
        'none'    { "這一版沒有雲端測試紀錄（GitHub 可能還在排隊），所以不發佈。等幾分鐘再按一次；一直這樣的話請告訴 Claude「CI 沒有跑」。" }
        'ratelimit' { "$($ci.Text)，這次先不發佈（什麼都沒改）。那時候以後再按一次收更新就好。" }
        default   { "$($ci.Text)，沒辦法確認 Windows、Mac 都通過，所以這次不發佈。確認網路後再按一次。" }
    }
    Finish "ci_$($ci.State)" $why 1
}
Say "  ✓ $($ci.Text)"

if (-not $Yes -and (Confirmed-In-Hub)) {
    Say "（已經在 Yeep Hub 確認過要收，這裡不再問）"
} elseif (-not $Yes) {
    $ans = Read-Host "`n收下並發佈？（直接 Enter = 是，輸入 n = 取消）"
    if ($ans -match '^\s*(n|no)\s*$') { Finish 'cancelled' '已取消，什麼都沒有改。' 0 }
}

# 由電腦上現在這一版檢查新版（使用者 2026-12-25 的規則）：在改任何東西之前，沒有跳過的方法；-Yes、在 Yeep Hub 按過都不算看過這個。
# 直接寫在這裡、不包成函式：這樣在資料夾雙擊時它才能在同一個視窗問你（從 Yeep Hub 在背景收會跳出視窗）。
$gate = Join-Path $PSScriptRoot 'gate_check.py'
$python = Find-Python
if (-not $python) { Finish 'gate' '這台電腦找不到 Python（3.9 以上），沒辦法先檢查新版，所以不收，什麼都沒有改。裝好 Python 再按一次，或把這段告訴 Claude。' 1 }
if (-not (Test-Path -LiteralPath $gate)) { Finish 'gate' '少了檢查新版的程式（tools\gate_check.py），所以不收，什麼都沒有改。把這段告訴 Claude。' 1 }
Say ''
Say '由現在這一版檢查新版…'
$gateCode = 1
$global:LASTEXITCODE = 1
try {
    & $python -I -B -X utf8 $gate $Root $startHead $pend "$($Cfg.name)" $newVer $script:GitExe
    $gateCode = $LASTEXITCODE
} catch { Say "檢查新版的程式跑不起來：$($_.Exception.Message)" }
if ($gateCode -ne 77) {
    Finish 'gate' '這一版有要你看過的地方，你沒有同意（或檢查沒有跑完），所以先不收，什麼都沒有改。想好了再收一次就好。' 1
}

$tag = "v$newVer"
$hadMain = [bool](Sha 'refs/heads/main')
$oldMain = Sha 'refs/heads/main'
if ($hadMain -and (G merge-base --is-ancestor refs/heads/main refs/remotes/origin/pending -AllowFail).Code -ne 0) {
    Finish 'local_commits' '你電腦上的 main 有 GitHub 上沒有的修改，為了不弄丟它們，這次先不收。請在 GitHub Desktop 先 Push（或告訴 Claude）。' 1
}
$madeTag = $false
$pushedMain = $false
try {
    if ($hadMain) { G checkout -q main | Out-Null } else { G checkout -q -b main refs/remotes/origin/main | Out-Null }
    G merge -q --ff-only refs/remotes/origin/pending | Out-Null
    if ($needTag) {
        if (Sha "refs/tags/$tag") { G tag -d $tag | Out-Null }          # 只在你電腦上、GitHub 上沒有的舊標籤
        G tag $tag $pend | Out-Null
        $madeTag = $true
    }
    Say ''
    Say '推到 GitHub…'
    G push origin "$($pend):refs/heads/main" | Out-Null
    $pushedMain = $true
    if ($needTag) { G push origin "refs/tags/$tag" | Out-Null }
} catch {
    $err = $_.Exception.Message
    if (-not $pushedMain) {
        # GitHub 上什麼都沒變：把你電腦上的資料夾也恢復原狀
        try {
            if ($madeTag) { G tag -d $tag -AllowFail | Out-Null }
            if ($hadMain) {
                G checkout -q main -AllowFail | Out-Null
                G reset -q --hard $oldMain -AllowFail | Out-Null      # 一開始就確認過沒有未存的修改
            }
            if ($startBranch -ne 'HEAD') { G checkout -q $startBranch -AllowFail | Out-Null } else { G checkout -q --detach $startHead -AllowFail | Out-Null }
            if (-not $hadMain) { G branch -D main -AllowFail | Out-Null }
        } catch { }
        Finish 'push_failed' "推到 GitHub 失敗，所以沒有發佈（資料夾已恢復原狀）：`n$err`n確認 GitHub Desktop 已經登入、網路正常後再按一次。" 1
    }
    Finish 'tag_failed' "main 已經更新，但版本標籤 $tag 推不上去：`n$err`n再按一次收更新就會接著完成發佈。" 1
}

$Result.tag = if ($needTag) { $tag } else { $null }
if (-not $needTag) {
    Finish 'main_updated' "完成：GitHub 上的 $($Cfg.name) 程式已更新（版本號仍是 v$newVer，同事不會收到更新）。" 0
}
if ($NoReleaseWait) { Finish 'tagged' "完成：已推上 $tag，GitHub 正在打包發佈。進度：https://github.com/$($Cfg.repo)/actions" 0 }
if (Wait-Release $tag) {
    Finish 'published' "完成：$($Cfg.name) $tag 已發佈。同事電腦上的程式下次開啟時會自動更新。`nhttps://github.com/$($Cfg.repo)/releases/tag/$tag" 0
}
Finish 'tagged' "已推上 $tag，但 GitHub 打包超過 15 分鐘還沒好。請看進度：https://github.com/$($Cfg.repo)/actions`n（打包沒通過的話，把那頁的訊息告訴 Claude。）" 1
