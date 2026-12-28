"""Validation for segmentation-grounded visual edit task planning."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from visual_edit_planner import build_visual_edit_plan


def _reject(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("Invalid visual edit plan input was accepted")


def main():
    mapping = {
        "kind": "blender_segmentation_mesh_mapping",
        "object": {"name": "Cube", "ai_object_id": "cube-id"},
        "mesh_fingerprint": "a" * 64,
        "truncated": False,
        "faces": [
            {"face_index": 4, "mask_coverage": 0.9},
            {"face_index": 2, "mask_coverage": 0.4},
            {"face_index": 4, "mask_coverage": 0.8},
            {"face_index": 1, "mask_coverage": 0.1},
        ],
    }
    plan = build_visual_edit_plan(
        mapping, {"op": "assign_material_faces", "name": "AI Accent",
                  "color": [0.2, 0.4, 0.8, 1.0]},
        min_coverage=0.3)
    task = plan["task"]
    operation = task["operations"]["operations"][0]
    assert plan["kind"] == "blender_visual_edit_plan"
    assert plan["status"] == "planned"
    assert plan["execution"]["performed"] is False
    assert operation["faces"] == [2, 4]
    assert operation["expected_mesh_fingerprint"] == mapping["mesh_fingerprint"]
    assert operation["object"] == "Cube"
    assert task["role"] == "planner"
    assert task["handoff"]["next_role"] == "builder"

    inset = build_visual_edit_plan(
        mapping, {"op": "mesh_edit", "action": "inset_faces", "amount": 0.05})
    inset_op = inset["task"]["operations"]["operations"][0]
    assert inset_op["indices"] == [1, 2, 4]
    assert inset_op["expected_mesh_fingerprint"] == mapping["mesh_fingerprint"]

    extrude = build_visual_edit_plan(
        mapping, {"op": "mesh_edit", "action": "extrude_faces", "offset": [0, 0, 0.2]})
    assert extrude["task"]["operations"]["operations"][0]["action"] == "extrude_faces"

    truncated = dict(mapping, truncated=True)
    _reject(lambda: build_visual_edit_plan(
        truncated, {"op": "assign_material_faces", "name": "M"}))
    allowed = build_visual_edit_plan(
        truncated, {"op": "assign_material_faces", "name": "M"},
        allow_truncated=True)
    assert allowed["selection"]["source_mapping_truncated"] is True

    _reject(lambda: build_visual_edit_plan(mapping, {"op": "delete"}))
    _reject(lambda: build_visual_edit_plan(
        mapping, {"op": "mesh_edit", "action": "dissolve_vertices"}))
    _reject(lambda: build_visual_edit_plan(
        mapping, {"op": "assign_material_faces", "name": "M", "unexpected": 1}))
    _reject(lambda: build_visual_edit_plan(
        mapping, {"op": "assign_material_faces", "name": "M"}, min_coverage=1.1))
    _reject(lambda: build_visual_edit_plan(
        dict(mapping, mesh_fingerprint="bad"),
        {"op": "assign_material_faces", "name": "M"}))
    _reject(lambda: build_visual_edit_plan(
        dict(mapping, faces=[]), {"op": "assign_material_faces", "name": "M"}))

    print("AI VISUAL EDIT PLANNER VALIDATION PASSED")


if __name__ == "__main__":
    main()
