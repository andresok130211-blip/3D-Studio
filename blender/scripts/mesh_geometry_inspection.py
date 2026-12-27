"""Bounded, read-only mesh topology inspection for external AI agents."""
import hashlib
import json
import math
import struct
import bpy

MAX_GEOMETRY_ITEMS = 10000


def _round_values(values, digits=6):
    output = []
    for value in values:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Mesh contains non-finite coordinate or normal data")
        output.append(round(number, digits))
    return output


def _resolve_object(reference):
    token = str(reference or "").strip()
    if not token:
        raise ValueError("An object name or AI object ID is required")
    named = bpy.data.objects.get(token)
    if named is not None:
        return named
    matches = [obj for obj in bpy.data.objects
               if obj.get("_ai_object_id") == token]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError("AI object ID is duplicated; resolve the identity before editing")
    raise ValueError("Object not found by name or AI object ID: " + token)


def mesh_data_fingerprint(obj):
    """Hash local mesh coordinates and indexed connectivity for stale-edit detection."""
    if obj is None or obj.type != "MESH":
        raise ValueError("A mesh object is required for fingerprinting")
    mesh = obj.data
    digest = hashlib.sha256()
    digest.update(struct.pack("<III", len(mesh.vertices), len(mesh.edges), len(mesh.polygons)))
    for vertex in mesh.vertices:
        values = tuple(float(value) for value in vertex.co)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Mesh contains non-finite vertex coordinates")
        digest.update(struct.pack("<3d", *values))
    for edge in mesh.edges:
        digest.update(struct.pack("<2I", int(edge.vertices[0]), int(edge.vertices[1])))
    for polygon in mesh.polygons:
        indices = [int(index) for index in polygon.vertices]
        digest.update(struct.pack("<I", len(indices)))
        for index in indices:
            digest.update(struct.pack("<I", index))
    return digest.hexdigest()


def build_mesh_geometry_report(object_reference, max_elements=2000,
                               vertex_start=0, edge_start=0, face_start=0):
    """Return bounded local-space vertices, edges and faces with snapshot indices."""
    obj = _resolve_object(object_reference)
    if obj.type != "MESH":
        raise ValueError("Geometry inspection currently requires a MESH object")
    limit = int(max_elements)
    starts = {
        "vertices": int(vertex_start),
        "edges": int(edge_start),
        "faces": int(face_start),
    }
    if limit < 1 or limit > MAX_GEOMETRY_ITEMS:
        raise ValueError("max_elements must be between 1 and %d" % MAX_GEOMETRY_ITEMS)
    if any(value < 0 for value in starts.values()):
        raise ValueError("Topology start indices must be non-negative")

    mesh = obj.data
    totals = {
        "vertices": len(mesh.vertices),
        "edges": len(mesh.edges),
        "faces": len(mesh.polygons),
    }
    vertex_slice = mesh.vertices[starts["vertices"]:starts["vertices"] + limit]
    edge_slice = mesh.edges[starts["edges"]:starts["edges"] + limit]
    face_slice = mesh.polygons[starts["faces"]:starts["faces"] + limit]

    vertices = [{
        "index": vertex.index,
        "co_local": _round_values(vertex.co),
    } for vertex in vertex_slice]
    edges = [{
        "index": edge.index,
        "vertices": [int(edge.vertices[0]), int(edge.vertices[1])],
    } for edge in edge_slice]
    faces = [{
        "index": polygon.index,
        "vertices": [int(index) for index in polygon.vertices],
        "normal_local": _round_values(polygon.normal),
        "material_index": int(polygon.material_index),
    } for polygon in face_slice]

    ranges = {}
    for key, items in (("vertices", vertices), ("edges", edges), ("faces", faces)):
        start = starts[key]
        end = start + len(items)
        ranges[key] = {
            "start": start, "end_exclusive": end, "total": totals[key],
            "truncated": end < totals[key],
        }

    matrix = [[round(float(obj.matrix_world[row][col]), 6)
               for col in range(4)] for row in range(4)]
    report = {
        "schema_version": "1.0",
        "kind": "blender_mesh_geometry",
        "object": {
            "name": obj.name,
            "ai_object_id": obj.get("_ai_object_id"),
            "type": obj.type,
            "matrix_world": matrix,
        },
        "coordinate_space": "object_local",
        "counts": totals,
        "mesh_fingerprint": mesh_data_fingerprint(obj),
        "ranges": ranges,
        "vertices": vertices,
        "edges": edges,
        "faces": faces,
        "note": "Indices are valid for this mesh snapshot only; inspect again after topology edits.",
    }
    json.dumps(report, allow_nan=False)
    return report
