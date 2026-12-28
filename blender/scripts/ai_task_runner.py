"""Deterministic AI task executor around the real Blender scene API.

The LLM/agent plans JSON. This module performs static preflight, executes the
native bpy operations, checks measurable acceptance criteria, and emits a
machine-readable before/after report. It does not pretend to be the LLM.
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from operation_catalog import OPERATIONS, validate_operation_batch
from scene_api import apply_operations
from scene_introspection import build_scene_report
from project_memory import record_verified_task

TASK_SCHEMA_VERSION = "1.0"


def _verify(report, criteria):
    errors = []
    scene = report["scene"]
    objects = {item["name"]: item for item in report["objects"]}
    id_index = report.get("object_id_index", {})

    for object_id in criteria.get("required_object_ids", []):
        entry = id_index.get(object_id)
        if entry is None or not entry.get("unique", False):
            errors.append({"criterion": "required_object_ids", "object_id": object_id,
                           "error": "Object ID is missing or ambiguous"})

    for object_id, expected_type in criteria.get("object_types_by_id", {}).items():
        entry = id_index.get(object_id)
        if entry is None or not entry.get("unique", False):
            errors.append({"criterion": "object_types_by_id", "object_id": object_id,
                           "error": "Object ID is missing or ambiguous"})
        elif entry.get("types") != [expected_type]:
            errors.append({"criterion": "object_types_by_id", "object_id": object_id,
                           "expected": expected_type, "actual": entry.get("types")})

    for name in criteria.get("required_objects", []):
        if name not in objects:
            errors.append({"criterion": "required_objects", "object": name, "error": "Object is missing"})

    for name, expected_type in criteria.get("object_types", {}).items():
        item = objects.get(name)
        if item is None:
            errors.append({"criterion": "object_types", "object": name, "error": "Object is missing"})
        elif item["type"] != expected_type:
            errors.append({"criterion": "object_types", "object": name,
                           "expected": expected_type, "actual": item["type"]})

    minimum_objects = int(criteria.get("min_object_count", 0))
    if scene["object_count"] < minimum_objects:
        errors.append({"criterion": "min_object_count", "expected": minimum_objects,
                       "actual": scene["object_count"]})

    minimum_meshes = int(criteria.get("min_mesh_count", 0))
    actual_meshes = sum(1 for item in objects.values() if item["type"] == "MESH")
    if actual_meshes < minimum_meshes:
        errors.append({"criterion": "min_mesh_count", "expected": minimum_meshes,
                       "actual": actual_meshes})

    minimum_vertices = criteria.get("minimum_vertices", {})
    for name, expected in minimum_vertices.items():
        item = objects.get(name)
        actual = item.get("mesh", {}).get("vertices", 0) if item else 0
        if actual < int(expected):
            errors.append({"criterion": "minimum_vertices", "object": name,
                           "expected": int(expected), "actual": actual})

    minimum_faces = criteria.get("minimum_faces", {})
    for name, expected in minimum_faces.items():
        item = objects.get(name)
        actual = item.get("mesh", {}).get("faces", 0) if item else 0
        if actual < int(expected):
            errors.append({"criterion": "minimum_faces", "object": name,
                           "expected": int(expected), "actual": actual})

    for name, expected in criteria.get("minimum_material_slots", {}).items():
        item = objects.get(name)
        actual = item.get("mesh", {}).get("material_slots", 0) if item else 0
        if actual < int(expected):
            errors.append({"criterion": "minimum_material_slots", "object": name,
                           "expected": int(expected), "actual": actual})

    for name, expected in criteria.get("maximum_non_manifold_edges", {}).items():
        item = objects.get(name)
        actual = item.get("mesh", {}).get("non_manifold_edges", 0) if item else 0
        if actual > int(expected):
            errors.append({"criterion": "maximum_non_manifold_edges", "object": name,
                           "maximum": int(expected), "actual": actual})

    for name in criteria.get("require_uvs", []):
        item = objects.get(name)
        if item is None or not item.get("mesh", {}).get("uv_layers"):
            errors.append({"criterion": "require_uvs", "object": name,
                           "error": "Object is missing or has no UV layer"})

    minimum_light_count = int(criteria.get("min_light_count", 0))
    actual_light_count = sum(1 for item in objects.values() if item["type"] == "LIGHT")
    if actual_light_count < minimum_light_count:
        errors.append({"criterion": "min_light_count", "expected": minimum_light_count,
                       "actual": actual_light_count})

    required_engine = criteria.get("render_engine")
    if required_engine and scene["render_engine"] != required_engine:
        errors.append({"criterion": "render_engine", "expected": required_engine,
                       "actual": scene["render_engine"]})

    forbidden_diagnostics = set(criteria.get("forbid_diagnostics", []))
    for diagnostic in report["diagnostics"]:
        if diagnostic.get("code") in forbidden_diagnostics:
            errors.append({"criterion": "forbid_diagnostics", "diagnostic": diagnostic})

    if criteria.get("require_camera", False) and not scene["active_camera"]:
        errors.append({"criterion": "require_camera", "error": "No active camera"})
    if criteria.get("require_light", False) and not any(item["type"] == "LIGHT" for item in objects.values()):
        errors.append({"criterion": "require_light", "error": "No light object found"})

    return {"passed": not errors, "checks": len(criteria), "errors": errors}


def _approval_preflight(operations, approved_effects):
    if not isinstance(approved_effects, list) or any(not isinstance(item, str) for item in approved_effects):
        raise ValueError("approved_effects must be an array of effect names")
    required_effects = {
        OPERATIONS[item.get("op")]["effect"]
        for item in operations.get("operations", [])
        if isinstance(item, dict) and item.get("op") in OPERATIONS
        and OPERATIONS[item.get("op")]["effect"] in {"destructive", "external_io"}
    }
    for item in operations.get("operations", []):
        if isinstance(item, dict) and item.get("op") == "node_graph_edit":
            nested = item.get("operations", [])
            if any(isinstance(action, dict) and action.get("action") in
                   {"remove_node", "remove_interface_socket"} for action in nested):
                required_effects.add("destructive")
    required = sorted(required_effects)
    missing = [effect for effect in required if effect not in approved_effects]
    if missing:
        raise ValueError("Explicit approval required for effects: " + ", ".join(missing))
    return {"required_effects": required, "approved_effects": sorted(set(approved_effects)), "passed": True}


def run_ai_task(task):
    """Run one task envelope against the current Blender scene."""
    if not isinstance(task, dict):
        raise ValueError("AI task must be a JSON object")
    if task.get("schema_version", TASK_SCHEMA_VERSION) != TASK_SCHEMA_VERSION:
        raise ValueError("Unsupported AI task schema version")
    operations = task.get("operations", {"operations": []})
    preflight = validate_operation_batch(operations)
    if not preflight["valid"]:
        raise ValueError("AI task preflight failed: " + json.dumps(preflight["errors"]))

    approval = _approval_preflight(operations, task.get("approved_effects", []))

    task_id = str(task.get("task_id", "blender-task"))[:100]
    acceptance = task.get("acceptance", {})
    agent_id = task.get("agent_id")
    role = task.get("role")
    parent_task_id = task.get("parent_task_id")
    context_refs = task.get("context_refs", [])
    artifacts = task.get("artifacts", [])
    handoff = task.get("handoff")
    if agent_id is not None and (not isinstance(agent_id, str) or not agent_id.strip() or len(agent_id) > 120):
        raise ValueError("agent_id must be a non-empty string up to 120 characters")
    if role is not None and role not in {"inspector", "planner", "builder", "reviewer"}:
        raise ValueError("role must be inspector, planner, builder, or reviewer")
    if parent_task_id is not None and (not isinstance(parent_task_id, str) or not parent_task_id.strip() or len(parent_task_id) > 100):
        raise ValueError("parent_task_id must be a non-empty string up to 100 characters")
    if not isinstance(context_refs, list) or len(context_refs) > 100 or any(not isinstance(ref, str) or not ref.strip() or len(ref) > 2048 for ref in context_refs):
        raise ValueError("context_refs must be an array of non-empty strings up to 2048 characters")
    if not isinstance(artifacts, list) or len(artifacts) > 100:
        raise ValueError("artifacts must be an array with at most 100 entries")
    for artifact in artifacts:
        if not isinstance(artifact, dict) or not isinstance(artifact.get("kind"), str) or not artifact["kind"].strip() or not isinstance(artifact.get("ref"), str) or not artifact["ref"].strip():
            raise ValueError("each artifact requires non-empty kind and ref strings")
        if set(artifact) - {"kind", "ref", "description"}:
            raise ValueError("artifact contains unsupported fields")
    if handoff is not None:
        if not isinstance(handoff, dict) or handoff.get("status") not in {"ready", "blocked", "needs_review", "complete"}:
            raise ValueError("handoff.status must be ready, blocked, needs_review, or complete")
        if handoff.get("next_role") not in {"inspector", "planner", "builder", "reviewer", "user", "none"}:
            raise ValueError("handoff.next_role is invalid")
        if not isinstance(handoff.get("summary"), str) or len(handoff["summary"]) > 4000:
            raise ValueError("handoff.summary must be a string up to 4000 characters")
        for field in ("findings", "unresolved_issues", "recommended_actions"):
            values = handoff.get(field, [])
            if not isinstance(values, list) or len(values) > 100 or any(not isinstance(value, str) or len(value) > 1000 for value in values):
                raise ValueError("handoff." + field + " must be an array of strings up to 1000 characters")
    if not isinstance(acceptance, dict):
        raise ValueError("acceptance must be an object")

    # Forward task-level approval to nested node-graph actions.
    for operation in operations.get("operations", []):
        if isinstance(operation, dict) and operation.get("op") == "node_graph_edit":
            operation["approved_effects"] = list(task.get("approved_effects", []))
    before = build_scene_report()
    atomic = task.get("atomic", False)
    if not isinstance(atomic, bool):
        raise ValueError("atomic must be a boolean")
    checkpoint_path = None
    original_path = bpy.data.filepath
    if atomic:
        if not original_path or not os.path.isfile(original_path):
            raise ValueError("Atomic tasks require a saved .blend project; save the project before execution")
        handle = tempfile.NamedTemporaryFile(prefix="cloud3d-checkpoint-", suffix=".blend", delete=False)
        checkpoint_path = handle.name
        handle.close()
        try:
            bpy.ops.wm.save_as_mainfile(filepath=checkpoint_path, copy=True, compress=False)
        except Exception:
            if os.path.exists(checkpoint_path):
                os.remove(checkpoint_path)
            raise

    try:
        execution = apply_operations(operations)
        after = build_scene_report()
        verification = _verify(after, acceptance)
        if not verification["passed"]:
            raise RuntimeError("AI task did not meet acceptance criteria: " + json.dumps(verification["errors"]))
    except Exception as execution_error:
        rollback = {"attempted": bool(atomic), "restored": False}
        if checkpoint_path:
            try:
                bpy.ops.wm.open_mainfile(filepath=checkpoint_path)
                # Re-establish the original project path without changing the
                # in-memory checkpoint that was just restored.
                bpy.ops.wm.save_as_mainfile(filepath=original_path, copy=True, compress=False)
                bpy.ops.wm.open_mainfile(filepath=original_path)
                rollback["restored"] = True
            except Exception as rollback_error:
                rollback["error"] = str(rollback_error)
                rollback["recovery_file"] = checkpoint_path
            if rollback["restored"] and os.path.exists(checkpoint_path):
                os.remove(checkpoint_path)
        if atomic and not rollback["restored"]:
            raise RuntimeError("Task failed and rollback could not be confirmed; recovery file: "
                               + str(rollback.get("recovery_file", checkpoint_path))
                               + "; execution error: " + str(execution_error)
                               + "; rollback error: " + str(rollback.get("error")))
        raise
    else:
        if checkpoint_path and os.path.exists(checkpoint_path):
            os.remove(checkpoint_path)

    result = {
        "schema_version": TASK_SCHEMA_VERSION,
        "report_kind": "blender_ai_task_result",
        "task_id": task_id,
        "agent": {"agent_id": agent_id, "role": role, "parent_task_id": parent_task_id},
        "handoff_packet": {
            "context_refs": context_refs,
            "artifacts": artifacts,
            "status": handoff.get("status") if handoff else None,
            "summary": handoff.get("summary") if handoff else None,
            "next_role": handoff.get("next_role") if handoff else None,
            "findings": handoff.get("findings", []) if handoff else [],
            "unresolved_issues": handoff.get("unresolved_issues", []) if handoff else [],
            "recommended_actions": handoff.get("recommended_actions", []) if handoff else [],
            "changeset": {
                "operation_count": len(execution),
                "operations": [item.get("op") for item in operations.get("operations", []) if isinstance(item, dict)],
                "object_count_before": before["scene"]["object_count"],
                "object_count_after": after["scene"]["object_count"],
                "active_camera_before": before["scene"]["active_camera"],
                "active_camera_after": after["scene"]["active_camera"]
            }
        },
        "task": str(task.get("task", ""))[:4000],
        "status": "verified" if verification["passed"] else "verification_failed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "blender_version": bpy.app.version_string,
        "preflight": {**preflight, "approval": approval},
        "transaction": {"atomic": atomic, "status": "committed" if atomic else "non_atomic"},
        "execution": {"status": "completed", "operation_count": len(execution), "results": execution},
        "verification": verification,
        "scene_before": {
            "object_count": before["scene"]["object_count"],
            "active_camera": before["scene"]["active_camera"],
        },
        "scene_after": {
            "object_count": after["scene"]["object_count"],
            "active_camera": after["scene"]["active_camera"],
            "diagnostics": after["diagnostics"],
        },
    }
    json.dumps(result, allow_nan=False)
    bpy.context.scene["ai_agent_handoff_json"] = json.dumps(result["handoff_packet"], ensure_ascii=False, allow_nan=False)
    result["project_history_event"] = record_verified_task(result, scene=bpy.context.scene, scene_report=after)
    bpy.context.scene["ai_task_result_json"] = json.dumps(result, ensure_ascii=False, allow_nan=False)
    return result


def main():
    task_path = os.environ.get("AI_TASK_FILE", "ai_task.json")
    with open(task_path, "r", encoding="utf-8") as handle:
        task = json.load(handle)
    result = run_ai_task(task)
    print("AI TASK VERIFIED:", json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
