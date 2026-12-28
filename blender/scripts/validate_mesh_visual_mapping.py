"""Tests for camera-space visual grounding."""
import os
import sys
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_visual_mapping import raycast_screen_points, project_mesh_face_centers


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    obj.name = "Grounding Cube"
    bpy.ops.object.camera_add(location=(0, -6, 0))
    camera = bpy.context.object
    camera.name = "Grounding Camera"
    camera.rotation_euler = (Vector((0, 0, 0)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = camera

    projected = project_mesh_face_centers(obj.name, camera.name)
    visible = [face for face in projected["faces"] if face["in_frame"]]
    assert visible, projected
    assert projected["occlusion_test"], projected
    assert any(face["visible_from_camera"] for face in visible), projected
    center = raycast_screen_points([{"x": 0.5, "y": 0.5, "id": "center"}], camera.name)
    assert center["results"][0]["hit"], center
    assert center["results"][0]["object"] == obj.name, center
    assert isinstance(center["results"][0]["face_index"], int), center
    assert center["results"][0]["mesh_fingerprint"], center
    miss = raycast_screen_points([{"x": 0.01, "y": 0.01}], camera.name)
    assert not miss["results"][0]["hit"], miss
    print("CAMERA VISUAL GROUNDING VALIDATION PASSED")


if __name__ == "__main__":
    main()
