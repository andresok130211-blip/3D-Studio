"""Read-only semantic topology analysis for native Blender mesh objects."""
import json
import math
import os
import sys

import bpy
import bmesh

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_geometry_inspection import mesh_data_fingerprint, _resolve_object

MAX_COMPONENT_DETAILS = 1000


def _finite(value, label):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite mesh value in " + label)
    return number


def build_mesh_analysis_report(object_reference, max_component_details=200):
    """Analyze connectivity, topology health, face metrics and material regions.

    All geometric measurements are in object-local coordinates. This function
    does not apply modifiers, change selection, or mutate the source mesh.
    """
    obj = _resolve_object(object_reference)
    if obj.type != "MESH":
        raise ValueError("Semantic mesh analysis requires a MESH object")
    detail_limit = int(max_component_details)
    if detail_limit < 0 or detail_limit > MAX_COMPONENT_DETAILS:
        raise ValueError("max_component_details must be between 0 and %d" % MAX_COMPONENT_DETAILS)

    mesh = obj.data
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        adjacency = [[] for _ in bm.verts]
        for edge in bm.edges:
            a, b = edge.verts
            adjacency[a.index].append(b.index)
            adjacency[b.index].append(a.index)

        visited = set()
        components = []
        for vertex in bm.verts:
            if vertex.index in visited:
                continue
            stack = [vertex.index]
            visited.add(vertex.index)
            members = []
            while stack:
                current = stack.pop()
                members.append(current)
                for neighbor in adjacency[current]:
                    if neighbor not in visited:
                        visited.add(neighbor)
                        stack.append(neighbor)
            members.sort()
            components.append(members)
        components.sort(key=lambda group: (-len(group), group[0] if group else -1))

        boundary_edges = [edge for edge in bm.edges if edge.is_boundary]
        wire_edges = [edge for edge in bm.edges if edge.is_wire]
        non_manifold_edges = [edge for edge in bm.edges if not edge.is_manifold]
        loose_vertices = [vertex for vertex in bm.verts if not vertex.link_edges]
        edge_lengths = [_finite(edge.calc_length(), "edge length") for edge in bm.edges]
        face_areas = [_finite(face.calc_area(), "face area") for face in bm.faces]

        material_regions = {}
        for face in bm.faces:
            key = str(int(face.material_index))
            material_regions[key] = material_regions.get(key, 0) + 1

        component_details = []
        for component_id, indices in enumerate(components[:detail_limit]):
            points = [bm.verts[index].co for index in indices]
            mins = [min(float(point[axis]) for point in points) for axis in range(3)]
            maxs = [max(float(point[axis]) for point in points) for axis in range(3)]
            component_details.append({
                "component_id": component_id,
                "vertex_count": len(indices),
                "vertex_indices": indices[:2000],
                "edge_count": sum(1 for edge in bm.edges
                                  if edge.verts[0].index in set(indices)
                                  and edge.verts[1].index in set(indices)),
                "bounds_local": {
                    "min": [round(_finite(v, "component bounds"), 6) for v in mins],
                    "max": [round(_finite(v, "component bounds"), 6) for v in maxs],
                },
            })

        report = {
            "schema_version": "1.0",
            "kind": "blender_mesh_semantic_analysis",
            "object": {
                "name": obj.name,
                "ai_object_id": obj.get("_ai_object_id"),
                "type": obj.type,
            },
            "coordinate_space": "object_local",
            "mesh_fingerprint": mesh_data_fingerprint(obj),
            "counts": {
                "vertices": len(bm.verts),
                "edges": len(bm.edges),
                "faces": len(bm.faces),
                "connected_components": len(components),
                "boundary_edges": len(boundary_edges),
                "wire_edges": len(wire_edges),
                "non_manifold_edges": len(non_manifold_edges),
                "loose_vertices": len(loose_vertices),
            },
            "edge_length": {
                "min": round(min(edge_lengths), 6) if edge_lengths else 0.0,
                "max": round(max(edge_lengths), 6) if edge_lengths else 0.0,
                "mean": round(sum(edge_lengths) / len(edge_lengths), 6) if edge_lengths else 0.0,
            },
            "face_area": {
                "min": round(min(face_areas), 6) if face_areas else 0.0,
                "max": round(max(face_areas), 6) if face_areas else 0.0,
                "mean": round(sum(face_areas) / len(face_areas), 6) if face_areas else 0.0,
            },
            "material_regions": [
                {"material_index": int(index), "face_count": count}
                for index, count in sorted(material_regions.items(), key=lambda item: int(item[0]))
            ],
            "components": component_details,
            "components_truncated": len(components) > detail_limit,
            "diagnostics": [],
            "note": "Read-only base-mesh analysis. Measurements are local-space; modifiers are not evaluated.",
        }
        if boundary_edges:
            report["diagnostics"].append({
                "code": "BOUNDARY_EDGES",
                "severity": "info",
                "count": len(boundary_edges),
                "message": "Mesh contains open boundary edges.",
            })
        if wire_edges:
            report["diagnostics"].append({
                "code": "WIRE_EDGES",
                "severity": "warning",
                "count": len(wire_edges),
                "message": "Mesh contains edges that are not connected to any face.",
            })
        if loose_vertices:
            report["diagnostics"].append({
                "code": "LOOSE_VERTICES",
                "severity": "warning",
                "count": len(loose_vertices),
                "message": "Mesh contains vertices with no connected edges.",
            })
        if len(components) > 1:
            report["diagnostics"].append({
                "code": "DISCONNECTED_COMPONENTS",
                "severity": "info",
                "count": len(components),
                "message": "Mesh consists of multiple disconnected vertex components.",
            })
        json.dumps(report, allow_nan=False)
        return report
    finally:
        bm.free()
