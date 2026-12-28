"""Camera-space visual grounding between image points and Blender mesh faces."""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_geometry_inspection import _resolve_object, mesh_data_fingerprint


def _camera_frame_point(camera, x, y, scene):
    frame = camera.data.view_frame(scene=scene)
    if len(frame) != 4:
        raise ValueError("Camera view frame is unavailable")
    # Blender view_frame order: bottom-left, bottom-right, top-right, top-left.
    bottom = frame[0].lerp(frame[1], x)
    top = frame[3].lerp(frame[2], x)
    return bottom.lerp(top, 1.0 - y)


def _ray_from_screen(camera, x, y, scene):
    point = _camera_frame_point(camera, x, y, scene)
    matrix = camera.matrix_world
    if camera.data.type == "ORTHO":
        origin = matrix @ point
        direction = matrix.to_3x3() @ Vector((0.0, 0.0, -1.0))
    else:
        origin = matrix.translation.copy()
        direction = (matrix.to_3x3() @ point).normalized()
    return origin, direction.normalized()


def raycast_screen_points(points, camera_reference=None, object_reference=None,
                          max_distance=100000.0):
    """Map normalized top-left-origin image points (0..1) to exact scene hits."""
    scene = bpy.context.scene
    camera = _resolve_object(camera_reference) if camera_reference else scene.camera
    if camera is None or camera.type != "CAMERA":
        raise ValueError("A valid camera is required")
    if not isinstance(points, list) or not points:
        raise ValueError("points must be a non-empty array")
    if len(points) > 500:
        raise ValueError("At most 500 screen points are allowed")
    if isinstance(max_distance, bool) or not isinstance(max_distance, (int, float)):
        raise ValueError("max_distance must be a finite positive number")
    max_distance = float(max_distance)
    if not math.isfinite(max_distance) or max_distance <= 0:
        raise ValueError("max_distance must be a finite positive number")
    target = _resolve_object(object_reference) if object_reference else None
    if target is not None and target.type != "MESH":
        raise ValueError("object filter must reference a MESH object")

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    results = []
    for index, point in enumerate(points):
        if not isinstance(point, dict) or set(point) - {"x", "y", "id"}:
            raise ValueError("Each point must contain only x, y, and optional id")
        x, y = point.get("x"), point.get("y")
        if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            raise ValueError("screen point x and y must be numbers")
        x, y = float(x), float(y)
        if not math.isfinite(x) or not math.isfinite(y) or not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError("screen coordinates must be finite and between 0 and 1")
        origin, direction = _ray_from_screen(camera, x, y, scene)
        hit, location, normal, face_index, hit_object, matrix = scene.ray_cast(
            depsgraph, origin, direction, distance=max_distance)
        if not hit or (target is not None and hit_object != target):
            results.append({"point_id": point.get("id", index), "x": x, "y": y, "hit": False})
            continue
        evaluated = hit_object.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            polygon = mesh.polygons[face_index] if 0 <= face_index < len(mesh.polygons) else None
            local_location = evaluated.matrix_world.inverted() @ location
            local_normal = (evaluated.matrix_world.inverted().to_3x3().transposed() @ normal).normalized()
            item = {
                "point_id": point.get("id", index),
                "x": x, "y": y, "hit": True,
                "object": hit_object.name,
                "ai_object_id": hit_object.get("_ai_object_id"),
                "object_type": hit_object.type,
                "face_index": int(face_index),
                "world_location": [round(float(v), 6) for v in location],
                "world_normal": [round(float(v), 6) for v in normal],
                "local_location": [round(float(v), 6) for v in local_location],
                "local_normal": [round(float(v), 6) for v in local_normal],
                "distance": round(float((location - origin).length), 6),
                "material_index": int(polygon.material_index) if polygon else None,
            }
            if hit_object.type == "MESH":
                item["mesh_fingerprint"] = mesh_data_fingerprint(hit_object)
            results.append(item)
        finally:
            evaluated.to_mesh_clear()

    return {
        "schema_version": "1.0",
        "kind": "blender_visual_grounding",
        "camera": camera.name,
        "coordinate_convention": "normalized_image_top_left_origin",
        "results": results,
        "note": "Ray hits use evaluated scene geometry; face indices refer to the evaluated mesh and may differ from base-mesh indices when modifiers change topology. Use mesh inspection before base-mesh edits.",
    }


def project_mesh_face_centers(object_reference, camera_reference=None, max_faces=5000, test_occlusion=True):
    """Project base-mesh face centers into normalized camera image coordinates."""
    obj = _resolve_object(object_reference)
    if obj.type != "MESH":
        raise ValueError("Face projection requires a MESH object")
    camera = _resolve_object(camera_reference) if camera_reference else bpy.context.scene.camera
    if camera is None or camera.type != "CAMERA":
        raise ValueError("A valid camera is required")
    limit = int(max_faces)
    if limit < 1 or limit > 10000:
        raise ValueError("max_faces must be between 1 and 10000")
    from bpy_extras.object_utils import world_to_camera_view
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    faces = []
    for polygon in list(obj.data.polygons)[:limit]:
        world_center = obj.matrix_world @ polygon.center
        co = world_to_camera_view(scene, camera, world_center)
        record = {
            "face_index": int(polygon.index),
            "image_x": round(float(co.x), 6),
            "image_y": round(float(1.0 - co.y), 6),
            "depth": round(float(co.z), 6),
            "normal_world": [round(float(v), 6) for v in (obj.matrix_world.to_3x3() @ polygon.normal).normalized()],
            "in_frame": bool(0.0 <= co.x <= 1.0 and 0.0 <= co.y <= 1.0 and co.z > 0.0),
        }
        if test_occlusion and record["in_frame"]:
            origin = camera.matrix_world.translation.copy()
            direction = (world_center - origin).normalized()
            distance = (world_center - origin).length
            hit, hit_location, hit_normal, hit_index, hit_object, hit_matrix = scene.ray_cast(
                depsgraph, origin, direction, distance=distance + 1e-4)
            hit_original = getattr(hit_object, "original", hit_object) if hit_object else None
            record["visible_from_camera"] = bool(
                hit and hit_original == obj and int(hit_index) == int(polygon.index))
            record["occlusion_hit"] = ({
                "object": hit_object.name,
                "face_index": int(hit_index),
                "distance": round(float((hit_location - origin).length), 6),
            } if hit else None)
        else:
            record["visible_from_camera"] = None
            record["occlusion_hit"] = None
        faces.append(record)
    return {
        "schema_version": "1.0",
        "kind": "blender_mesh_face_projection",
        "object": {"name": obj.name, "ai_object_id": obj.get("_ai_object_id")},
        "camera": camera.name,
        "mesh_fingerprint": mesh_data_fingerprint(obj),
        "coordinate_convention": "normalized_image_top_left_origin",
        "faces": faces,
        "truncated": len(obj.data.polygons) > limit,
        "occlusion_test": bool(test_occlusion),
        "note": "Visibility is estimated by a camera-to-face-center ray cast; this center-sample test can miss partial occlusion across a face.",
    }
