"""Embedded, portable project memory and verified task history for Blender.

All records live in the active Blender scene's custom properties and therefore
travel with the saved .blend file. No network, sidecar file, or hidden service
is required.
"""
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone

MEMORY_SCHEMA_VERSION = "1.0"
HISTORY_LIMIT = 100
DEFAULT_CONTEXT_LIMIT = 12


def _now():
    return datetime.now(timezone.utc).isoformat()


def _read_json_property(scene, key, fallback):
    raw = scene.get(key)
    if not isinstance(raw, str) or not raw:
        return fallback
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return fallback
    return value


def _scene_fingerprint(scene_report):
    scene = scene_report.get("scene", {})
    objects = []
    for item in sorted(scene_report.get("objects", []), key=lambda entry: str(entry.get("id") or entry.get("name") or "")):
        objects.append({
            "id": item.get("id"),
            "name": item.get("name"),
            "type": item.get("type"),
            "location_world": item.get("location_world"),
            "dimensions_world": item.get("dimensions_world"),
            "bounds_world": item.get("bounds_world"),
            "mesh": item.get("mesh"),
            "materials": item.get("materials"),
        })
    payload = {
        "scene": {
            "object_count": scene.get("object_count"),
            "render_engine": scene.get("render_engine"),
            "active_camera": scene.get("active_camera"),
            "frame_current": scene.get("frame_current"),
        },
        "objects": objects,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _project_identity(scene):
    metadata = _read_json_property(scene, "ai_project_manifest_json", {})
    if not isinstance(metadata, dict):
        metadata = {}
    project_id = metadata.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        project_id = str(uuid.uuid4())
    filepath = getattr(__import__("bpy").data, "filepath", "")
    file_name = os.path.basename(filepath) if filepath else None
    created_at = metadata.get("created_at") or _now()
    return {
        "memory_schema_version": MEMORY_SCHEMA_VERSION,
        "project_id": project_id,
        "name": metadata.get("name") or (os.path.splitext(file_name)[0] if file_name else scene.name),
        "created_at": created_at,
        "updated_at": _now(),
        "file_name": file_name,
        "last_task_id": metadata.get("last_task_id"),
        "task_count": int(metadata.get("task_count", 0)),
    }


def ensure_project_memory(scene=None):
    """Create or refresh the embedded project manifest and return it."""
    if scene is None:
        import bpy
        scene = bpy.context.scene
    metadata = _project_identity(scene)
    scene["ai_project_manifest_json"] = json.dumps(metadata, ensure_ascii=False, allow_nan=False)
    if not isinstance(_read_json_property(scene, "ai_project_history_json", []), list):
        scene["ai_project_history_json"] = "[]"
    return metadata


def record_verified_task(result, scene=None, scene_report=None):
    """Append a compact event only after a task has passed verification."""
    if scene is None:
        import bpy
        scene = bpy.context.scene
    if not isinstance(result, dict) or result.get("status") != "verified":
        raise ValueError("Only verified task results can be written to project history")
    metadata = ensure_project_memory(scene)
    history = _read_json_property(scene, "ai_project_history_json", [])
    if not isinstance(history, list):
        history = []
    handoff = result.get("handoff_packet", {})
    changeset = handoff.get("changeset", {}) if isinstance(handoff, dict) else {}
    event = {
        "event_id": str(uuid.uuid4()),
        "event_type": "verified_task",
        "created_at": result.get("created_at") or _now(),
        "task_id": result.get("task_id"),
        "parent_task_id": result.get("agent", {}).get("parent_task_id"),
        "agent_id": result.get("agent", {}).get("agent_id"),
        "role": result.get("agent", {}).get("role"),
        "task_summary": str(result.get("task", ""))[:500],
        "status": "verified",
        "atomic": bool(result.get("transaction", {}).get("atomic")),
        "operation_count": changeset.get("operation_count", result.get("execution", {}).get("operation_count", 0)),
        "operations": changeset.get("operations", []),
        "object_count_before": result.get("scene_before", {}).get("object_count"),
        "object_count_after": result.get("scene_after", {}).get("object_count"),
        "handoff_status": handoff.get("status") if isinstance(handoff, dict) else None,
        "next_role": handoff.get("next_role") if isinstance(handoff, dict) else None,
        "unresolved_issues": handoff.get("unresolved_issues", [])[:20] if isinstance(handoff, dict) else [],
        "artifact_refs": [item.get("ref") for item in handoff.get("artifacts", []) if isinstance(item, dict) and item.get("ref")] if isinstance(handoff, dict) else [],
        "verification_passed": bool(result.get("verification", {}).get("passed")),
    }
    if scene_report is not None:
        event["scene_fingerprint"] = _scene_fingerprint(scene_report)
    history.append(event)
    history = history[-HISTORY_LIMIT:]
    metadata["updated_at"] = _now()
    metadata["last_task_id"] = result.get("task_id")
    metadata["task_count"] = int(metadata.get("task_count", 0)) + 1
    scene["ai_project_manifest_json"] = json.dumps(metadata, ensure_ascii=False, allow_nan=False)
    scene["ai_project_history_json"] = json.dumps(history, ensure_ascii=False, allow_nan=False)
    scene["ai_project_last_event_json"] = json.dumps(event, ensure_ascii=False, allow_nan=False)
    return event


def build_project_memory_report(scene=None, limit=DEFAULT_CONTEXT_LIMIT):
    """Return a bounded, portable project manifest and newest-first history."""
    if scene is None:
        import bpy
        scene = bpy.context.scene
    if not isinstance(limit, int) or limit < 1 or limit > HISTORY_LIMIT:
        raise ValueError("limit must be an integer from 1 to %d" % HISTORY_LIMIT)
    metadata = ensure_project_memory(scene)
    history = _read_json_property(scene, "ai_project_history_json", [])
    if not isinstance(history, list):
        history = []
    return {
        "schema_version": MEMORY_SCHEMA_VERSION,
        "kind": "blender_ai_project_memory",
        "project": metadata,
        "history_count": len(history),
        "history": list(reversed(history[-limit:])),
        "storage": "embedded_blend_scene_properties",
        "persistence_note": "Memory is persisted when the .blend project is saved.",
    }


def build_agent_context(scene=None, limit=DEFAULT_CONTEXT_LIMIT):
    """Small handoff context for a newly started agent."""
    memory = build_project_memory_report(scene=scene, limit=limit)
    return {
        "schema_version": MEMORY_SCHEMA_VERSION,
        "kind": "blender_ai_agent_context",
        "project": memory["project"],
        "recent_history": memory["history"],
        "history_count": memory["history_count"],
        "next_step_hint": (
            "Inspect the current Blender scene before editing; use recent history "
            "as provenance, not as a substitute for live scene inspection."
        ),
        "storage": memory["storage"],
        "persistence_note": memory["persistence_note"],
    }
