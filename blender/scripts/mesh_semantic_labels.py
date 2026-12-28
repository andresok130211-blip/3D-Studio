"""Persistent AI semantic labels for real Blender mesh face regions."""
import json
import math
import os
import sys
import uuid

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_geometry_inspection import _resolve_object, mesh_data_fingerprint

ATTRIBUTE_NAME = "ai_semantic_part_index"
REGISTRY_KEY = "ai_semantic_parts_json"
MAX_LABEL_LENGTH = 120
MAX_FACES_PER_REQUEST = 100000


def _registry(obj):
    raw = obj.get(REGISTRY_KEY, "[]")
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("Object semantic label registry is invalid JSON")
    if not isinstance(value, list):
        raise ValueError("Object semantic label registry must be a list")
    return value


def list_mesh_parts(object_reference):
    obj = _resolve_object(object_reference)
    if obj.type != "MESH":
        raise ValueError("Semantic parts require a MESH object")
    registry = _registry(obj)
    attribute = obj.data.attributes.get(ATTRIBUTE_NAME)
    parts = []
    for part in registry:
        if not isinstance(part, dict) or not isinstance(part.get("index"), int):
            continue
        indices = []
        if attribute and attribute.domain == "FACE" and attribute.data_type == "INT":
            indices = [i for i, item in enumerate(attribute.data)
                       if item.value == part["index"]]
        item = dict(part)
        item["face_count"] = len(indices)
        item["face_indices"] = indices
        parts.append(item)
    return {
        "schema_version": "1.0",
        "kind": "blender_mesh_semantic_parts",
        "object": {"name": obj.name, "ai_object_id": obj.get("_ai_object_id")},
        "mesh_fingerprint": mesh_data_fingerprint(obj),
        "attribute": ATTRIBUTE_NAME if attribute else None,
        "parts": parts,
    }


def annotate_mesh_faces(object_reference, face_indices, label, category="",
                        confidence=1.0, source="ai_inference",
                        expected_mesh_fingerprint=None):
    """Assign a persistent semantic part label to explicit base-mesh faces."""
    obj = _resolve_object(object_reference)
    if obj.type != "MESH":
        raise ValueError("Semantic annotation requires a MESH object")
    if not isinstance(label, str) or not label.strip() or len(label.strip()) > MAX_LABEL_LENGTH:
        raise ValueError("label must be a non-empty string up to 120 characters")
    if not isinstance(category, str) or len(category) > MAX_LABEL_LENGTH:
        raise ValueError("category must be a string up to 120 characters")
    if not isinstance(source, str) or not source.strip() or len(source) > MAX_LABEL_LENGTH:
        raise ValueError("source must be a non-empty string up to 120 characters")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        raise ValueError("confidence must be a number between 0 and 1")
    confidence = float(confidence)
    if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
        raise ValueError("confidence must be between 0 and 1")
    if not isinstance(face_indices, (list, tuple)) or not face_indices:
        raise ValueError("face_indices must be a non-empty list")
    if len(face_indices) > MAX_FACES_PER_REQUEST:
        raise ValueError("Too many face indices in one annotation request")
    indices = []
    for value in face_indices:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("face indices must be integers")
        if value < 0 or value >= len(obj.data.polygons):
            raise ValueError("face index out of range: %s" % value)
        indices.append(value)
    if len(set(indices)) != len(indices):
        raise ValueError("face_indices must not contain duplicates")

    fingerprint = mesh_data_fingerprint(obj)
    if expected_mesh_fingerprint and expected_mesh_fingerprint != fingerprint:
        raise ValueError("Mesh fingerprint mismatch; inspect the mesh again before annotating")

    attribute = obj.data.attributes.get(ATTRIBUTE_NAME)
    if attribute is None:
        attribute = obj.data.attributes.new(
            name=ATTRIBUTE_NAME, type="INT", domain="FACE")
    elif attribute.domain != "FACE" or attribute.data_type != "INT":
        raise ValueError("Existing semantic attribute has an incompatible type or domain")

    registry = _registry(obj)
    clean_label = label.strip()
    part = next((entry for entry in registry
                 if isinstance(entry, dict)
                 and entry.get("label") == clean_label
                 and entry.get("category", "") == category), None)
    if part is None:
        next_index = max([entry.get("index", 0) for entry in registry
                          if isinstance(entry, dict)
                          and isinstance(entry.get("index"), int)] + [0]) + 1
        part = {
            "part_id": str(uuid.uuid4()),
            "index": next_index,
            "label": clean_label,
            "category": category,
        }
        registry.append(part)

    for face_index in indices:
        attribute.data[face_index].value = part["index"]
    part["confidence"] = confidence
    part["source"] = source.strip()
    part["last_face_count"] = len(indices)
    obj[REGISTRY_KEY] = json.dumps(registry, ensure_ascii=False, allow_nan=False)
    return {
        "schema_version": "1.0",
        "kind": "blender_mesh_semantic_annotation",
        "object": {"name": obj.name, "ai_object_id": obj.get("_ai_object_id")},
        "part": dict(part),
        "annotated_face_indices": indices,
        "mesh_fingerprint": mesh_data_fingerprint(obj),
        "note": "Labels are stored as a FACE-domain integer mesh attribute plus an object registry; they persist in the .blend file.",
    }
