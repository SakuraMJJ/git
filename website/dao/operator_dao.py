from __future__ import annotations

from sqlalchemy import func, or_

from extensions import db
from model import (MAPPING_TYPES, class_mapping, gee_api_info, oge_api_info, operator_mapping, )

VALID_MAPPING_TYPES = MAPPING_TYPES


def get_statistics() -> dict:
    by_mapping_type = {mapping_type: 0 for mapping_type in MAPPING_TYPES}
    rows = (
        db.session.query(operator_mapping.mapping_type, func.count(operator_mapping.id))
        .group_by(operator_mapping.mapping_type)
        .all()
    )
    for mapping_type, count in rows:
        by_mapping_type[mapping_type] = count

    return {
        "total_gee_apis": gee_api_info.query.count(),
        "total_oge_apis": oge_api_info.query.count(),
        "total_mappings": operator_mapping.query.count(),
        "by_mapping_type": by_mapping_type,
        "by_mapping_types": by_mapping_type,
        "llm_available": False,
    }


def list_class_mappings():
    return class_mapping.query.order_by(class_mapping.id).all()


def list_gee_apis(keyword: str = "", class_name: str = "", page: int = 1, per_page: int = 50, ):
    query = gee_api_info.query

    if keyword:
        like_val = f"%{keyword}%"
        query = query.filter(
            or_(
                gee_api_info.api_full_name.like(like_val),
                gee_api_info.class_name.like(like_val),
                gee_api_info.method_name.like(like_val),
                gee_api_info.description.like(like_val),
            )
        )

    if class_name:
        query = query.filter(gee_api_info.class_name == class_name)

    return (
        query.order_by(gee_api_info.id)
        .paginate(page=page, per_page=per_page, error_out=False)
    )


def list_oge_apis(keyword: str = "", catalog: str = "", page: int = 1, per_page: int = 50, ):
    query = oge_api_info.query

    if keyword:
        like_val = f"%{keyword}%"
        query = query.filter(
            or_(
                oge_api_info.api_name.like(like_val),
                oge_api_info.catalog_name.like(like_val),
                oge_api_info.description.like(like_val),
            )
        )

    if catalog:
        query = query.filter(oge_api_info.catalog_name.like(f"%{catalog}%"))

    return (
        query.order_by(oge_api_info.id)
        .paginate(page=page, per_page=per_page, error_out=False)
    )


def build_mapping_query():
    return (
        db.session.query(operator_mapping, gee_api_info, oge_api_info)
        .join(gee_api_info, operator_mapping.gee_api_id == gee_api_info.id)
        .outerjoin(oge_api_info, operator_mapping.oge_api_id == oge_api_info.id)
    )


def list_mappings(mapping_type: str = "all", keyword: str = "", class_name: str = "", page: int = 1, per_page: int = 50, ):
    query = build_mapping_query()

    if mapping_type != "all":
        query = query.filter(operator_mapping.mapping_type == mapping_type)

    if class_name:
        query = query.filter(gee_api_info.class_name == class_name)

    if keyword:
        like_val = f"%{keyword}%"
        query = query.filter(
            or_(
                gee_api_info.api_full_name.like(like_val),
                gee_api_info.class_name.like(like_val),
                gee_api_info.description.like(like_val),
                oge_api_info.api_name.like(like_val),
                oge_api_info.catalog_name.like(like_val),
                oge_api_info.description.like(like_val),
                operator_mapping.native_python_code.like(like_val),
                operator_mapping.review_comment.like(like_val),
            )
        )

    return (
        query.order_by(operator_mapping.id)
        .paginate(page=page, per_page=per_page, error_out=False)
    )


def get_mapping_by_gee_name(gee_name: str):
    return (
        build_mapping_query()
        .filter(gee_api_info.api_full_name == gee_name)
        .first()
    )


def get_gee_api_by_name(gee_name: str):
    return gee_api_info.query.filter_by(api_full_name=gee_name).first()


def list_all_gee_apis():
    return gee_api_info.query.order_by(gee_api_info.id).all()


def list_native_python(keyword: str = "", page: int = 1, per_page: int = 50):
    query = build_mapping_query().filter(
        operator_mapping.mapping_type == "native_python"
    )

    if keyword:
        like_val = f"%{keyword}%"
        query = query.filter(
            or_(
                gee_api_info.api_full_name.like(like_val),
                gee_api_info.class_name.like(like_val),
                gee_api_info.description.like(like_val),
                operator_mapping.native_python_code.like(like_val),
            )
        )

    return (
        query.order_by(operator_mapping.id)
        .paginate(page=page, per_page=per_page, error_out=False)
    )


def get_mappings_by_gee_names(gee_names):
    if not gee_names:
        return {}

    unique_names = list(dict.fromkeys(gee_names))
    rows = (
        build_mapping_query()
        .filter(gee_api_info.api_full_name.in_(unique_names))
        .all()
    )

    result = {}

    for mapping, gee, oge in rows:
        result[gee.api_full_name] = (mapping, gee, oge)

    return result
