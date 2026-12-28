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
    extended = apply_node_graph_operations({
        "owner_kind": "GEOMETRY_NODES",
        "owner_name": cube.name + "/" + modifier.name,
        "operations": [
            {"action": "add_interface_socket", "name": "Strength",
             "in_out": "INPUT", "socket_type": "NodeSocketFloat", "default_value": 0.75},
            {"action": "set_node_property", "node_name": "AI Transform",
             "property": "label", "value": "AI Controlled Transform"},
            {"action": "set_node_property", "node_name": "AI Transform",
             "property": "width", "value": 220},
            {"action": "remove_link", "from_node": "AI Transform", "from_socket": "Geometry",
             "to_node": "Group Output", "to_socket": "Geometry"},
            {"action": "link", "from_node": "AI Transform", "from_socket": "Geometry",
             "to_node": "Group Output", "to_socket": "Geometry"},
        ],
    })
    assert extended["operation_count"] == 5, extended
    graph = next(item for item in build_node_graph_report()["graphs"]
                 if item["owner_kind"] == "GEOMETRY_NODES")
    strength_socket = next(item for item in graph["interface"]
                           if item["name"] == "Strength" and item["in_out"] == "INPUT")
    assert any(item["label"] == "AI Controlled Transform" for item in graph["nodes"]), graph
    interface_edit = apply_node_graph_operations({
        "owner_kind": "GEOMETRY_NODES", "owner_name": cube.name + "/" + modifier.name,
        "operations": [
            {"action": "set_interface_default", "socket_id": strength_socket["identifier"],
             "in_out": "INPUT", "value": 0.5},
            {"action": "rename_interface_socket", "socket_id": strength_socket["identifier"],
             "in_out": "INPUT", "new_name": "Influence"},
        ],
    })
    assert interface_edit["operation_count"] == 2, interface_edit
    graph = next(item for item in build_node_graph_report()["graphs"]
                 if item["owner_kind"] == "GEOMETRY_NODES")
    influence = next(item for item in graph["interface"] if item["name"] == "Influence")
    assert abs(influence["default_value"] - 0.5) < 1e-6, influence
    try:
        apply_node_graph_operations({
            "owner_kind": "GEOMETRY_NODES", "owner_name": cube.name + "/" + modifier.name,
            "operations": [{"action": "remove_interface_socket",
                            "socket_id": influence["identifier"], "in_out": "INPUT"}],
        })
    except ValueError as exc:
        assert "approval" in str(exc).lower(), str(exc)
    else:
        raise AssertionError("Interface socket removal must require approval")
    socket_removal = apply_node_graph_operations({
        "owner_kind": "GEOMETRY_NODES", "owner_name": cube.name + "/" + modifier.name,
        "approved_effects": ["destructive"],
        "operations": [{"action": "remove_interface_socket",
                        "socket_id": influence["identifier"], "in_out": "INPUT"}],
    })
    assert socket_removal["operation_count"] == 1, socket_removal
    try:
        apply_node_graph_operations({
            "owner_kind": "GEOMETRY_NODES", "owner_name": cube.name + "/" + modifier.name,
            "operations": [{"action": "remove_node", "node_name": "AI Transform"}],
        })
    except ValueError as exc:
        assert "approval" in str(exc).lower(), str(exc)
    else:
        raise AssertionError("Destructive node removal was not approval-gated")
    removed = apply_node_graph_operations({
        "owner_kind": "GEOMETRY_NODES", "owner_name": cube.name + "/" + modifier.name,
        "approved_effects": ["destructive"],
        "operations": [{"action": "remove_node", "node_name": "AI Transform"}],
    })
    assert removed["operation_count"] == 1
    print("AI NODE GRAPH EDITING PASSED:", {
        "material": result, "geometry_nodes": gn_result,
        "extended": extended, "interface_edit": interface_edit,
        "socket_removal": socket_removal, "approved_removal": removed
    })


if __name__ == "__main__":
    main()
