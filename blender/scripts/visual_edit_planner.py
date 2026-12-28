"""Build a validated Blender task plan from an AI segmentation mapping report.

This is a planner adapter, not an LLM or an executor. It converts face indices
from a fresh segmentation report into a normal AI task envelope.
"""
import math
import uuid

SUPPORTED_EDITS = {
    "assign_material_faces": {"name", "color", "metallic", "roughness"},
    "mesh_edit": {
        "action", "amount", "segments", "profile", "depth", "offset",
        "use_even_offset",
    },
}
SUPPORTED_MESH_ACTIONS = {"inset_faces", "extrude_faces"}


def build_visual_edit_plan(mapping_report, edit_spec, min_coverage=0.0,
                           allow_truncated=False, atomic=False,
                           task_description="Apply an edit to a visually selected mesh region"):
    """Return a task envelope and audit metadata without changing the Blender scene."""
    if not isinstance(mapping_report, dict) or mapping_report.get("kind") != "blender_segmentation_mesh_mapping":
        raise ValueError("mapping_report must be a Blender segmentation mapping report")
    if not isinstance(allow_truncated, bool) or not isinstance(atomic, bool):
        raise ValueError("allow_truncated and atomic must be boolean values")
    if not isinstance(edit_spec, dict):
        raise ValueError("edit_spec must be an object")
    obj = mapping_report.get("object")
    if not isinstance(obj, dict) or not isinstance(obj.get("name"), str) or not obj["name"]:
        raise ValueError("mapping report is missing its target object name")
    fingerprint = mapping_report.get("mesh_fingerprint")
    if not isinstance(fingerprint, str) or len(fingerprint) != 64 or any(c not in "0123456789abcdef" for c in fingerprint.lower()):
        raise ValueError("mapping report is missing a valid mesh SHA-256 fingerprint")
    if mapping_report.get("truncated") and not allow_truncated:
        raise ValueError("Segmentation report is truncated; obtain a complete mapping or explicitly allow truncation")
    if isinstance(min_coverage, bool) or not isinstance(min_coverage, (int, float)):
        raise ValueError("min_coverage must be a number between 0 and 1")
    min_coverage = float(min_coverage)
    if not math.isfinite(min_coverage) or not 0 <= min_coverage <= 1:
        raise ValueError("min_coverage must be between 0 and 1")

    records = mapping_report.get("faces")
    if not isinstance(records, list) or not records:
        raise ValueError("Segmentation mapping contains no selected faces")
    selected = []
    seen = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Each mapped face record must be an object")
        index = record.get("face_index")
        coverage = record.get("mask_coverage")
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            raise ValueError("Mapped face indices must be non-negative integers")
        if isinstance(coverage, bool) or not isinstance(coverage, (int, float)) or not math.isfinite(float(coverage)) or not 0 <= coverage <= 1:
            raise ValueError("Mapped face coverage must be finite and between 0 and 1")
        if float(coverage) >= min_coverage and index not in seen:
            selected.append(index)
            seen.add(index)
    if not selected:
        raise ValueError("No faces meet min_coverage")
    if len(selected) > 10000:
        raise ValueError("Selected face count exceeds the task safety limit")
    selected.sort()

    operation_name = edit_spec.get("op")
    if operation_name not in SUPPORTED_EDITS:
        raise ValueError("Only assign_material_faces and mesh_edit are supported by the visual planner")
    allowed = SUPPORTED_EDITS[operation_name]
    extra = set(edit_spec) - ({"op"} | allowed)
    if extra:
        raise ValueError("Unsupported edit parameters: " + ", ".join(sorted(extra)))

    operation = {"op": operation_name, "object": obj["name"]}
    if operation_name == "assign_material_faces":
        if not isinstance(edit_spec.get("name"), str) or not edit_spec["name"].strip():
            raise ValueError("assign_material_faces requires a non-empty material name")
        operation.update(edit_spec)
        operation["faces"] = selected
        operation["expected_mesh_fingerprint"] = fingerprint
    else:
        action = edit_spec.get("action")
        if action not in SUPPORTED_MESH_ACTIONS:
            raise ValueError("Visual planner supports inset_faces and extrude_faces mesh edits")
        operation.update(edit_spec)
        operation["indices"] = selected
        operation["expected_mesh_fingerprint"] = fingerprint

    if not isinstance(task_description, str) or not task_description.strip() or len(task_description) > 4000:
        raise ValueError("task_description must be a non-empty string up to 4000 characters")
    task_id = "visual-edit-" + uuid.uuid4().hex
    task = {
        "schema_version": "1.0",
        "task_id": task_id,
        "task": task_description,
        "atomic": bool(atomic),
        "operations": {"operations": [operation]},
        "acceptance": {},
        "agent_id": "visual-edit-planner",
        "role": "planner",
        "handoff": {
            "status": "ready",
            "summary": "A segmentation-grounded edit task is prepared; verify the live mesh fingerprint before execution.",
            "next_role": "builder",
            "findings": [
                "Target object and face indices came from a Blender segmentation mapping report.",
                "The operation carries the mapping fingerprint as a stale-snapshot guard.",
                "The plan was generated without modifying the Blender scene."
            ],
            "unresolved_issues": [],
            "recommended_actions": [
                "Inspect the live scene and confirm the target object still has the expected mesh fingerprint.",
                "Review the selected face region and operation parameters before execution.",
                "Run the task through ai_task_runner; use atomic mode only when the project is already saved."
            ]
        }
    }
    return {
        "schema_version": "1.0",
        "kind": "blender_visual_edit_plan",
        "status": "planned",
        "task": task,
        "selection": {
            "object": obj["name"],
            "ai_object_id": obj.get("ai_object_id"),
            "mesh_fingerprint": fingerprint,
            "selected_face_indices": selected,
            "selected_face_count": len(selected),
            "min_coverage": min_coverage,
            "source_mapping_truncated": bool(mapping_report.get("truncated")),
        },
        "execution": {"performed": False, "requires_builder_review": True},
    }
