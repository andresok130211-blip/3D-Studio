"""Tests for camera projection of Blender mesh faces."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from visual_mesh_projection import project_mesh_faces


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    bpy.ops.object.camera_add(location=(4, -6, 4))
    camera = bpy.context.object
    camera.rotation_euler = (1.1, 0.0, 0.55)
    bpy.context.scene.camera = camera
    report = project_mesh_faces(obj.name, camera.name)
    assert report["total_faces"] == 6, report
    assert report["returned_faces"] == 6, report
    assert report["camera"] == camera.name, report
    assert all(len(face["vertices_uv_depth"]) == 4 for face in report["faces"]), report
    assert all(len(face["projected_bounds_uv"]) == 4 for face in report["faces"]), report
    limited = project_mesh_faces(obj.name, camera.name, max_faces=2)
    assert limited["returned_faces"] == 2 and limited["truncated"], limited
    print("VISUAL MESH PROJECTION VALIDATION PASSED")


if __name__ == "__main__":
    main()
