from __future__ import annotations

import json
from typing import Any

from extensions import db
from model import conversion_runs, conversion_steps


def to_json_text(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def save_conversion_run(
    *,
    case_name: str,
    gee_code: str,
    engine: str,
    llm_model: str | None,
    final_oge_code: str | None,
    match_rate: float | None,
    feasibility: str | None,
    raw_result: dict[str, Any] | None,
    steps: list[dict[str, Any]],
    user_id: int | None = None,
    username: str | None = None,
) -> conversion_runs:
    run = conversion_runs(
        user_id=user_id,
        username=username,
        case_name=case_name,
        gee_code=gee_code,
        engine=engine,
        llm_model=llm_model,
        final_oge_code=final_oge_code,
        match_rate=match_rate,
        feasibility=feasibility,
        raw_result_json=to_json_text(raw_result),
    )

    try:
        db.session.add(run)
        db.session.flush()

        for step in steps:
            db.session.add(
                conversion_steps(
                    run_id=run.id,
                    step_index=step.get("step_index"),
                    step_description=step.get("step_description"),
                    gee_code_snippet=step.get("gee_code_snippet") or "",
                    gee_operators_json=to_json_text(step.get("gee_operators")),
                    mapping_result_json=to_json_text(step.get("snippet_match_result")),
                    semantic_analysis=step.get("semantic_analysis"),
                    oge_code=step.get("oge_code"),
                    feasibility=step.get("feasibility"),
                    missing_apis_json=to_json_text(step.get("missing_report")),
                    raw_llm_result_json=to_json_text(step.get("llm_payload"))
                    or step.get("llm_raw_result"),
                )
            )

        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    return run


def list_recent_runs(limit: int = 20, user_id: int | None = None):
    query = conversion_runs.query
    if user_id is not None:
        query = query.filter(conversion_runs.user_id == user_id)

    return (
        query
        .order_by(conversion_runs.created_at.desc(), conversion_runs.id.desc())
        .limit(limit)
        .all()
    )


def get_run(run_id: int, user_id: int | None = None):
    query = conversion_runs.query.filter(conversion_runs.id == run_id)
    if user_id is not None:
        query = query.filter(conversion_runs.user_id == user_id)
    return query.first()
