from __future__ import annotations

import re
from typing import Any

from dao import conversion_dao, operator_dao

from services import pipeline_service

from services import llm_service

import json


def api_error(message: str, status_code: int = 400):
    return {"success": False, "error": message}, status_code


def get_str_arg(args, name: str, default: str = "") -> str:
    value = args.get(name, default)
    return value.strip() if isinstance(value, str) else default


def get_int_arg(args, name: str, default: int, *, min_value: int | None = None, max_value: int | None = None, ) -> int:
    raw_value = args.get(name)
    try:
        value = int(raw_value) if raw_value not in (None, "") else default
    except (TypeError, ValueError):
        value = default

    if min_value is not None:
        value = max(value, min_value)
    if max_value is not None:
        value = min(value, max_value)
    return value


def get_page_args(args, default_per_page: int = 50) -> tuple[int, int]:
    page = get_int_arg(args, "page", 1, min_value=1)
    per_page = get_int_arg(args, "per_page", default_per_page, min_value=1, max_value=200)
    return page, per_page


def to_iso(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def to_float(value: Any) -> float | None:
    return float(value) if value is not None else None


def serialize_gee_api(row) -> dict[str, Any]:
    return {
        "id": row.id,
        "api_full_name": row.api_full_name,
        "class_name": row.class_name,
        "method_name": row.method_name,
        "return_type": row.return_type,
        "arg_types": row.arg_types or [],
        "arg_count": row.arg_count,
        "description": row.description,
        "is_analytical": row.is_analytical,
        "created_at": to_iso(row.created_at),
    }


def serialize_oge_api(row) -> dict[str, Any]:
    return {
        "id": row.id,
        "api_name": row.api_name,
        "catalog_id": row.catalog_id,
        "catalog_name": row.catalog_name,
        "input_types": row.input_types or [],
        "output_type": row.output_type,
        "description": row.description,
        "is_custom_model": row.is_custom_model,
        "is_deprecated": row.is_deprecated,
        "is_general_purpose": row.is_general_purpose,
        "raw_definition_json": row.raw_definition_json,
        "sampleCode": row.sampleCode,
    }


def serialize_mapping_item(mapping, gee, oge) -> dict[str, Any]:
    return {
        "id": mapping.id,
        "gee_api": {
            "full_name": gee.api_full_name,
            "api_full_name": gee.api_full_name,
            "class_name": gee.class_name,
            "description": gee.description,
        },
        "oge_api": oge.api_name if oge else None,
        "mapping_type": mapping.mapping_type,
        "confidence": to_float(mapping.confidence),
        "verification_status": mapping.verification_status,
        "has_python_code": bool(mapping.native_python_code),
    }


def serialize_mapping_detail(mapping, gee, oge) -> dict[str, Any]:
    native_python_code = mapping.native_python_code or ""
    return {
        "id": mapping.id,
        "gee_api": serialize_gee_api(gee),
        "oge_api": serialize_oge_api(oge) if oge else None,
        "mapping_type": mapping.mapping_type,
        "oge_api_id": mapping.oge_api_id,
        "combo_steps": mapping.combo_steps,
        "native_python_code": mapping.native_python_code,
        "native_python_code_preview": native_python_code[:1000],
        "confidence": to_float(mapping.confidence),
        "llm_judge_detail": mapping.llm_judge_detail,
        "verification_status": mapping.verification_status,
        "review_comment": mapping.review_comment,
    }


def get_not_found():
    return api_error("接口不存在", 404)


def get_internal_error():
    return api_error("服务器内部错误", 500)


def get_llm_status() -> dict[str, Any]:
    return {
        "success": True,
        "available": llm_service.is_available(),
        "model": llm_service.get_model(),
        "base_url": llm_service.get_base_url(),
    }


def build_llm_step_prompt(
    gee_code,
    case_name,
    gee_api_names,
    match_result: dict[str, Any] | None = None,
):
    mapping_text = (
        json.dumps(match_result, ensure_ascii=False, indent=2)
        if match_result is not None
        else "本阶段不提供映射结果，后端会在拆分后逐步匹配。"
    )
    return f"""
你是一个 GEE 转 OGE 的代码转换助手。

任务名称：
{case_name}

原始 GEE 代码：
```javascript
{gee_code}
```

已经识别出的 GEE API：
{json.dumps(gee_api_names, ensure_ascii=False, indent=2)}

数据库中的总体 API 映射结果：
{mapping_text}

请根据原始 GEE 代码的执行顺序，对代码进行语义拆分。

要求：
1. 按语义拆成多个步骤，每一步尽量对应一个明确的处理动作。
2. 每个步骤必须包含原始 GEE 代码片段，gee_code_snippet 必须从原始代码中截取，不要改写。
3. 每个步骤提取该片段中用到的 GEE 算子。
4. gee_operators 只能从“已经识别出的 GEE API”列表中选择，不要编造。
5. 如果一个代码片段没有可用算子，gee_operators 返回空数组。
6. source_start_line 和 source_end_line 尽量返回该片段在原始代码中的行号；无法判断时返回 null。
7. 只返回 JSON，不要返回 Markdown。

返回格式：
{{
  "steps": [
    {{
      "step_index": 1,
      "step_description": "...",
      "gee_code_snippet": "...",
      "source_start_line": 1,
      "source_end_line": 1,
      "gee_operators": ["..."],
      "semantic_analysis": "..."
    }}
  ]
}}
""".strip()


def build_llm_prompt(
    gee_code_snippet,
    case_name,
    gee_operators,
    snippet_match_result,
    step_description: str = "",
    semantic_analysis: str = "",
):
    return f"""
你是一个 GEE 转 OGE 的代码转换助手。

任务名称：
{case_name}

当前步骤描述：
{step_description or "未提供"}

当前步骤语义分析：
{semantic_analysis or "未提供"}

当前步骤的原始 GEE 代码片段：
```javascript
{gee_code_snippet}
```

当前步骤识别出的 GEE API：
{json.dumps(gee_operators, ensure_ascii=False, indent=2)}

当前步骤的数据库 API 映射结果：
{json.dumps(snippet_match_result, ensure_ascii=False, indent=2)}

请根据：
1. 当前 GEE 代码片段的语义和执行顺序
2. 已识别出的 GEE API
3. 数据库中的 GEE-OGE 映射结果
4. OGE 的调用格式：service.getProcess("xxx").execute(...)

生成当前步骤对应的 OGE Python 代码片段。

要求：
1. 优先使用数据库映射结果中存在的 OGE API 或 native_python_code。
2. 如果 mapping_type 是 missing，不要假装存在确定映射；可以写候选方案，但必须放入 missing_report。
3. 如果无法稳定生成可运行代码，oge_code 中用 TODO 注释说明原因。
4. 只返回 JSON，不要返回 Markdown。

返回格式：
{{
  "task_goal": "...",
  "step_description": "...",
  "workflow_steps": [],
  "used_oge_operators": [],
  "oge_code": "...",
  "convert_explanation": "...",
  "missing_report": [],
  "feasibility": "full_feasible 或 partial_feasible 或 infeasible"
}}
""".strip()


def build_llm_merge_prompt(gee_code, case_name, step_results):
    prompt_steps = [
        {
            "step_index": step.get("step_index"),
            "step_description": step.get("step_description"),
            "gee_code_snippet": step.get("gee_code_snippet"),
            "gee_operators": step.get("gee_operators"),
            "snippet_match_result": step.get("snippet_match_result"),
            "oge_code": step.get("oge_code"),
            "feasibility": step.get("feasibility"),
            "missing_report": step.get("missing_report"),
        }
        for step in step_results
    ]
    return f"""
你是一个 GEE 转 OGE 的代码转换助手。

任务名称：
{case_name}

原始 GEE 代码：
```javascript
{gee_code}
```

每个步骤已经生成的 OGE 代码片段：
{json.dumps(prompt_steps, ensure_ascii=False, indent=2)}

请把这些步骤级 OGE 代码片段合并为一份完整、连贯的 OGE Python workflow。

要求：
1. 保留原始 GEE 代码的主要任务目标和步骤顺序。
2. 合并重复的 import、初始化、service 创建语句。
3. 尽量协调步骤之间的变量依赖，变量名要前后一致。
4. 对暂时无法实现的步骤保留 TODO 注释，并写入 missing_report。
5. 不要编造数据库中没有依据的确定 OGE API。
6. 只返回 JSON，不要返回 Markdown。

返回格式：
{{
  "task_goal": "...",
  "workflow_steps": [],
  "oge_code": "...",
  "missing_report": [],
  "feasibility": "full_feasible 或 partial_feasible 或 infeasible",
  "merge_notes": "..."
}}
""".strip()


def strip_llm_json_text(llm_text: str) -> str:
    text = (llm_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def parse_llm_json(llm_text: str):
    text = strip_llm_json_text(llm_text)
    if not text:
        return None

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    candidates = []
    object_start, object_end = text.find("{"), text.rfind("}")
    list_start, list_end = text.find("["), text.rfind("]")
    if object_start != -1 and object_end > object_start:
        candidates.append(text[object_start: object_end + 1])
    if list_start != -1 and list_end > list_start:
        candidates.append(text[list_start: list_end + 1])

    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue

    return None


def normalize_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def missing_item_to_text(item: Any) -> str:
    if item is None:
        return ""
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, (int, float, bool)):
        return str(item)
    if isinstance(item, dict):
        for key in (
            "api",
            "gee_api",
            "gee_api_name",
            "api_name",
            "operator",
            "name",
            "step",
            "message",
            "reason",
            "description",
        ):
            text = missing_item_to_text(item.get(key))
            if text:
                return text
        try:
            return json.dumps(item, ensure_ascii=False)
        except TypeError:
            return str(item).strip()
    if isinstance(item, (list, tuple, set)):
        return ", ".join(
            text for text in (missing_item_to_text(child) for child in item) if text
        )
    return str(item).strip()


def normalize_missing_report(value) -> list[str]:
    result = []
    for item in normalize_list(value):
        text = missing_item_to_text(item)
        if text and text not in result:
            result.append(text)
    return result


def normalize_feasibility(value, missing_items: list | None = None) -> str:
    normalized = str(value or "").strip()
    mapping = {
        "directly_feasible": "full_feasible",
        "alternatively_feasible": "partial_feasible",
        "temporarily_infeasible": "infeasible",
        "full_feasible": "full_feasible",
        "partial_feasible": "partial_feasible",
        "infeasible": "infeasible",
    }
    if normalized in mapping:
        return mapping[normalized]
    return "partial_feasible" if missing_items else "full_feasible"


def filter_known_operators(operators, gee_api_names) -> list[str]:
    known = set(gee_api_names)
    result = []
    for operator in normalize_list(operators):
        name = str(operator).strip()
        if name in known and name not in result:
            result.append(name)
    return result


def fallback_steps_from_code(gee_code, gee_api_names):
    steps = []
    statements = [item.strip() for item in re.findall(r"[^;]+;?", gee_code) if item.strip()]

    for index, statement in enumerate(statements, start=1):
        operators = filter_known_operators(
            pipeline_service.extract_gee_apis(statement),
            gee_api_names,
        )
        steps.append(
            {
                "step_index": index,
                "step_description": f"执行第 {index} 段 GEE 代码",
                "gee_code_snippet": statement,
                "source_start_line": None,
                "source_end_line": None,
                "gee_operators": operators,
                "semantic_analysis": "LLM 未返回有效步骤拆分，后端按语句进行兜底拆分。",
            }
        )

    return steps or [
        {
            "step_index": 1,
            "step_description": "处理原始 GEE 代码",
            "gee_code_snippet": gee_code,
            "source_start_line": None,
            "source_end_line": None,
            "gee_operators": gee_api_names,
            "semantic_analysis": "LLM 未返回有效步骤拆分，后端保留整段代码作为单一步骤。",
        }
    ]


def normalize_llm_steps(llm_payload, gee_code, gee_api_names):
    if isinstance(llm_payload, dict):
        raw_steps = llm_payload.get("steps") or []
    elif isinstance(llm_payload, list):
        raw_steps = llm_payload
    else:
        raw_steps = []

    steps = []
    for index, raw_step in enumerate(raw_steps, start=1):
        if not isinstance(raw_step, dict):
            continue

        snippet = str(
            raw_step.get("gee_code_snippet")
            or raw_step.get("split_code")
            or raw_step.get("code")
            or ""
        ).strip()
        if not snippet:
            continue

        operators = filter_known_operators(
            raw_step.get("gee_operators") or raw_step.get("operators"),
            gee_api_names,
        )
        if not operators:
            operators = filter_known_operators(
                pipeline_service.extract_gee_apis(snippet),
                gee_api_names,
            )

        steps.append(
            {
                "step_index": int(raw_step.get("step_index") or index),
                "step_description": str(
                    raw_step.get("step_description")
                    or raw_step.get("description")
                    or f"执行第 {index} 个语义步骤"
                ).strip(),
                "gee_code_snippet": snippet,
                "source_start_line": raw_step.get("source_start_line"),
                "source_end_line": raw_step.get("source_end_line"),
                "gee_operators": operators,
                "semantic_analysis": str(raw_step.get("semantic_analysis") or "").strip(),
            }
        )

    if not steps:
        steps = fallback_steps_from_code(gee_code, gee_api_names)

    for index, step in enumerate(steps, start=1):
        step["step_index"] = index

    return steps


def build_snippet_match_result(gee_operators, match_result):
    detail_by_api = {
        detail.get("gee_api"): detail
        for detail in match_result.get("match_details", [])
    }
    details = []
    missing_apis = []

    for api_name in gee_operators:
        detail = detail_by_api.get(api_name)
        if detail is None:
            detail = {
                "gee_api": api_name,
                "status": "missing",
                "mapping_type": "missing",
                "oge_api": None,
                "confidence": None,
            }

        details.append(detail)
        if detail.get("status") == "missing" or detail.get("mapping_type") == "missing":
            missing_apis.append(api_name)

    total_count = len(gee_operators)
    matched_count = total_count - len(missing_apis)

    return {
        "match_details": details,
        "match_rate": matched_count / total_count if total_count else 0,
        "matched_count": matched_count,
        "missing_count": len(missing_apis),
        "missing_apis": missing_apis,
    }


def normalize_step_codegen_result(step, snippet_match_result, llm_text, llm_payload):
    missing_report = []
    if isinstance(llm_payload, dict):
        missing_report = normalize_missing_report(llm_payload.get("missing_report"))
        oge_code = str(llm_payload.get("oge_code") or "").strip()
        if not oge_code:
            oge_code = "# TODO: LLM 未返回当前步骤的 OGE 代码。"

        feasibility = normalize_feasibility(
            llm_payload.get("feasibility"),
            missing_report or snippet_match_result.get("missing_apis"),
        )
        convert_explanation = str(llm_payload.get("convert_explanation") or "").strip()
        used_oge_operators = normalize_list(llm_payload.get("used_oge_operators"))
    else:
        missing_report = normalize_missing_report(snippet_match_result.get("missing_apis", []))
        oge_code = strip_llm_json_text(llm_text) or "# TODO: LLM 未返回当前步骤的 OGE 代码。"
        feasibility = normalize_feasibility(None, missing_report)
        convert_explanation = "LLM 未返回 JSON，已将原始返回内容作为 OGE 代码候选。"
        used_oge_operators = []

    return {
        **step,
        "snippet_match_result": snippet_match_result,
        "oge_code": oge_code,
        "convert_explanation": convert_explanation,
        "used_oge_operators": used_oge_operators,
        "missing_report": missing_report,
        "feasibility": feasibility,
        "llm_payload": llm_payload if isinstance(llm_payload, dict) else None,
        "llm_raw_result": llm_text,
    }


def build_llm_result(
    gee_code,
    case_name,
    gee_api_names,
    match_result,
    split_payload,
    step_results,
    merge_text,
    merge_payload,
):
    base_result = pipeline_service.build_step_result(
        gee_code=gee_code,
        case_name=case_name,
        gee_api_names=gee_api_names,
        match_result=match_result,
    )

    workflow_steps = [
        step.get("step_description") or f"Step {step.get('step_index')}"
        for step in step_results
    ]
    required_apis = [step.get("gee_operators", []) for step in step_results]
    missing_report = []
    for step in step_results:
        for item in normalize_missing_report(step.get("missing_report")):
            if item not in missing_report:
                missing_report.append(item)

    if isinstance(merge_payload, dict):
        final_oge_code = str(merge_payload.get("oge_code") or "").strip()
        task_goal = merge_payload.get("task_goal")
        merge_workflow_steps = merge_payload.get("workflow_steps")
        merge_missing_report = normalize_missing_report(merge_payload.get("missing_report"))
        feasibility = normalize_feasibility(
            merge_payload.get("feasibility"),
            merge_missing_report or missing_report,
        )
        if merge_workflow_steps:
            workflow_steps = merge_workflow_steps
        if merge_missing_report:
            missing_report = merge_missing_report
    else:
        final_oge_code = ""
        task_goal = None
        feasibility = normalize_feasibility(None, missing_report)

    if not final_oge_code:
        final_oge_code = "\n\n".join(
            step.get("oge_code", "")
            for step in step_results
            if step.get("oge_code")
        )

    base_result["step1"] = {
        **base_result["step1"],
        "task_goal": task_goal
        or base_result["step1"].get("task_goal")
        or f"将案例「{case_name}」中的 GEE 代码转换为 OGE/Python 工作流",
        "workflow_steps": workflow_steps,
    }
    base_result["step2"] = {
        "required_apis": required_apis,
        "all_apis": gee_api_names,
        "api_count": len(gee_api_names),
        "variable_types": [],
    }
    base_result["step4"] = {
        "step_codes": [
            {
                "step_index": step.get("step_index"),
                "step_description": step.get("step_description"),
                "gee_code": step.get("gee_code_snippet"),
                "gee_code_snippet": step.get("gee_code_snippet"),
                "source_start_line": step.get("source_start_line"),
                "source_end_line": step.get("source_end_line"),
                "gee_operators": step.get("gee_operators", []),
                "snippet_match_result": step.get("snippet_match_result"),
                "semantic_analysis": step.get("semantic_analysis"),
                "convert_explanation": step.get("convert_explanation"),
                "oge_code": step.get("oge_code"),
                "feasibility": step.get("feasibility"),
                "missing_report": normalize_missing_report(step.get("missing_report")),
            }
            for step in step_results
        ],
        "feasibility_flags": [
            {
                "step_index": step.get("step_index"),
                "feasibility": step.get("feasibility"),
            }
            for step in step_results
        ],
    }
    base_result["step5"] = {
        "overall_feasible": feasibility == "full_feasible",
        "blocking_apis": missing_report,
        "non_blocking_gaps": [],
        "rescue_suggestions": [
            {
                "api": api_name,
                "suggestion": "该 API 或步骤仍需补充映射、native_python_code，或由 LLM 给出可验证的替代实现。",
            }
            for api_name in missing_report
        ],
    }
    base_result["step6"] = {
        "oge_code": final_oge_code,
        "missing_report": missing_report or None,
        "feasibility": feasibility,
        "llm_generated": True,
        "merge_notes": merge_payload.get("merge_notes") if isinstance(merge_payload, dict) else None,
    }
    base_result["llm_analysis"] = split_payload
    base_result["llm_oge_code"] = final_oge_code
    base_result["llm_raw_result"] = {
        "merge": merge_text,
        "steps": [step.get("llm_raw_result") for step in step_results],
    }
    base_result["llm_enhancements"] = [
        "LLM 已完成步骤拆分",
        "LLM 已按步骤生成 OGE 代码片段",
        "LLM 已合并生成完整 OGE workflow",
    ]
    base_result["match_rate"] = match_result.get("match_rate", 0)

    return base_result


def get_stats() -> dict[str, Any]:
    data = operator_dao.get_statistics()
    data["llm_available"] = llm_service.is_available()
    return {
        "success": True,
        "data": data,
    }


def get_classes() -> dict[str, Any]:
    rows = operator_dao.list_class_mappings()
    data = [
        {
            "id": row.id,
            "gee_class": row.gee_class,
            "oge_class": row.oge_class,
            "is_valid": row.is_valid,
            "remark": row.remark,
        }
        for row in rows
    ]
    return {"success": True, "data": data}


def get_gee_apis(args) -> dict[str, Any]:
    keyword = get_str_arg(args, "keyword")
    class_filter = get_str_arg(args, "class")
    page, per_page = get_page_args(args)

    pagination = operator_dao.list_gee_apis(
        keyword=keyword,
        class_name=class_filter,
        page=page,
        per_page=per_page,
    )

    return {
        "success": True,
        "data": [serialize_gee_api(row) for row in pagination.items],
        "total": pagination.total,
        "page": pagination.page,
        "per_page": pagination.per_page,
    }


def get_oge_apis(args) -> dict[str, Any]:
    keyword = get_str_arg(args, "keyword")
    catalog = get_str_arg(args, "catalog")
    page, per_page = get_page_args(args)

    pagination = operator_dao.list_oge_apis(
        keyword=keyword,
        catalog=catalog,
        page=page,
        per_page=per_page,
    )

    return {
        "success": True,
        "data": [serialize_oge_api(row) for row in pagination.items],
        "total": pagination.total,
        "page": pagination.page,
        "per_page": pagination.per_page,
    }


def get_mapping_list(args):
    type_filter = get_str_arg(args, "type", "all") or "all"
    keyword = get_str_arg(args, "keyword")
    class_filter = get_str_arg(args, "class")
    page, per_page = get_page_args(args)

    if type_filter != "all" and type_filter not in operator_dao.VALID_MAPPING_TYPES:
        return api_error("不支持的映射类型", 400)

    pagination = operator_dao.list_mappings(
        mapping_type=type_filter,
        keyword=keyword,
        class_name=class_filter,
        page=page,
        per_page=per_page,
    )

    return {
        "success": True,
        "total": pagination.total,
        "page": pagination.page,
        "per_page": pagination.per_page,
        "data": [
            serialize_mapping_item(mapping, gee, oge)
            for mapping, gee, oge in pagination.items
        ],
    }


def get_mapping_detail(gee_name: str):
    row = operator_dao.get_mapping_by_gee_name(gee_name)
    if not row:
        if operator_dao.get_gee_api_by_name(gee_name):
            return api_error("未找到映射关系", 404)
        return api_error("GEE API 不存在", 404)

    mapping, gee, oge = row
    return {
        "success": True,
        "data": serialize_mapping_detail(mapping, gee, oge),
    }


def get_native_python_list(args):
    keyword = get_str_arg(args, "keyword")
    page, per_page = get_page_args(args)

    pagination = operator_dao.list_native_python(
        keyword=keyword,
        page=page,
        per_page=per_page,
    )

    data = []
    for mapping, gee, oge in pagination.items:
        code = mapping.native_python_code or ""
        data.append(
            {
                "gee_api": {
                    "full_name": gee.api_full_name,
                    "api_full_name": gee.api_full_name,
                    "class_name": gee.class_name,
                    "description": gee.description,
                },
                "oge_api": oge.api_name if oge else None,
                "python_code_length": len(code),
                "python_code_preview": code[:500],
                "confidence": to_float(mapping.confidence),
            }
        )

    return {
        "success": True,
        "total": pagination.total,
        "page": pagination.page,
        "per_page": pagination.per_page,
        "data": data,
    }


def get_convert(data):
    gee_code = str(data.get("gee_code", "")).strip()
    case_name = str(data.get("case_name", "未命名案例")).strip() or "未命名案例"

    if not gee_code:
        return api_error("GEE 代码不能为空", 400)

    return {
        "success": True,
        "result": pipeline_service.run_demo_pipeline(gee_code, case_name),
        "record_id": None,
        "engine": "demo",
    }


def get_convert_llm(data):
    gee_code = str(data.get("gee_code", "")).strip()
    case_name = str(data.get("case_name", "未命名案例")).strip() or "未命名案例"
    username = str(data.get("username", "")).strip() or None
    raw_user_id = data.get("user_id")
    try:
        user_id = int(raw_user_id) if raw_user_id not in (None, "") else None
    except (TypeError, ValueError):
        user_id = None

    if not gee_code:
        return api_error("GEE 代码不能为空", 400)

    if not llm_service.is_available():
        return api_error("LLM_API_KEY 或 LLM_MODEL 未配置", 503)

    gee_api_names = pipeline_service.extract_gee_apis(gee_code)
    match_result = pipeline_service.match_apis(gee_api_names)

    split_prompt = build_llm_step_prompt(
        gee_code=gee_code,
        case_name=case_name,
        gee_api_names=gee_api_names,
        match_result=match_result,
    )

    try:
        split_llm_text = llm_service.call_llm(split_prompt)
    except Exception as exc:
        return api_error(f"LLM 步骤拆分失败：{exc}", 502)

    split_payload = parse_llm_json(split_llm_text)
    steps = normalize_llm_steps(split_payload, gee_code, gee_api_names)

    step_results = []
    for step in steps:
        snippet_match_result = build_snippet_match_result(
            step.get("gee_operators", []),
            match_result,
        )
        step_prompt = build_llm_prompt(
            gee_code_snippet=step.get("gee_code_snippet", ""),
            case_name=case_name,
            gee_operators=step.get("gee_operators", []),
            snippet_match_result=snippet_match_result,
            step_description=step.get("step_description", ""),
            semantic_analysis=step.get("semantic_analysis", ""),
        )

        try:
            step_llm_text = llm_service.call_llm(step_prompt)
        except Exception as exc:
            return api_error(
                f"LLM 第 {step.get('step_index')} 步代码生成失败：{exc}",
                502,
            )

        step_payload = parse_llm_json(step_llm_text)
        step_results.append(
            normalize_step_codegen_result(
                step=step,
                snippet_match_result=snippet_match_result,
                llm_text=step_llm_text,
                llm_payload=step_payload,
            )
        )

    merge_prompt = build_llm_merge_prompt(
        gee_code=gee_code,
        case_name=case_name,
        step_results=step_results,
    )

    try:
        merge_llm_text = llm_service.call_llm(merge_prompt)
    except Exception as exc:
        return api_error(f"LLM 工作流合并失败：{exc}", 502)

    merge_payload = parse_llm_json(merge_llm_text)
    result = build_llm_result(
        gee_code=gee_code,
        case_name=case_name,
        gee_api_names=gee_api_names,
        match_result=match_result,
        split_payload=split_payload,
        step_results=step_results,
        merge_text=merge_llm_text,
        merge_payload=merge_payload,
    )

    raw_result = {
        "split_llm_result": split_payload or split_llm_text,
        "step_results": step_results,
        "merge_llm_result": merge_payload or merge_llm_text,
        "match_result": match_result,
    }

    try:
        run = conversion_dao.save_conversion_run(
            user_id=user_id,
            username=username,
            case_name=case_name,
            gee_code=gee_code,
            engine="llm_enhanced",
            llm_model=llm_service.get_model(),
            final_oge_code=result["step6"].get("oge_code"),
            match_rate=result.get("match_rate"),
            feasibility=result["step6"].get("feasibility"),
            raw_result=raw_result,
            steps=step_results,
        )
        record_id = run.id
    except Exception as exc:
        return api_error(f"转换结果保存失败：{exc}", 500)

    return {
        "success": True,
        "result": result,
        "record_id": record_id,
        "engine": "llm_enhanced",
        "gee_api_names": gee_api_names,
        "match_result": match_result,
        "llm_result": merge_llm_text,
    }


def parse_json_text(value):
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def serialize_conversion_step(row) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "step_index": row.step_index,
        "step_description": row.step_description,
        "gee_code_snippet": row.gee_code_snippet,
        "gee_operators": parse_json_text(row.gee_operators_json) or [],
        "mapping_result": parse_json_text(row.mapping_result_json),
        "semantic_analysis": row.semantic_analysis,
        "oge_code": row.oge_code,
        "feasibility": row.feasibility,
        "missing_apis": parse_json_text(row.missing_apis_json) or [],
        "raw_llm_result": parse_json_text(row.raw_llm_result_json),
        "created_at": to_iso(row.created_at),
    }


def serialize_conversion_run(row, include_steps: bool = False) -> dict[str, Any]:
    data = {
        "id": row.id,
        "user_id": row.user_id,
        "username": row.username,
        "case_name": row.case_name,
        "gee_code": row.gee_code if include_steps else None,
        "gee_code_preview": (row.gee_code or "")[:300],
        "engine": row.engine,
        "llm_model": row.llm_model,
        "final_oge_code": row.final_oge_code if include_steps else None,
        "step6_workflow": row.final_oge_code,
        "match_rate": to_float(row.match_rate),
        "feasibility": row.feasibility,
        "raw_result": parse_json_text(row.raw_result_json) if include_steps else None,
        "created_at": to_iso(row.created_at),
    }
    if include_steps:
        data["steps"] = [
            serialize_conversion_step(step)
            for step in sorted(row.steps, key=lambda item: item.step_index)
        ]
    return data


def get_history_list(args, user_id: int | None = None):
    limit = get_int_arg(args, "limit", 20, min_value=1, max_value=100)
    if user_id is None:
        return {
            "success": True,
            "limit": limit,
            "data": [],
            "message": "游客无历史记录，请登录后查看",
        }

    rows = conversion_dao.list_recent_runs(limit=limit, user_id=user_id)
    return {
        "success": True,
        "limit": limit,
        "data": [serialize_conversion_run(row) for row in rows],
    }


def get_history_detail(record_id: int, user_id: int | None = None):
    if user_id is None:
        return api_error("游客无历史记录，请登录后查看", 401)

    row = conversion_dao.get_run(record_id, user_id=user_id)
    if row is None:
        return api_error("历史记录不存在", 404)

    return {
        "success": True,
        "data": serialize_conversion_run(row, include_steps=True),
    }
