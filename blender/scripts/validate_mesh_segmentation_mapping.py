"""Tests for 2D segmentation contour to Blender mesh mapping."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_segmentation_mapping import map_segmentation_polygon


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    bpy.ops.object.camera_add(location=(4, -6, 4))
    camera = bpy.context.object
    camera.rotation_euler = (1.1, 0.0, 0.55)
    bpy.context.scene.camera = camera
    # The full image contour must include all projected face portions in frame.
    result = map_segmentation_polygon(
        obj.name, [[0, 0], [1, 0], [1, 1], [0, 1]],
        camera_reference=camera.name, min_overlap=0.01, sample_grid=8)
    assert result["matched_face_count"] > 0, result
    assert all(0 <= face["mask_coverage"] <= 1 for face in result["faces"]), result
    assert all(isinstance(face["face_index"], int) for face in result["faces"]), result
    assert result["mesh_fingerprint"], result
    visible = map_segmentation_polygon(
        obj.name, [[0, 0], [1, 0], [1, 1], [0, 1]],
        camera_reference=camera.name, min_overlap=0.01,
        sample_grid=6, visible_only=True)
    assert all(face["visible_from_camera"] for face in visible["faces"]), visible
    for bad in ([[0, 0], [1, 1]], [[-0.1, 0], [1, 0], [1, 1]]):
        try:
            map_segmentation_polygon(obj.name, bad, camera_reference=camera.name)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid segmentation contour was accepted")
    print("AI SEGMENTATION TO MESH MAPPING VALIDATION PASSED")


if __name__ == "__main__":
    main()
