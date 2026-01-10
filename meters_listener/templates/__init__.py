from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class TemplateField:
    name: str
    obis: str
    label: str | None = None


@dataclass(frozen=True)
class PushTemplate:
    name: str
    description: str | None
    fields: list[TemplateField]


def load_template(name: str) -> PushTemplate:
    base = Path(__file__).resolve().parent
    path = base / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"Template not found: {path}")
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    fields = [TemplateField(**f) for f in raw["fields"]]
    return PushTemplate(name=raw["name"], description=raw.get("description"), fields=fields)


