"""Headless integration checks for the general-purpose native Blender scene API."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scene_api import apply_operations


def main():
    bpy.ops.wm.read_factory_settings(use_empty=False)
    result = apply_operations({
        "operations": [
            {"op": "clear_scene"},
            {"op": "add_mesh", "name": "Custom Pyramid", "vertices": [[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0],[0,0,2]], "faces": [[0,1,2,3],[0,1,4],[1,2,4],[2,3,4],[3,0,4]]},
            {"op": "set_mesh_vertices", "object": "Custom Pyramid", "vertices": [{"index": 4, "co": [0,0,2.5]}]},
            {"op": "add_curve", "name": "Guide Curve", "points": [[0,0,0],[1,1,1],[2,0,1]], "bevel_depth": 0.04},
            {"op": "add_primitive", "primitive": "CUBE", "name": "Test Cube", "location": [0, 0, 0]},
            {"op": "add_primitive", "primitive": "CUBE", "name": "Topology Test", "location": [5, 0, 0]},
            {"op": "mesh_edit", "object": "Topology Test", "action": "inset_faces", "indices": [0], "amount": 0.1},
            {"op": "transform", "object": "Test Cube", "location": [1, 2, 3], "rotation_deg": [0, 0, 45], "scale": [2, 1, 1]},
            {"op": "duplicate", "object": "Test Cube", "new_name": "Cube Copy", "offset": [3, 0, 0]},
            {"op": "add_primitive", "primitive": "UV_SPHERE", "name": "Test Sphere", "location": [0, 0, 2]},
            {"op": "rename", "object": "Test Sphere", "new_name": "Renamed Sphere"},
            {"op": "set_visibility", "object": "Renamed Sphere", "visible": False},
            {"op": "set_dimensions", "object": "Test Cube", "dimensions": [4, 2, 2]},
            {"op": "set_parent", "object": "Cube Copy", "parent": "Test Cube"},
            {"op": "add_modifier", "object": "Test Cube", "modifier": "BEVEL", "name": "Edge bevel", "settings": {"width": 0.05, "segments": 2}},
            {"op": "apply_modifier", "object": "Test Cube", "name": "Edge bevel"},
            {"op": "set_material", "object": "Test Cube", "name": "Test Alloy", "color": [0.2, 0.4, 0.8, 1], "metallic": 0.7, "roughness": 0.25},
            {"op": "assign_material_faces", "object": "Test Cube", "name": "Accent Red", "color": [0.8, 0.05, 0.03, 1], "faces": [0]},
            {"op": "uv_smart_project", "object": "Test Cube"},
            {"op": "shade_smooth", "object": "Renamed Sphere"},
            {"op": "set_origin", "object": "Test Cube", "mode": "ORIGIN_GEOMETRY"},
            {"op": "create_collection", "name": "Architecture"},
            {"op": "move_to_collection", "object": "Test Cube", "collection": "Architecture"},
            {"op": "add_text", "name": "Scene Label", "text": "Editable Blender Scene", "location": [0, -2, 0], "size": 0.5, "extrude": 0.01},
            {"op": "add_light", "type": "AREA", "name": "Test Area Light", "location": [4, -4, 6], "energy": 1200, "size": 5},
            {"op": "add_camera", "name": "Test Camera", "location": [7, -7, 5], "target": [0, 0, 0]},
            {"op": "keyframe", "object": "Test Cube", "frame": 1, "location": [1, 2, 3]},
            {"op": "keyframe", "object": "Test Cube", "frame": 24, "location": [2, 2, 3], "rotation_deg": [0, 0, 90]},
            {"op": "set_units", "system": "METRIC", "scale_length": 1.0},
            {"op": "set_render", "engine": "BLENDER_EEVEE", "resolution_x": 640, "resolution_y": 480, "percentage": 50, "samples": 16},
            {"op": "assign_ai_ids"}
        ]
    })
    assert len(result) == 31, len(result)
    assert bpy.data.objects.get("Custom Pyramid") is not None
    assert len(bpy.data.objects["Custom Pyramid"].data.vertices) == 5
    assert bpy.data.objects["Custom Pyramid"].data.vertices[4].co.z == 2.5
    assert bpy.data.objects.get("Guide Curve") is not None
    assert len(bpy.data.objects["Topology Test"].data.polygons) > 6
    assert bpy.data.objects.get("Test Cube") is not None
    assert bpy.data.objects.get("Cube Copy") is not None
    assert bpy.data.objects.get("Renamed Sphere") is not None
    assert bpy.data.objects["Renamed Sphere"].hide_viewport
    assert bpy.data.objects["Cube Copy"].parent == bpy.data.objects["Test Cube"]
    assert len(bpy.data.objects["Test Cube"].data.materials) >= 2
    assert bpy.data.objects.get("Test Sphere") is None
    assert bpy.data.objects.get("Scene Label") is not None
    assert bpy.data.objects["Test Cube"].animation_data is not None
    assert len(bpy.data.objects["Test Cube"].data.uv_layers) > 0
    assert bpy.data.collections.get("Architecture") is not None
    assert bpy.data.objects["Test Cube"].users_collection[0].name == "Architecture"
    assert bpy.context.scene.camera is not None
    assert all(isinstance(obj.get("_ai_object_id"), str) and obj.get("_ai_object_id") for obj in bpy.context.scene.objects)
    assert len({obj["_ai_object_id"] for obj in bpy.context.scene.objects}) == len(bpy.context.scene.objects)
    assert bpy.context.scene.frame_end >= 24
    print("NATIVE BLENDER API VALIDATION PASSED:", len(result), "operations")


if __name__ == "__main__":
    main()
