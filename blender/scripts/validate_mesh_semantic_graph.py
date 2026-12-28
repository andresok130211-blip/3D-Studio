"""Tests for persistent semantic part relationships in Blender scenes."""
import json
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_semantic_selection import select_mesh_elements
from mesh_semantic_labels import annotate_mesh_faces
from mesh_semantic_graph import build_scene_semantic_graph


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    cube = bpy.context.object
    cube["_ai_object_id"] = "stable-airframe-id"

    top = select_mesh_elements(cube.name, "faces", {
        "normal_axis": "Z", "normal_sign": 1, "min_normal_alignment": 0.9})
    side = select_mesh_elements(cube.name, "faces", {
        "normal_axis": "X", "normal_sign": 1, "min_normal_alignment": 0.9})
    assert len(top["indices"]) == 1 and len(side["indices"]) == 1
    roof = annotate_mesh_faces(cube.name, top["indices"], "roof", category="building_part",
                               expected_mesh_fingerprint=top["mesh_fingerprint"])
    wall = annotate_mesh_faces(cube.name, side["indices"], "wall", category="building_part",
                               expected_mesh_fingerprint=side["mesh_fingerprint"])

    bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
    child = bpy.context.object
    child.name = "Attached Detail"
    child.parent = cube

    before_objects = len(bpy.context.scene.objects)
    report = build_scene_semantic_graph(include_unlabeled=True)
    assert report["kind"] == "blender_scene_semantic_graph"
    assert report["node_count"] == len(report["nodes"])
    assert report["edge_count"] == len(report["edges"])
    assert len(bpy.context.scene.objects) == before_objects
    assert report["mesh_fingerprints"][cube.name]
    assert json.loads(json.dumps(report, allow_nan=False))["schema_version"] == "1.0"

    nodes = {node["id"]: node for node in report["nodes"]}
    roof_node = nodes["part:" + roof["part"]["part_id"]]
    wall_node = nodes["part:" + wall["part"]["part_id"]]
    assert roof_node["label"] == "roof" and roof_node["face_count"] == 1
    assert wall_node["label"] == "wall" and wall_node["face_count"] == 1
    assert any(edge["relation"] == "contains"
               and edge["source"] == "object:stable-airframe-id"
               and edge["target"] == roof_node["id"] for edge in report["edges"])
    contacts = [edge for edge in report["edges"]
                if edge["relation"] == "touches"
                and {edge["source"], edge["target"]} == {roof_node["id"], wall_node["id"]}]
    assert len(contacts) == 1 and contacts[0]["shared_edge_count"] == 1, contacts
    assert any(edge["relation"] == "parent_of"
               and edge["source"] == "object:stable-airframe-id"
               and edge["target"] == "object-name:Attached Detail"
               for edge in report["edges"]), report["edges"]
    unassigned = [node for node in report["nodes"] if node["kind"] == "unassigned_mesh_region"]
    assert len(unassigned) == 2 and unassigned[0]["face_count"] == 4, unassigned

    cube.name = "Renamed Main Structure"
    renamed = build_scene_semantic_graph("stable-airframe-id")
    assert any(node.get("label") == "roof" for node in renamed["nodes"])
    assert any(node.get("label") == "wall" for node in renamed["nodes"])
    print("AI SEMANTIC PART GRAPH VALIDATION PASSED")


if __name__ == "__main__":
    main()
