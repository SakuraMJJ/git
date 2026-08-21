from __future__ import annotations

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin, urlsplit, urlunsplit

from .operator_paths import (
    GEE_RAW_DIR,
    load_cached_json,
    write_json,
)


API_DOC_URL = "https://developers.google.com/earth-engine/apidocs"

INDEX_FILE = GEE_RAW_DIR / "GEEOperatorIndex.json"
DETAIL_FILE = GEE_RAW_DIR / "GEEOperatorDetailsRaw.json"
FAILED_FILE = GEE_RAW_DIR / "GEEFailedDetailSlugs.json"
SUMMARY_FILE = GEE_RAW_DIR / "GEEOperatorDetailMetadataSummary.json"

SOURCE_NAME = "Google Earth Engine API Reference"
CLIENT_SCOPE = "Client Libraries"
CODE_EDITOR_SCOPE = "Code Editor"

CLIENT_PREFIXES = ("ee-", "export-")
CODE_EDITOR_PREFIXES = ("map-", "ui-")
CODE_EDITOR_EXACT_SLUGS = {"map", "exports", "print", "require"}
GLOBAL_CODE_EDITOR_SLUGS = {"exports", "print", "require"}

SECTION_HEADINGS = ("h2", "h3", "h4")
LAST_UPDATED_RE = re.compile(r"Last updated\s+([0-9]{4}-[0-9]{2}-[0-9]{2})\s+UTC", re.I)
NOISE_PHRASES = (
    "Stay organized with collections",
    "Save and categorize content based on your preferences.",
    "Send feedback",
)

HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/149.0.0.0 Safari/537.36"
    ),
}

API_FIELD_NAMES = (
    "id",
    "order",
    "fullName",
    "className",
    "methodName",
    "linkText",
    "slug",
    "url",
    "source",
    "scope",
    "organization",
)

CLASS_NAME_OVERRIDES = {
    "algorithms": "ee.Algorithms",
    "array": "ee.Array",
    "blob": "ee.Blob",
    "classifier": "ee.Classifier",
    "clusterer": "ee.Clusterer",
    "confusionmatrix": "ee.ConfusionMatrix",
    "data": "ee.data",
    "date": "ee.Date",
    "daterange": "ee.DateRange",
    "dictionary": "ee.Dictionary",
    "element": "ee.Element",
    "errormargin": "ee.ErrorMargin",
    "feature": "ee.Feature",
    "featurecollection": "ee.FeatureCollection",
    "filter": "ee.Filter",
    "geometry": "ee.Geometry",
    "image": "ee.Image",
    "imagecollection": "ee.ImageCollection",
    "join": "ee.Join",
    "kernel": "ee.Kernel",
    "list": "ee.List",
    "model": "ee.Model",
    "number": "ee.Number",
    "pixeltype": "ee.PixelType",
    "projection": "ee.Projection",
    "reducer": "ee.Reducer",
    "serializer": "ee.Serializer",
    "string": "ee.String",
    "terrain": "ee.Terrain",
}

UI_TOKEN_NAME_OVERRIDES = {
    "button": "Button",
    "chart": "Chart",
    "checkbox": "Checkbox",
    "dateslider": "DateSlider",
    "label": "Label",
    "map": "Map",
    "panel": "Panel",
    "select": "Select",
    "slider": "Slider",
    "splitpanel": "SplitPanel",
    "textbox": "Textbox",
    "thumbnail": "Thumbnail",
    "activelist": "ActiveList",
    "drawingtools": "DrawingTools",
    "geometrylayer": "GeometryLayer",
    "layer": "Layer",
    "layout": "Layout",
    "linker": "Linker",
    "style": "Style",
    "widget": "Widget",
}

LOWERCASE_UI_NAMESPACE_TOKENS = {
    "array",
    "data",
    "feature",
    "image",
    "root",
    "url",
    "util",
}

KNOWN_LOWERCASE_CATALOG_NAMES = {
    "ee.data",
    "Export.classifier",
    "Export.image",
    "Export.map",
    "Export.table",
    "Export.video",
    "ui.data",
    "ui.root",
    "ui.url",
    "ui.util",
}


def load_gee_index() -> tuple[dict[str, Any], Path]:
    data, path = load_cached_json(INDEX_FILE)
    return data, path


def load_gee_details() -> tuple[list[dict[str, Any]], Path]:
    data, path = load_cached_json(DETAIL_FILE)
    if not isinstance(data, list):
        raise ValueError(f"GEE detail cache is not a list: {path}")
    return [item for item in data if isinstance(item, dict)], path


def normalize_text(value: object) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def remove_noise(value: object) -> str:
    text = normalize_text(value)
    for phrase in NOISE_PHRASES:
        text = text.replace(phrase, " ")
    return normalize_text(text)


def clean_title(value: object) -> str:
    text = normalize_text(value)
    for phrase in NOISE_PHRASES:
        if phrase in text:
            text = text.split(phrase, 1)[0]
    return normalize_text(text).rstrip(".")


def canonical_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def slug_from_url(url: str) -> str:
    return urlsplit(url).path.rstrip("/").split("/")[-1]


def operator_scope(slug: str) -> str | None:
    if slug.startswith(CLIENT_PREFIXES):
        return CLIENT_SCOPE
    if slug.startswith(CODE_EDITOR_PREFIXES) or slug in CODE_EDITOR_EXACT_SLUGS:
        return CODE_EDITOR_SCOPE
    return None


def is_operator_slug(slug: str) -> bool:
    return operator_scope(slug) is not None


def title_case_token(token: str) -> str:
    if not token:
        return token
    return token[:1].upper() + token[1:]


def canonical_ee_class(class_token: str, constructor_names: dict[str, str]) -> str:
    if class_token in constructor_names:
        return constructor_names[class_token]
    if class_token in CLASS_NAME_OVERRIDES:
        return CLASS_NAME_OVERRIDES[class_token]
    return f"ee.{title_case_token(class_token)}"


def is_catalog_name(name: str) -> bool:
    if not name:
        return False
    if name in KNOWN_LOWERCASE_CATALOG_NAMES:
        return True
    if name == "Map":
        return True
    if not name.startswith(("ee.", "Export.", "ui.")):
        return False
    return name.rsplit(".", 1)[-1][:1].isupper()


def build_catalog_names(links: list[tuple[str, str]]) -> dict[str, str]:
    catalog_names: dict[str, str] = {}
    for slug, link_text in links:
        if is_catalog_name(link_text):
            catalog_names[slug] = link_text
    return catalog_names


def build_token_names(catalog_names: dict[str, str]) -> dict[str, str]:
    token_names = dict(UI_TOKEN_NAME_OVERRIDES)
    for full_name in catalog_names.values():
        if not full_name.startswith("ui."):
            continue
        for token in full_name.split(".")[1:]:
            token_names[token.lower()] = token
    return token_names


def build_constructor_names(catalog_names: dict[str, str]) -> dict[str, str]:
    constructor_names: dict[str, str] = {}
    for slug, full_name in catalog_names.items():
        if not slug.startswith("ee-"):
            continue
        parts = slug.split("-")
        if len(parts) == 2:
            constructor_names[parts[1]] = full_name
    return constructor_names


def method_from_slug(slug: str) -> str:
    return slug.rsplit("-", 1)[-1]


def full_name_from_link_text(link_text: str) -> tuple[str, str, str] | None:
    if not link_text:
        return None
    if link_text in {"Map"}:
        return link_text, link_text, ""
    if not link_text.startswith(("ee.", "Export.", "Map.", "ui.")):
        return None
    leaf = link_text.rsplit(".", 1)[-1]
    if is_catalog_name(link_text):
        return link_text, link_text, ""
    class_name = link_text.rsplit(".", 1)[0]
    return link_text, class_name, leaf


def longest_catalog_prefix(
    slug: str,
    catalog_names: dict[str, str],
    prefix: str,
) -> tuple[str, str] | None:
    candidates = [
        (catalog_slug, full_name)
        for catalog_slug, full_name in catalog_names.items()
        if catalog_slug.startswith(prefix)
        and (slug == catalog_slug or slug.startswith(catalog_slug + "-"))
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: len(item[0]))


def canonical_ui_parent(
    parent_slug: str,
    catalog_names: dict[str, str],
    token_names: dict[str, str],
) -> str:
    match = longest_catalog_prefix(parent_slug, catalog_names, "ui-")
    if match:
        catalog_slug, base_name = match
        remaining = parent_slug[len(catalog_slug):].strip("-").split("-")
        remaining = [token for token in remaining if token]
    else:
        base_name = "ui"
        remaining = parent_slug.removeprefix("ui-").split("-")

    parts = [base_name]
    for token in remaining:
        if token in LOWERCASE_UI_NAMESPACE_TOKENS:
            parts.append(token)
        else:
            parts.append(token_names.get(token, title_case_token(token)))
    return ".".join(parts)


def build_code_editor_name(
    slug: str,
    link_text: str,
    catalog_names: dict[str, str],
    token_names: dict[str, str],
) -> tuple[str, str, str]:
    direct = full_name_from_link_text(link_text)
    if direct is not None:
        return direct

    if slug in GLOBAL_CODE_EDITOR_SLUGS:
        method_name = link_text or slug
        return method_name, "Global", method_name

    if slug == "map":
        return "Map", "Map", ""

    if slug.startswith("map-"):
        method_name = link_text or method_from_slug(slug)
        return f"Map.{method_name}", "Map", method_name

    if slug.startswith("ui-"):
        parts = slug.split("-")
        if len(parts) == 2:
            class_name = f"ui.{token_names.get(parts[1], title_case_token(parts[1]))}"
            return class_name, class_name, ""

        method_name = link_text or method_from_slug(slug)
        parent_slug = slug.rsplit("-", 1)[0]
        class_name = canonical_ui_parent(parent_slug, catalog_names, token_names)
        return f"{class_name}.{method_name}", class_name, method_name

    return link_text or slug, "Global", link_text or slug


def build_client_name(
    slug: str,
    link_text: str,
    constructor_names: dict[str, str],
) -> tuple[str, str, str]:
    direct = full_name_from_link_text(link_text)
    if direct is not None:
        return direct

    parts = slug.split("-")
    if slug.startswith("export-") and len(parts) >= 3:
        class_name = f"Export.{parts[1]}"
        method_name = link_text or parts[-1]
        return f"{class_name}.{method_name}", class_name, method_name

    if slug.startswith("ee-") and len(parts) >= 2:
        class_token = parts[1]
        class_name = canonical_ee_class(class_token, constructor_names)
        if len(parts) == 2:
            return class_name, class_name, ""
        method_name = link_text or "".join(
            [parts[2], *[title_case_token(item) for item in parts[3:]]]
        )
        return f"{class_name}.{method_name}", class_name, method_name

    return link_text or slug, link_text or slug, ""


def build_name_from_slug(
    slug: str,
    link_text: str,
    scope: str,
    catalog_names: dict[str, str],
    constructor_names: dict[str, str],
    token_names: dict[str, str],
) -> tuple[str, str, str]:
    if scope == CODE_EDITOR_SCOPE:
        return build_code_editor_name(slug, link_text, catalog_names, token_names)
    return build_client_name(slug, link_text, constructor_names)


def cumulative_names(name: str) -> list[str]:
    parts = name.split(".")
    return [".".join(parts[: index + 1]) for index in range(len(parts))]


def build_organization(class_name: str, scope: str) -> dict[str, object]:
    if scope == CODE_EDITOR_SCOPE:
        root_name = "Code Editor"
        if class_name == "Global":
            names = [root_name, "Global"]
        elif class_name == "Map":
            names = [root_name, "Map"]
        elif class_name.startswith("ui."):
            names = [root_name, *cumulative_names(class_name)]
        else:
            names = [root_name, class_name]
    else:
        root_name = "Export" if class_name.startswith("Export.") else "ee"
        names = cumulative_names(class_name)
        if not names or names[0] != root_name:
            names.insert(0, root_name)

    path = []
    for index, name in enumerate(names):
        node_type = "class" if index == len(names) - 1 else "namespace"
        path.append({"id": name, "name": name, "nodeType": node_type})

    return {
        "path": path,
        "pathIds": names,
        "pathNames": names,
        "pathName": " / ".join(names),
        "rootCatalogId": names[0],
        "rootCatalogName": names[0],
        "leafCatalogId": names[-1],
        "leafCatalogName": names[-1],
    }


def load_html(url: str) -> str:
    import requests

    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.text


def fetch_html(url: str, retries: int) -> str:
    import requests

    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = requests.get(url, headers=HEADERS, timeout=45)
            response.raise_for_status()
            return response.text
        except Exception as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(min(20, attempt * attempt))
    raise RuntimeError(str(last_error))


def parse_index(html: str) -> dict[str, object]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    raw_links: list[tuple[str, str, str]] = []
    seen_urls: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        full_url = canonical_url(urljoin(API_DOC_URL + "/", anchor["href"]))
        path = urlsplit(full_url).path
        if not path.startswith("/earth-engine/apidocs/"):
            continue

        slug = slug_from_url(full_url)
        if slug == "apidocs" or not is_operator_slug(slug):
            continue
        if full_url in seen_urls:
            continue

        seen_urls.add(full_url)
        raw_links.append(
            (
                slug,
                normalize_text(anchor.get_text(" ", strip=True)),
                full_url,
            )
        )

    catalog_names = build_catalog_names(
        [(slug, link_text) for slug, link_text, _ in raw_links]
    )
    constructor_names = build_constructor_names(catalog_names)
    token_names = build_token_names(catalog_names)

    operators = []
    for order, (slug, link_text, url) in enumerate(raw_links, start=1):
        scope = operator_scope(slug)
        if scope is None:
            continue

        full_name, class_name, method_name = build_name_from_slug(
            slug,
            link_text,
            scope,
            catalog_names,
            constructor_names,
            token_names,
        )
        operators.append(
            {
                "id": slug,
                "order": order,
                "fullName": full_name,
                "className": class_name,
                "methodName": method_name,
                "linkText": link_text,
                "slug": slug,
                "url": url,
                "source": SOURCE_NAME,
                "scope": scope,
                "organization": build_organization(class_name, scope),
            }
        )

    class_names = sorted({operator["className"] for operator in operators})
    scopes = [CLIENT_SCOPE, CODE_EDITOR_SCOPE]
    operator_count_by_scope = {
        scope: sum(operator["scope"] == scope for operator in operators)
        for scope in scopes
    }
    class_count_by_scope = {
        scope: len(
            {
                operator["className"]
                for operator in operators
                if operator["scope"] == scope
            }
        )
        for scope in scopes
    }

    return {
        "summary": {
            "source": API_DOC_URL,
            "scope": "Client Libraries + Code Editor",
            "scopes": scopes,
            "operatorCount": len(operators),
            "operatorCountByScope": operator_count_by_scope,
            "classCount": len(class_names),
            "classCountByScope": class_count_by_scope,
            "metadataFields": list(API_FIELD_NAMES),
        },
        "operatorIds": [operator["id"] for operator in operators],
        "classNames": class_names,
        "operators": operators,
    }


def crawl_gee_index() -> dict[str, Any]:
    html = load_html(API_DOC_URL)
    index_data = parse_index(html)
    write_json(INDEX_FILE, index_data)
    return index_data


def clean_soup(html: str) -> Any:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for element in soup(["script", "style", "noscript", "svg"]):
        element.decompose()
    return soup


def main_content(soup: Any) -> Any:
    return soup.find("devsite-content") or soup.find("article") or soup.find("main") or soup


def heading_text(tag: Any) -> str:
    return normalize_text(tag.get_text(" ", strip=True)).replace("#", "").strip()


def heading_level(tag: Any) -> int:
    if tag.name and tag.name.startswith("h") and tag.name[1:].isdigit():
        return int(tag.name[1:])
    return 99


def section_nodes(root: Any, names: Iterable[str]) -> list[Any]:
    from bs4 import Tag

    wanted = {name.lower() for name in names}
    nodes: list[Any] = []
    for heading in root.find_all(SECTION_HEADINGS):
        text = heading_text(heading).lower()
        if not any(text == name or text.startswith(name + " ") for name in wanted):
            continue

        current_level = heading_level(heading)
        for sibling in heading.find_next_siblings():
            if (
                isinstance(sibling, Tag)
                and sibling.name in SECTION_HEADINGS
                and heading_level(sibling) <= current_level
            ):
                break
            if isinstance(sibling, Tag):
                nodes.append(sibling)
    return nodes


def extract_title(root: Any) -> str | None:
    h1 = root.find("h1")
    if h1 is None:
        return None
    title = clean_title(h1.get_text(" ", strip=True))
    return title or None


def extract_description(root: Any, title: str | None) -> str | None:
    text = remove_noise(root.get_text(" ", strip=True))
    if title and title in text:
        text = text.split(title, 1)[1].strip()

    for marker in (
        " Usage Returns ",
        " Usage ",
        " Argument Type Details ",
        " Arguments ",
        " Returns ",
        " Examples ",
        " Except as otherwise noted",
        " Last updated ",
    ):
        if marker in text:
            text = text.split(marker, 1)[0].strip()

    text = normalize_text(text)
    return text or None


def parse_table(table: Any) -> dict[str, object] | None:
    headers = [
        normalize_text(cell.get_text(" ", strip=True))
        for cell in table.find_all("th")
    ]
    rows = []
    for tr in table.find_all("tr"):
        cells = tr.find_all(["td", "th"])
        if not cells:
            continue
        values = [normalize_text(cell.get_text(" ", strip=True)) for cell in cells]
        if headers and values == headers:
            continue
        if headers and len(headers) == len(values):
            rows.append(dict(zip(headers, values)))
        elif values:
            rows.append({"values": values})

    if not headers and not rows:
        return None
    return {"headers": headers, "rows": rows}


def extract_tables(root: Any) -> list[dict[str, object]]:
    tables = []
    for table in root.find_all("table"):
        parsed = parse_table(table)
        if parsed:
            tables.append(parsed)
    return tables


def headers_match(table: dict[str, object], expected: Iterable[str]) -> bool:
    headers = {str(header).strip().lower() for header in table.get("headers", [])}
    return all(item.lower() in headers for item in expected)


def extract_usage_returns(tables: list[dict[str, object]]) -> dict[str, str]:
    data = {}
    for table in tables:
        if not headers_match(table, ("Usage", "Returns")):
            continue
        rows = table.get("rows") or []
        if not rows or not isinstance(rows[0], dict):
            continue
        usage = normalize_text(rows[0].get("Usage"))
        returns = normalize_text(rows[0].get("Returns"))
        if usage:
            data["usage"] = usage
        if returns:
            data["returns"] = returns
        break
    return data


def extract_arguments(tables: list[dict[str, object]]) -> list[dict[str, object]]:
    arguments = []
    for table in tables:
        if not headers_match(table, ("Argument", "Type", "Details")):
            continue
        for row in table.get("rows") or []:
            if not isinstance(row, dict):
                continue
            item = {"order": len(arguments) + 1}
            name = normalize_text(row.get("Argument"))
            type_name = normalize_text(row.get("Type"))
            details = normalize_text(row.get("Details"))
            if name:
                item["name"] = name
            if type_name:
                item["type"] = type_name
            if details:
                item["details"] = details
            if len(item) > 1:
                arguments.append(item)
    return arguments


def code_text(code_tag: Any) -> str:
    lines = [line.rstrip() for line in code_tag.get_text("", strip=False).splitlines()]
    return "\n".join(lines).strip()


def code_language(code_tag: Any) -> str | None:
    from bs4 import Tag

    classes = []
    for tag in (code_tag, code_tag.parent if isinstance(code_tag.parent, Tag) else None):
        if tag is not None:
            classes.extend(tag.get("class", []))
    class_text = " ".join(classes).lower()
    if "python" in class_text:
        return "python"
    if "javascript" in class_text or "language-js" in class_text:
        return "javascript"
    return None


def extract_examples(root: Any) -> list[dict[str, object]]:
    examples = []
    seen = set()
    for node in section_nodes(root, ("Examples", "Example")):
        for code_tag in node.find_all(["pre", "code"]):
            code = code_text(code_tag)
            if not code or code in seen:
                continue
            seen.add(code)
            item = {"order": len(examples) + 1, "code": code}
            language = code_language(code_tag)
            if language:
                item["language"] = language
            examples.append(item)
    return examples


def extract_last_updated(root: Any) -> str | None:
    text = normalize_text(root.get_text(" ", strip=True))
    match = LAST_UPDATED_RE.search(text)
    if not match:
        return None
    return match.group(1)


def parse_detail(html: str, index_item: dict[str, object]) -> dict[str, object]:
    soup = clean_soup(html)
    root = main_content(soup)
    tables = extract_tables(root)

    detail = {
        field: index_item[field]
        for field in API_FIELD_NAMES
        if field in index_item
    }

    title = extract_title(root)
    if title:
        detail["title"] = title

    description = extract_description(root, title)
    if description:
        detail["description"] = description

    detail.update(extract_usage_returns(tables))
    arguments = extract_arguments(tables)
    if arguments:
        detail["arguments"] = arguments

    examples = extract_examples(root)
    if examples:
        detail["examples"] = examples

    last_updated = extract_last_updated(root)
    if last_updated:
        detail["lastUpdated"] = last_updated

    if tables:
        detail["tables"] = tables

    return detail


def fetch_detail(index_item: dict[str, object], retries: int) -> dict[str, object]:
    return parse_detail(fetch_html(str(index_item["url"]), retries), index_item)


def build_summary(
    details: list[dict[str, object]],
    failures: list[dict[str, object]],
    *,
    current_index_count: int = 0,
    stale_cache_count: int = 0,
) -> dict[str, object]:
    field_counts: dict[str, int] = {}
    table_header_counts: dict[str, int] = {}
    operator_count_by_scope: dict[str, int] = {}
    class_names_by_scope: dict[str, set[str]] = {}

    for detail in details:
        for field in detail:
            field_counts[field] = field_counts.get(field, 0) + 1

        scope = normalize_text(detail.get("scope")) or "Unknown"
        operator_count_by_scope[scope] = operator_count_by_scope.get(scope, 0) + 1

        class_name = normalize_text(detail.get("className"))
        if class_name:
            class_names_by_scope.setdefault(scope, set()).add(class_name)

        for table in detail.get("tables", []):
            headers = " | ".join(table.get("headers", []))
            table_header_counts[headers] = table_header_counts.get(headers, 0) + 1

    return {
        "currentIndexOperatorCount": current_index_count,
        "operatorCount": len(details),
        "staleCacheCount": stale_cache_count,
        "operatorCountByScope": dict(sorted(operator_count_by_scope.items())),
        "classCountByScope": {
            scope: len(class_names)
            for scope, class_names in sorted(class_names_by_scope.items())
        },
        "failedCount": len(failures),
        "fieldCounts": dict(sorted(field_counts.items())),
        "tableHeaderCounts": dict(
            sorted(table_header_counts.items(), key=lambda item: (-item[1], item[0]))
        ),
    }


def load_existing_details(fresh: bool) -> list[dict[str, Any]]:
    if fresh:
        return []
    try:
        details, _path = load_gee_details()
        return details
    except FileNotFoundError:
        return []


def ordered_details_with_stale_cache(
    operators: list[dict[str, Any]],
    details_by_id: dict[str, dict[str, object]],
) -> tuple[list[dict[str, object]], int]:
    current_ids = [str(operator.get("id")) for operator in operators if operator.get("id")]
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


def update_gee_details(
    index_data: dict[str, Any],
    *,
    fresh: bool = False,
    limit: int = 0,
    workers: int | None = None,
    retries: int = 3,
) -> dict[str, Any]:
    operators = index_data.get("operators", []) if isinstance(index_data, dict) else []
    operators = [operator for operator in operators if isinstance(operator, dict)]
    if limit > 0:
        operators = operators[:limit]

    existing_details = load_existing_details(fresh)
    details_by_id: dict[str, dict[str, object]] = {
        str(detail["id"]): detail
        for detail in existing_details
        if isinstance(detail, dict) and detail.get("id")
    }

    for operator in operators:
        operator_id = str(operator.get("id") or "")
        if not operator_id or operator_id not in details_by_id:
            continue
        refreshed = dict(details_by_id[operator_id])
        for field in API_FIELD_NAMES:
            if field in operator:
                refreshed[field] = operator[field]
        details_by_id[operator_id] = refreshed

    failures: list[dict[str, object]] = []
    pending_operators = [
        operator for operator in operators if str(operator.get("id")) not in details_by_id
    ]

    max_workers = workers or int(os.getenv("GEE_DETAIL_WORKERS", "4"))
    print("GEE existing detail count:", len(details_by_id))
    print("GEE pending detail count:", len(pending_operators))

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(fetch_detail, operator, retries): operator
            for operator in pending_operators
        }

        for completed, future in enumerate(as_completed(futures), start=1):
            operator = futures[future]
            try:
                detail = future.result()
                details_by_id[str(detail["id"])] = detail
            except Exception as exc:
                failures.append(
                    {
                        "id": operator.get("id"),
                        "fullName": operator.get("fullName"),
                        "scope": operator.get("scope"),
                        "slug": operator.get("slug"),
                        "url": operator.get("url"),
                        "error": str(exc),
                    }
                )

            if completed == 1 or completed % 50 == 0 or completed == len(futures):
                print(
                    f"GEE processed pending {completed}/{len(futures)} "
                    f"success={len(details_by_id)} failed={len(failures)}"
                )

            if completed % 100 == 0:
                partial_details, stale_count = ordered_details_with_stale_cache(
                    operators,
                    details_by_id,
                )
                partial_summary = build_summary(
                    partial_details,
                    failures,
                    current_index_count=len(operators),
                    stale_cache_count=stale_count,
                )
                write_json(DETAIL_FILE, partial_details)
                write_json(FAILED_FILE, failures)
                write_json(SUMMARY_FILE, partial_summary)

    ordered_details, stale_count = ordered_details_with_stale_cache(operators, details_by_id)
    summary = build_summary(
        ordered_details,
        failures,
        current_index_count=len(operators),
        stale_cache_count=stale_count,
    )

    write_json(DETAIL_FILE, ordered_details)
    write_json(FAILED_FILE, failures)
    write_json(SUMMARY_FILE, summary)

    return {
        "details": ordered_details,
        "failures": failures,
        "summary": summary,
        "pending_count": len(pending_operators),
        "detail_file": DETAIL_FILE,
        "failed_file": FAILED_FILE,
        "summary_file": SUMMARY_FILE,
    }
