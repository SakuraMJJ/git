from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


DATA_BASE_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = DATA_BASE_DIR.parent
if str(DATA_BASE_DIR) not in sys.path:
    sys.path.insert(0, str(DATA_BASE_DIR))

from operators.operator_paths import DB_PATH, REPORT_DIR


MAPPING_REVIEW_DIR = PROJECT_DIR / "mapping" / "gee_oge_review"
DIFF_REPORT = MAPPING_REVIEW_DIR / "GEE_OGE与完整报告差异说明.md"
STATUS_REPORT = MAPPING_REVIEW_DIR / "GEE_OGE完整实现状态报告(1).md"
AUDIT_REPORT = REPORT_DIR / "operator_mapping_import_report.json"

GEE_API_ALIASES = {
    "ee.Feature.contained": "ee.Feature.containedIn",
}

OGE_API_ALIASES = {
    "Feature.contained": "Feature.containedIn",
}

# The diff report says these OGE operators were not found or are uncertain.
UNCERTAIN_OGE_APIS = {
    "Coverage.svmClassificationBySAGA",
    "Coverage.unmask",
    "List Declaration",
    "List Sequence",
}

# Explicit direct mappings supplied by the diff report. These override rows that
# the full status report marked as wrong, or add recently available OGE APIs that
# the full report did not mention.
DIFF_DIRECT_OVERRIDES = {
    "ee.Image.remap": "Coverage.remap",
    "ee.Kernel.circle": "Kernel.circle",
    "ee.Kernel.square": "Kernel.square",
    "ee.Feature.set": "Feature.set",
    "ee.Image.and": "Coverage.and",
    "ee.Image.rgbToHsv": "Coverage.rgbToHsv",
    "ee.Feature": "Feature.loadFromGeometry",
}

# Mentioned in the diff report, but it says the GEE API was not found.
DIFF_EXPLICIT_SKIP_GEE_APIS = {
    "ee.FeatureCollection.fromFeatures",
}


@dataclass(frozen=True)
class MappingRow:
    gee_api: str
    oge_api: str | None
    mapping_type: str
    source: str
    comment: str
    native_python_function: str | None = None


def read_report(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    # Some older generated reports may be UTF-8 text decoded as GBK and saved
    # back. If that signature appears, repair it; otherwise keep normal UTF-8.
    if "瀹屾暣" in text or "鏄犲皠" in text:
        try:
            return text.encode("gbk").decode("utf-8")
        except UnicodeError:
            return text
    return text


def split_table_row(line: str) -> list[str]:
    line = line.strip()
    if not line.startswith("|"):
        return []
    return [cell.strip() for cell in line.strip("|").split("|")]


def is_separator_row(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)


def table_context(headings: list[str]) -> str:
    return " > ".join(headings[-4:])


def iter_markdown_tables(text: str) -> list[dict[str, Any]]:
    lines = text.splitlines()
    headings: list[str] = []
    tables: list[dict[str, Any]] = []
    index = 0
    in_code_block = False

    while index < len(lines):
        line = lines[index].strip()
        if line.startswith("```"):
            in_code_block = not in_code_block
            index += 1
            continue
        if in_code_block:
            index += 1
            continue

        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            title = line[level:].strip()
            headings = headings[: level - 1] + [title]
            index += 1
            continue

        if line.startswith("|") and index + 1 < len(lines):
            header = split_table_row(lines[index])
            separator = split_table_row(lines[index + 1])
            if header and is_separator_row(separator):
                rows: list[list[str]] = []
                index += 2
                while index < len(lines) and lines[index].strip().startswith("|"):
                    row = split_table_row(lines[index])
                    if row:
                        rows.append(row)
                    index += 1
                tables.append(
                    {
                        "context": table_context(headings),
                        "headers": header,
                        "rows": rows,
                    }
                )
                continue

        index += 1

    return tables


def first_backtick_value(text: str) -> str | None:
    match = re.search(r"`([^`]+)`", text)
    if not match:
        return None
    return match.group(1).strip()


def has_problem_or_difference(text: str) -> bool:
    markers = ("🔴", "🟡", "有误", "错误", "差异", "需修正", "不同")
    return any(marker in text for marker in markers)


def is_green_status(text: str) -> bool:
    return "🟢" in text and not has_problem_or_difference(text.replace("🟢", ""))


def normalize_header_index(headers: list[str], keyword: str) -> int | None:
    for index, header in enumerate(headers):
        if keyword in header:
            return index
    return None


def collect_direct_mappings(status_text: str) -> list[MappingRow]:
    rows: list[MappingRow] = []
    for table in iter_markdown_tables(status_text):
        headers = table["headers"]
        gee_index = normalize_header_index(headers, "GEE API")
        oge_index = normalize_header_index(headers, "OGE API")
        status_index = normalize_header_index(headers, "状态")
        if gee_index is None or oge_index is None or status_index is None:
            continue

        for source_row in table["rows"]:
            if max(gee_index, oge_index, status_index) >= len(source_row):
                continue

            gee_api = first_backtick_value(source_row[gee_index])
            oge_api = first_backtick_value(source_row[oge_index])
            status = source_row[status_index]
            if not gee_api or not oge_api or oge_api == "Python":
                continue
            if oge_api in UNCERTAIN_OGE_APIS:
                continue
            if not is_green_status(status):
                continue

            rows.append(
                MappingRow(
                    gee_api=gee_api,
                    oge_api=oge_api,
                    mapping_type="one_to_one",
                    source="GEE_OGE完整实现状态报告(1).md",
                    comment=f"完整实现状态报告标注为绿色正确映射；章节：{table['context']}",
                )
            )

    return rows


def collect_native_python_mappings(status_text: str) -> list[MappingRow]:
    rows: list[MappingRow] = []
    for table in iter_markdown_tables(status_text):
        headers = table["headers"]
        gee_index = normalize_header_index(headers, "GEE API")
        python_index = normalize_header_index(headers, "Python 函数")
        if gee_index is None or python_index is None:
            continue

        for source_row in table["rows"]:
            if max(gee_index, python_index) >= len(source_row):
                continue

            gee_api = first_backtick_value(source_row[gee_index])
            function_name = first_backtick_value(source_row[python_index])
            if not gee_api or not function_name:
                continue

            rows.append(
                MappingRow(
                    gee_api=gee_api,
                    oge_api=None,
                    mapping_type="native_python",
                    source="GEE_OGE完整实现状态报告(1).md",
                    comment=f"完整实现状态报告列为 Python 实现；章节：{table['context']}",
                    native_python_function=function_name,
                )
            )

    return rows


def collect_diff_overrides() -> list[MappingRow]:
    rows: list[MappingRow] = []
    for gee_api, oge_api in DIFF_DIRECT_OVERRIDES.items():
        rows.append(
            MappingRow(
                gee_api=gee_api,
                oge_api=oge_api,
                mapping_type="one_to_one",
                source="GEE_OGE与完整报告差异说明.md",
                comment="差异说明明确给出的直接对应映射，覆盖完整实现状态报告中的问题/遗漏。",
            )
        )
    return rows


def load_api_ids(connection: sqlite3.Connection, table: str, name_column: str) -> dict[str, int]:
    return {
        str(name): int(row_id)
        for row_id, name in connection.execute(f"SELECT id, {name_column} FROM {table}")
    }


def build_rows(connection: sqlite3.Connection) -> tuple[list[tuple[Any, ...]], dict[str, Any]]:
    status_text = read_report(STATUS_REPORT)
    _diff_text = read_report(DIFF_REPORT)

    direct_rows = collect_direct_mappings(status_text)
    override_rows = collect_diff_overrides()
    native_rows = collect_native_python_mappings(status_text)

    by_gee: dict[str, MappingRow] = {}
    skipped_duplicate_lower_priority: list[dict[str, str]] = []

    for row in direct_rows:
        by_gee[row.gee_api] = row

    for row in override_rows:
        by_gee[row.gee_api] = row

    for row in native_rows:
        if row.gee_api in by_gee:
            skipped_duplicate_lower_priority.append(
                {
                    "gee_api": row.gee_api,
                    "skipped_mapping_type": row.mapping_type,
                    "kept_mapping_type": by_gee[row.gee_api].mapping_type,
                }
            )
            continue
        by_gee[row.gee_api] = row

    for gee_api in DIFF_EXPLICIT_SKIP_GEE_APIS:
        by_gee.pop(gee_api, None)

    gee_ids = load_api_ids(connection, "gee_api_info", "api_full_name")
    oge_ids = load_api_ids(connection, "oge_api_info", "api_name")

    insert_rows: list[tuple[Any, ...]] = []
    missing_gee: list[dict[str, str | None]] = []
    missing_oge: list[dict[str, str | None]] = []
    skipped_uncertain: list[str] = sorted(UNCERTAIN_OGE_APIS)

    for row in sorted(by_gee.values(), key=lambda item: item.gee_api):
        gee_lookup_name = GEE_API_ALIASES.get(row.gee_api, row.gee_api)
        oge_lookup_name = OGE_API_ALIASES.get(row.oge_api or "", row.oge_api)

        gee_id = gee_ids.get(gee_lookup_name)
        if gee_id is None:
            missing_gee.append(
                {
                    "gee_api": row.gee_api,
                    "gee_lookup_name": gee_lookup_name,
                    "oge_api": row.oge_api,
                    "mapping_type": row.mapping_type,
                }
            )
            continue

        oge_id = None
        if row.mapping_type != "native_python":
            if row.oge_api is None:
                missing_oge.append(
                    {
                        "gee_api": row.gee_api,
                        "oge_api": None,
                        "mapping_type": row.mapping_type,
                    }
                )
                continue
            oge_id = oge_ids.get(oge_lookup_name)
            if oge_id is None:
                missing_oge.append(
                    {
                        "gee_api": row.gee_api,
                        "oge_api": row.oge_api,
                        "oge_lookup_name": oge_lookup_name,
                        "mapping_type": row.mapping_type,
                    }
                )
                continue

        insert_rows.append(
            (
                gee_id,
                oge_id,
                row.mapping_type,
            )
        )

    audit = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_reports": [str(STATUS_REPORT), str(DIFF_REPORT)],
        "candidate_counts": {
            "direct_green_from_status_report": len(direct_rows),
            "direct_overrides_from_diff_report": len(override_rows),
            "native_python_from_status_report": len(native_rows),
        },
        "insertable_rows": len(insert_rows),
        "skipped_duplicate_lower_priority": skipped_duplicate_lower_priority,
        "skipped_uncertain_oge_apis": skipped_uncertain,
        "explicitly_skipped_gee_apis": sorted(DIFF_EXPLICIT_SKIP_GEE_APIS),
        "gee_api_aliases": GEE_API_ALIASES,
        "oge_api_aliases": OGE_API_ALIASES,
        "missing_gee_api_rows": missing_gee,
        "missing_oge_api_rows": missing_oge,
        "operator_mapping_columns_written": [
            "gee_api_id",
            "oge_api_id",
            "mapping_type",
        ],
        "operator_mapping_columns_left_empty": [
            "combo_steps",
            "native_python_code",
            "confidence",
            "llm_judge_detail",
            "review_comment",
        ],
    }
    return insert_rows, audit


def write_rows(
    connection: sqlite3.Connection,
    rows: list[tuple[Any, ...]],
    *,
    replace: bool,
) -> int:
    existing_count = connection.execute("SELECT COUNT(*) FROM operator_mapping").fetchone()[0]
    if existing_count and not replace:
        raise RuntimeError(
            "operator_mapping is not empty. Re-run with --replace to rebuild it from reports."
        )

    if replace:
        connection.execute("DELETE FROM operator_mapping")
        connection.execute("DELETE FROM sqlite_sequence WHERE name = 'operator_mapping'")

    connection.executemany(
        """
        INSERT INTO operator_mapping (
            gee_api_id,
            oge_api_id,
            mapping_type
        )
        VALUES (?, ?, ?)
        """,
        rows,
    )
    return len(rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Populate operator_mapping from the GEE/OGE review reports.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Only print counts and write audit JSON.")
    parser.add_argument("--replace", action="store_true", help="Clear operator_mapping before inserting.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(DB_PATH) as connection:
        rows, audit = build_rows(connection)
        if args.dry_run:
            inserted = 0
        else:
            inserted = write_rows(connection, rows, replace=args.replace)
            connection.commit()

    audit["dry_run"] = bool(args.dry_run)
    audit["inserted_rows"] = inserted
    AUDIT_REPORT.write_text(
        json.dumps(audit, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"Database: {DB_PATH}")
    print(f"Insertable rows: {audit['insertable_rows']}")
    print(f"Inserted rows: {inserted}")
    print(f"Missing GEE rows: {len(audit['missing_gee_api_rows'])}")
    print(f"Missing OGE rows: {len(audit['missing_oge_api_rows'])}")
    print(f"Audit report: {AUDIT_REPORT}")


if __name__ == "__main__":
    main()
