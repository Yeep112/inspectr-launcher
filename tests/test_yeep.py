"""v1.6.0：Yeep Hub 卡片的即時數據、「用 Inspectr 打開（…）」（照 Yeep Hub docs/integration.md 的檔案格式；這個 launcher 不用 yeep-core）。"""
import json
import os
import time

import pytest


@pytest.fixture
def yeep(launcher, tmp_path, monkeypatch):
    monkeypatch.setenv("YEEP_MSG_DIR", str(tmp_path / "inbox"))
    monkeypatch.setenv("YEEPHUB_STATUS_DIR", str(tmp_path / "status"))
    monkeypatch.setattr(launcher, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(launcher, "log_text", lambda kind, text: None)
    os.makedirs(tmp_path / "data")
    return launcher


def _send(tmp_path, ctx, kind="open", t=None, to="inspectr", name="0001.json"):
    box = tmp_path / "inbox" / "inspectr"
    box.mkdir(parents=True, exist_ok=True)
    msg = {"yeepmsg": 1, "id": name[:4], "from": "yeephub", "to": to, "kind": kind, "t": t or time.time(),
           "context": ctx, "text": "x"}
    (box / name).write_text(json.dumps(msg), encoding="utf-8")


def _file(tmp_path, name):
    p = tmp_path / "files" / name
    p.parent.mkdir(exist_ok=True)
    p.write_text("x", encoding="utf-8")
    return str(p)


def test_tests_never_touch_real_yeep(launcher, monkeypatch, tmp_path):
    monkeypatch.delenv("YEEP_MSG_DIR", raising=False)
    monkeypatch.delenv("YEEPHUB_STATUS_DIR", raising=False)
    monkeypatch.setenv("INSPECTR_DATA_DIR", str(tmp_path))
    assert launcher.yeep_dir("inbox") == os.path.join(str(tmp_path), "Yeep", "inbox")
    assert launcher.yeep_dir("status") == os.path.join(str(tmp_path), "Yeep", "status")


def test_status_card(yeep, tmp_path):
    p = _file(tmp_path, "P038_RT.db")
    yeep.remember_file(p)
    out = yeep.write_hub_status(p, now=1000.0)
    data = json.loads(open(out, encoding="utf-8").read())
    assert data["items"][0] == {"label": "最近打開", "value": "P038_RT.db"}
    assert data["context"] == {"db": "P038_RT", "sample": "P038"}
    assert str(tmp_path / "files") not in json.dumps(data, ensure_ascii=False)      # 卡片上沒有完整路徑
    weird = _file(tmp_path, "a..b.db")
    data = json.loads(open(yeep.write_hub_status(weird), encoding="utf-8").read())
    assert "context" not in data                                                     # 不安全的名字不放


def test_open_from_message_only_recent(yeep, tmp_path):
    p1, p2 = _file(tmp_path, "P038_RT.db"), _file(tmp_path, "Q101.db")
    yeep.remember_file(p1)
    yeep.remember_file(p2)
    assert yeep.recent_files()[0] == p2
    _send(tmp_path, {"db": "p038_rt"}, name="0001.json")
    _send(tmp_path, {"db": "../../Windows/x"}, name="0002.json")                # 不安全：丟掉
    _send(tmp_path, {"db": "P038_RT"}, t=time.time() - 8 * 86400, name="0003.json")   # 過期：丟掉
    _send(tmp_path, {"db": "P038_RT"}, to="other", name="0004.json")             # 不是給我的
    hit, said = yeep.file_from_messages()
    assert hit == p1 and "P038_RT.db" in said
    assert os.listdir(tmp_path / "inbox" / "inspectr") == []                             # 拿了就刪
    log = [json.loads(x) for x in (tmp_path / "inbox" / "_log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["id"] for e in log] == ["0001", "0002"] and all(e["event"] == "taken" for e in log)
    said_apps = json.loads((tmp_path / "inbox" / "_apps" / "inspectr.json").read_text(encoding="utf-8"))
    assert said_apps["msg"] == 1 and said_apps["version"] == yeep.VERSION
    _send(tmp_path, {"db": "Z999"}, name="0005.json")
    hit, said = yeep.file_from_messages()
    assert hit is None and "沒有" in said                                           # 找不到：說，不亂開
    assert yeep.file_from_messages() == (None, "")


def test_missing_recent_file_is_dropped(yeep, tmp_path):
    p = _file(tmp_path, "P038_RT.db")
    yeep.remember_file(p)
    os.remove(p)
    assert yeep.recent_files() == []


def test_start_adds_dbpath(yeep, tmp_path, monkeypatch):
    p = _file(tmp_path, "P038_RT.db")
    yeep.remember_file(p)
    _send(tmp_path, {"db": "P038_RT"})
    argv = ["plottr-inspectr"]
    assert yeep.yeep_on_start(argv) == p and argv[-2:] == ["--dbpath", p]
    shown = []
    monkeypatch.setattr(yeep, "show_info", shown.append)
    monkeypatch.setattr(yeep, "stop_splash", lambda: None)
    _send(tmp_path, {"db": "Z999"}, name="0002.json")
    argv = ["plottr-inspectr"]
    assert yeep.yeep_on_start(argv) is None and argv == ["plottr-inspectr"] and "Z999" in shown[0]
    q = _file(tmp_path, "Q101.db")
    argv = ["plottr-inspectr", "--dbpath", q]                     # 雙擊 .db：照它開、記進最近開過的
    assert yeep.yeep_on_start(argv) == q and yeep.recent_files()[0] == q
    assert yeep.db_from_argv(["x.db"]) == "x.db" and yeep.db_from_argv(["--dbpath=y.db"]) == "y.db"
