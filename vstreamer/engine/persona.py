"""성격 데이터 저장공간(persona/*.yaml)을 읽고 쓰는 모듈."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

# 섹션 이름 -> (파일 이름, 목록 키, ID 접두어)
SECTIONS = {
    "rules":     ("02_social_rules.yaml", "rules", "R"),
    "topics":    ("03_topics.yaml", "topics", "T"),
    "knowledge": ("04_knowledge.yaml", "knowledge", "K"),
    "memories":  ("05_memories.yaml", "memories", "M"),
    "examples":  ("06_examples.yaml", "examples", "E"),
    "lessons":   ("07_lessons.yaml", "lessons", "L"),
}
IDENTITY_FILE = "01_identity.yaml"


def _read_header(path: Path) -> str:
    """파일 맨 위 주석(설명)을 보존하기 위해 읽어둔다."""
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            lines.append(line)
        else:
            break
    return "\n".join(lines).rstrip() + "\n\n"


class Persona:
    def __init__(self, persona_dir: str | Path):
        self.dir = Path(persona_dir)
        self.reload()

    # ---------- 읽기 ----------
    def reload(self) -> None:
        self.identity: dict = self._load(IDENTITY_FILE)
        self.data: dict[str, dict] = {}
        for name, (fname, _key, _p) in SECTIONS.items():
            self.data[name] = self._load(fname)

    def _load(self, fname: str) -> dict:
        path = self.dir / fname
        if not path.exists():
            raise FileNotFoundError(f"성격 파일이 없어요: {path}")
        try:
            loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as e:
            raise ValueError(f"{fname} 형식이 잘못됐어요 (들여쓰기나 따옴표를 확인하세요):\n{e}") from e
        return loaded

    def items(self, section: str) -> list[dict]:
        _f, key, _p = SECTIONS[section]
        return self.data[section].get(key) or []

    @property
    def banned_words(self) -> list[str]:
        return self.data["topics"].get("banned_words") or []

    # ---------- 쓰기 (가르치기) ----------
    def next_id(self, section: str) -> str:
        prefix = SECTIONS[section][2]
        nums = [int(m.group(1)) for it in self.items(section)
                if (m := re.match(rf"{prefix}(\d+)$", str(it.get("id", ""))))]
        return f"{prefix}{(max(nums) + 1) if nums else 1:03d}"

    def add(self, section: str, entry: dict) -> str:
        fname, key, _p = SECTIONS[section]
        new_id = self.next_id(section)
        entry = {"id": new_id, **entry}
        if section in ("memories", "lessons") and "date" not in entry:
            entry["date"] = date.today().isoformat()
        self.data[section].setdefault(key, [])
        if self.data[section][key] is None:
            self.data[section][key] = []
        self.data[section][key].append(entry)
        self._save(fname, self.data[section])
        return new_id

    def remove(self, section: str, item_id: str) -> bool:
        """ID로 항목을 지운다. 지웠으면 True."""
        fname, key, _p = SECTIONS[section]
        items = self.data[section].get(key) or []
        kept = [it for it in items if str(it.get("id")) != str(item_id)]
        if len(kept) == len(items):
            return False
        self.data[section][key] = kept
        self._save(fname, self.data[section])
        return True

    def _save(self, fname: str, content: dict) -> None:
        path = self.dir / fname
        header = _read_header(path)
        body = yaml.safe_dump(content, allow_unicode=True, sort_keys=False,
                              default_flow_style=None, width=1000)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(header + body, encoding="utf-8")
        tmp.replace(path)
