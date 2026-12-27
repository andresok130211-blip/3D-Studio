"""Headless checks for native Blender node graph editing."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from node_graph_api import apply_node_graph_operations
from node_graph_introspection import build_node_graph_report


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    material = bpy.data.materials.new("AI Editable Material")
    material.use_nodes = True
    shader = material.node_tree.nodes.get("Principled BSDF")
    assert shader is not None
    result = apply_node_graph_operations({
        "owner_kind": "MATERIAL", "owner_name": material.name,
        "operations": [
            {"action": "add_node", "node_type": "ShaderNodeMath", "node_name": "AI Multiply"},
            {"action": "set_input", "node_name": "AI Multiply", "socket": "Value_001", "value": 2.0},
            {"action": "link", "from_node": "AI Multiply", "from_socket": "Value",
             "to_node": "Principled BSDF", "to_socket": "Metallic"},
        ],
    })
    assert result["operation_count"] == 3, result
    assert material.node_tree.nodes.get("AI Multiply") is not None
    assert len(material.node_tree.links) >= 1
    report = build_node_graph_report()
    graph = next(item for item in report["graphs"]
                 if item["owner_kind"] == "MATERIAL" and item["owner_name"] == material.name)
    assert graph["node_count"] >= 3 and graph["link_count"] >= 1, graph
    print("AI NODE GRAPH EDITING PASSED:", result)


if __name__ == "__main__":
    main()
