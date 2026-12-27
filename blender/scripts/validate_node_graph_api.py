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
    # Initialize an attached Geometry Nodes modifier with a valid geometry interface.
    bpy.ops.mesh.primitive_cube_add()
    cube = bpy.context.object
    modifier = cube.modifiers.new("AI Geometry", "NODES")
    gn_result = apply_node_graph_operations({
        "owner_kind": "GEOMETRY_NODES",
        "owner_name": cube.name + "/" + modifier.name,
        "operations": [
            {"action": "add_node", "node_type": "GeometryNodeTransform",
             "node_name": "AI Transform"},
            {"action": "set_input", "node_name": "AI Transform",
             "socket": "Translation", "value": [0.0, 0.0, 1.0]},
            {"action": "link", "from_node": "Group Input", "from_socket": "Geometry",
             "to_node": "AI Transform", "to_socket": "Geometry"},
            {"action": "link", "from_node": "AI Transform", "from_socket": "Geometry",
             "to_node": "Group Output", "to_socket": "Geometry"},
        ],
    })
    assert gn_result["operation_count"] == 4, gn_result
    assert modifier.node_group is not None
    assert len(modifier.node_group.links) == 2
    assert modifier.node_group.interface.items_tree, "Geometry interface was not created"
    print("AI NODE GRAPH EDITING PASSED:", {"material": result, "geometry_nodes": gn_result})


if __name__ == "__main__":
    main()
