from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from .operator_paths import (
    OGE_RAW_DIR,
    load_cached_json,
    write_json,
)


TREE_URL = "http://www.openearth.org.cn/api/model/getTree"
DETAIL_URL = "http://www.openearth.org.cn/api/model/get"

TREE_FILE = OGE_RAW_DIR / "OperatorTreeRaw.json"
INDEX_FILE = OGE_RAW_DIR / "OperatorIndex.json"
DETAIL_FILE = OGE_RAW_DIR / "OperatorDetailsRaw.json"
FAILED_DETAIL_FILE = OGE_RAW_DIR / "FailedDetailIds.json"

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/149.0.0.0 Safari/537.36 Edg/149.0.0.0"
    ),
    "Referer": "http://www.openearth.org.cn/models",
}


def build_headers() -> dict[str, str]:
    headers = dict(HEADERS)
    token = os.getenv("OPENEARTH_TOKEN", "").strip()
    if token:
        headers["Authorization"] = token if token.startswith("Bearer ") else f"Bearer {token}"
    return headers


def load_oge_tree() -> tuple[dict[str, Any], Path]:
    data, path = load_cached_json(TREE_FILE)
    return data, path


def load_oge_index() -> tuple[dict[str, Any], Path]:
    data, path = load_cached_json(INDEX_FILE)
    return data, path


def load_oge_details() -> tuple[list[dict[str, Any]], Path]:
    data, path = load_cached_json(DETAIL_FILE)
    if not isinstance(data, list):
        raise ValueError(f"OGE detail cache is not a list: {path}")
    return [item for item in data if isinstance(item, dict)], path


def fetch_json(url: str, *, params: dict[str, Any] | None = None, timeout: int = 20) -> dict[str, Any]:
    import requests

    response = requests.get(url, params=params, headers=build_headers(), timeout=timeout)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError(f"Expected object response from {url}")
    return data


def crawl_oge_tree() -> dict[str, Any]:
    tree = fetch_json(TREE_URL, timeout=20)
    write_json(TREE_FILE, tree)
    return tree


def category_from_node(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": node.get("id"),
        "globalNodeId": node.get("globalNodeId"),
        "name": node.get("name"),
        "nameEn": node.get("nameEn"),
        "alias": node.get("alias"),
        "aliasEn": node.get("aliasEn"),
        "nodeType": node.get("nodeType"),
        "modelCount": node.get("modelCount"),
    }


def build_organization(path: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "path": path,
        "pathIds": [item.get("id") for item in path],
        "pathNames": [item.get("name") for item in path],
        "pathNamesEn": [item.get("nameEn") for item in path],
        "pathName": " / ".join(item.get("name") or "" for item in path),
        "pathNameEn": " / ".join(item.get("nameEn") or "" for item in path),
        "rootCatalogId": path[0].get("id") if path else None,
        "rootCatalogName": path[0].get("name") if path else None,
        "rootCatalogNameEn": path[0].get("nameEn") if path else None,
        "leafCatalogId": path[-1].get("id") if path else None,
        "leafCatalogName": path[-1].get("name") if path else None,
        "leafCatalogNameEn": path[-1].get("nameEn") if path else None,
    }


def operator_from_node(node: dict[str, Any], parent_path: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": node.get("id"),
        "globalNodeId": node.get("globalNodeId"),
        "name": node.get("name"),
        "nameEn": node.get("nameEn"),
        "alias": node.get("alias"),
        "aliasEn": node.get("aliasEn"),
        "nodeType": node.get("nodeType"),
        "modelCount": node.get("modelCount"),
        "parents": parent_path,
        "organization": build_organization(parent_path),
    }


def walk_tree(
    node: Any,
    parent_path: list[dict[str, Any]],
    operators: list[dict[str, Any]],
    category_count: int,
) -> int:
    if isinstance(node, list):
        for item in node:
            category_count = walk_tree(item, parent_path, operators, category_count)
        return category_count

    if not isinstance(node, dict):
        return category_count

    node_type = node.get("nodeType")
    if node_type == 0:
        category_count += 1
        current_path = parent_path + [category_from_node(node)]
        for child in node.get("children") or []:
            category_count = walk_tree(child, current_path, operators, category_count)
        return category_count

    if node_type == 1:
        operators.append(operator_from_node(node, parent_path))
        return category_count

    for child in node.get("children") or []:
        category_count = walk_tree(child, parent_path, operators, category_count)
    return category_count


def build_oge_index(tree: dict[str, Any]) -> dict[str, Any]:
    operators: list[dict[str, Any]] = []
    category_count = walk_tree(tree.get("data", []), [], operators, 0)
    operator_ids = [item["id"] for item in operators if item.get("id") is not None]

    index_data = {
        "summary": {
            "treeCode": tree.get("code"),
            "treeMessage": tree.get("msg"),
            "categoryCount": category_count,
            "operatorCount": len(operator_ids),
        },
        "operatorIds": operator_ids,
        "operators": operators,
        "tree": tree.get("data", []),
    }
    write_json(INDEX_FILE, index_data)
    return index_data


def crawl_oge_index() -> dict[str, Any]:
    return build_oge_index(crawl_oge_tree())


def load_existing_details(fresh: bool) -> list[dict[str, Any]]:
    if fresh:
        return []
    try:
        details, _path = load_oge_details()
        return details
    except FileNotFoundError:
        return []


def fetch_detail(operator_id: Any, retries: int) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            data = fetch_json(
                DETAIL_URL,
                params={"modelId": operator_id},
                timeout=20,
            )
            if data.get("code") != 20000:
                raise RuntimeError(f"OGE API returned {data.get('code')}: {data.get('msg')}")
            operator = data.get("data")
            if not isinstance(operator, dict):
                raise RuntimeError("OGE API returned empty detail data")
            operator.setdefault("id", operator_id)
            return operator
        except Exception as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(min(20, attempt * attempt))
    raise RuntimeError(str(last_error))


def build_summary(
    details: list[dict[str, Any]],
    failures: list[Any],
    *,
    index_data: dict[str, Any],
    current_index_count: int = 0,
    stale_cache_count: int = 0,
) -> dict[str, Any]:
    catalog_names = {
        str(item.get("catalogName"))
        for item in details
        if item.get("catalogName")
    }
    return {
        "indexOperatorCount": len(index_data.get("operatorIds", [])),
        "currentIndexOperatorCount": current_index_count,
        "operatorCount": len(details),
        "staleCacheCount": stale_cache_count,
        "catalogCount": len(catalog_names),
        "failedCount": len(failures),
    }


def ordered_details_with_stale_cache(
    operator_ids: list[Any],
    details_by_id: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    current_ids = [str(operator_id) for operator_id in operator_ids]
    current_id_set = set(current_ids)
    ordered_details = [
        details_by_id[operator_id]
        for operator_id in current_ids
        if operator_id in details_by_id
    ]
    stale_details = [
        detail
        for operator_id, detail in details_by_id.items()
        if operator_id not in current_id_set
    ]
    return ordered_details + stale_details, len(stale_details)


def update_oge_details(
    index_data: dict[str, Any],
    *,
    fresh: bool = False,
    limit: int = 0,
    retries: int = 3,
) -> dict[str, Any]:
    operator_ids = index_data.get("operatorIds", [])
    if not isinstance(operator_ids, list):
        operator_ids = []
    if limit > 0:
        operator_ids = operator_ids[:limit]

    organization_by_id = {
        item.get("id"): item.get("organization", {})
        for item in index_data.get("operators", [])
        if isinstance(item, dict)
    }

    details_by_id: dict[str, dict[str, Any]] = {
        str(detail["id"]): detail
        for detail in load_existing_details(fresh)
        if isinstance(detail, dict) and detail.get("id") is not None
    }

    for operator_id in operator_ids:
        key = str(operator_id)
        if key not in details_by_id:
            continue
        refreshed = dict(details_by_id[key])
        refreshed["organization"] = organization_by_id.get(operator_id, {})
        details_by_id[key] = refreshed

    pending_ids = [operator_id for operator_id in operator_ids if str(operator_id) not in details_by_id]
    failures: list[Any] = []

    print("OGE existing detail count:", len(details_by_id))
    print("OGE pending detail count:", len(pending_ids))

    for index, operator_id in enumerate(pending_ids, start=1):
        try:
            operator = fetch_detail(operator_id, retries)
            operator["organization"] = organization_by_id.get(operator_id, {})
            details_by_id[str(operator.get("id", operator_id))] = operator
        except Exception as exc:
            print(f"OGE detail failed id={operator_id}: {exc}")
            failures.append(operator_id)

        if index == 1 or index % 50 == 0 or index == len(pending_ids):
            print(
                f"OGE processed pending {index}/{len(pending_ids)} "
                f"success={len(details_by_id)} failed={len(failures)}"
            )

        if index % 100 == 0:
            partial_details, stale_count = ordered_details_with_stale_cache(
                operator_ids,
                details_by_id,
            )
            partial_summary = build_summary(
                partial_details,
                failures,
                index_data=index_data,
                current_index_count=len(operator_ids),
                stale_cache_count=stale_count,
            )
            write_json(DETAIL_FILE, partial_details)
            write_json(FAILED_DETAIL_FILE, failures)
            write_json(DETAIL_FILE.with_name("OperatorDetailSummary.json"), partial_summary)

    ordered_details, stale_count = ordered_details_with_stale_cache(operator_ids, details_by_id)
    summary = build_summary(
        ordered_details,
        failures,
        index_data=index_data,
        current_index_count=len(operator_ids),
        stale_cache_count=stale_count,
    )

    write_json(DETAIL_FILE, ordered_details)
    write_json(FAILED_DETAIL_FILE, failures)
    write_json(DETAIL_FILE.with_name("OperatorDetailSummary.json"), summary)

    return {
        "details": ordered_details,
        "failures": failures,
        "summary": summary,
        "pending_count": len(pending_ids),
        "detail_file": DETAIL_FILE,
        "failed_file": FAILED_DETAIL_FILE,
    }
