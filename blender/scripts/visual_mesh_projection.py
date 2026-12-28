"""Project Blender base-mesh faces into normalized camera image coordinates."""
import math
import os
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_geometry_inspection import _resolve_object, mesh_data_fingerprint

SEMANTIC_ATTRIBUTE = "ai_semantic_part_index"


def project_mesh_faces(object_reference, camera_reference=None, max_faces=5000,
                       include_vertices=True):
    """Return camera-space face projections for AI visual-to-mesh grounding.

    Coordinates are normalized to the render frame: x/y in [0,1] when in frame,
    origin at bottom-left. This is projection, not an occlusion/visibility test.
    """
    obj = _resolve_object(object_reference)
    if obj.type != "MESH":
        raise ValueError("Mesh projection requires a MESH object")
    camera = _resolve_object(camera_reference) if camera_reference else bpy.context.scene.camera
    if camera is None or camera.type != "CAMERA":
        raise ValueError("A valid camera is required")
    if isinstance(max_faces, bool) or not isinstance(max_faces, int) or not 1 <= max_faces <= 20000:
        raise ValueError("max_faces must be an integer between 1 and 20000")

    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    bpy.context.view_layer.update()
    mesh = obj.data
    semantic = mesh.attributes.get(SEMANTIC_ATTRIBUTE)
    registry = {}
    try:
        import json
        registry = {entry.get("index"): entry for entry in json.loads(obj.get("ai_semantic_parts_json", "[]"))
                    if isinstance(entry, dict)}
    except (TypeError, ValueError):
        registry = {}

    records = []
    for polygon in mesh.polygons[:max_faces]:
        world_points = [obj.matrix_world @ mesh.vertices[index].co for index in polygon.vertices]
        projected = [world_to_camera_view(scene, camera, point) for point in world_points]
        center_world = obj.matrix_world @ polygon.center
        center = world_to_camera_view(scene, camera, center_world)
        coordinates = [[round(float(point.x), 7), round(float(point.y), 7),
                        round(float(point.z), 7)] for point in projected]
        min_x = min(point[0] for point in coordinates)
        max_x = max(point[0] for point in coordinates)
        min_y = min(point[1] for point in coordinates)
        max_y = max(point[1] for point in coordinates)
        in_front = all(point[2] > 0 for point in coordinates)
        intersects_frame = (in_front and max_x >= 0 and min_x <= 1
                            and max_y >= 0 and min_y <= 1)
        record = {
            "face_index": int(polygon.index),
            "center_uv_depth": [round(float(center.x), 7), round(float(center.y), 7),
                                round(float(center.z), 7)],
            "projected_bounds_uv": [round(min_x, 7), round(min_y, 7),
                                    round(max_x, 7), round(max_y, 7)],
            "in_front_of_camera": in_front,
            "intersects_image_frame": intersects_frame,
            "normal_world": [round(float(value), 7) for value in
                             (obj.matrix_world.to_3x3() @ polygon.normal).normalized()],
            "material_index": int(polygon.material_index),
        }
        if include_vertices:
            record["vertices_uv_depth"] = coordinates
        if semantic and semantic.domain == "FACE" and semantic.data_type == "INT":
            part_index = semantic.data[polygon.index].value
            record["semantic_part"] = registry.get(part_index)
        records.append(record)

    return {
        "schema_version": "1.0",
        "kind": "blender_mesh_camera_projection",
        "object": {"name": obj.name, "ai_object_id": obj.get("_ai_object_id")},
        "camera": camera.name,
        "render": {"resolution_x": scene.render.resolution_x,
                   "resolution_y": scene.render.resolution_y,
                   "resolution_percentage": scene.render.resolution_percentage},
        "coordinate_convention": "normalized camera frame; origin bottom-left; depth positive in front",
        "mesh_fingerprint": mesh_data_fingerprint(obj),
        "total_faces": len(mesh.polygons),
        "returned_faces": len(records),
        "truncated": len(mesh.polygons) > len(records),
        "occlusion_test": False,
        "faces": records,
        "note": "Projection supplies geometric candidates for AI image grounding; it does not determine pixel visibility or resolve occlusion.",
    }
