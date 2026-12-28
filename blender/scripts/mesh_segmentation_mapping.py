"""Map an AI-provided 2D segmentation contour to real Blender base-mesh faces."""
import math
import os
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_geometry_inspection import _resolve_object, mesh_data_fingerprint


def _point_in_polygon(x, y, polygon):
    inside = False
    previous = polygon[-1]
    for current in polygon:
        x1, y1 = previous
        x2, y2 = current
        if ((y1 > y) != (y2 > y)):
            crossing = (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-30) + x1
            if x < crossing:
                inside = not inside
        previous = current
    return inside


def _validate_contour(contour):
    if not isinstance(contour, list) or not 3 <= len(contour) <= 10000:
        raise ValueError("mask polygon must contain between 3 and 10000 points")
    points = []
    for point in contour:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("each mask point must be [x, y]")
        x, y = point
        if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            raise ValueError("mask coordinates must be numbers")
        x, y = float(x), float(y)
        if not math.isfinite(x) or not math.isfinite(y) or not 0 <= x <= 1 or not 0 <= y <= 1:
            raise ValueError("mask coordinates must be finite and between 0 and 1")
        points.append((x, y))
    return points


def map_segmentation_polygon(object_reference, mask_polygon, camera_reference=None,
                             min_overlap=0.25, sample_grid=12, max_faces=10000,
                             visible_only=False):
    """Approximate each projected face's coverage by a 2D segmentation contour.

    The contour and projected points use normalized image coordinates with a
    top-left origin. Coverage is estimated by deterministic point sampling.
    """
    obj = _resolve_object(object_reference)
    if obj.type != "MESH":
        raise ValueError("Segmentation mapping requires a MESH object")
    camera = _resolve_object(camera_reference) if camera_reference else bpy.context.scene.camera
    if camera is None or camera.type != "CAMERA":
        raise ValueError("A valid camera is required")
    contour = _validate_contour(mask_polygon)
    if isinstance(min_overlap, bool) or not isinstance(min_overlap, (int, float)):
        raise ValueError("min_overlap must be a number between 0 and 1")
    min_overlap = float(min_overlap)
    if not math.isfinite(min_overlap) or not 0 <= min_overlap <= 1:
        raise ValueError("min_overlap must be between 0 and 1")
    if isinstance(sample_grid, bool) or not isinstance(sample_grid, int) or not 2 <= sample_grid <= 32:
        raise ValueError("sample_grid must be an integer between 2 and 32")
    if isinstance(max_faces, bool) or not isinstance(max_faces, int) or not 1 <= max_faces <= 20000:
        raise ValueError("max_faces must be an integer between 1 and 20000")

    bpy.context.view_layer.update()
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    semantic = obj.data.attributes.get("ai_semantic_part_index")
    semantic_registry = {}
    try:
        import json
        semantic_registry = {
            entry.get("index"): entry
            for entry in json.loads(obj.get("ai_semantic_parts_json", "[]"))
            if isinstance(entry, dict)
        }
    except (TypeError, ValueError):
        pass

    ray_origin = camera.matrix_world.translation.copy()
    records = []
    for face in list(obj.data.polygons)[:max_faces]:
        world_vertices = [obj.matrix_world @ obj.data.vertices[i].co for i in face.vertices]
        projected = [world_to_camera_view(scene, camera, point) for point in world_vertices]
        if len(projected) < 3 or any(point.z <= 0 for point in projected):
            continue
        polygon = [(float(point.x), float(1.0 - point.y)) for point in projected]
        min_x = max(0.0, min(p[0] for p in polygon))
        max_x = min(1.0, max(p[0] for p in polygon))
        min_y = max(0.0, min(p[1] for p in polygon))
        max_y = min(1.0, max(p[1] for p in polygon))
        if min_x >= max_x or min_y >= max_y:
            continue

        samples = 0
        covered = 0
        for row in range(sample_grid):
            y = min_y + (row + 0.5) * (max_y - min_y) / sample_grid
            for column in range(sample_grid):
                x = min_x + (column + 0.5) * (max_x - min_x) / sample_grid
                if _point_in_polygon(x, y, polygon):
                    samples += 1
                    if _point_in_polygon(x, y, contour):
                        covered += 1
        if samples == 0:
            continue
        overlap = covered / samples
        if overlap < min_overlap:
            continue

        visible = None
        if visible_only:
            center_world = obj.matrix_world @ face.center
            direction = center_world - ray_origin
            distance = direction.length
            if distance <= 1e-9:
                visible = False
            else:
                hit, hit_location, hit_normal, hit_index, hit_object, hit_matrix = scene.ray_cast(
                    depsgraph, ray_origin, direction.normalized(), distance=distance + 1e-4)
                original = getattr(hit_object, "original", hit_object) if hit_object else None
                visible = bool(hit and original == obj and int(hit_index) == int(face.index))
            if not visible:
                continue

        record = {
            "face_index": int(face.index),
            "mask_coverage": round(overlap, 6),
            "sample_count": samples,
            "covered_samples": covered,
            "projected_bounds": [round(min_x, 7), round(min_y, 7), round(max_x, 7), round(max_y, 7)],
            "visible_from_camera": visible,
            "material_index": int(face.material_index),
        }
        if semantic and semantic.domain == "FACE" and semantic.data_type == "INT":
            part_index = semantic.data[face.index].value
            record["semantic_part"] = semantic_registry.get(part_index)
        records.append(record)

    records.sort(key=lambda item: (-item["mask_coverage"], item["face_index"]))
    return {
        "schema_version": "1.0",
        "kind": "blender_segmentation_mesh_mapping",
        "object": {"name": obj.name, "ai_object_id": obj.get("_ai_object_id")},
        "camera": camera.name,
        "coordinate_convention": "normalized_image_top_left_origin",
        "mesh_fingerprint": mesh_data_fingerprint(obj),
        "mask_polygon": [[round(x, 7), round(y, 7)] for x, y in contour],
        "parameters": {"min_overlap": min_overlap, "sample_grid": sample_grid,
                       "visible_only": bool(visible_only), "max_faces": max_faces},
        "matched_face_count": len(records),
        "total_faces": len(obj.data.polygons),
        "truncated": len(obj.data.polygons) > max_faces,
        "faces": records,
        "note": "Coverage is an approximate deterministic sample of projected base-mesh faces, not pixel-perfect segmentation. Face-center ray tests can miss partial occlusion. Topology-changing modifiers are not mapped to base-mesh faces.",
    }
