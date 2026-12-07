"""모든 테스트 한 번에 돌리기:  python tests/run_all.py

진짜 runtime.db와 성격 파일을 건드리지 않도록, 테스트마다 프로젝트를 임시 폴더에 복사해서 그 복사본으로 돌린다.
AI는 진짜로 부르지 않는다 (dryrun 또는 가짜 서버). 그래서 API 키가 없어도 되고 비용도 0원이다.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
# (테스트 파일, AI 연결을 dryrun으로 바꿔서 돌릴지)
TESTS = [("test_brain.py", True), ("test_games.py", True), ("test_cost.py", False),
         ("test_events.py", False), ("test_free.py", False), ("test_lyrics.py", False),
         ("test_search.py", False), ("test_rap.py", False), ("test_avatar.py", False)]


def make_copy(dst: Path, dryrun: bool) -> None:
    for name in ("engine", "persona"):
        shutil.copytree(PROJECT / name, dst / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("config.yaml", "main.py"):
        shutil.copy2(PROJECT / name, dst / name)
    if dryrun:
        cfg = (dst / "config.yaml").read_text(encoding="utf-8")
        cfg = re.sub(r"(?m)^  provider: anthropic", "  provider: dryrun", cfg, count=1)
        (dst / "config.yaml").write_text(cfg, encoding="utf-8")


def main() -> int:
    env = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY")}
    failed = []
    for test, dryrun in TESTS:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "copy"
            make_copy(dst, dryrun)
            p = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HERE / test), str(dst)],
                               capture_output=True, text=True, encoding="utf-8", env=env)
            last = (p.stdout.strip().splitlines() or ["(출력 없음)"])[-1]
            print(f"{'✓' if p.returncode == 0 else '✗'} {test}: {last}")
            if p.returncode != 0:
                failed.append(test)
                print(p.stdout[-2000:], p.stderr[-2000:], sep="\n")
    print("\n모두 통과!" if not failed else f"\n실패: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
