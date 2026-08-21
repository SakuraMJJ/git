from __future__ import annotations

import sqlite3
from pathlib import Path


DATA_BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = DATA_BASE_DIR / "db" / "member.db"
SCHEMA_PATH = DATA_BASE_DIR / "schemas" / "member_schema.sql"


def init_db(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def main() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as connection:
        init_db(connection)
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            )
        ]
        connection.commit()

    print(f"Database: {DB_PATH}")
    print(f"Created tables: {', '.join(tables)}")


if __name__ == "__main__":
    main()
