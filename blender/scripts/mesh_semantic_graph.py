"""Read-only semantic part graph for native Blender scenes.

The graph exposes persistent object/part identities, containment, mesh-face
adjacency and Blender parent relationships. It does not infer labels.
"""
import json
import os
import sys
from collections import defaultdict
from itertools import combinations

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_geometry_inspection import _resolve_object, mesh_data_fingerprint
from mesh_semantic_labels import ATTRIBUTE_NAME, REGISTRY_KEY


def _load_registry(obj):
    try:
        registry = json.loads(obj.get(REGISTRY_KEY, "[]"))
    except (TypeError, ValueError):
        raise ValueError("Semantic part registry is invalid JSON on " + obj.name)
    if not isinstance(registry, list):
        raise ValueError("Semantic part registry must be a list on " + obj.name)
    return registry


def _object_key(obj):
    object_id = obj.get("_ai_object_id")
    return ("object:" + object_id) if isinstance(object_id, str) and object_id else ("object-name:" + obj.name)


def build_scene_semantic_graph(object_reference=None, include_unlabeled=False):
    """Return JSON graph nodes and relations without modifying Blender data."""
    if not isinstance(include_unlabeled, bool):
        raise ValueError("include_unlabeled must be boolean")
    if object_reference:
        objects = [_resolve_object(object_reference)]
    else:
        objects = sorted(list(bpy.context.scene.objects), key=lambda item: item.name.lower())

    nodes = []
    edges = []
    object_keys = {}
    part_nodes_by_object = {}
    diagnostics = []
    id_names = defaultdict(list)
    for obj in objects:
        if obj.type != "MESH":
            continue
        object_key = _object_key(obj)
        object_keys[obj.name] = object_key
        object_id = obj.get("_ai_object_id")
        if object_id:
            id_names[object_id].append(obj.name)
        nodes.append({
            "id": object_key,
            "kind": "object",
            "name": obj.name,
            "ai_object_id": object_id,
            "object_type": obj.type,
        })

        registry = _load_registry(obj)
        by_index = {}
        by_part_id = {}
        for part in registry:
            if not isinstance(part, dict):
                diagnostics.append({"code": "INVALID_PART_REGISTRY_ENTRY", "object": obj.name})
                continue
            index = part.get("index")
            part_id = part.get("part_id")
            if isinstance(index, bool) or not isinstance(index, int) or index <= 0:
                diagnostics.append({"code": "INVALID_PART_INDEX", "object": obj.name})
                continue
            if not isinstance(part_id, str) or not part_id:
                diagnostics.append({"code": "MISSING_PART_ID", "object": obj.name, "index": index})
                continue
            if index in by_index or part_id in by_part_id:
                diagnostics.append({"code": "DUPLICATE_PART_IDENTITY", "object": obj.name, "index": index})
                continue
            by_index[index] = part
            by_part_id[part_id] = part

        attribute = obj.data.attributes.get(ATTRIBUTE_NAME)
        if attribute is None:
            if registry:
                diagnostics.append({"code": "MISSING_SEMANTIC_ATTRIBUTE", "object": obj.name})
            part_nodes_by_object[obj.name] = {}
            continue
        if attribute.domain != "FACE" or attribute.data_type != "INT":
            diagnostics.append({"code": "INCOMPATIBLE_SEMANTIC_ATTRIBUTE", "object": obj.name})
            part_nodes_by_object[obj.name] = {}
            continue

        face_indices = defaultdict(list)
        for face_index, item in enumerate(attribute.data):
            part_index = int(item.value)
            if part_index == 0:
                continue
            if part_index not in by_index:
                diagnostics.append({"code": "UNREGISTERED_SEMANTIC_PART_INDEX",
                                    "object": obj.name, "index": part_index})
                continue
            face_indices[part_index].append(face_index)

        part_keys = {}
        for part_index, part in sorted(by_index.items()):
            indices = face_indices.get(part_index, [])
            if not indices:
                diagnostics.append({"code": "EMPTY_SEMANTIC_PART",
                                    "object": obj.name, "part_id": part["part_id"]})
                continue
            part_key = "part:" + part["part_id"]
            part_keys[part_index] = part_key
            polygons = [obj.data.polygons[i] for i in indices]
            points = [obj.data.vertices[v].co for poly in polygons for v in poly.vertices]
            bounds = None
            if points:
                bounds = {
                    "min": [round(min(float(p[a]) for p in points), 6) for a in range(3)],
                    "max": [round(max(float(p[a]) for p in points), 6) for a in range(3)],
                }
            nodes.append({
                "id": part_key,
                "kind": "mesh_part",
                "part_id": part["part_id"],
                "object": obj.name,
                "object_id": object_id,
                "label": part.get("label", ""),
                "category": part.get("category", ""),
                "confidence": part.get("confidence"),
                "source": part.get("source"),
                "face_count": len(indices),
                "face_indices": indices,
                "bounds_local": bounds,
            })
            edges.append({"source": object_key, "target": part_key, "relation": "contains"})
        part_nodes_by_object[obj.name] = part_keys

        # Derive part-to-part contact from shared base-mesh edges.
        edge_faces = defaultdict(list)
        for poly in obj.data.polygons:
            for edge_key in poly.edge_keys:
                edge_faces[tuple(sorted(int(v) for v in edge_key))].append(poly.index)
        contacts = defaultdict(lambda: {"shared_edge_count": 0, "shared_edge_length": 0.0})
        for edge_key, linked_faces in edge_faces.items():
            semantic_parts = set()
            for face_index in linked_faces:
                value = int(attribute.data[face_index].value)
                if value in part_keys:
                    semantic_parts.add(value)
            if len(semantic_parts) < 2:
                continue
            a, b = edge_key
            length = (obj.data.vertices[a].co - obj.data.vertices[b].co).length
            for left, right in combinations(sorted(semantic_parts), 2):
                key = (left, right)
                contacts[key]["shared_edge_count"] += 1
                contacts[key]["shared_edge_length"] += float(length)
        for (left, right), contact in sorted(contacts.items()):
            edges.append({
                "source": part_keys[left],
                "target": part_keys[right],
                "relation": "touches",
                "shared_edge_count": contact["shared_edge_count"],
                "shared_edge_length": round(contact["shared_edge_length"], 6),
                "object": obj.name,
            })

        if include_unlabeled:
            unassigned = [i for i, item in enumerate(attribute.data) if int(item.value) == 0]
            if unassigned:
                key = "unassigned:" + object_key
                nodes.append({"id": key, "kind": "unassigned_mesh_region",
                              "object": obj.name, "face_count": len(unassigned),
                              "face_indices": unassigned})
                edges.append({"source": object_key, "target": key, "relation": "contains"})

    for object_id, names in id_names.items():
        if len(names) > 1:
            diagnostics.append({"code": "DUPLICATE_AI_OBJECT_ID",
                                "object_id": object_id, "objects": sorted(names)})
    selected_names = set(object_keys)
    for obj in objects:
        if obj.name not in selected_names or not obj.parent:
            continue
        parent = obj.parent
        if parent.name in selected_names:
            edges.append({"source": object_keys[parent.name],
                          "target": object_keys[obj.name], "relation": "parent_of"})

    result = {
        "schema_version": "1.0",
        "kind": "blender_scene_semantic_graph",
        "coordinate_space": "object_local_for_part_bounds",
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges,
        "mesh_fingerprints": {
            obj.name: mesh_data_fingerprint(obj)
            for obj in objects if obj.type == "MESH"
        },
        "diagnostics": diagnostics,
        "note": "Part adjacency is derived from shared edges in base mesh topology; modifiers, occlusion and semantic inference are not evaluated.",
    }
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    return result
