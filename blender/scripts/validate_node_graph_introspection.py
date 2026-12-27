"""Smoke test for AI-readable Blender node graph inspection."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from node_graph_introspection import build_node_graph_report


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    material = bpy.data.materials.new("AI Test Material")
    material.use_nodes = True
    bpy.context.scene.use_nodes = True
    before_material_nodes = len(material.node_tree.nodes)
    report = build_node_graph_report()
    assert report["report_kind"] == "blender_node_graph_inventory"
    assert report["graph_count"] >= 2, report
    kinds = {graph["owner_kind"] for graph in report["graphs"]}
    assert "MATERIAL" in kinds and "COMPOSITOR" in kinds, kinds
    assert all(graph["node_count"] > 0 for graph in report["graphs"])
    assert len(material.node_tree.nodes) == before_material_nodes
    print("AI NODE GRAPH INSPECTION PASSED:", report["graph_count"], "graphs")


if __name__ == "__main__":
    main()
