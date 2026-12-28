"""Deterministic, read-only semantic selectors for Blender mesh elements."""
import json
import math
import os
import sys

import bpy
import bmesh

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_geometry_inspection import _resolve_object, mesh_data_fingerprint

MAX_SELECTION_RESULTS = 10000
AXES = {"X": 0, "Y": 1, "Z": 2}


def _vector(value, field):
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(field + " must contain exactly three numbers")
    result = tuple(float(item) for item in value)
    if not all(math.isfinite(item) for item in result):
        raise ValueError(field + " values must be finite")
    return result


def _range(value, field):
    if value is None:
        return None, None
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(field + " must be [minimum, maximum]")
    low = None if value[0] is None else float(value[0])
    high = None if value[1] is None else float(value[1])
    if any(item is not None and not math.isfinite(item) for item in (low, high)):
        raise ValueError(field + " values must be finite")
    if low is not None and high is not None and low > high:
        raise ValueError(field + " minimum exceeds maximum")
    return low, high


def _inside(point, minimum, maximum):
    return all((minimum is None or point[i] >= minimum[i]) and
               (maximum is None or point[i] <= maximum[i]) for i in range(3))


def select_mesh_elements(object_reference, element_type, criteria=None, max_results=2000):
    """Select base-mesh indices by measurable geometric/topological criteria.

    Supported element_type values: vertices, edges, faces.
    Bounds and normals use object-local coordinates. No scene state is changed.
    """
    obj = _resolve_object(object_reference)
    if obj.type != "MESH":
        raise ValueError("Semantic selection requires a MESH object")
    kind = str(element_type).lower()
    if kind not in {"vertices", "edges", "faces"}:
        raise ValueError("element_type must be vertices, edges, or faces")
    query = criteria or {}
    if not isinstance(query, dict):
        raise ValueError("criteria must be an object")
    allowed = {
        "component_id", "material_index", "normal_axis", "normal_sign",
        "min_normal_alignment", "area_range", "length_range",
        "bounds_min", "bounds_max", "boundary_only", "manifold_only",
    }
    unknown = sorted(set(query) - allowed)
    if unknown:
        raise ValueError("Unsupported selector criteria: " + ", ".join(unknown))
    limit = int(max_results)
    if limit < 1 or limit > MAX_SELECTION_RESULTS:
        raise ValueError("max_results must be between 1 and %d" % MAX_SELECTION_RESULTS)

    component_id = query.get("component_id")
    if component_id is not None:
        component_id = int(component_id)
        if component_id < 0:
            raise ValueError("component_id must be non-negative")
    material_index = query.get("material_index")
    if material_index is not None:
        material_index = int(material_index)
        if material_index < 0:
            raise ValueError("material_index must be non-negative")
        if kind != "faces":
            raise ValueError("material_index is only valid for face selection")
    axis_name = str(query.get("normal_axis", "")).upper()
    if axis_name and (kind != "faces" or axis_name not in AXES):
        raise ValueError("normal_axis must be X, Y, or Z and requires faces")
    axis = AXES.get(axis_name)
    sign = int(query.get("normal_sign", 1))
    if sign not in (-1, 1):
        raise ValueError("normal_sign must be -1 or 1")
    alignment = float(query.get("min_normal_alignment", 0.0))
    if not math.isfinite(alignment) or alignment < 0 or alignment > 1:
        raise ValueError("min_normal_alignment must be between 0 and 1")
    if alignment and axis is None:
        raise ValueError("min_normal_alignment requires normal_axis")
    area_min, area_max = _range(query.get("area_range"), "area_range")
    length_min, length_max = _range(query.get("length_range"), "length_range")
    if (area_min is not None or area_max is not None) and kind != "faces":
        raise ValueError("area_range is only valid for faces")
    if (length_min is not None or length_max is not None) and kind != "edges":
        raise ValueError("length_range is only valid for edges")
    bounds_min = _vector(query.get("bounds_min"), "bounds_min")
    bounds_max = _vector(query.get("bounds_max"), "bounds_max")
    if bounds_min and bounds_max and any(bounds_min[i] > bounds_max[i] for i in range(3)):
        raise ValueError("bounds_min exceeds bounds_max")
    boundary_only = bool(query.get("boundary_only", False))
    manifold_only = bool(query.get("manifold_only", False))
    if boundary_only and kind != "edges":
        raise ValueError("boundary_only is only valid for edges")
    if manifold_only and kind != "edges":
        raise ValueError("manifold_only is only valid for edges")

    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        adjacency = [[] for _ in bm.verts]
        for edge in bm.edges:
            a, b = edge.verts
            adjacency[a.index].append(b.index)
            adjacency[b.index].append(a.index)
        component_for_vertex = {}
        groups = []
        seen = set()
        for vertex in bm.verts:
            if vertex.index in seen:
                continue
            stack = [vertex.index]
            seen.add(vertex.index)
            group = []
            while stack:
                current = stack.pop()
                group.append(current)
                for neighbor in adjacency[current]:
                    if neighbor not in seen:
                        seen.add(neighbor)
                        stack.append(neighbor)
            group.sort()
            groups.append(group)
        groups.sort(key=lambda group: (-len(group), group[0] if group else -1))
        for index, group in enumerate(groups):
            for vertex_index in group:
                component_for_vertex[vertex_index] = index

        elements = {"vertices": bm.verts, "edges": bm.edges, "faces": bm.faces}[kind]
        matched = []
        for element in elements:
            if kind == "vertices":
                center = element.co
                component = component_for_vertex[element.index]
            elif kind == "edges":
                center = (element.verts[0].co + element.verts[1].co) * 0.5
                component = component_for_vertex[element.verts[0].index]
                length = element.calc_length()
                if length_min is not None and length < length_min:
                    continue
                if length_max is not None and length > length_max:
                    continue
                if boundary_only and not element.is_boundary:
                    continue
                if manifold_only and not element.is_manifold:
                    continue
            else:
                center = element.calc_center_median()
                component = component_for_vertex[element.verts[0].index] if element.verts else -1
                area = element.calc_area()
                if material_index is not None and element.material_index != material_index:
                    continue
                if area_min is not None and area < area_min:
                    continue
                if area_max is not None and area > area_max:
                    continue
                if axis is not None:
                    signed = float(element.normal[axis]) * sign
                    if signed < alignment:
                        continue
            if component_id is not None and component != component_id:
                continue
            if not _inside(center, bounds_min, bounds_max):
                continue
            matched.append(int(element.index))

        total = len(matched)
        result = {
            "schema_version": "1.0",
            "kind": "blender_mesh_semantic_selection",
            "object": {"name": obj.name, "ai_object_id": obj.get("_ai_object_id")},
            "element_type": kind,
            "coordinate_space": "object_local",
            "criteria": query,
            "mesh_fingerprint": mesh_data_fingerprint(obj),
            "total_matches": total,
            "indices": matched[:limit],
            "truncated": total > limit,
            "component_count": len(groups),
            "note": "Read-only selector on base mesh. Indices are snapshot-specific; pass mesh_fingerprint to guarded edits.",
        }
        json.dumps(result, allow_nan=False)
        return result
    finally:
        bm.free()
