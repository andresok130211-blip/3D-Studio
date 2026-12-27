"""Controlled editing of native Blender node graphs for AI agents."""
import math
import bpy

MAX_NODE_OPS = 100
OWNER_KINDS = {"MATERIAL", "WORLD", "COMPOSITOR", "GEOMETRY_NODES"}


def _new_geometry_node_group(modifier, name):
    """Create a valid Geometry Nodes group with a pass-through geometry interface."""
    group = bpy.data.node_groups.new(name + " | AI Graph", "GeometryNodeTree")
    modifier.node_group = group
    if hasattr(group, "interface"):
        group.interface.new_socket(
            name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        group.interface.new_socket(
            name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    else:
        group.inputs.new("NodeSocketGeometry", "Geometry")
        group.outputs.new("NodeSocketGeometry", "Geometry")
    input_node = group.nodes.new("NodeGroupInput")
    output_node = group.nodes.new("NodeGroupOutput")
    group.links.new(input_node.outputs.get("Geometry"),
                    output_node.inputs.get("Geometry"))
    return group


def _tree(owner_kind, owner_name, tree_type=None):
    kind = str(owner_kind).upper()
    name = str(owner_name)
    if kind not in OWNER_KINDS:
        raise ValueError("Unsupported node graph owner_kind: " + kind)
    if kind == "MATERIAL":
        owner = bpy.data.materials.get(name)
        if owner is None:
            raise ValueError("Material not found: " + name)
        owner.use_nodes = True
        return owner.node_tree
    if kind == "WORLD":
        owner = bpy.data.worlds.get(name)
        if owner is None:
            raise ValueError("World not found: " + name)
        owner.use_nodes = True
        return owner.node_tree
    if kind == "COMPOSITOR":
        scene = bpy.data.scenes.get(name)
        if scene is None:
            raise ValueError("Scene not found: " + name)
        scene.use_nodes = True
        return scene.node_tree
    # Geometry Nodes must already be attached to an object's modifier.
    if "/" not in name:
        raise ValueError("Geometry Nodes owner_name must be 'Object/Modifier'")
    object_name, modifier_name = name.split("/", 1)
    obj = bpy.data.objects.get(object_name)
    modifier = obj.modifiers.get(modifier_name) if obj else None
    if modifier is None or modifier.type != "NODES":
        raise ValueError("Geometry Nodes modifier not found: " + name)
    if modifier.node_group is None:
        group_type = str(tree_type or "GeometryNodeTree")
        if group_type != "GeometryNodeTree":
            raise ValueError("Geometry Nodes modifier requires a GeometryNodeTree")
        return _new_geometry_node_group(modifier, name)
    return modifier.node_group


def _socket(sockets, token):
    matches = [item for item in sockets
               if item.name == str(token) or getattr(item, "identifier", None) == str(token)]
    if len(matches) != 1:
        raise ValueError("Socket not found or ambiguous: " + str(token))
    return matches[0]


def _finite_value(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(float(value)):
            raise ValueError("Socket numeric values must be finite")
    if isinstance(value, list):
        for item in value:
            _finite_value(item)
    return value


def apply_node_graph_operations(spec):
    """Apply bounded node graph edits using Blender's native node API."""
    tree = _tree(spec.get("owner_kind"), spec.get("owner_name"), spec.get("tree_type"))
    operations = spec.get("operations")
    if not isinstance(operations, list) or not operations or len(operations) > MAX_NODE_OPS:
        raise ValueError("Node graph operations must contain 1-100 operations")
    results = []
    for item in operations:
        action = str(item.get("action", "")).lower()
        if action == "add_node":
            node_type = str(item.get("node_type", ""))
            if not node_type.startswith(("ShaderNode", "CompositorNode", "GeometryNode", "Node")):
                raise ValueError("Node type is outside the supported Blender node namespaces")
            node = tree.nodes.new(node_type)
            node.name = str(item.get("node_name", node.name))[:80]
            if "location" in item:
                location = item["location"]
                if not isinstance(location, (list, tuple)) or len(location) != 2:
                    raise ValueError("Node location must contain two numbers")
                node.location = (float(location[0]), float(location[1]))
            results.append({"action": action, "node_name": node.name, "node_type": node.bl_idname})
        elif action == "set_input":
            node = tree.nodes.get(str(item.get("node_name", "")))
            if node is None:
                raise ValueError("Node not found: " + str(item.get("node_name")))
            socket = _socket(node.inputs, item.get("socket"))
            if not hasattr(socket, "default_value"):
                raise ValueError("Input socket has no editable default value")
            value = _finite_value(item.get("value"))
            try:
                socket.default_value = value
            except (TypeError, ValueError, AttributeError) as exc:
                raise ValueError("Value is incompatible with socket: " + str(exc))
            results.append({"action": action, "node_name": node.name, "socket": socket.name})
        elif action == "link":
            source = tree.nodes.get(str(item.get("from_node", "")))
            target = tree.nodes.get(str(item.get("to_node", "")))
            if source is None or target is None:
                raise ValueError("Both source and target nodes must exist")
            output = _socket(source.outputs, item.get("from_socket"))
            input_socket = _socket(target.inputs, item.get("to_socket"))
            if output.type != input_socket.type and "CUSTOM" not in {output.type, input_socket.type}:
                raise ValueError("Socket types do not match: %s -> %s" % (output.type, input_socket.type))
            tree.links.new(output, input_socket)
            results.append({"action": action, "from_node": source.name,
                            "from_socket": output.name, "to_node": target.name,
                            "to_socket": input_socket.name})
        else:
            raise ValueError("Unsupported node graph action: " + action)
    return {"owner_kind": str(spec["owner_kind"]).upper(),
            "owner_name": str(spec["owner_name"]), "tree_name": tree.name,
            "operation_count": len(results), "results": results}
