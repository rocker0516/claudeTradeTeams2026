"""錄製資料健檢:斷流/倒退/交叉盤/缺口 一鍵報告。

用法:
    .\\.venv\\Scripts\\python.exe scripts\\check_recordings.py
退出碼:全 OK = 0,有 WARN = 1(可接排程告警)。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tradeteams.data.quality import check_all_recordings


def main() -> None:
    checks = check_all_recordings()
    for h in checks:
        print(h.format())
    bad = [h for h in checks if not h.ok]
    print(f"\n{len(checks) - len(bad)}/{len(checks)} 條流正常")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
