from __future__ import annotations

import argparse
import sys
from pathlib import Path

DATA_BASE_DIR = Path(__file__).resolve().parents[1]
if str(DATA_BASE_DIR) not in sys.path:
    sys.path.insert(0, str(DATA_BASE_DIR))

from operators.gee_operator_source import load_gee_details
from operators.oge_operator_source import load_oge_details, load_oge_index
from operators.operator_db import (
    connect,
    init_db,
    insert_gee_api_info,
    insert_oge_api_info,
    replace_class_mapping,
    sync_new_class_mapping,
    table_counts,
    write_class_report,
)
from operators.operator_paths import DB_PATH, ensure_data_dirs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Load cached GEE/OGE operator JSON into Operator_DB.db.",
    )
    parser.add_argument(
        "--update-existing",
        action="store_true",
        help="Update existing API rows as well as inserting new ones.",
    )
    parser.add_argument(
        "--replace-class-mapping",
        action="store_true",
        help="Rebuild class_mapping from scratch instead of only adding new rows.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    ensure_data_dirs()

    gee_details, gee_detail_path = load_gee_details()
    oge_details, oge_detail_path = load_oge_details()
    oge_index, oge_index_path = load_oge_index()

    with connect(DB_PATH) as connection:
        init_db(connection)
        gee_stats = insert_gee_api_info(
            connection,
            gee_details,
            update_existing=args.update_existing,
        )
        oge_stats = insert_oge_api_info(
            connection,
            oge_details,
            index_data=oge_index,
            update_existing=args.update_existing,
        )
        if args.replace_class_mapping:
            class_mapping_count = replace_class_mapping(connection, gee_details, oge_details)
            class_mapping_label = "Rebuilt class_mapping rows"
        else:
            class_stats = sync_new_class_mapping(connection, gee_details, oge_details)
            class_mapping_count = class_stats["inserted"]
            class_mapping_label = "New class_mapping rows"
        connection.commit()
        counts = table_counts(connection)

    write_class_report(gee_details, oge_details)

    print(f"Database: {DB_PATH}")
    print(f"GEE detail cache: {gee_detail_path}")
    print(f"OGE detail cache: {oge_detail_path}")
    print(f"OGE index cache: {oge_index_path}")
    print(f"GEE inserted/updated rows: {gee_stats['inserted_or_updated']}")
    print(f"GEE skipped existing rows: {gee_stats['skipped_existing']}")
    print(f"OGE inserted/updated rows: {oge_stats['inserted_or_updated']}")
    print(f"OGE skipped existing rows: {oge_stats['skipped_existing']}")
    print(f"{class_mapping_label}: {class_mapping_count}")
    for table_name, count in counts.items():
        print(f"{table_name}: {count}")


if __name__ == "__main__":
    main()
