"""收更新時，由電腦上現在這一版先檢查新版（yeep-core updategate；使用者 2026-12-25 的規則，2026-12-26 21:50 同意接上這裡）。

receive_update.ps1 在雲端測試通過之後、改任何東西之前叫：
    python -I -X utf8 tools/gate_check.py <資料夾> <現在這一版的 commit> <新版的 commit> <軟體名字> <版本> <git>
可以收 → 結束碼 77；其他（按 N、關掉視窗、檢查出錯、這個程式當掉）都不是 77 → 不收。沒有跳過的方法。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from yeep_core import updategate  # noqa: E402

OK = 77


def main(argv):
    if len(argv) != 6:
        print("用法：gate_check.py <資料夾> <現在的 commit> <新版的 commit> <名字> <版本> <git>")
        return 2
    root, old, new, name, version, git = argv
    ok, _text = updategate.approve(root, old, new, name, version, log=lambda t: print(t, flush=True), git=git)
    return OK if ok is True else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
