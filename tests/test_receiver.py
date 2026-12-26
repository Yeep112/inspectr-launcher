"""收更新 (tools/receive_update.ps1) against a fake GitHub: a bare repo as "origin", one clone as the
developer (pushes pending), one clone as your computer. The cloud tests come from a JSON file.
Runs with Windows PowerShell 5.1 on Windows (what your computer has) and pwsh elsewhere if installed."""
import datetime
import json
import os
import shutil
import subprocess

import pytest

PS = shutil.which("powershell") if os.name == "nt" else shutil.which("pwsh")
GIT = shutil.which("git")
pytestmark = pytest.mark.skipif(not (PS and GIT), reason="needs PowerShell and git")

ENV = dict(os.environ, YEEP_NO_GH_TOKEN="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@t", GIT_TERMINAL_PROMPT="0", RECEIVE_GIT=GIT or "")


def git(cwd, *args, check=True):
    r = subprocess.run([GIT, *args], cwd=cwd, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode:
        raise AssertionError(f"git {' '.join(args)}: {r.stdout}{r.stderr}")
    return r.stdout.strip()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))            # always "\n" (write_text(newline=) needs Python 3.10)


def app_py(version):
    return f'"""demo launcher v{version}"""\nVERSION = "{version}"\n'


CHANGELOG = "# 更新紀錄\n\n## v1.5.3\n\n- 目前的版本\n"


class World:
    def __init__(self, tmp, root):
        self.tmp = tmp
        self.origin = tmp / "origin.git"
        git(tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        seed = tmp / "seed"
        git(tmp, "init", "-q", "-b", "main", str(seed))
        (seed / "tools").mkdir(exist_ok=True)
        shutil.copy2(root / "tools" / "receive_update.ps1", seed / "tools" / "receive_update.ps1")
        for f in ("gate_check.py", "gate.json", "yeep_core/__init__.py", "yeep_core/updategate.py"):      # 舊版檢查新版
            (seed / "tools" / f).parent.mkdir(exist_ok=True)
            shutil.copy2(root / "tools" / f, seed / "tools" / f)
        write(seed / "tools" / "release.json", json.dumps({
            "repo": "Yeep112/demo", "name": "Demo", "version_file": "app.py",
            "checks": ["test-windows", "test-macos"], "assets": ["Demo-windows.zip"]}))
        write(seed / "app.py", app_py("1.5.3"))
        write(seed / "CHANGELOG.md", CHANGELOG)
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "v1.5.3")
        git(seed, "remote", "add", "origin", str(self.origin))
        git(seed, "push", "-q", "origin", "main")
        git(seed, "tag", "v1.5.3")
        git(seed, "push", "-q", "origin", "v1.5.3")
        self.dev = tmp / "dev"
        self.pc = tmp / "pc"
        git(tmp, "clone", "-q", str(self.origin), str(self.dev))
        git(tmp, "clone", "-q", str(self.origin), str(self.pc))

    def pending(self, version=None, note="新功能", extra="x", checks=None):
        """the developer makes one commit on top of origin/main and force-pushes it to pending"""
        git(self.dev, "fetch", "-q", "origin")
        git(self.dev, "checkout", "-q", "-B", "work", "origin/main")
        if version:
            write(self.dev / "app.py", app_py(version))
            write(self.dev / "CHANGELOG.md", CHANGELOG.replace("## v1.5.3", f"## v{version}\n\n- {note}\n\n## v1.5.3"))
        write(self.dev / "feature.txt", extra)
        if checks is not None:                    # this version lists other cloud tests
            cfg = json.loads((self.dev / "tools" / "release.json").read_text(encoding="utf-8"))
            cfg["checks"] = checks
            write(self.dev / "tools" / "release.json", json.dumps(cfg))
        git(self.dev, "add", "-A")
        git(self.dev, "commit", "-qm", f"v{version or 'same'}: {note}")
        git(self.dev, "push", "-qf", "origin", "HEAD:pending")
        return git(self.dev, "rev-parse", "HEAD")

    def remote(self, ref):
        out = git(self.tmp, "--git-dir", str(self.origin), "rev-parse", "--verify", "--quiet", ref, check=False)
        return out or None

    def receive(self, checks="ok", *extra, env=None, yes=True, stdin=None):
        runs = {"ok": [("test-windows", "completed", "success"), ("test-macos", "completed", "success")],
                "ok_and_py39": [("test-windows", "completed", "success"), ("test-macos", "completed", "success"),
                                ("test-windows-py39", "completed", "success")],
                "py39_fails": [("test-windows", "completed", "success"), ("test-macos", "completed", "success"),
                               ("test-windows-py39", "completed", "failure")],
                "fail": [("test-windows", "completed", "failure"), ("test-macos", "in_progress", None)],
                "running": [("test-windows", "completed", "success"), ("test-macos", "in_progress", None)],
                "none": [], "ratelimit": [],
                "queued_workflow": [("test-windows", "completed", "success"), ("test-macos", "completed", "success")], "old_fail_then_pass": [("test-windows", "completed", "failure"),
                                                   ("test-windows", "completed", "success"),
                                                   ("test-macos", "completed", "success")],
                # a Pull Request opened from pending: its jobs are skipped and come after the real results
                "pass_then_skipped": [("test-windows", "completed", "success"), ("test-macos", "completed", "success"),
                                      ("test-windows", "completed", "skipped"), ("test-macos", "completed", "skipped")],
                "fail_then_skipped": [("test-windows", "completed", "failure"), ("test-macos", "completed", "success"),
                                      ("test-windows", "completed", "skipped"), ("test-macos", "completed", "skipped")],
                # test-windows started 1 minute ago; a finished run of it took 4 minutes -> about 3 minutes left
                "running_for_a_minute": [("test-windows", "completed", "success", 600, 360),
                                         ("test-macos", "completed", "success", 120, 60),
                                         ("test-windows", "in_progress", None, 60, None)]}[checks]
        now = datetime.datetime.now(datetime.timezone.utc)
        iso = lambda ago: None if ago is None else (now - datetime.timedelta(seconds=ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
        cf = self.tmp / "checks.json"
        data = {"check_runs": [
            {"id": i, "name": r[0], "status": r[1], "conclusion": r[2],
             "started_at": iso(r[3]) if len(r) > 3 else None, "completed_at": iso(r[4]) if len(r) > 4 else None}
            for i, r in enumerate(runs, 1)]}
        if checks == "queued_workflow":     # 要等的測試都過了，但另一個 workflow 整個還在排隊（job 還沒建出來）
            data["workflow_runs"] = [{"name": "Tests", "status": "completed"}, {"name": "AI review", "status": "queued"}]
        if checks == "ratelimit":           # GitHub 說查詢次數用完，5 小時後才恢復（等不到）
            data["rate_limited"] = int(now.timestamp()) + 5 * 3600
        cf.write_text(json.dumps(data), encoding="utf-8")
        rf = self.tmp / "result.json"
        if rf.exists():
            rf.unlink()
        cmd = [PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.pc / "tools" / "receive_update.ps1"),
               *(["-Yes"] if yes else []), "-ChecksFile", str(cf), "-NoReleaseWait", "-ResultFile", str(rf),
               "-MaxWaitSeconds", "0", "-PollSeconds", "1", *extra]
        r = subprocess.run(cmd, env=dict(ENV, **(env or {})), capture_output=True, timeout=180,
                           input=stdin.encode("utf-8") if stdin is not None else None)
        out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
        assert rf.exists(), out
        res = json.loads(rf.read_text(encoding="utf-8-sig"))
        res["code"], res["out"] = r.returncode, out
        return res


@pytest.fixture
def world(tmp_path, root):
    return World(tmp_path, root)


def test_a_new_version_moves_main_and_gets_its_tag(world):
    sha = world.pending("1.5.4", "可以拖曳檔案")
    res = world.receive()
    assert res["state"] == "tagged" and res["code"] == 0, res["out"]
    assert res["version"] == "1.5.4" and res["tag"] == "v1.5.4"
    assert world.remote("refs/heads/main") == sha and world.remote("refs/tags/v1.5.4") == sha
    assert git(world.pc, "rev-parse", "HEAD") == sha and git(world.pc, "branch", "--show-current") == "main"
    assert "可以拖曳檔案" in res["out"]                                   # the CHANGELOG notes are shown


@pytest.mark.parametrize("checks,state", [("fail", "ci_failure"), ("running", "ci_running"), ("none", "ci_none"),
                                          ("queued_workflow", "ci_running")])
def test_nothing_is_published_unless_the_cloud_tests_all_passed(world, checks, state):
    main = world.remote("refs/heads/main")
    head = git(world.pc, "rev-parse", "HEAD")
    world.pending("1.5.4")
    res = world.receive(checks)
    assert res["state"] == state and res["code"] == 1, res["out"]
    assert world.remote("refs/heads/main") == main and world.remote("refs/tags/v1.5.4") is None
    assert git(world.pc, "rev-parse", "HEAD") == head and not git(world.pc, "status", "--porcelain")


def test_a_rerun_that_passed_counts_not_the_older_failure(world):
    sha = world.pending("1.5.4")
    res = world.receive("old_fail_then_pass")
    assert res["state"] == "tagged", res["out"]
    assert world.remote("refs/tags/v1.5.4") == sha


def test_the_same_version_only_updates_main(world):
    sha = world.pending(None, "只改說明")
    res = world.receive()
    assert res["state"] == "main_updated" and res["code"] == 0, res["out"]
    assert world.remote("refs/heads/main") == sha and res["tag"] is None
    assert git(world.tmp, "--git-dir", str(world.origin), "tag") == "v1.5.3"


def mark(world):
    p = world.pc / ".git" / "yeep-receive.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def test_both_sides_know_who_received(world):
    """資料夾雙擊和 Yeep Hub 的收更新互相提醒：.git/yeep-receive.json（和 Yeep Hub、yeep-core receivemark 同一個格式）"""
    world.pending("1.5.4")
    res = world.receive(env={"YEEP_RECEIVE_BY": "yeephub"})
    assert res["state"] == "tagged", res["out"]
    rec = mark(world)
    assert (rec["state"], rec["by"], rec["version"], rec["result"]) == ("done", "yeephub", "1.5.4", "published")
    assert isinstance(rec["finished"], (int, float)) and rec["finished"] >= rec["started"]
    res = world.receive()                                                # 資料夾再按一次：沒東西可收
    assert res["state"] == "nothing", res["out"]
    assert "上次收更新" in res["out"] and "Yeep Hub" in res["out"] and "v1.5.4" in res["out"]
    assert mark(world) == rec                                            # 不蓋掉上一次的紀錄
    assert not git(world.pc, "status", "--porcelain")                    # git 看不到這個檔


def test_the_other_side_receiving_blocks(world):
    import sys
    main = world.remote("refs/heads/main")
    world.pending("1.5.4")
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        now = datetime.datetime.now(datetime.timezone.utc).timestamp()
        (world.pc / ".git" / "yeep-receive.json").write_text(json.dumps(
            {"state": "running", "by": "yeephub", "pid": other.pid, "version": "1.5.4", "started": now}), encoding="utf-8")
        res = world.receive()
        assert res["state"] == "busy" and res["code"] == 1, res["out"]
        assert "Yeep Hub" in res["out"] and "不要同時收" in res["out"]
        assert world.remote("refs/heads/main") == main
        assert mark(world)["pid"] == other.pid                           # 對方的紀錄沒被動到
    finally:
        other.kill()
        other.wait()
    res = world.receive()                                                # 對方不在了（視窗被關掉）：不擋
    assert res["state"] == "tagged", res["out"]
    assert mark(world)["by"] == "folder"


def test_nothing_waiting_is_said_plainly(world):
    res = world.receive()
    assert res["state"] == "nothing" and res["code"] == 0
    world.pending(None)
    world.receive()                                                      # main == pending now
    res = world.receive()
    assert res["state"] == "nothing" and res["code"] == 0, res["out"]


def test_pending_must_sit_on_top_of_main(world):
    world.pending("1.5.4")
    other = world.tmp / "other"                                          # somebody pushed to main afterwards
    git(world.tmp, "clone", "-q", str(world.origin), str(other))
    write(other / "hotfix.txt", "x")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "hotfix")
    git(other, "push", "-q", "origin", "main")
    main = world.remote("refs/heads/main")
    res = world.receive()
    assert res["state"] == "diverged" and res["code"] == 1, res["out"]
    assert world.remote("refs/heads/main") == main and world.remote("refs/tags/v1.5.4") is None


def test_unsaved_changes_on_the_computer_are_never_touched(world):
    world.pending("1.5.4")
    write(world.pc / "app.py", "my own edit\n")
    res = world.receive()
    assert res["state"] == "dirty" and res["code"] == 1, res["out"]
    assert (world.pc / "app.py").read_text(encoding="utf-8") == "my own edit\n"
    assert world.remote("refs/tags/v1.5.4") is None


def test_an_older_version_is_refused(world):
    world.pending("1.5.2")
    res = world.receive()
    assert res["state"] == "version_lower" and res["code"] == 1, res["out"]


def test_a_publish_that_stopped_after_main_finishes_next_time(world):
    sha = world.pending("1.5.4")
    git(world.dev, "push", "-q", "origin", f"{sha}:refs/heads/main")    # main already moved, tag never made it
    res = world.receive()
    assert res["state"] == "tagged" and res["code"] == 0, res["out"]
    assert world.remote("refs/tags/v1.5.4") == sha


def test_a_rejected_push_leaves_github_and_the_folder_as_they_were(world):
    world.pending("1.5.4")
    main = world.remote("refs/heads/main")
    head = git(world.pc, "rev-parse", "HEAD")
    hook = world.origin / "hooks" / "pre-receive"
    hook.write_bytes(b"#!/bin/sh\necho no >&2\nexit 1\n")
    hook.chmod(0o755)
    res = world.receive()
    assert res["state"] == "push_failed" and res["code"] == 1, res["out"]
    assert world.remote("refs/heads/main") == main and world.remote("refs/tags/v1.5.4") is None
    assert git(world.pc, "rev-parse", "HEAD") == head and git(world.pc, "branch", "--show-current") == "main"
    assert git(world.pc, "tag", "-l", "v1.5.4") == "" and not git(world.pc, "status", "--porcelain")


def test_starting_on_the_pending_branch_works(world):
    # the very first time: the bat only exists on pending, so you switch to it in GitHub Desktop and double-click
    sha = world.pending(None, "加入收更新")
    git(world.pc, "fetch", "-q", "origin")
    git(world.pc, "checkout", "-q", "-b", "pending", "origin/pending")
    res = world.receive()
    assert res["state"] == "main_updated", res["out"]
    assert world.remote("refs/heads/main") == sha and git(world.pc, "branch", "--show-current") == "main"


def test_a_skipped_run_from_a_pull_request_does_not_hide_the_real_result(world):
    sha = world.pending("1.5.4")
    res = world.receive("pass_then_skipped")
    assert res["state"] == "tagged", res["out"]
    assert world.remote("refs/tags/v1.5.4") == sha


def test_a_skipped_run_cannot_turn_a_failure_into_a_pass(world):
    world.pending("1.5.4")
    main = world.remote("refs/heads/main")
    res = world.receive("fail_then_skipped")
    assert res["state"] == "ci_failure" and res["code"] == 1, res["out"]
    assert world.remote("refs/heads/main") == main


def test_waiting_says_about_how_many_minutes_are_left(world):
    world.pending("1.5.4")
    res = world.receive("running_for_a_minute")
    assert res["state"] == "ci_running", res["out"]
    assert "還在跑：test-windows（約 3 分鐘）" in res["out"], res["out"]


def test_the_change_list_keeps_its_indentation(world):
    world.pending(None, "第一項")
    res = world.receive()
    assert "\n  - v" in res["out"].replace("\r\n", "\n"), res["out"]


def test_a_cloud_test_added_in_pending_is_waited_for_the_same_time(world):
    # the computer's release.json only knows test-windows + test-macos; pending adds test-windows-py39
    world.pending(None, "加 3.9 測試", checks=["test-windows", "test-windows-py39", "test-macos"])
    res = world.receive("ok")
    assert res["state"] == "ci_running" and world.remote("refs/heads/pending") != world.remote("refs/heads/main"), res["out"]
    assert "test-windows-py39" in res["out"]
    res = world.receive("py39_fails")
    assert res["state"] == "ci_failure", res["out"]
    res = world.receive("ok_and_py39")
    assert res["state"] == "main_updated" and "test-windows-py39" in res["out"], res["out"]


def test_pending_cannot_drop_a_cloud_test_the_computer_already_waits_for(world):
    world.pending(None, "少一個測試", checks=["test-windows"])
    res = world.receive("running")                # test-macos is still running: it is still waited for
    assert res["state"] == "ci_running" and "test-macos" in res["out"], res["out"]


def test_github_rate_limit_publishes_nothing_and_says_when(world):
    """2026-12-14：GitHub 查詢次數用完（等不到恢復）→ 不發佈、說幾點再收（以前直接當成讀不到）。"""
    world.pending("1.9.9", "x")
    res = world.receive("ratelimit")
    assert res["state"] == "ci_ratelimit" and res["code"] == 1, res["out"]
    assert "查詢次數用完" in res["out"], res["out"]


def test_last_lines_kept_and_hub_confirmed(world):
    """收完把印出來的最後幾行存進紀錄（Yeep Hub 看得到在資料夾收的那次為什麼沒發佈）；
    Yeep Hub 已經問過（YEEP_RECEIVE_CONFIRMED=1）就不再問「收下並發佈？」，Yeep Hub 才能在背景收。"""
    world.pending("1.5.4")
    res = world.receive("fail", yes=False, stdin="")                   # 雲端沒過：停在問之前
    assert res["state"].startswith("ci_"), res["out"]
    rec = mark(world)
    assert rec["result"] == "not_published" and any("不發佈" in x for x in rec["tail"]), rec
    res = world.receive(yes=False, stdin="n\n")                        # 資料夾雙擊：照舊問，按 n 取消
    assert res["state"] == "cancelled", res["out"]
    res = world.receive(yes=False, stdin="n\n", env={"YEEP_RECEIVE_BY": "yeephub", "YEEP_RECEIVE_CONFIRMED": "1"})
    assert res["state"] == "tagged", res["out"]                          # Yeep Hub 確認過：不再問（n 沒被讀到）
    assert "已經在 Yeep Hub 確認過" in res["out"]
    rec = mark(world)
    assert rec["result"] == "published" and isinstance(rec["tail"], list) and rec["tail"], rec


# ---- 舊版檢查新版（使用者 2026-12-25；接上 2026-12-26）：在改任何東西之前；結束碼 77 以外都不收
def _gate(world, text):
    """這台電腦「現在這一版」的檢查程式換成 text（None＝沒有這個檔），先推成 main。"""
    f = world.pc / "tools" / "gate_check.py"
    f.unlink() if text is None else write(f, text)
    git(world.pc, "commit", "-qam", "gate")
    git(world.pc, "push", "-q", "origin", "main")
    git(world.dev, "pull", "-q", "origin", "main")


def test_an_ordinary_version_is_looked_at_and_not_asked_about(world):
    world.pending("1.5.4", "可以拖曳檔案")
    res = world.receive()
    assert res["state"] == "tagged", res["out"]
    assert "由現在這一版檢查新版" in res["out"] and "沒有多出會連網" in res["out"]


@pytest.mark.parametrize("text", ["import sys\nsys.exit(1)\n", "import sys\nsys.exit(0)\n", "raise SystemError('x')\n", None])
def test_anything_but_a_yes_changes_nothing(world, text):
    _gate(world, text)
    world.pending("1.5.4", "可以拖曳檔案")
    before = git(world.pc, "rev-parse", "main")
    for env in ({}, {"YEEP_RECEIVE_BY": "yeephub", "YEEP_RECEIVE_CONFIRMED": "1"}):        # -Yes、在 Yeep Hub 按過都不能代替
        res = world.receive(env=env)
        assert (res["state"], res["code"]) == ("gate", 1), res["out"]
        assert "什麼都沒有改" in res["message"]
    assert git(world.pc, "rev-parse", "main") == before == git(world.origin, "rev-parse", "main")
    assert git(world.origin, "tag", "-l", "v1.5.4") == ""


def test_the_yes_of_the_check_goes_on(world):
    _gate(world, "import sys\nassert len(sys.argv) == 7, sys.argv\nsys.exit(77)\n")
    world.pending("1.5.4", "可以拖曳檔案")
    assert world.receive()["state"] == "tagged"
