"""Validation for segmentation-grounded visual edit task planning."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from visual_edit_planner import build_visual_edit_plan
from scene_api import apply_operations
from mesh_geometry_inspection import mesh_data_fingerprint
from mesh_segmentation_mapping import map_segmentation_polygon
from ai_task_runner import run_ai_task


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

    # A stale mapping must be rejected before a new material is created.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    cube = bpy.context.object
    fresh = mesh_data_fingerprint(cube)
    apply_operations({"operations": [{
        "op": "assign_material_faces", "object": cube.name,
        "name": "Fresh Snapshot Material", "faces": [0],
        "expected_mesh_fingerprint": fresh,
    }]})
    assert cube.data.materials.get("Fresh Snapshot Material") is not None
    stale = mesh_data_fingerprint(cube)
    cube.data.vertices[0].co.x += 0.25
    try:
        apply_operations({"operations": [{
            "op": "assign_material_faces", "object": cube.name,
            "name": "Must Not Be Created", "faces": [0],
            "expected_mesh_fingerprint": stale,
        }]})
    except ValueError as exc:
        assert "stale" in str(exc).lower(), str(exc)
    else:
        raise AssertionError("Stale face-material assignment was accepted")
    assert cube.data.materials.get("Must Not Be Created") is None

    # End-to-end: camera mask -> mapped base faces -> planned task -> verified Blender edit.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    target = bpy.context.object
    bpy.ops.object.camera_add(location=(4, -6, 4))
    camera = bpy.context.object
    camera.rotation_euler = (1.1, 0.0, 0.55)
    bpy.context.scene.camera = camera
    bpy.context.view_layer.update()
    mapping_report = map_segmentation_polygon(
        target.name, [[0, 0], [1, 0], [1, 1], [0, 1]],
        camera_reference=camera.name, min_overlap=0.01, sample_grid=8)
    assert mapping_report["matched_face_count"] > 0, mapping_report
    generated = build_visual_edit_plan(
        mapping_report,
        {"op": "assign_material_faces", "name": "Mapped AI Surface",
         "color": [0.15, 0.35, 0.65, 1.0]},
        min_coverage=0.01)
    execution_result = run_ai_task(generated["task"])
    assert execution_result["status"] == "verified", execution_result
    assert target.data.materials.get("Mapped AI Surface") is not None
    assert execution_result["handoff_packet"]["next_role"] == "builder"

    print("AI VISUAL EDIT PLANNER VALIDATION PASSED")


if __name__ == "__main__":
    main()
