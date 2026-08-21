from __future__ import annotations

import argparse

from operators.gee_operator_source import (
    crawl_gee_index,
    load_gee_details,
    load_gee_index,
    update_gee_details,
)
from operators.oge_operator_source import load_oge_details
from operators.operator_db import (
    connect,
    init_db,
    insert_gee_api_info,
    sync_new_class_mapping,
    table_counts,
    write_class_report,
)
from operators.operator_paths import DB_PATH, ensure_data_dirs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch GEE operators and insert only new APIs into Operator_DB.db.",
    )
    parser.add_argument(
        "--from-cache",
        action="store_true",
        help="Read cached JSON instead of requesting the website.",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore cached detail pages and refetch all website details.",
    )
    parser.add_argument("--limit", type=int, default=0, help="Limit operators for testing.")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent detail requests.")
    parser.add_argument("--retries", type=int, default=3, help="Detail request retries.")
    parser.add_argument(
        "--update-existing",
        action="store_true",
        help="Update existing API rows as well as inserting new ones.",
    )
    parser.add_argument(
        "--skip-class-mapping",
        action="store_true",
        help="Do not add new class_mapping rows.",
    )
    return parser.parse_args()


def maybe_load_oge_details() -> list[dict]:
    try:
        details, path = load_oge_details()
        print(f"Loaded OGE detail cache for class mapping: {path}")
        return details
    except FileNotFoundError:
        print("OGE detail cache not found; skipped class_mapping/report update.")
        return []


def main() -> None:
    args = parse_args()
    ensure_data_dirs()

    if args.from_cache:
        index_data, index_path = load_gee_index()
        gee_details, detail_path = load_gee_details()
        print(f"Loaded GEE index cache: {index_path}")
        print(f"Loaded GEE detail cache: {detail_path}")
    else:
        print("Fetching GEE operator index...")
        index_data = crawl_gee_index()
        print("Fetching missing GEE operator details...")
        detail_result = update_gee_details(
            index_data,
            fresh=args.fresh,
            limit=args.limit,
            workers=args.workers,
            retries=args.retries,
        )
        gee_details = detail_result["details"]

    oge_details = [] if args.skip_class_mapping else maybe_load_oge_details()

    with connect(DB_PATH) as connection:
        init_db(connection)
        gee_stats = insert_gee_api_info(
            connection,
            gee_details,
            update_existing=args.update_existing,
        )
        class_stats = None
        if oge_details and not args.skip_class_mapping:
            class_stats = sync_new_class_mapping(connection, gee_details, oge_details)
        connection.commit()
        counts = table_counts(connection)

    if oge_details and not args.skip_class_mapping:
        write_class_report(gee_details, oge_details)

    print(f"Database: {DB_PATH}")
    print(f"GEE source rows: {gee_stats['source']}")
    print(f"GEE valid rows: {gee_stats['valid']}")
    print(f"GEE inserted/updated rows: {gee_stats['inserted_or_updated']}")
    print(f"GEE skipped existing rows: {gee_stats['skipped_existing']}")
    if class_stats is not None:
        print(f"New class_mapping rows: {class_stats['inserted']}")
    for table_name, count in counts.items():
        print(f"{table_name}: {count}")


if __name__ == "__main__":
    main()
