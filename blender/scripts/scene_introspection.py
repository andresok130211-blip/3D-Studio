"""Read-only, machine-oriented inspection of a real Blender scene.

The report is designed for AI agents: stable identifiers, concise object data,
mesh statistics, relationships, and actionable diagnostics. It never mutates
the current scene.
"""
import json
import math
import bpy
from mathutils import Vector

REPORT_SCHEMA_VERSION = "1.0"
MAX_REPORTED_OBJECTS = 1000


def _round_vector(values, digits=5):
    return [round(float(value), digits) for value in values]


def _world_bounds(obj):
    if obj.type not in {"MESH", "CURVE", "FONT", "SURFACE", "META"}:
        return None
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    if not corners:
        return None
    minimum = [min(point[i] for point in corners) for i in range(3)]
    maximum = [max(point[i] for point in corners) for i in range(3)]
    return {"min": _round_vector(minimum), "max": _round_vector(maximum)}


def _mesh_stats(obj):
    mesh = obj.data
    edge_use = {}
    for polygon in mesh.polygons:
        for edge_key in polygon.edge_keys:
            key = tuple(sorted(edge_key))
            edge_use[key] = edge_use.get(key, 0) + 1
    boundary_edges = sum(1 for count in edge_use.values() if count == 1)
    non_manifold_edges = sum(1 for count in edge_use.values() if count != 2)
    return {
        "vertices": len(mesh.vertices),
        "edges": len(mesh.edges),
        "faces": len(mesh.polygons),
        "triangles": sum(max(0, len(poly.vertices) - 2) for poly in mesh.polygons),
        "boundary_edges": boundary_edges,
        "non_manifold_edges": non_manifold_edges,
        "uv_layers": [layer.name for layer in mesh.uv_layers],
        "material_slots": len(mesh.materials),
    }


def _object_report(obj):
    item = {
        "id": obj.get("_ai_object_id"),
        "id_source": "persistent_uuid" if obj.get("_ai_object_id") else "unassigned_legacy_object",
        "name": obj.name,
        "type": obj.type,
        "parent": obj.parent.name if obj.parent else None,
        "collections": sorted(collection.name for collection in obj.users_collection),
        "location_world": _round_vector(obj.matrix_world.translation),
        "rotation_euler_degrees": _round_vector([math.degrees(v) for v in obj.rotation_euler]),
        "scale": _round_vector(obj.scale),
        "dimensions": _round_vector(obj.dimensions),
        "visible_viewport": not obj.hide_viewport and obj.visible_get(),
        "visible_render": not obj.hide_render,
        "selected": obj.select_get(),
        "materials": [
            slot.material.name if slot.material else None
            for slot in obj.material_slots
        ],
        "modifiers": [
            {"name": modifier.name, "type": modifier.type,
             "show_viewport": modifier.show_viewport, "show_render": modifier.show_render}
            for modifier in obj.modifiers
        ],
        "animation": bool(obj.animation_data and obj.animation_data.action),
        "bounds_world": _world_bounds(obj),
    }
    if obj.type == "MESH":
        item["mesh"] = _mesh_stats(obj)
    elif obj.type == "CURVE":
        item["curve"] = {
            "dimensions": obj.data.dimensions,
            "splines": len(obj.data.splines),
            "bevel_depth": round(float(obj.data.bevel_depth), 5),
        }
    elif obj.type == "FONT":
        item["text"] = {"body": obj.data.body[:500], "size": round(float(obj.data.size), 5)}
    elif obj.type == "LIGHT":
        item["light"] = {"kind": obj.data.type, "energy": round(float(obj.data.energy), 4)}
    elif obj.type == "CAMERA":
        item["camera"] = {"lens_mm": round(float(obj.data.lens), 4)}
    return item


def build_scene_report(max_objects=MAX_REPORTED_OBJECTS):
    """Return a JSON-serializable snapshot and actionable scene diagnostics."""
    limit = max(1, min(int(max_objects), MAX_REPORTED_OBJECTS))
    scene = bpy.context.scene
    objects = sorted(list(scene.objects), key=lambda obj: obj.name.lower())
    diagnostics = []
    if scene.camera is None:
        diagnostics.append({"severity": "warning", "code": "MISSING_CAMERA",
                            "message": "Scene has no active camera.",
                            "suggested_action": "Add a camera and assign it to the scene."})
    if not any(obj.type == "LIGHT" for obj in objects):
        diagnostics.append({"severity": "warning", "code": "MISSING_LIGHT",
                            "message": "Scene contains no lights.",
                            "suggested_action": "Add suitable lighting before rendering."})
    ids_by_object = {}
    objects_by_id = {}
    for obj in objects:
        object_id = obj.get("_ai_object_id")
        if not isinstance(object_id, str) or not object_id:
            diagnostics.append({"severity": "info", "code": "MISSING_AI_OBJECT_ID",
                                "object": obj.name,
                                "message": "Legacy object has no persistent AI identifier.",
                                "suggested_action": "Run assign_ai_ids before using durable object references."})
        else:
            objects_by_id.setdefault(object_id, []).append(obj.name)
        if obj.type == "MESH":
            stats = _mesh_stats(obj)
            if stats["faces"] == 0:
                diagnostics.append({"severity": "error", "code": "EMPTY_MESH",
                                    "object": obj.name, "message": "Mesh has no faces."})
            if stats["material_slots"] == 0:
                diagnostics.append({"severity": "info", "code": "MESH_WITHOUT_MATERIAL",
                                    "object": obj.name,
                                    "message": "Mesh has no assigned material."})
            if stats["non_manifold_edges"]:
                diagnostics.append({"severity": "warning", "code": "NON_MANIFOLD_MESH",
                                    "object": obj.name,
                                    "message": "%d edges are not shared by exactly two faces." % stats["non_manifold_edges"],
                                    "suggested_action": "Inspect boundary or non-manifold geometry before fabrication."})
    duplicate_ids = {key: sorted(names) for key, names in objects_by_id.items() if len(names) > 1}
    for object_id, names in duplicate_ids.items():
        diagnostics.append({"severity": "error", "code": "DUPLICATE_AI_OBJECT_ID",
                            "object_id": object_id, "objects": names,
                            "message": "Multiple Blender objects share the same AI object ID.",
                            "suggested_action": "Assign a fresh UUID to all but one object before issuing durable references."})
    reported = objects[:limit]
    result = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_kind": "blender_scene_snapshot",
        "blender_version": bpy.app.version_string,
        "scene": {
            "name": scene.name,
            "frame_current": scene.frame_current,
            "frame_start": scene.frame_start,
            "frame_end": scene.frame_end,
            "render_engine": scene.render.engine,
            "resolution": [scene.render.resolution_x, scene.render.resolution_y],
            "active_camera": scene.camera.name if scene.camera else None,
            "object_count": len(objects),
            "collection_count": len(bpy.data.collections),
            "material_count": len(bpy.data.materials),
            "world": scene.world.name if scene.world else None,
        },
        "selection": {
            "active_object": bpy.context.view_layer.objects.active.name
                if bpy.context.view_layer.objects.active else None,
            "selected_objects": sorted(obj.name for obj in bpy.context.selected_objects),
        },
        "collections": [
            {"name": collection.name,
             "objects": sorted(obj.name for obj in collection.objects)}
            for collection in sorted(bpy.data.collections, key=lambda value: value.name.lower())
        ],
        "objects": [_object_report(obj) for obj in reported],
        "object_id_index": {
            object_id: {
                "names": sorted(names),
                "types": sorted({obj.type for obj in objects if obj.name in names}),
                "unique": len(names) == 1,
            }
            for object_id, names in sorted(objects_by_id.items())
        },
        "diagnostics": diagnostics,
        "truncated": len(objects) > limit,
    }
    # Guarantee the result can be passed directly to an external agent as JSON.
    json.dumps(result, allow_nan=False)
    return result
