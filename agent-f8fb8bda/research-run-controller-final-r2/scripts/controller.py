#!/usr/bin/env python3
"""State controller for agent-authored, dependency-aware research runs.

The controller deliberately does not decompose questions or call search tools.  An
Agent authors plan.json and executes real tools; this program validates, journals,
replays, budgets, and finalizes the resulting run.  Python 3 standard library only.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unicodedata

SCHEMA_VERSION = "2.0"
FAILURES = {"error", "rate_limited", "permission", "parse_failed"}
ACTUAL = {"success", "empty", *FAILURES}
DONE = {"success", "empty", "cache_hit"}
STATUSES = ACTUAL | {"cache_hit"}
QUERY_KINDS = {"search", "retrieve", "lookup", "fetch"}
RESEARCH_KINDS = QUERY_KINDS | {"parse", "extract", "compute"}


class ControllerError(Exception):
    pass


def now():
    # A fixed clock is opt-in for replay tests. Normal runs always retain real times.
    fixed = os.environ.get("RRC_FIXED_TIME")
    if fixed:
        try:
            parsed = dt.datetime.fromisoformat(fixed.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("timezone required")
            return parsed.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")
        except ValueError as exc:
            raise ControllerError("RRC_FIXED_TIME must be ISO-8601 with timezone") from exc
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def parse_time(value):
    if not isinstance(value, str) or not value.strip():
        raise ControllerError("occurred_at must be a non-empty ISO-8601 string")
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ControllerError("invalid ISO-8601 occurred_at") from exc
    if parsed.tzinfo is None:
        raise ControllerError("occurred_at must include a timezone")
    return parsed.astimezone(dt.timezone.utc)


def read_json(path):
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise ControllerError("missing file: %s" % path) from exc
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise ControllerError("invalid UTF-8 JSON: %s" % path) from exc


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    atomic_text(path, payload)


def atomic_text(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".%s." % path.name, dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalize_query(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def normalize_params(value):
    if isinstance(value, dict):
        return {key: normalize_params(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [normalize_params(item) for item in value]
    return value


def query_key(action, parameters, tool):
    params = copy.deepcopy(parameters)
    if "query" in params:
        if not isinstance(params["query"], str) or not params["query"].strip():
            raise ControllerError("query must be a non-empty string")
        params["query"] = normalize_query(params["query"])
    payload = {
        "tool": tool,
        "sources": sorted(action.get("sources", [])),
        "parameters": normalize_params(params),
    }
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def is_query_action(action):
    return action.get("kind") in QUERY_KINDS and "query" in action.get("params", {})


def contract_fields(contract):
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("field", item.get("key")))
                if isinstance(name, str) and name:
                    fields.append(name)
        return fields
    if not isinstance(contract, dict):
        return []
    for key in ("fields", "properties"):
        if isinstance(contract.get(key), dict):
            return list(contract[key])
    if isinstance(contract.get("required"), list):
        return list(contract["required"])
    return list(contract)


def get_contract(case):
    return case.get("output_contract", case.get("outputContract", {}))


def default_for(contract, key):
    spec = None
    if isinstance(contract, list):
        spec = next((item for item in contract if isinstance(item, dict) and
                     item.get("name", item.get("field", item.get("key"))) == key), None)
    elif isinstance(contract, dict):
        if isinstance(contract.get("fields"), dict):
            spec = contract["fields"].get(key)
        elif isinstance(contract.get("properties"), dict):
            spec = contract["properties"].get(key)
        else:
            spec = contract.get(key)
    kind = spec.get("type") if isinstance(spec, dict) else None
    if kind == "array":
        return []
    if kind == "object":
        return {}
    return None


def blank_result(case):
    contract = get_contract(case)
    result = {key: default_for(contract, key) for key in contract_fields(contract)}
    result.update({
        "case_id": case.get("case_id"),
        "status": "partial",
        "research_output": result.get("research_output"),
        "sources": result.get("sources") or [],
        "uncertainty": result.get("uncertainty") or [],
        "change_records": result.get("change_records") or [],
        "output_contract": contract,
    })
    result["uncertainty"] = [{
        "type": "run_initialized",
        "statement": "运行刚初始化；Agent 尚未完成定制计划、真实检索与综合。",
        "limits": ["当前产物是尽早保存的 partial，不是研究结论。"],
    }]
    result["change_records"] = [{"timestamp": now(), "change": "initialized_honest_partial"}]
    return result


def enumerate_materials(input_dir):
    root = Path(input_dir).resolve()
    materials = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name in {"case.json", "task.md"}:
            continue
        materials.append({
            "path": path.relative_to(root).as_posix(),
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })
    return materials


def input_fingerprint(input_dir):
    """Bind a run to exact case/task/material bytes, without reading source content into claims."""
    root = Path(input_dir).resolve()
    files = [root / "case.json", root / "task.md"] + [root / item["path"] for item in enumerate_materials(root)]
    manifest = []
    for path in files:
        manifest.append({"path": path.relative_to(root).as_posix(), "sha256": sha256_file(path),
                         "bytes": path.stat().st_size})
    return {"manifest": manifest,
            "sha256": hashlib.sha256(canonical(manifest).encode("utf-8")).hexdigest(),
            "python": sys.version.split()[0], "platform": sys.platform,
            "controller_sha256": sha256_file(Path(__file__)),
            "clock": "fixed" if os.environ.get("RRC_FIXED_TIME") else "wall"}


def error(code, path, message):
    return {"code": code, "path": path, "message": message}


def cycle_errors(nodes, label):
    errors = []
    graph = {node.get("id"): list(node.get("depends_on", [])) for node in nodes}
    visiting, visited, stack = set(), set(), []

    def visit(node):
        if node in visited:
            return
        if node in visiting:
            start = stack.index(node) if node in stack else 0
            errors.append(error("DAG_CYCLE", label, " -> ".join(stack[start:] + [node])))
            return
        visiting.add(node)
        stack.append(node)
        for parent in graph.get(node, []):
            if parent in graph:
                visit(parent)
        stack.pop()
        visiting.remove(node)
        visited.add(node)

    for node in graph:
        visit(node)
    return errors


def placeholder(value):
    if isinstance(value, str):
        stripped = value.strip().lower()
        return stripped in {"todo", "tbd", "pending", "agent fills this", "待填写"}
    if isinstance(value, list):
        return any(placeholder(item) for item in value)
    if isinstance(value, dict):
        return any(placeholder(item) for item in value.values())
    return False


def validate_plan(plan, case_id=None):
    errors = []
    if not isinstance(plan, dict):
        return [error("PLAN_NOT_OBJECT", "plan", "plan must be a JSON object")]
    if plan.get("agent_completed") is not True or plan.get("created_by") != "agent":
        errors.append(error("AGENT_PLAN_REQUIRED", "agent_completed",
                            "Agent must read the actual task and author the completed plan"))
    if case_id is not None and plan.get("case_id") != case_id:
        errors.append(error("CASE_ID_MISMATCH", "case_id", "plan and case IDs differ"))
    for key in ("research_question", "task_type"):
        if not isinstance(plan.get(key), str) or not plan.get(key).strip():
            errors.append(error("MISSING_FIELD", key, "non-empty string required"))
    if placeholder(plan):
        errors.append(error("PLACEHOLDER", "plan", "placeholder text remains"))

    subquestions = plan.get("subquestions")
    actions = plan.get("actions")
    if not isinstance(subquestions, list) or not subquestions:
        errors.append(error("SUBQUESTIONS_REQUIRED", "subquestions", "at least one customized SQ required"))
        subquestions = []
    if not isinstance(actions, list) or not actions:
        errors.append(error("ACTIONS_REQUIRED", "actions", "at least one executable action required"))
        actions = []

    sq_ids = set()
    for index, sq in enumerate(subquestions):
        path = "subquestions[%d]" % index
        if not isinstance(sq, dict):
            errors.append(error("INVALID_SQ", path, "object required")); continue
        sid = sq.get("id")
        if not isinstance(sid, str) or not sid:
            errors.append(error("MISSING_ID", path, "id required")); continue
        if sid in sq_ids:
            errors.append(error("DUPLICATE_SQ", path, sid))
        sq_ids.add(sid)
        for key in ("question", "time_scope"):
            if not isinstance(sq.get(key), str) or not sq.get(key).strip():
                errors.append(error("MISSING_FIELD", path + "." + key, "required"))
        for key in ("objects", "comparisons", "metrics"):
            if not isinstance(sq.get(key), list):
                errors.append(error("MISSING_FIELD", path + "." + key, "list required; use [] when not applicable"))
        if not sq.get("objects"):
            errors.append(error("OBJECT_REQUIRED", path + ".objects", "research object required"))
        if not isinstance(sq.get("depends_on"), list):
            errors.append(error("DEPENDENCIES_REQUIRED", path + ".depends_on", "list required"))
        roles = sq.get("evidence_roles")
        if not isinstance(roles, list) or not roles:
            errors.append(error("ROLES_REQUIRED", path + ".evidence_roles", "critical roles required"))
            roles = []
        role_ids = set()
        for rindex, role in enumerate(roles):
            rpath = path + ".evidence_roles[%d]" % rindex
            if not isinstance(role, dict) or not role.get("role") or not role.get("rationale"):
                errors.append(error("INVALID_ROLE", rpath, "role and rationale required")); continue
            if role["role"] in role_ids:
                errors.append(error("DUPLICATE_ROLE", rpath, role["role"]))
            role_ids.add(role["role"])
            if not isinstance(role.get("min_sources"), int) or role["min_sources"] < 1:
                errors.append(error("INVALID_ROLE", rpath + ".min_sources", "positive integer required"))
        saturation = sq.get("saturation")
        if not isinstance(saturation, dict):
            errors.append(error("SATURATION_REQUIRED", path + ".saturation", "object required"))
        else:
            if not isinstance(saturation.get("required_query_families"), list) or not saturation["required_query_families"]:
                errors.append(error("QUERY_FAMILIES_REQUIRED", path + ".saturation", "diverse families required"))
            if not isinstance(saturation.get("consecutive_zero_gain_queries"), int) or saturation["consecutive_zero_gain_queries"] < 1:
                errors.append(error("INVALID_SATURATION", path + ".saturation", "positive zero-gain window required"))
    for sq in subquestions:
        if isinstance(sq, dict):
            for dep in sq.get("depends_on", []):
                if dep not in sq_ids:
                    errors.append(error("MISSING_DEPENDENCY", "subquestions." + str(sq.get("id")), dep))
    errors.extend(cycle_errors([sq for sq in subquestions if isinstance(sq, dict)], "subquestions"))

    action_ids = set()
    seen_keys = {}
    for index, action in enumerate(actions):
        path = "actions[%d]" % index
        if not isinstance(action, dict):
            errors.append(error("INVALID_ACTION", path, "object required")); continue
        aid = action.get("id")
        if not isinstance(aid, str) or not aid:
            errors.append(error("MISSING_ID", path, "id required")); continue
        if aid in action_ids:
            errors.append(error("DUPLICATE_ACTION", path, aid))
        action_ids.add(aid)
        for key in ("kind", "sources", "params", "depends_on", "acceptance", "evidence_roles", "priority", "sq_ids"):
            if key not in action:
                errors.append(error("MISSING_FIELD", path + "." + key, "required"))
        if not isinstance(action.get("sources"), list) or not action.get("sources"):
            errors.append(error("SOURCES_REQUIRED", path + ".sources", "exact source/tool scope required"))
        if not isinstance(action.get("params"), dict) or not action.get("params"):
            errors.append(error("PARAMS_REQUIRED", path + ".params", "exact non-empty parameters required"))
        if not isinstance(action.get("acceptance"), dict) or not action.get("acceptance"):
            errors.append(error("ACCEPTANCE_REQUIRED", path + ".acceptance", "acceptance criteria required"))
        if not isinstance(action.get("evidence_roles"), list):
            errors.append(error("ROLES_REQUIRED", path + ".evidence_roles", "list required"))
        if not isinstance(action.get("depends_on"), list):
            errors.append(error("DEPENDENCIES_REQUIRED", path + ".depends_on", "list required"))
        if not isinstance(action.get("priority"), int) or action.get("priority") < 0:
            errors.append(error("INVALID_PRIORITY", path + ".priority", "non-negative integer required"))
        if not isinstance(action.get("sq_ids"), list) or any(sq not in sq_ids for sq in action.get("sq_ids", [])):
            errors.append(error("INVALID_SQ_LINK", path + ".sq_ids", "known SQ IDs required"))
        retry = action.get("retry_policy")
        if not isinstance(retry, dict) or not isinstance(retry.get("max_attempts"), int) or retry["max_attempts"] < 1:
            errors.append(error("RETRY_POLICY_REQUIRED", path + ".retry_policy", "finite max_attempts required"))
        else:
            for key in ("backoff_base_seconds", "backoff_max_seconds"):
                if not isinstance(retry.get(key), (int, float)) or retry[key] < 0:
                    errors.append(error("INVALID_BACKOFF", path + ".retry_policy." + key, "non-negative number required"))
        if is_query_action(action):
            try:
                key = query_key(action, action["params"], action.get("tool", action["kind"]))
                if key in seen_keys and not action.get("cache_reuse_allowed"):
                    errors.append(error("UNDECLARED_CACHE_REUSE", path,
                                        "normalized query duplicates %s; set cache_reuse_allowed" % seen_keys[key]))
                seen_keys.setdefault(key, aid)
            except ControllerError as exc:
                errors.append(error("INVALID_QUERY", path + ".params", str(exc)))
    for action in actions:
        if isinstance(action, dict):
            for dep in action.get("depends_on", []):
                if dep not in action_ids:
                    errors.append(error("MISSING_DEPENDENCY", "actions." + str(action.get("id")), dep))
    errors.extend(cycle_errors([a for a in actions if isinstance(a, dict)], "actions"))

    for sq in subquestions:
        if not isinstance(sq, dict) or not sq.get("id"):
            continue
        sid = sq["id"]
        linked = [a for a in actions if isinstance(a, dict) and sid in a.get("sq_ids", [])]
        families = {a.get("params", {}).get("query_family") for a in linked}
        for family in sq.get("saturation", {}).get("required_query_families", []):
            if family not in families:
                errors.append(error("UNPLANNED_QUERY_FAMILY", "subquestions." + sid, family))
        action_roles = {role for a in linked for role in a.get("evidence_roles", [])}
        for role in sq.get("evidence_roles", []):
            if isinstance(role, dict) and role.get("role") not in action_roles:
                errors.append(error("UNPLANNED_ROLE", "subquestions." + sid, str(role.get("role"))))

    budget = plan.get("budget")
    if not isinstance(budget, dict):
        errors.append(error("BUDGET_REQUIRED", "budget", "object required"))
    else:
        for key in ("max_calls", "reserve_synthesis_calls", "reserve_final_output_calls"):
            if not isinstance(budget.get(key), int) or budget[key] < 0 or (key == "max_calls" and budget[key] < 1):
                errors.append(error("INVALID_BUDGET", "budget." + key, "positive calls and non-negative reserves required"))
        if all(isinstance(budget.get(key), int) for key in ("max_calls", "reserve_synthesis_calls", "reserve_final_output_calls")):
            if budget["reserve_synthesis_calls"] + budget["reserve_final_output_calls"] >= budget["max_calls"]:
                errors.append(error("INVALID_BUDGET", "budget", "reserves must leave research capacity"))
    return errors


def load_events(work):
    path = Path(work) / "events.jsonl"
    events, ids = [], set()
    if not path.exists():
        return events
    with path.open("r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ControllerError("corrupt events.jsonl at line %d" % number) from exc
            if event.get("event_id") in ids:
                raise ControllerError("duplicate event_id in ledger at line %d" % number)
            ids.add(event.get("event_id"))
            events.append(event)
    return events


def identity(record):
    return record.get("source", "") + "::" + record.get("record_id", "")


def build_status(plan, events):
    actions = {action["id"]: action for action in plan["actions"]}
    subquestions = {sq["id"]: sq for sq in plan["subquestions"]}
    by_action = {}
    cache = {}
    for event in events:
        by_action.setdefault(event["action_id"], []).append(event)
        key = event.get("cache_key")
        if key and event["status"] in ACTUAL:
            cache.setdefault(key, []).append(event)

    coverage = {}
    histories = {sid: [] for sid in subquestions}
    seen_global, seen_sq = set(), {sid: set() for sid in subquestions}
    families = {sid: set() for sid in subquestions}
    role_sources = {(sid, role["role"]): set() for sid, sq in subquestions.items() for role in sq["evidence_roles"]}
    role_records = {(sid, role["role"]): [] for sid, sq in subquestions.items() for role in sq["evidence_roles"]}
    new_eligible_total = 0

    for event in events:
        per_sq_new = {sid: 0 for sid in event.get("sq_ids", [])}
        for record in event.get("eligible_records", []):
            rid = identity(record)
            if rid not in seen_global and event["status"] != "cache_hit":
                seen_global.add(rid)
                new_eligible_total += 1
            for mapping in record.get("mappings", []):
                sid = mapping["sq_id"]
                if rid not in seen_sq[sid]:
                    seen_sq[sid].add(rid)
                    per_sq_new[sid] = per_sq_new.get(sid, 0) + 1
                for role in mapping.get("roles", []):
                    role_sources[(sid, role)].add(record["source"])
                    role_records[(sid, role)].append({"event_id": event["event_id"], "record_id": record["record_id"],
                                                     "source": record["source"], "locator": record["locator"]})
        action = actions[event["action_id"]]
        if event["status"] in {"success", "empty"} and is_query_action(action):
            family = action.get("params", {}).get("query_family")
            for sid in event.get("sq_ids", []):
                if family:
                    families[sid].add(family)
                histories[sid].append({"event_id": event["event_id"], "cache_key": event.get("cache_key"),
                                       "query_family": family, "new_eligible": per_sq_new.get(sid, 0)})

    sq_status = {}
    for sid, sq in subquestions.items():
        roles = {}
        covered = True
        for role in sq["evidence_roles"]:
            name = role["role"]
            sources = sorted(role_sources[(sid, name)])
            ok = len(sources) >= role["min_sources"]
            covered = covered and ok
            roles[name] = {"covered": ok, "required_sources": role["min_sources"],
                           "distinct_sources": sources, "evidence": role_records[(sid, name)]}
        required_families = set(sq["saturation"]["required_query_families"])
        missing_families = sorted(required_families - families[sid])
        window = sq["saturation"]["consecutive_zero_gain_queries"]
        recent = histories[sid][-window:]
        zero_gain = len(recent) == window and all(item["new_eligible"] == 0 for item in recent)
        saturated = covered and not missing_families and zero_gain
        reasons = []
        if not covered: reasons.append("critical_evidence_roles_uncovered")
        if missing_families: reasons.append("diverse_query_families_not_attempted")
        if not zero_gain: reasons.append("marginal_zero_gain_window_not_met")
        sq_status[sid] = {"roles": roles, "critical_roles_covered": covered,
                          "attempted_query_families": sorted(families[sid]),
                          "missing_query_families": missing_families,
                          "recent_queries": recent, "zero_gain_window_met": zero_gain,
                          "saturated": saturated, "blocking_reasons": reasons}

    calls = sum(event["status"] in ACTUAL for event in events)
    unique_queries = len({event["cache_key"] for event in events if event["status"] in ACTUAL and event.get("cache_key")})
    failures = sum(event["status"] in FAILURES for event in events)
    cache_hits = sum(event["status"] == "cache_hit" for event in events)
    budget = plan["budget"]
    reserve = budget["reserve_synthesis_calls"] + budget["reserve_final_output_calls"]
    research_limit = budget["max_calls"] - reserve
    unresolved = []
    for aid, attempts in by_action.items():
        actual = [event for event in attempts if event["status"] in ACTUAL]
        if not actual:
            continue
        last = actual[-1]
        if last["status"] not in FAILURES:
            continue
        later_done = any(event["status"] in DONE and event.get("occurred_at", "") >= last.get("occurred_at", "")
                         for event in attempts[attempts.index(last) + 1:])
        alternative = any(event.get("resolves_action_id") == aid and event["status"] in DONE and
                          event.get("occurred_at", "") >= last.get("occurred_at", "") for event in events)
        if not later_done and not alternative:
            unresolved.append({"action_id": aid, "event_id": last["event_id"], "status": last["status"],
                               "error": last.get("error")})

    ready, blocked = [], []
    all_saturated = all(item["saturated"] for item in sq_status.values())
    research_exhausted = calls >= research_limit
    for aid, action in actions.items():
        attempts = by_action.get(aid, [])
        actual = [event for event in attempts if event["status"] in ACTUAL]
        last = attempts[-1] if attempts else None
        if last and last["status"] in DONE:
            continue
        missing_deps = [dep for dep in action["depends_on"]
                        if not by_action.get(dep) or by_action[dep][-1]["status"] not in DONE]
        if missing_deps:
            blocked.append({"action_id": aid, "reason": "dependencies_not_complete", "dependencies": missing_deps}); continue
        if is_query_action(action) and action.get("sq_ids") and all(sq_status[sid]["saturated"] for sid in action["sq_ids"]):
            blocked.append({"action_id": aid, "reason": "mapped_subquestions_saturated"}); continue
        retry_at = None
        if last and last["status"] in FAILURES:
            retryable = bool(last.get("error", {}).get("retryable"))
            if not retryable or len(actual) >= action["retry_policy"]["max_attempts"]:
                blocked.append({"action_id": aid, "reason": "failure_not_retryable_or_attempts_exhausted"}); continue
            exponent = max(0, len(actual) - 1)
            delay = min(action["retry_policy"]["backoff_base_seconds"] * (2 ** exponent),
                        action["retry_policy"]["backoff_max_seconds"])
            delay = max(delay, float(last.get("retry_after_seconds") or 0))
            retry_dt = parse_time(last["occurred_at"]) + dt.timedelta(seconds=delay)
            retry_at = retry_dt.isoformat().replace("+00:00", "Z")
            if retry_dt > dt.datetime.now(dt.timezone.utc):
                blocked.append({"action_id": aid, "reason": "backoff_pending", "retry_at": retry_at}); continue
        if action["kind"] in RESEARCH_KINDS and research_exhausted:
            blocked.append({"action_id": aid, "reason": "research_budget_exhausted_synthesis_and_output_reserved"}); continue
        item = {"action_id": aid, "kind": action["kind"], "tool": action.get("tool", action["kind"]),
                "priority": action["priority"], "sq_ids": action["sq_ids"], "sources": action["sources"],
                "params": action["params"], "acceptance": action["acceptance"],
                "evidence_roles": action["evidence_roles"], "next_attempt": len(actual) + 1,
                "retry_at": retry_at}
        if is_query_action(action):
            key = query_key(action, action["params"], item["tool"])
            item["cache_key"] = key
            reusable = [event for event in cache.get(key, []) if event["status"] in {"success", "empty"}]
            if reusable:
                original = reusable[0]
                item["cache_available"] = {"event_id": original["event_id"], "result": original["result"]}
        ready.append(item)
    ready.sort(key=lambda item: (item["priority"], item["action_id"]))
    if unresolved:
        run_state = "blocked_by_unresolved_failure"
    elif research_exhausted and not all_saturated:
        run_state = "budget_exhausted_partial_required"
    elif all_saturated:
        run_state = "ready_to_finalize"
    else:
        run_state = "in_progress"
    return {
        "schema_version": SCHEMA_VERSION, "case_id": plan["case_id"], "generated_at": now(),
        "run_state": run_state, "coverage": sq_status,
        "all_subquestions_saturated": all_saturated,
        "next_actions": ready, "blocked_actions": blocked, "unresolved_failures": unresolved,
        "metrics": {"calls": calls, "unique_queries": unique_queries, "cache_hits": cache_hits,
                    "new_eligible": new_eligible_total, "failures": failures},
        "budget": {"max_calls": budget["max_calls"], "research_call_limit": research_limit,
                   "reserve_synthesis_calls": budget["reserve_synthesis_calls"],
                   "reserve_final_output_calls": budget["reserve_final_output_calls"],
                   "research_calls_remaining": max(0, research_limit - calls),
                   "total_calls_remaining": max(0, budget["max_calls"] - calls),
                   "research_exhausted": research_exhausted},
    }


def save_status(work, plan, events):
    status = build_status(plan, events)
    checkpoint = {"schema_version": SCHEMA_VERSION, "case_id": plan["case_id"],
                  "event_count": len(events), "last_event_id": events[-1]["event_id"] if events else None,
                  "ledger_sha256": sha256_file(Path(work) / "events.jsonl") if events else None,
                  "replayed_at": now(), "next_actions": status["next_actions"], "status": status}
    atomic_json(Path(work) / "checkpoint.json", checkpoint)
    atomic_json(Path(work) / "status.json", status)
    return status


def validated_plan(work):
    plan = read_json(Path(work) / "plan.json")
    case_id = None
    checkpoint_path = Path(work) / "checkpoint.json"
    if checkpoint_path.exists():
        case_id = read_json(checkpoint_path).get("case_id")
    errors = validate_plan(plan, case_id)
    if errors:
        raise ControllerError("plan invalid: " + "; ".join(item["code"] + ":" + item["path"] for item in errors))
    return plan


def verify_artifact(work, result):
    if not isinstance(result, dict) or "artifact_path" not in result or "sha256" not in result:
        raise ControllerError("result.artifact_path and result.sha256 are required (null for no artifact)")
    if result["artifact_path"] is None:
        if result["sha256"] is not None:
            raise ControllerError("artifact hash must be null when artifact path is null")
        return
    relative = Path(result["artifact_path"])
    if relative.is_absolute():
        raise ControllerError("artifact_path must be relative to work")
    root = Path(work).resolve()
    artifact = (root / relative).resolve()
    if root not in artifact.parents or not artifact.is_file():
        raise ControllerError("result artifact missing or outside work")
    actual = sha256_file(artifact)
    if result["sha256"] != actual:
        raise ControllerError("result artifact SHA-256 mismatch")


def validate_event(work, plan, events, incoming):
    if not isinstance(incoming, dict):
        raise ControllerError("event must be a JSON object")
    event = copy.deepcopy(incoming)
    required = ("event_id", "action_id", "occurred_at", "tool", "status", "parameters", "result", "error")
    for key in required:
        if key not in event:
            raise ControllerError("missing event field: " + key)
    if any(item["event_id"] == event["event_id"] for item in events):
        raise ControllerError("duplicate event_id")
    actions = {action["id"]: action for action in plan["actions"]}
    if event["action_id"] not in actions:
        raise ControllerError("unknown action_id")
    action = actions[event["action_id"]]
    if event["status"] not in STATUSES:
        raise ControllerError("invalid event status")
    parse_time(event["occurred_at"])
    if not isinstance(event["tool"], str) or not event["tool"] or not isinstance(event["parameters"], dict):
        raise ControllerError("tool and exact parameters required")
    verify_artifact(work, event["result"])
    if event["status"] in {"success", "empty"} and event["result"]["artifact_path"] is None:
        raise ControllerError("success/empty must retain a result artifact and matching SHA-256")
    if event["status"] in FAILURES:
        problem = event["error"]
        if not isinstance(problem, dict) or not problem.get("type") or not problem.get("message") or not isinstance(problem.get("retryable"), bool):
            raise ControllerError("failure requires error.type, error.message and boolean error.retryable")
    elif event["error"] is not None:
        raise ControllerError("non-failure event must have error=null")
    if event["status"] == "empty" and event.get("eligible_records"):
        raise ControllerError("empty event cannot contain eligible records")
    attempts = [item for item in events if item["action_id"] == action["id"] and item["status"] in ACTUAL]
    key = query_key(action, event["parameters"], event["tool"]) if is_query_action(action) else None
    if event.get("cache_key") is not None and event.get("cache_key") != key:
        raise ControllerError("supplied cache_key does not match normalized query")
    event["cache_key"] = key
    event["normalized_query"] = normalize_query(event["parameters"]["query"]) if key else None

    if event["status"] == "cache_hit":
        if not key or event.get("cache_reuse") is not True:
            raise ControllerError("cache_hit requires a query and cache_reuse=true")
        original = next((item for item in events if item["event_id"] == event.get("reused_event_id")), None)
        if not original or original["cache_key"] != key or original["status"] not in {"success", "empty"}:
            raise ControllerError("cache_hit must reference a successful/empty event with the same key")
        if event["result"] != original["result"]:
            raise ControllerError("cache_hit result must exactly reuse original artifact and hash")
    else:
        if event.get("attempt") != len(attempts) + 1:
            raise ControllerError("attempt must equal the next finite attempt for this action")
        duplicates = [item for item in events if item.get("cache_key") == key and item["status"] in ACTUAL] if key else []
        if duplicates and not event.get("retry_reason"):
            raise ControllerError("DUPLICATE_QUERY: use status to reuse cache or supply an intentional retry_reason")
        previous = next((item for item in reversed(events) if item["action_id"] == action["id"]), None)
        if previous and previous["status"] in DONE:
            raise ControllerError("action already complete; create a justified follow-up action")
        if previous and previous["status"] in FAILURES:
            if not previous["error"].get("retryable") or len(attempts) >= action["retry_policy"]["max_attempts"]:
                raise ControllerError("failure is permanent or finite attempts exhausted")
            if not event.get("retry_reason"):
                raise ControllerError("retry after failure requires retry_reason")
            exponent = max(0, len(attempts) - 1)
            delay = min(action["retry_policy"]["backoff_base_seconds"] * (2 ** exponent),
                        action["retry_policy"]["backoff_max_seconds"])
            delay = max(delay, float(previous.get("retry_after_seconds") or 0))
            elapsed = (parse_time(event["occurred_at"]) - parse_time(previous["occurred_at"])).total_seconds()
            if elapsed + 1e-6 < delay:
                raise ControllerError("exponential backoff not satisfied; wait %.6f seconds" % delay)

    if not isinstance(event.get("sq_ids"), list) or not event["sq_ids"]:
        event["sq_ids"] = list(action["sq_ids"])
    if any(sid not in action["sq_ids"] for sid in event["sq_ids"]):
        raise ControllerError("event sq_ids must be a subset of action sq_ids")
    subquestions = {sq["id"]: sq for sq in plan["subquestions"]}
    records = event.get("eligible_records", [])
    if not isinstance(records, list):
        raise ControllerError("eligible_records must be a list")
    for record in records:
        for key_name in ("record_id", "source", "title", "locator", "mappings"):
            if key_name not in record:
                raise ControllerError("eligible record missing " + key_name)
        if record["source"] not in action["sources"]:
            raise ControllerError("eligible record source is outside action sources")
        if not isinstance(record["mappings"], list) or not record["mappings"]:
            raise ControllerError("each eligible record needs explicit SQ/role mappings")
        for mapping in record["mappings"]:
            sid = mapping.get("sq_id")
            if sid not in event["sq_ids"]:
                raise ControllerError("record mapping SQ is not mapped to this event")
            declared = {role["role"] for role in subquestions[sid]["evidence_roles"]}
            if not mapping.get("roles") or any(role not in declared for role in mapping["roles"]):
                raise ControllerError("record mapping contains an undeclared evidence role")
    screened = event.get("screened_out_records", [])
    if not isinstance(screened, list):
        raise ControllerError("screened_out_records must be a list")
    eligible_ids = {record["record_id"] for record in records}
    screened_ids = set()
    for record in screened:
        for key_name in ("record_id", "source", "title", "locator", "exclusion_reason"):
            if key_name not in record:
                raise ControllerError("screened-out record missing " + key_name)
        if record["source"] not in action["sources"]:
            raise ControllerError("screened-out record source is outside action sources")
        if not isinstance(record["exclusion_reason"], str) or not record["exclusion_reason"].strip():
            raise ControllerError("screened-out record requires concrete exclusion_reason")
        if record["record_id"] in eligible_ids or record["record_id"] in screened_ids:
            raise ControllerError("screened-out record_id duplicates eligible/screened record")
        screened_ids.add(record["record_id"])
    if event.get("resolves_action_id") is not None and event["resolves_action_id"] not in actions:
        raise ControllerError("unknown resolves_action_id")
    event["recorded_at"] = now()
    return event


def cmd_init(args):
    input_dir, work, output = Path(args.input_dir), Path(args.work), Path(args.output)
    case = read_json(input_dir / "case.json")
    if not case.get("case_id"):
        raise ControllerError("case.json requires case_id")
    task = (input_dir / "task.md").read_text(encoding="utf-8")
    if not task.strip():
        raise ControllerError("task.md is empty")
    work.mkdir(parents=True, exist_ok=True); output.mkdir(parents=True, exist_ok=True)
    if (work / "events.jsonl").exists() or (work / "plan.json").exists() or (work / "checkpoint.json").exists():
        raise ControllerError("existing run detected; resume with status instead of overwriting it")
    materials = enumerate_materials(input_dir)
    atomic_json(work / "materials.json", {"schema_version": SCHEMA_VERSION, "case_id": case["case_id"], "enumerated_at": now(),
                                          "task_sha256": hashlib.sha256(task.encode("utf-8")).hexdigest(),
                                          "case_sha256": sha256_file(input_dir / "case.json"),
                                          "input_fingerprint": input_fingerprint(input_dir),
                                          "material_count": len(materials), "materials": materials})
    template = {
        "schema_version": SCHEMA_VERSION, "case_id": case["case_id"], "created_by": "agent",
        "agent_completed": False, "task_type": "", "research_question": "",
        "subquestions": [], "actions": [],
        "budget": {"max_calls": 24, "reserve_synthesis_calls": 2, "reserve_final_output_calls": 1},
        "agent_note": "模板不是拆解结果。阅读真实 case/task/materials 后，由 Agent 新建 plan.json，填写定制 DAG、精确参数、证据角色和边际停止规则。",
    }
    atomic_json(work / "plan.template.json", template)
    atomic_json(work / "checkpoint.json", {"schema_version": SCHEMA_VERSION, "case_id": case["case_id"],
                                          "event_count": 0, "last_event_id": None, "ledger_sha256": None,
                                          "next_actions": [], "status": {"run_state": "awaiting_agent_plan"}})
    result = blank_result(case)
    atomic_json(output / "result.json", result)
    response = {"case_id": case["case_id"], "material_count": len(materials),
                "plan_template": str(work / "plan.template.json"), "partial_result": str(output / "result.json"),
                "next": "Agent must author work/plan.json from the actual task; then run validate."}
    print(json.dumps(response, ensure_ascii=False, indent=2))
    return 0


def cmd_validate(args):
    work = Path(args.work)
    try:
        plan = read_json(work / "plan.json")
        case_id = read_json(work / "checkpoint.json").get("case_id")
        errors = validate_plan(plan, case_id)
    except ControllerError as exc:
        plan, errors = None, [error("VALIDATION_INPUT", "plan", str(exc))]
    report = {"valid": not errors, "validated_at": now(), "errors": errors}
    atomic_json(work / "validation.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 2


def cmd_record(args):
    work = Path(args.work)
    plan = validated_plan(work)
    events = load_events(work)
    incoming = read_json(args.event)
    current = build_status(plan, events)
    action_id = incoming.get("action_id") if isinstance(incoming, dict) else None
    if action_id not in {item["action_id"] for item in current["next_actions"]}:
        raise ControllerError("action is not currently ready; check dependencies, backoff, saturation and budget")
    event = validate_event(work, plan, events, incoming)
    known = set()
    for prior in events:
        for record in prior.get("eligible_records", []):
            known.add(identity(record))
    new_ids = [identity(record) for record in event.get("eligible_records", [])
               if identity(record) not in known and event["status"] != "cache_hit"]
    event["new_eligible_record_ids"] = new_ids
    payload = canonical(event) + "\n"
    ledger = work / "events.jsonl"
    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(payload); handle.flush(); os.fsync(handle.fileno())
    events.append(event)
    status = save_status(work, plan, events)
    print(json.dumps({"recorded": event["event_id"], "cache_key": event["cache_key"],
                      "new_eligible": len(new_ids), "metrics": status["metrics"],
                      "run_state": status["run_state"]}, ensure_ascii=False, indent=2))
    return 0


def cmd_status(args):
    work = Path(args.work)
    plan = validated_plan(work)
    status = save_status(work, plan, load_events(work))
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def missing_value(value):
    return value is None or value == "" or value == {}


def audit_answer(answer, plan, events):
    """Audit conclusion closure against the immutable tool ledger; never invent research facts."""
    errors, warnings = [], []
    counts = {"ledger_records": 0, "ledger_eligible": 0, "ledger_excluded": 0,
              "matrix_records": 0, "claims": 0, "conflicts": 0, "gaps": 0}
    research = answer.get("research_output") if isinstance(answer, dict) else None
    if not isinstance(research, dict):
        return ["answer.research_output must be an object"], warnings, counts
    if not isinstance(research.get("summary"), str) or not research["summary"].strip():
        errors.append("research_output.summary must be a non-empty bounded conclusion")
    sq_ids = {sq["id"] for sq in plan["subquestions"]}
    actions = {action["id"]: action for action in plan["actions"]}
    events_by_id = {event["event_id"]: event for event in events}
    ledger = {}
    record_sqs = {}
    for event in events:
        returned = [("include", record) for record in event.get("eligible_records", [])]
        returned += [("exclude", record) for record in event.get("screened_out_records", [])]
        for decision, record in returned:
            rid = record["record_id"]
            if decision == "include":
                record_sqs.setdefault(rid, set()).update(mapping["sq_id"] for mapping in record.get("mappings", []))
            item = {"record_id": rid, "source": record["source"], "title": record.get("title"),
                    "locator": record["locator"], "event_id": event["event_id"], "decision": decision,
                    "eligible": decision == "include"}
            if rid in ledger and any(ledger[rid][key] != item[key] for key in ("source", "locator")):
                errors.append("ledger record_id %s has inconsistent source/locator across events" % rid)
            if rid in ledger and ledger[rid]["decision"] != decision:
                errors.append("ledger record_id %s has conflicting include/exclude decisions" % rid)
            ledger.setdefault(rid, item)
    counts["ledger_records"] = len(ledger)
    counts["ledger_eligible"] = sum(item["eligible"] for item in ledger.values())
    counts["ledger_excluded"] = len(ledger) - counts["ledger_eligible"]

    matrix = research.get("evidence_matrix")
    if not isinstance(matrix, list) or not matrix:
        errors.append("research_output.evidence_matrix must be a non-empty array")
        matrix = []
    matrix_by_id = {}
    for index, row in enumerate(matrix):
        if not isinstance(row, dict):
            errors.append("evidence_matrix[%d] must be an object" % index); continue
        rid = row.get("record_id")
        if not isinstance(rid, str) or not rid:
            errors.append("evidence_matrix[%d] requires record_id" % index); continue
        if rid in matrix_by_id:
            errors.append("evidence_matrix record_id duplicated: " + rid)
        matrix_by_id[rid] = row
        if rid not in ledger:
            errors.append("evidence_matrix references record absent from ledger: " + rid); continue
        original = ledger[rid]
        decision = row.get("decision")
        if decision not in {"include", "exclude"} or decision != original["decision"]:
            errors.append("evidence_matrix decision must match ledger include/exclude: " + rid)
        if row.get("source") != original["source"] or row.get("locator") != original["locator"]:
            errors.append("evidence_matrix source/locator must exactly match ledger: " + rid)
        if row.get("sq_id") not in sq_ids:
            errors.append("evidence_matrix has unknown sq_id: " + rid)
        if decision == "include" and (not isinstance(row.get("fields"), dict) or not row["fields"]):
            errors.append("evidence_matrix requires non-empty comparable fields: " + rid)
        if not isinstance(row.get("inclusion_reason"), str) or not row["inclusion_reason"].strip():
            errors.append("evidence_matrix requires inclusion_reason: " + rid)
        if decision == "include" and (not isinstance(row.get("supports"), list) or not row["supports"]):
            errors.append("evidence_matrix requires claim links in supports: " + rid)
        if decision == "exclude" and row.get("supports") not in (None, []):
            errors.append("excluded evidence_matrix row cannot support claims: " + rid)
    counts["matrix_records"] = len(matrix_by_id)
    for rid in sorted(set(ledger) - set(matrix_by_id)):
        errors.append("ledger record not accounted for in evidence_matrix: " + rid)
    supplied_sources = answer.get("sources")
    if not isinstance(supplied_sources, list) or not supplied_sources:
        errors.append("answer.sources must be a non-empty array")
        supplied_sources = []
    source_ids = set()
    for index, source in enumerate(supplied_sources):
        if not isinstance(source, dict) or source.get("record_id") not in ledger:
            errors.append("sources[%d] references record absent from ledger" % index); continue
        rid = source["record_id"]
        if rid in source_ids:
            errors.append("sources record_id duplicated: " + rid)
        source_ids.add(rid)
        original = ledger[rid]
        if source.get("source") != original["source"] or source.get("locator") != original["locator"]:
            errors.append("sources source/locator must exactly match ledger: " + rid)
        if not isinstance(source.get("access"), str) or not source["access"].strip():
            errors.append("sources requires actual access description: " + rid)
    for rid in sorted(set(matrix_by_id) - source_ids):
        errors.append("evidence_matrix record missing from sources: " + rid)

    synthesis = research.get("synthesis")
    if not isinstance(synthesis, list) or not synthesis:
        errors.append("research_output.synthesis must be a non-empty claim array")
        synthesis = []
    claims = {}
    for index, claim in enumerate(synthesis):
        if not isinstance(claim, dict):
            errors.append("synthesis[%d] must be an object" % index); continue
        cid = claim.get("claim_id")
        if not isinstance(cid, str) or not cid or cid in claims:
            errors.append("synthesis[%d] requires unique claim_id" % index); continue
        claims[cid] = claim
        if not isinstance(claim.get("statement"), str) or not claim["statement"].strip():
            errors.append("claim %s requires non-empty statement" % cid)
        kind = claim.get("fact_or_inference")
        if kind not in {"material_fact", "inference", "unknown"}:
            errors.append("claim %s has invalid fact_or_inference" % cid)
        if kind == "inference" and (not isinstance(claim.get("premises"), list) or not claim["premises"]):
            errors.append("inference %s must list explicit premises" % cid)
        if kind == "unknown" and (not isinstance(claim.get("missing"), str) or not claim["missing"].strip()):
            errors.append("unknown claim %s must identify missing evidence" % cid)
        refs = claim.get("evidence_refs")
        if not isinstance(refs, list) or not refs:
            if kind != "unknown":
                errors.append("claim %s requires evidence_refs" % cid)
            refs = []
        linked_records = set()
        for ref in refs:
            if not isinstance(ref, dict) or ref.get("record_id") not in ledger or not ledger[ref["record_id"]]["eligible"]:
                errors.append("claim %s has dangling evidence_ref" % cid); continue
            rid = ref["record_id"]
            linked_records.add(rid)
            if ref.get("locator") != ledger[rid]["locator"]:
                errors.append("claim %s evidence locator mismatch: %s" % (cid, rid))
            if rid not in matrix_by_id or cid not in matrix_by_id[rid].get("supports", []):
                errors.append("claim %s evidence not reverse-linked by matrix: %s" % (cid, rid))
        record_ids = claim.get("record_ids", [])
        if not isinstance(record_ids, list):
            errors.append("claim %s record_ids must be an array" % cid)
        elif linked_records and set(record_ids) != linked_records:
            errors.append("claim %s record_ids must equal evidence_refs record_ids" % cid)
    counts["claims"] = len(claims)
    for rid, row in matrix_by_id.items():
        for cid in row.get("supports", []) if isinstance(row.get("supports"), list) else []:
            if cid not in claims:
                errors.append("evidence_matrix supports unknown claim: %s / %s" % (rid, cid))
            elif rid not in {ref.get("record_id") for ref in claims[cid].get("evidence_refs", []) if isinstance(ref, dict)}:
                errors.append("matrix reverse link missing from claim: %s / %s" % (rid, cid))

    conflicts = research.get("conflicts")
    if not isinstance(conflicts, list):
        errors.append("research_output.conflicts must be an array")
        conflicts = []
    dimensions = ("population", "intervention", "comparator", "outcome", "followup", "method")
    for index, conflict in enumerate(conflicts):
        if not isinstance(conflict, dict):
            errors.append("conflicts[%d] must be an object" % index); continue
        cid = conflict.get("conflict_id", "conflicts[%d]" % index)
        counts["conflicts"] += 1
        linked = conflict.get("claim_ids")
        if not isinstance(linked, list) or len(linked) < 2 or any(item not in claims for item in linked):
            errors.append("conflict %s must link at least two known claims" % cid)
        refs = conflict.get("evidence_refs")
        if not isinstance(refs, list) or len(refs) < 2:
            errors.append("conflict %s requires at least two evidence_refs" % cid); refs = []
        for ref in refs:
            if not isinstance(ref, dict) or ref.get("record_id") not in ledger or not ledger[ref["record_id"]]["eligible"]:
                errors.append("conflict %s has dangling evidence_ref" % cid)
        dims = conflict.get("dimensions")
        if not isinstance(dims, dict):
            errors.append("conflict %s requires six comparability dimensions" % cid)
        else:
            for name in dimensions:
                dim = dims.get(name)
                if not isinstance(dim, dict) or dim.get("comparability") not in {"comparable", "partly_comparable", "not_comparable"} or not isinstance(dim.get("comparison"), str) or not dim["comparison"].strip():
                    errors.append("conflict %s requires comparability/comparison for %s" % (cid, name))
        if conflict.get("disposition") not in {"unresolved", "conditional_synthesis", "methodological_explanation"}:
            errors.append("conflict %s has invalid disposition" % cid)
        if not isinstance(conflict.get("bounded_conclusion"), str) or not conflict["bounded_conclusion"].strip():
            errors.append("conflict %s requires bounded_conclusion" % cid)

    gaps = research.get("research_gaps")
    if not isinstance(gaps, list):
        errors.append("research_output.research_gaps must be an array")
        gaps = []
    for index, gap in enumerate(gaps):
        if isinstance(gap, str):
            warnings.append("research_gaps[%d] should be object with type/basis/statement" % index); continue
        if not isinstance(gap, dict):
            errors.append("research_gaps[%d] must be object" % index); continue
        counts["gaps"] += 1
        if gap.get("sq_id") not in sq_ids:
            errors.append("research_gaps[%d] requires known sq_id" % index)
        if gap.get("type") not in {"supplied-corpus-not-found", "search-gap", "evidence-limitation"}:
            errors.append("research_gaps[%d] has invalid gap type" % index)
        if not isinstance(gap.get("basis"), str) or not gap["basis"].strip():
            errors.append("research_gaps[%d] requires concrete basis" % index)
        if not isinstance(gap.get("statement"), str) or not gap["statement"].strip():
            errors.append("research_gaps[%d] requires statement" % index)
        linked = gap.get("claim_ids", [])
        if not isinstance(linked, list) or any(item not in claims for item in linked):
            errors.append("research_gaps[%d] has unknown claim_ids" % index)
        refs = gap.get("basis_refs")
        if not isinstance(refs, list) or not refs:
            errors.append("research_gaps[%d] requires non-empty basis_refs" % index)
            refs = []
        for ref in refs:
            if not isinstance(ref, dict) or ref.get("kind") not in {"record", "event"}:
                errors.append("research_gaps[%d] basis_ref must be record or event" % index); continue
            if ref["kind"] == "record":
                rid = ref.get("record_id")
                if rid not in ledger or not ledger[rid]["eligible"]:
                    errors.append("research_gaps[%d] has dangling basis record" % index)
                elif ref.get("locator") != ledger[rid]["locator"]:
                    errors.append("research_gaps[%d] basis record locator mismatch" % index)
                elif gap.get("sq_id") not in record_sqs.get(rid, set()):
                    errors.append("research_gaps[%d] basis record is not mapped to gap sq_id" % index)
                continue
            event = events_by_id.get(ref.get("event_id"))
            action = actions.get(ref.get("action_id"))
            if not event or not action or event["action_id"] != action["id"]:
                errors.append("research_gaps[%d] has dangling basis event/action" % index)
            elif event["status"] not in {"success", "empty"} or not is_query_action(action):
                errors.append("research_gaps[%d] basis event must be a completed query" % index)
            elif gap.get("sq_id") not in action["sq_ids"] or gap["sq_id"] not in event.get("sq_ids", []):
                errors.append("research_gaps[%d] basis event is not mapped to gap sq_id" % index)
    return sorted(set(errors)), sorted(set(warnings)), counts


def reproducibility_manifest(work, input_dir, answer_path):
    """Bind finalization inputs and retained artifacts without adding network/runtime state."""
    work = Path(work)
    root = work.resolve()
    files = []
    for name in ("materials.json", "plan.json", "answer.json", "events.jsonl"):
        path = work / name
        if path.exists():
            files.append({"path": name, "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    artifacts = work / "artifacts"
    if artifacts.exists():
        for path in sorted(artifacts.rglob("*")):
            if path.is_symlink():
                raise ControllerError("reproducibility manifest does not follow artifact symlinks")
            if path.is_file():
                resolved = path.resolve()
                if root not in resolved.parents:
                    raise ControllerError("artifact outside work: %s" % path)
                files.append({"path": path.relative_to(work).as_posix(), "bytes": path.stat().st_size,
                              "sha256": sha256_file(path)})
    payload = {"schema_version": SCHEMA_VERSION, "case_id": None,
               "generated_at": now(), "files": sorted(files, key=lambda item: item["path"]),
               "input_fingerprint": input_fingerprint(input_dir),
               "replay": {"command": "python3 scripts/controller.py status --work <work>",
                          "note": "Replay is read-only apart from status/checkpoint; verify every file hash before trusting conclusions."},
               "answer_present": Path(answer_path).exists()}
    return payload


def report_markdown(result, status, events, reasons):
    metrics = status["metrics"]
    lines = ["# Research run report", "", "- case_id: `%s`" % result["case_id"],
             "- status: **%s**" % result["status"], "- generated_at: %s" % now(),
             "- 本报告只汇总本次真实账本指标；没有基线，不宣称效率提升。", "",
             "## 本次运行指标", "",
             "| calls | unique_queries | cache_hits | new_eligible | failures |",
             "|---:|---:|---:|---:|---:|",
             "| {calls} | {unique_queries} | {cache_hits} | {new_eligible} | {failures} |".format(**metrics),
             "", "## 覆盖与边际停止", ""]
    for sid, item in status["coverage"].items():
        lines.append("- `%s`: saturated=%s；未查 query families=%s；zero-gain=%s" %
                     (sid, item["saturated"], item["missing_query_families"], item["zero_gain_window_met"]))
        for role, value in item["roles"].items():
            lines.append("  - role `%s`: covered=%s, sources=%s" % (role, value["covered"], value["distinct_sources"]))
    lines.extend(["", "## 失败、降级与恢复", ""])
    if not events:
        lines.append("无工具事件。")
    for event in events:
        extra = ""
        if event.get("retry_reason"): extra += "; retry=" + event["retry_reason"]
        if event.get("degradation"): extra += "; degradation=" + canonical(event["degradation"])
        if event.get("resolves_action_id"): extra += "; resolves=" + event["resolves_action_id"]
        lines.append("- `%s` / `%s`: %s, artifact=`%s`, sha256=`%s`, error=%s%s" %
                     (event["event_id"], event["action_id"], event["status"], event["result"]["artifact_path"],
                      event["result"]["sha256"], canonical(event["error"]), extra))
    lines.extend(["", "## 未完成原因 / 限制", ""])
    lines.extend(["- " + reason for reason in reasons] or ["- 无；仅表示满足本计划内停止条件，不声称全局穷尽或全局新颖性。"])
    lines.extend(["", "## 预算", "", "```json", json.dumps(status["budget"], ensure_ascii=False, indent=2), "```", ""])
    if result["status"] == "partial":
        lines.extend(["## partial 的 next_actions", "", "```json",
                      json.dumps(status["next_actions"], ensure_ascii=False, indent=2), "```", ""])
    return "\n".join(lines)


def cmd_finalize(args):
    work, output = Path(args.work), Path(args.output)
    case = read_json(Path(args.input_dir) / "case.json")
    plan = validated_plan(work)
    events = load_events(work)
    status = save_status(work, plan, events)
    answer_path = work / "answer.json"
    answer = read_json(answer_path) if answer_path.exists() else {}
    input_check = None
    materials_path = work / "materials.json"
    if materials_path.exists():
        stored = read_json(materials_path).get("input_fingerprint")
        current = input_fingerprint(args.input_dir)
        # Python/platform/controller versions are reported; only the content manifest binds the run.
        input_check = {"matches": stored.get("manifest") == current["manifest"] if isinstance(stored, dict) else False,
                       "recorded": stored, "current": current}
    artifact_errors = []
    for event in events:
        try:
            verify_artifact(work, event["result"])
        except ControllerError as exc:
            artifact_errors.append({"event_id": event["event_id"], "error": str(exc)})
    result = blank_result(case)
    values = answer.get("contract_values", {}) if isinstance(answer.get("contract_values"), dict) else {}
    for key in contract_fields(get_contract(case)):
        if key in answer:
            result[key] = answer[key]
        elif key in values:
            result[key] = values[key]
    result["case_id"] = case["case_id"]
    result["output_contract"] = get_contract(case)
    for key in ("research_output", "sources", "uncertainty"):
        if key in answer:
            result[key] = answer[key]
    reasons = []
    if not answer:
        reasons.append("work/answer.json 缺失或为空")
    if answer.get("case_id") not in (None, case["case_id"]):
        reasons.append("answer case_id 与输入不一致；已保留原 case_id")
    missing = [key for key in contract_fields(get_contract(case)) if key not in result or missing_value(result[key])]
    for key in ("research_output", "sources", "uncertainty"):
        if key not in answer or missing_value(result.get(key)) or (key == "sources" and not result.get(key)):
            if key not in missing: missing.append(key)
    if missing:
        reasons.append("contract/必需字段缺失或为空: " + ", ".join(sorted(set(missing))))
    unsaturated = [sid for sid, item in status["coverage"].items() if not item["saturated"]]
    if unsaturated:
        reasons.append("子问题未满足角色覆盖与边际停止: " + ", ".join(unsaturated))
    if status["unresolved_failures"]:
        reasons.append("存在未解决工具错误: " + ", ".join(item["action_id"] for item in status["unresolved_failures"]))
    if answer.get("status") == "partial":
        reasons.append("Agent 明确声明 partial")
    if status["budget"]["research_exhausted"] and unsaturated:
        reasons.append("研究预算耗尽；已为综合和最终输出保留额度，不伪报完成")
    if input_check is not None and not input_check["matches"]:
        reasons.append("输入 case/task/materials 指纹与初始化时不一致；拒绝把变化后的结果绑定到旧账本")
    if artifact_errors:
        reasons.append("工具账本引用的 artifact 缺失或 SHA-256 不匹配: " +
                       ", ".join(item["event_id"] for item in artifact_errors))
    answer_errors, answer_warnings, answer_counts = audit_answer(answer, plan, events)
    reasons.extend("结论回链审计: " + item for item in answer_errors)
    reproducibility_errors = []
    try:
        reproducibility = reproducibility_manifest(work, args.input_dir, answer_path)
        reproducibility["case_id"] = case["case_id"]
    except (ControllerError, OSError) as exc:
        reproducibility_errors.append(str(exc))
        reproducibility = {"schema_version": SCHEMA_VERSION, "case_id": case["case_id"],
                           "generated_at": now(), "files": [], "error": str(exc), "answer_present": answer_path.exists()}
        reasons.append("可复现清单生成失败: " + str(exc))
    result["status"] = "partial" if reasons else "success"
    result["uncertainty"] = result.get("uncertainty") if isinstance(result.get("uncertainty"), list) else []
    result["uncertainty"] = list(result["uncertainty"]) + [{"type": "controller_limit", "statement": reason} for reason in reasons]
    supplied_changes = answer.get("change_records", [])
    result["change_records"] = (supplied_changes if isinstance(supplied_changes, list) else []) + [{
        "timestamp": now(), "change": "finalized_from_replayed_ledger", "status": result["status"],
        "event_count": len(events), "metrics": status["metrics"],
    }]
    result["run_metrics"] = status["metrics"]
    result["input_fingerprint"] = input_check
    result["answer_audit"] = {"valid": not answer_errors and not artifact_errors and
                              not reproducibility_errors and (input_check is None or input_check["matches"]),
                              "counts": answer_counts, "errors": answer_errors,
                              "artifact_errors": artifact_errors, "reproducibility_errors": reproducibility_errors,
                              "warnings": answer_warnings}
    result["coverage"] = status["coverage"]
    result["next_actions"] = status["next_actions"] if result["status"] == "partial" else []
    output.mkdir(parents=True, exist_ok=True)
    atomic_json(output / "reproducibility.json", reproducibility)
    result["reproducibility"] = {"path": "reproducibility.json",
                                 "sha256": sha256_file(output / "reproducibility.json"),
                                 "file_count": len(reproducibility["files"]),
                                 "ledger_sha256": next((item["sha256"] for item in reproducibility["files"]
                                                        if item["path"] == "events.jsonl"), None),
                                 "answer_sha256": next((item["sha256"] for item in reproducibility["files"]
                                                        if item["path"] == "answer.json"), None)}
    atomic_json(output / "result.json", result)
    atomic_json(output / "audit.json", result["answer_audit"])
    atomic_text(output / "run_report.md", report_markdown(result, status, events, reasons))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"],
                      "reasons": reasons, "metrics": status["metrics"],
                      "result": str(output / "result.json")}, ensure_ascii=False, indent=2))
    if not answer:
        raise ControllerError("finalize wrote partial artifacts because answer.json is missing")
    if reasons:
        raise ControllerError("finalize wrote partial artifacts; see audit.json and uncertainty")
    return 0


def parser():
    main = argparse.ArgumentParser(description=__doc__)
    sub = main.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init"); init.add_argument("--input-dir", required=True); init.add_argument("--work", required=True); init.add_argument("--output", required=True); init.set_defaults(func=cmd_init)
    validate = sub.add_parser("validate"); validate.add_argument("--work", required=True); validate.set_defaults(func=cmd_validate)
    record = sub.add_parser("record"); record.add_argument("--work", required=True); record.add_argument("--event", required=True); record.set_defaults(func=cmd_record)
    status = sub.add_parser("status"); status.add_argument("--work", required=True); status.set_defaults(func=cmd_status)
    final = sub.add_parser("finalize"); final.add_argument("--input-dir", required=True); final.add_argument("--work", required=True); final.add_argument("--output", required=True); final.set_defaults(func=cmd_finalize)
    return main


def main():
    args = parser().parse_args()
    try:
        return args.func(args)
    except ControllerError as exc:
        print(json.dumps({"error": str(exc), "status": "nonzero_existing_artifacts_preserved"}, ensure_ascii=False), file=sys.stderr)
        return 2
    except (OSError, UnicodeError) as exc:
        print(json.dumps({"error": str(exc), "status": "nonzero_existing_artifacts_preserved"}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
