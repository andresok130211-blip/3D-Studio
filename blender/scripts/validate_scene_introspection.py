"""Smoke tests for the AI-readable, read-only Blender scene report."""
import json
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scene_introspection import build_scene_report
from scene_api import _object


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(size=2, location=(1, 2, 3))
    cube = bpy.context.object
    cube.name = "AI Test Cube"
    cube["_ai_object_id"] = "test-cube-stable-id"
    bpy.ops.object.camera_add(location=(5, -5, 4))
    bpy.context.scene.camera = bpy.context.object
    bpy.ops.object.light_add(type="AREA", location=(3, -3, 5))
    report = build_scene_report()
    assert report["report_kind"] == "blender_scene_snapshot"
    assert report["scene"]["object_count"] == 3
    assert report["scene"]["active_camera"] == bpy.context.scene.camera.name
    cube_report = next(item for item in report["objects"] if item["name"] == "AI Test Cube")
    assert cube_report["id"] == "test-cube-stable-id"
    assert _object("test-cube-stable-id") == cube
    assert cube_report["id_source"] == "persistent_uuid"
    assert cube_report["mesh"]["vertices"] == 8
    assert cube_report["mesh"]["faces"] == 6
    assert cube_report["bounds_world"]["min"] == [0.0, 1.0, 2.0]
    assert cube_report["bounds_world"]["max"] == [2.0, 3.0, 4.0]
    assert not any(item["code"] == "MISSING_CAMERA" for item in report["diagnostics"])
    assert json.loads(json.dumps(report))["schema_version"] == "1.0"
    # Inspection must not change the scene.
    assert len(bpy.context.scene.objects) == 3
    print("AI SCENE INTROSPECTION VALIDATION PASSED")


if __name__ == "__main__":
    main()
