from __future__ import annotations

import re

from dao import operator_dao


def extract_gee_apis(gee_code):
    apis = []
    exists = set()
    variable_types = {}

    def add_api(api_name):
        if api_name not in exists:
            apis.append(api_name)
            exists.add(api_name)

    def remember_assignment(match_start, class_name):
        before_text = gee_code[:match_start]
        current_line = before_text.splitlines()[-1]
        assign_match = re.search(
            r"(?:var|let|const)?\s*([A-Za-z_$][\w$]*)\s*=\s*$",
            current_line,
        )
        if assign_match:
            variable_types[assign_match.group(1)] = class_name

    for match in re.finditer(r"(ee(?:\.[A-Za-z_]\w*)+)\s*\(", gee_code):
        api_name = match.group(1)
        add_api(api_name)
        remember_assignment(match.start(), api_name)

    for match in re.finditer(r"\b([A-Za-z_$][\w$]*)\.([A-Za-z_]\w*)\s*\(", gee_code):
        variable_name = match.group(1)
        method_name = match.group(2)

        class_name = variable_types.get(variable_name)
        if not class_name:
            continue

        api_name = f"{class_name}.{method_name}"
        add_api(api_name)
        remember_assignment(match.start(), class_name)

    chain_pattern = re.compile(
        r"(ee(?:\.[A-Za-z_]\w*)+)\s*\([^)]*\)((?:\s*\.[A-Za-z_]\w*\s*\([^)]*\))+)"
    )
    method_pattern = re.compile(r"\.([A-Za-z_]\w*)\s*\(")

    for chain_match in chain_pattern.finditer(gee_code):
        class_name = chain_match.group(1)
        method_chain = chain_match.group(2)
        add_api(class_name)

        for method_match in method_pattern.finditer(method_chain):
            add_api(f"{class_name}.{method_match.group(1)}")

    return apis


def match_apis(gee_api_names):
    mapping_dict = operator_dao.get_mappings_by_gee_names(gee_api_names)
    match_details = []
    missing_apis = []

    for api_name in gee_api_names:
        row = mapping_dict.get(api_name)

        if row is None:
            missing_apis.append(api_name)
            match_details.append(
                {
                    "gee_api": api_name,
                    "status": "missing",
                    "mapping_type": "missing",
                    "oge_api": None,
                    "confidence": None,
                }
            )
            continue

        mapping, gee, oge = row
        match_details.append(
            {
                "gee_api": gee.api_full_name,
                "status": "matched",
                "mapping_type": mapping.mapping_type,
                "oge_api": oge.api_name if oge else None,
                "confidence": (
                    float(mapping.confidence)
                    if mapping.confidence is not None
                    else None
                ),
                "has_python_code": bool(mapping.native_python_code),
                "native_python_code": mapping.native_python_code,
            }
        )

    total_count = len(gee_api_names)
    matched_count = total_count - len(missing_apis)
    match_rate = matched_count / total_count if total_count else 0

    return {
        "match_details": match_details,
        "match_rate": match_rate,
        "matched_count": matched_count,
        "missing_count": len(missing_apis),
        "missing_apis": missing_apis,
    }


def build_mapping_summary(match_details):
    summary = {
        "direct_feasible": 0,
        "combo_feasible": 0,
        "native_python": 0,
        "missing": 0,
    }

    for detail in match_details:
        mapping_type = detail.get("mapping_type")
        status = detail.get("status")

        if status == "missing" or mapping_type == "missing":
            summary["missing"] += 1
        elif mapping_type == "one_to_one":
            summary["direct_feasible"] += 1
        elif mapping_type in ("one_to_many", "many_to_one"):
            summary["combo_feasible"] += 1
        elif mapping_type == "native_python":
            summary["native_python"] += 1
        else:
            summary["combo_feasible"] += 1

    return summary


def build_step_code(detail, step_index):
    gee_api = detail.get("gee_api") or f"step_{step_index}"
    mapping_type = detail.get("mapping_type") or "unknown"
    oge_api = detail.get("oge_api")
    native_python_code = (detail.get("native_python_code") or "").strip()

    if detail.get("status") == "missing":
        return (
            f"# Step {step_index}: {gee_api}\n"
            "# TODO: 当前映射库还没有这个 GEE API 的映射。\n"
            "# 需要在 operator_mapping 中补充 OGE 映射，或提供 native_python_code。"
        )

    if mapping_type == "native_python":
        if native_python_code:
            return (
                f"# Step {step_index}: {gee_api}\n"
                "# mapping_type: native_python\n"
                f"{native_python_code}"
            )

        return (
            f"# Step {step_index}: {gee_api}\n"
            "# TODO: 该 API 标记为 native_python，但数据库中还没有 native_python_code。"
        )

    if oge_api:
        return (
            f"# Step {step_index}: {gee_api} -> {oge_api}\n"
            f"# mapping_type: {mapping_type}\n"
            "# TODO: 根据原始 GEE 参数补全 execute(...) 的输入。\n"
            f"step_{step_index}_result = service.getProcess(\"{oge_api}\").execute(...)"
        )

    return (
        f"# Step {step_index}: {gee_api}\n"
        "# TODO: 已找到映射记录，但缺少 OGE API 或 Python 原生实现。"
    )


def build_workflow_code(case_name, step_codes, has_gaps):
    header = "\n".join(
        [
            "# 规则引擎生成的 Demo OGE 工作流",
            f"# 案例: {case_name}",
            "import oge",
            "",
            "oge.initialize()",
            "service = oge.Service.initialize()",
        ]
    )

    if step_codes:
        body = [item["oge_code"] for item in step_codes]
    else:
        body = [
            "# TODO: 没有识别到 GEE API。",
            "# 请检查输入代码，或继续完善 extract_gee_apis()。",
        ]

    if has_gaps:
        body.append("# TODO: 部分步骤还需要补充映射或 native_python_code，当前 workflow 还不能直接运行。")

    return f"{header}\n\n" + "\n\n".join(body)


def build_step_result(gee_code, case_name, gee_api_names, match_result):
    match_details = match_result.get("match_details", [])
    missing_apis = match_result.get("missing_apis", [])
    matched_count = match_result.get("matched_count", 0)
    match_rate = match_result.get("match_rate", 0)

    workflow_steps = [
        f"识别并迁移 {api_name}"
        for api_name in gee_api_names
    ] or ["未识别到可映射的 GEE API"]

    step_codes = []
    feasibility_flags = []
    for index, detail in enumerate(match_details, start=1):
        api_name = detail.get("gee_api")
        if detail.get("status") == "missing":
            feasibility = "infeasible"
        elif (
            detail.get("mapping_type") == "native_python"
            and not (detail.get("native_python_code") or "").strip()
        ):
            feasibility = "partial_feasible"
        else:
            feasibility = "full_feasible"
        step_codes.append(
            {
                "step_index": index,
                "step_description": workflow_steps[index - 1],
                "gee_code": api_name,
                "gee_code_snippet": api_name,
                "gee_operators": [api_name] if api_name else [],
                "snippet_match_result": {
                    "match_details": [detail],
                    "match_rate": 0 if detail.get("status") == "missing" else 1,
                    "matched_count": 0 if detail.get("status") == "missing" else 1,
                    "missing_count": 1 if detail.get("status") == "missing" else 0,
                    "missing_apis": [api_name] if detail.get("status") == "missing" and api_name else [],
                },
                "oge_code": build_step_code(detail, index),
                "feasibility": feasibility,
                "mapping_type": detail.get("mapping_type"),
                "oge_api": detail.get("oge_api"),
            }
        )
        feasibility_flags.append(
            {
                "step_index": index,
                "feasibility": feasibility,
            }
        )

    non_blocking_gaps = []
    for detail in match_details:
        api_name = detail.get("gee_api")
        needs_native_code = (
            detail.get("mapping_type") == "native_python"
            and not (detail.get("native_python_code") or "").strip()
        )
        if needs_native_code and api_name:
            non_blocking_gaps.append(api_name)

    mapping_summary = build_mapping_summary(match_details)
    overall_feasible = (
        len(missing_apis) == 0
        and len(non_blocking_gaps) == 0
        and len(gee_api_names) > 0
    )
    if overall_feasible:
        feasibility = "full_feasible"
    elif matched_count > 0:
        feasibility = "partial_feasible"
    else:
        feasibility = "infeasible"

    rescue_suggestions = [
        {
            "api": api_name,
            "suggestion": "在 operator_mapping 中补充 OGE 映射，或提供 native_python_code 作为兜底实现。",
        }
        for api_name in missing_apis
    ]

    if non_blocking_gaps:
        rescue_suggestions.extend(
            {
                "api": api_name,
                "suggestion": "当前使用 Python 原生实现，后续需要检查输入输出参数是否能和 OGE 工作流衔接。",
            }
            for api_name in non_blocking_gaps
        )

    oge_code = build_workflow_code(
        case_name=case_name,
        step_codes=step_codes,
        has_gaps=bool(missing_apis or non_blocking_gaps),
    )

    return {
        "success": True,
        "step1": {
            "task_goal": f"将案例「{case_name}」中的 GEE 代码转换为 OGE/Python 工作流",
            "workflow_steps": workflow_steps,
            "key_params": {
                "case_name": case_name,
                "source_code_length": len(gee_code),
                "detected_api_count": len(gee_api_names),
                "matched_api_count": matched_count,
                "missing_api_count": len(missing_apis),
            },
            "raw_snippets": [
                {
                    "step_description": "原始 GEE 代码",
                    "code_snippet": gee_code,
                }
            ],
        },
        "step2": {
            "required_apis": [[api_name] for api_name in gee_api_names],
            "all_apis": gee_api_names,
            "api_count": len(gee_api_names),
            "variable_types": [],
        },
        "step3": {
            **match_result,
            "mapping_summary": mapping_summary,
        },
        "step4": {
            "step_codes": step_codes,
            "feasibility_flags": feasibility_flags,
        },
        "step5": {
            "overall_feasible": overall_feasible,
            "blocking_apis": missing_apis,
            "non_blocking_gaps": non_blocking_gaps,
            "rescue_suggestions": rescue_suggestions,
        },
        "step6": {
            "oge_code": oge_code,
            "missing_report": missing_apis or None,
            "feasibility": feasibility,
            "llm_generated": False,
        },
        "match_rate": match_rate,
        "error": None,
    }


def run_demo_pipeline(gee_code, case_name):
    gee_api_names = extract_gee_apis(gee_code)
    match_result = match_apis(gee_api_names)
    result = build_step_result(gee_code, case_name, gee_api_names, match_result)
    return result
