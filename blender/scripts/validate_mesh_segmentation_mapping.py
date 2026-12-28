"""Tests for 2D segmentation contour to Blender mesh mapping."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_segmentation_mapping import map_segmentation_polygon


def _must_reject(call, description):
    try:
        call()
    except ValueError:
        return
    raise AssertionError(description)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    bpy.ops.object.camera_add(location=(4, -6, 4))
    camera = bpy.context.object
    camera.rotation_euler = (1.1, 0.0, 0.55)
    bpy.context.scene.camera = camera
    bpy.context.view_layer.update()

    full_mask = [[0, 0], [1, 0], [1, 1], [0, 1]]
    result = map_segmentation_polygon(
        obj.name, full_mask, camera_reference=camera.name,
        min_overlap=0.01, sample_grid=8)
    assert result["matched_face_count"] > 0, result
    assert result["total_faces"] == 6, result
    assert all(0 <= face["mask_coverage"] <= 1 for face in result["faces"]), result
    assert all(isinstance(face["face_index"], int) for face in result["faces"]), result
    assert result["mesh_fingerprint"], result
    assert result["coordinate_convention"] == "normalized_image_top_left_origin"

    strict = map_segmentation_polygon(
        obj.name, full_mask, camera_reference=camera.name,
        min_overlap=1.0, sample_grid=8)
    assert strict["matched_face_count"] > 0, strict
    assert all(face["mask_coverage"] == 1.0 for face in strict["faces"]), strict

    limited = map_segmentation_polygon(
        obj.name, full_mask, camera_reference=camera.name,
        min_overlap=0.01, sample_grid=4, max_faces=1)
    assert limited["truncated"] is True, limited
    assert limited["parameters"]["max_faces"] == 1

    visible = map_segmentation_polygon(
        obj.name, full_mask, camera_reference=camera.name,
        min_overlap=0.01, sample_grid=6, visible_only=True)
    assert all(face["visible_from_camera"] is True for face in visible["faces"]), visible

    invalid_contours = (
        [[0, 0], [1, 1]],
        [[-0.1, 0], [1, 0], [1, 1]],
        [[0, 0], [float("nan"), 0], [1, 1]],
    )
    for contour in invalid_contours:
        _must_reject(
            lambda contour=contour: map_segmentation_polygon(
                obj.name, contour, camera_reference=camera.name),
            "Invalid segmentation contour was accepted")

    _must_reject(
        lambda: map_segmentation_polygon(
            obj.name, full_mask, camera_reference=camera.name, min_overlap=1.1),
        "Out-of-range overlap threshold was accepted")
    _must_reject(
        lambda: map_segmentation_polygon(
            obj.name, full_mask, camera_reference=camera.name, sample_grid=1),
        "Out-of-range sample grid was accepted")
    _must_reject(
        lambda: map_segmentation_polygon(
            obj.name, full_mask, camera_reference=camera.name, max_faces=0),
        "Out-of-range face limit was accepted")

    print("AI SEGMENTATION TO MESH MAPPING VALIDATION PASSED")


if __name__ == "__main__":
    main()
