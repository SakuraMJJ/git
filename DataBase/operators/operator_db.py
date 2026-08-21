from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from .operator_paths import (
    CLASS_REPORT_PATH,
    DB_PATH,
    LEGACY_SCHEMA_PATH,
    SCHEMA_PATH,
)


CLIENT_LIBRARIES_SCOPE = "Client Libraries"
CODE_EDITOR_SCOPE = "Code Editor"

NON_ANALYTICAL_GEE_CLASSES = {
    "ee.List",
    "ee.Dictionary",
    "ee.data",
    "Export.image",
    "Export.table",
    "Export.video",
}

OGE_CUSTOM_MODEL_CATALOG_IDS = {117}
OGE_GENERAL_PURPOSE_NAME_PREFIXES = {
    "Coverage",
    "CoverageCollection",
    "Feature",
    "FeatureCollection",
}
OGE_GENERAL_PURPOSE_ROOT_CATALOG_IDS = {
    132,
    133,
    134,
}
OGE_GENERAL_PURPOSE_EXTRA_CATALOG_IDS = {146}

SPECIAL_CLASS_MAPPINGS = {
    "ee.Image": ("Coverage", "GEE Image maps to OGE Coverage."),
    "ee.ImageCollection": (
        "CoverageCollection",
        "GEE ImageCollection maps to OGE CoverageCollection.",
    ),
}


def as_json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def to_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def normalize_type(type_text: Any) -> str | None:
    if type_text is None:
        return None
    text = str(type_text).strip()
    if not text:
        return None
    text = re.split(r",\s*default\s*:", text, maxsplit=1, flags=re.I)[0]
    return text.strip()


def parse_definition(raw_definition_json: Any) -> tuple[list[str], str | None, str | None]:
    if not raw_definition_json:
        return [], None, None

    if isinstance(raw_definition_json, str):
        raw_text = raw_definition_json
        try:
            definition = json.loads(raw_definition_json)
        except json.JSONDecodeError:
            return [], None, raw_text
    else:
        definition = raw_definition_json
        raw_text = as_json_text(raw_definition_json)

    if not isinstance(definition, dict):
        return [], None, raw_text

    args = definition.get("args") or []
    input_types: list[str] = []
    if isinstance(args, list):
        for arg in args:
            if isinstance(arg, dict):
                arg_type = normalize_type(arg.get("type"))
                if arg_type:
                    input_types.append(arg_type)

    output_type = None
    output = definition.get("output")
    if isinstance(output, dict):
        output_type = normalize_type(output.get("type"))

    return input_types, output_type, raw_text


def normalize_gee_scope(scope: Any) -> str:
    if str(scope or "").strip() == CODE_EDITOR_SCOPE:
        return CODE_EDITOR_SCOPE
    return CLIENT_LIBRARIES_SCOPE


def is_gee_analytical(class_name: str | None, scope: Any = None) -> int:
    if normalize_gee_scope(scope) == CODE_EDITOR_SCOPE:
        return 0
    if not class_name:
        return 0
    if class_name in NON_ANALYTICAL_GEE_CLASSES:
        return 0
    if class_name.startswith("ui."):
        return 0
    return 1


def is_oge_custom_model(catalog_id: int | None, operator_type: int | None) -> int:
    if catalog_id in OGE_CUSTOM_MODEL_CATALOG_IDS:
        return 1
    if operator_type == 2:
        return 1
    return 0


def operator_name_prefix(api_name: str | None) -> str | None:
    if not api_name or "." not in api_name:
        return None
    return api_name.split(".", 1)[0]


def is_oge_general_purpose(
    api_name: str | None,
    root_catalog_id: int | None,
    leaf_catalog_id: int | None,
) -> int:
    if leaf_catalog_id in OGE_GENERAL_PURPOSE_EXTRA_CATALOG_IDS:
        return 1

    prefix = operator_name_prefix(api_name)
    if (
        prefix in OGE_GENERAL_PURPOSE_NAME_PREFIXES
        and root_catalog_id in OGE_GENERAL_PURPOSE_ROOT_CATALOG_IDS
    ):
        return 1

    return 0


def schema_path() -> Path:
    if SCHEMA_PATH.exists():
        return SCHEMA_PATH
    return LEGACY_SCHEMA_PATH


def init_db(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(schema_path().read_text(encoding="utf-8"))

    gee_columns = {
        row[1].lower() for row in connection.execute("PRAGMA table_info(gee_api_info)")
    }
    if "scope" in gee_columns:
        connection.execute("DROP INDEX IF EXISTS idx_gee_api_info_scope")
        connection.execute("ALTER TABLE gee_api_info DROP COLUMN scope")

    oge_columns = {
        row[1].lower() for row in connection.execute("PRAGMA table_info(oge_api_info)")
    }
    if "samplecode" not in oge_columns:
        connection.execute("ALTER TABLE oge_api_info ADD COLUMN samplecode TEXT")


def execute_insert(
    connection: sqlite3.Connection,
    sql: str,
    rows: list[tuple[Any, ...]],
) -> int:
    before = connection.total_changes
    connection.executemany(sql, rows)
    return connection.total_changes - before


def insert_gee_api_info(
    connection: sqlite3.Connection,
    details: list[dict[str, Any]],
    *,
    update_existing: bool = False,
) -> dict[str, int]:
    now = datetime.now().isoformat(timespec="seconds")
    rows = []
    for item in details:
        arguments = item.get("arguments") or []
        arg_types = []
        if isinstance(arguments, list):
            for arg in arguments:
                if isinstance(arg, dict):
                    arg_type = normalize_type(arg.get("type"))
                    if arg_type:
                        arg_types.append(arg_type)

        scope = normalize_gee_scope(item.get("scope"))
        rows.append(
            (
                item.get("fullName"),
                item.get("className"),
                item.get("methodName"),
                normalize_type(item.get("returns")),
                as_json_text(arg_types),
                len(arg_types),
                item.get("description"),
                is_gee_analytical(item.get("className"), scope),
                item.get("lastUpdated") or now,
            )
        )

    rows = [row for row in rows if row[0] and row[1]]
    conflict_clause = (
        """
        DO UPDATE SET
            class_name = excluded.class_name,
            method_name = excluded.method_name,
            return_type = excluded.return_type,
            arg_types = excluded.arg_types,
            arg_count = excluded.arg_count,
            description = excluded.description,
            is_analytical = excluded.is_analytical,
            created_at = excluded.created_at
        """
        if update_existing
        else "DO NOTHING"
    )
    changed = execute_insert(
        connection,
        f"""
        INSERT INTO gee_api_info (api_full_name,
                                  class_name,
                                  method_name,
                                  return_type,
                                  arg_types,
                                  arg_count,
                                  description,
                                  is_analytical,
                                  created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(api_full_name) {conflict_clause}
        """,
        rows,
    )
    return {
        "source": len(details),
        "valid": len(rows),
        "inserted_or_updated": changed,
        "skipped_existing": max(len(rows) - changed, 0) if not update_existing else 0,
    }


def build_oge_parent_info(index_data: dict[str, Any] | None) -> dict[int, tuple[str, int | None, int | None]]:
    if not isinstance(index_data, dict):
        return {}

    parent_info: dict[int, tuple[str, int | None, int | None]] = {}
    for operator in index_data.get("operators", []):
        if not isinstance(operator, dict):
            continue

        operator_id = to_int(operator.get("id"))
        parents = operator.get("parents") or []
        if operator_id is None:
            continue

        path_names = [
            str(parent.get("name"))
            for parent in parents
            if isinstance(parent, dict) and parent.get("name")
        ]
        root_catalog_id = to_int(parents[0].get("id")) if parents else None
        leaf_catalog_id = to_int(parents[-1].get("id")) if parents else None
        parent_info[operator_id] = (
            " > ".join(path_names),
            root_catalog_id,
            leaf_catalog_id,
        )
    return parent_info


def oge_catalog_ids_from_detail(item: dict[str, Any]) -> tuple[int | None, int | None]:
    organization = item.get("organization")
    if not isinstance(organization, dict):
        return None, None
    return (
        to_int(organization.get("rootCatalogId")),
        to_int(organization.get("leafCatalogId")),
    )


def insert_oge_api_info(
    connection: sqlite3.Connection,
    details: list[dict[str, Any]],
    *,
    index_data: dict[str, Any] | None = None,
    update_existing: bool = False,
) -> dict[str, int]:
    parent_info = build_oge_parent_info(index_data)
    rows = []
    for item in details:
        input_types, output_type, raw_definition_json = parse_definition(
            item.get("definitionJson")
        )
        api_name = item.get("name")
        catalog_id = to_int(item.get("catalogId"))
        operator_type = to_int(item.get("type"))

        detail_root_catalog_id, detail_leaf_catalog_id = oge_catalog_ids_from_detail(item)
        if item.get("id") is not None and to_int(item.get("id")) in parent_info:
            _parent_path, root_catalog_id, leaf_catalog_id = parent_info[to_int(item.get("id"))]
        else:
            root_catalog_id = detail_root_catalog_id
            leaf_catalog_id = detail_leaf_catalog_id

        rows.append(
            (
                api_name,
                catalog_id,
                item.get("catalogName"),
                as_json_text(input_types),
                output_type,
                item.get("description"),
                is_oge_custom_model(catalog_id, operator_type),
                int("_deprecated" in str(api_name or "").lower()),
                is_oge_general_purpose(api_name, root_catalog_id, leaf_catalog_id),
                raw_definition_json,
                item.get("sampleCode") or item.get("samplecode"),
            )
        )

    rows = [row for row in rows if row[0]]
    conflict_clause = (
        """
        DO UPDATE SET
            catalog_id = excluded.catalog_id,
            catalog_name = excluded.catalog_name,
            input_types = excluded.input_types,
            output_type = excluded.output_type,
            description = excluded.description,
            is_custom_model = excluded.is_custom_model,
            is_deprecated = excluded.is_deprecated,
            is_general_purpose = excluded.is_general_purpose,
            raw_definition_json = excluded.raw_definition_json,
            samplecode = excluded.samplecode
        """
        if update_existing
        else "DO NOTHING"
    )
    changed = execute_insert(
        connection,
        f"""
        INSERT INTO oge_api_info (api_name,
                                  catalog_id,
                                  catalog_name,
                                  input_types,
                                  output_type,
                                  description,
                                  is_custom_model,
                                  is_deprecated,
                                  is_general_purpose,
                                  raw_definition_json,
                                  samplecode)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(api_name) {conflict_clause}
        """,
        rows,
    )
    return {
        "source": len(details),
        "valid": len(rows),
        "inserted_or_updated": changed,
        "skipped_existing": max(len(rows) - changed, 0) if not update_existing else 0,
    }


def short_gee_class_name(class_name: str) -> str:
    if class_name.startswith("ee."):
        return class_name.removeprefix("ee.")
    return class_name


def collect_gee_classes(
    details: list[dict[str, Any]],
    scope: str | None = None,
) -> Counter[str]:
    classes: Counter[str] = Counter()
    for item in details:
        class_name = item.get("className")
        if not class_name:
            continue
        item_scope = normalize_gee_scope(item.get("scope"))
        if scope is not None and item_scope != scope:
            continue
        classes[str(class_name)] += 1
    return classes


def collect_oge_prefix_classes(details: list[dict[str, Any]]) -> Counter[str]:
    prefixes: Counter[str] = Counter()
    for item in details:
        name = str(item.get("name") or "")
        if "." in name:
            prefixes[name.rsplit(".", 1)[0]] += 1
    return prefixes


def collect_oge_definition_types(
    details: list[dict[str, Any]],
) -> tuple[Counter[str], Counter[str]]:
    input_types: Counter[str] = Counter()
    output_types: Counter[str] = Counter()
    for item in details:
        item_input_types, output_type, _ = parse_definition(item.get("definitionJson"))
        input_types.update(item_input_types)
        if output_type:
            output_types[output_type] += 1
    return input_types, output_types


def collect_oge_mapping_classes(details: list[dict[str, Any]]) -> set[str]:
    oge_prefixes = collect_oge_prefix_classes(details)
    oge_input_types, oge_output_types = collect_oge_definition_types(details)
    oge_type_names = set(oge_input_types) | set(oge_output_types)

    mapping_classes = set(oge_prefixes)
    for type_name in oge_type_names:
        if "<" in type_name or "[" in type_name or "(" in type_name:
            continue
        mapping_classes.add(type_name)
    return mapping_classes


def build_class_mapping_rows(
    gee_details: list[dict[str, Any]],
    oge_details: list[dict[str, Any]],
) -> list[tuple[str, str | None, int, str]]:
    gee_classes = collect_gee_classes(gee_details, CLIENT_LIBRARIES_SCOPE)
    oge_classes = collect_oge_mapping_classes(oge_details)

    matched_rows: list[tuple[str, str | None, int, str]] = []
    unmatched_rows: list[tuple[str, str | None, int, str]] = []

    for gee_class, _count in gee_classes.most_common():
        if gee_class in SPECIAL_CLASS_MAPPINGS:
            oge_class, remark = SPECIAL_CLASS_MAPPINGS[gee_class]
            matched_rows.append((gee_class, oge_class, 1, remark))
            continue

        short_name = short_gee_class_name(gee_class)
        if short_name in oge_classes:
            matched_rows.append((gee_class, short_name, 1, "Class names match."))
        else:
            unmatched_rows.append((gee_class, None, 0, "No direct OGE class found."))

    return matched_rows + unmatched_rows


def sync_new_class_mapping(
    connection: sqlite3.Connection,
    gee_details: list[dict[str, Any]],
    oge_details: list[dict[str, Any]],
) -> dict[str, int]:
    rows = build_class_mapping_rows(gee_details, oge_details)
    existing_pairs: set[tuple[str, str | None]] = set()
    existing_unmatched: set[str] = set()

    for gee_class, oge_class in connection.execute(
        "SELECT gee_class, oge_class FROM class_mapping"
    ):
        pair = (str(gee_class), str(oge_class) if oge_class is not None else None)
        existing_pairs.add(pair)
        if oge_class is None:
            existing_unmatched.add(str(gee_class))

    pending = []
    for row in rows:
        gee_class, oge_class, _is_valid, _remark = row
        pair = (gee_class, oge_class)
        if oge_class is None:
            if gee_class in existing_unmatched:
                continue
            existing_unmatched.add(gee_class)
        elif pair in existing_pairs:
            continue
        existing_pairs.add(pair)
        pending.append(row)

    inserted = execute_insert(
        connection,
        """
        INSERT OR IGNORE INTO class_mapping (gee_class, oge_class, is_valid, remark)
        VALUES (?, ?, ?, ?)
        """,
        pending,
    )
    return {
        "source": len(rows),
        "inserted": inserted,
        "skipped_existing": max(len(rows) - inserted, 0),
    }


def replace_class_mapping(
    connection: sqlite3.Connection,
    gee_details: list[dict[str, Any]],
    oge_details: list[dict[str, Any]],
) -> int:
    rows = build_class_mapping_rows(gee_details, oge_details)
    connection.execute("DELETE FROM class_mapping")
    connection.execute("DELETE FROM sqlite_sequence WHERE name = 'class_mapping'")
    connection.executemany(
        """
        INSERT INTO class_mapping (gee_class, oge_class, is_valid, remark)
        VALUES (?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)


def write_class_report(
    gee_details: list[dict[str, Any]],
    oge_details: list[dict[str, Any]],
    *,
    path: Path = CLASS_REPORT_PATH,
) -> None:
    gee_classes = collect_gee_classes(gee_details)
    oge_prefixes = collect_oge_prefix_classes(oge_details)
    oge_input_types, oge_output_types = collect_oge_definition_types(oge_details)
    oge_all_types = sorted(set(oge_input_types) | set(oge_output_types))

    lines: list[str] = []
    lines.append("OGE/GEE operator class extraction")
    lines.append(f"Generated at: {datetime.now().isoformat(timespec='seconds')}")
    lines.append("")
    lines.append(f"GEE API classes: {len(gee_classes)}")
    lines.append("class_name\toperator_count")
    for class_name, count in gee_classes.most_common():
        lines.append(f"{class_name}\t{count}")

    code_editor_classes = collect_gee_classes(gee_details, CODE_EDITOR_SCOPE)
    lines.append("")
    lines.append(f"GEE Code Editor classes: {len(code_editor_classes)}")
    lines.append("class_name\toperator_count")
    for class_name, count in code_editor_classes.most_common():
        lines.append(f"{class_name}\t{count}")

    lines.append("")
    lines.append(f"OGE operator name-prefix classes: {len(oge_prefixes)}")
    lines.append("oge_class_prefix\toperator_count")
    for class_name, count in oge_prefixes.most_common():
        lines.append(f"{class_name}\t{count}")

    lines.append("")
    lines.append(f"OGE definitionJson types: {len(oge_all_types)}")
    lines.append("type\tinput_count\toutput_count")
    for type_name in oge_all_types:
        lines.append(
            f"{type_name}\t{oge_input_types.get(type_name, 0)}\t"
            f"{oge_output_types.get(type_name, 0)}"
        )

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def table_counts(connection: sqlite3.Connection) -> dict[str, int]:
    names = [
        "class_mapping",
        "gee_api_info",
        "oge_api_info",
        "mapping_candidates",
        "operator_mapping",
    ]
    return {
        name: connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        for name in names
    }


def connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    return sqlite3.connect(db_path)
