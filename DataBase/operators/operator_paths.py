from __future__ import annotations

import json
from pathlib import Path
from typing import Any


PACKAGE_DIR = Path(__file__).resolve().parent
DB_DIR = PACKAGE_DIR.parent
DB_FILE_DIR = DB_DIR / "db"
SCHEMA_DIR = DB_DIR / "schemas"
REPORT_DIR = DB_DIR / "reports"

DB_PATH = DB_FILE_DIR / "Operator_DB.db"
SCHEMA_PATH = SCHEMA_DIR / "operator_schema.sql"
LEGACY_SCHEMA_PATH = SCHEMA_DIR / "operator_schemaschema.sql"

RAW_DIR = DB_DIR / "raw"
GEE_RAW_DIR = RAW_DIR / "GEE"
OGE_RAW_DIR = RAW_DIR / "OGE"

CLASS_REPORT_PATH = REPORT_DIR / "OGE_GEE_operator_classes.txt"


def ensure_data_dirs() -> None:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    DB_FILE_DIR.mkdir(parents=True, exist_ok=True)
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    GEE_RAW_DIR.mkdir(parents=True, exist_ok=True)
    OGE_RAW_DIR.mkdir(parents=True, exist_ok=True)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_cached_json(primary_path: Path) -> tuple[Any, Path]:
    if primary_path.exists():
        return read_json(primary_path), primary_path

    raise FileNotFoundError(f"No cached JSON found: {primary_path}")
