"""Controlled editing of native Blender node graphs for AI agents."""
import math
import bpy

MAX_NODE_OPS = 100
OWNER_KINDS = {"MATERIAL", "WORLD", "COMPOSITOR", "GEOMETRY_NODES"}
INTERFACE_SOCKET_TYPES = {
    "NodeSocketGeometry", "NodeSocketFloat", "NodeSocketInt",
    "NodeSocketBool", "NodeSocketVector", "NodeSocketColor",
    "NodeSocketString", "NodeSocketMaterial", "NodeSocketObject",
    "NodeSocketCollection", "NodeSocketRotation",
}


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
            raise ValueError("Numeric values must be finite")
    elif isinstance(value, (list, tuple)):
        for item in value:
            _finite_value(item)
    return value


def _remove_link(tree, item):
    source = tree.nodes.get(str(item.get("from_node", "")))
    target = tree.nodes.get(str(item.get("to_node", "")))
    if source is None or target is None:
        raise ValueError("Both link endpoint nodes must exist")
    output = _socket(source.outputs, item.get("from_socket"))
    input_socket = _socket(target.inputs, item.get("to_socket"))
    matches = [link for link in tree.links
               if link.from_socket == output and link.to_socket == input_socket]
    if len(matches) != 1:
        raise ValueError("Exact node link not found or ambiguous")
    tree.links.remove(matches[0])
    return {"action": "remove_link", "from_node": source.name,
            "from_socket": output.name, "to_node": target.name,
            "to_socket": input_socket.name}


def _set_node_property(tree, item):
    node = tree.nodes.get(str(item.get("node_name", "")))
    if node is None:
        raise ValueError("Node not found: " + str(item.get("node_name", "")))
    prop = str(item.get("property", "")).lower()
    value = item.get("value")
    if prop == "label":
        if not isinstance(value, str) or len(value) > 120:
            raise ValueError("Node label must be text of at most 120 characters")
    elif prop in {"mute", "hide"}:
        if not isinstance(value, bool):
            raise ValueError("Node %s must be boolean" % prop)
    elif prop == "width":
        value = float(_finite_value(value))
        if not 50.0 <= value <= 1000.0:
            raise ValueError("Node width must be between 50 and 1000")
    elif prop == "location":
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError("Node location must contain two numbers")
        value = tuple(float(_finite_value(part)) for part in value)
    else:
        raise ValueError("Node property is not in the editable allowlist: " + prop)
    setattr(node, prop, value)
    return {"action": "set_node_property", "node_name": node.name,
            "property": prop, "value": list(value) if prop == "location" else value}


def _add_interface_socket(tree, item):
    if getattr(tree, "bl_idname", "") != "GeometryNodeTree":
        raise ValueError("Interface sockets are currently supported only for Geometry Nodes")
    name = str(item.get("name", "")).strip()
    direction = str(item.get("in_out", "INPUT")).upper()
    socket_type = str(item.get("socket_type", ""))
    if not name or len(name) > 80:
        raise ValueError("Interface socket name must contain 1-80 characters")
    if direction not in {"INPUT", "OUTPUT"}:
        raise ValueError("Interface socket direction must be INPUT or OUTPUT")
    if socket_type not in INTERFACE_SOCKET_TYPES:
        raise ValueError("Unsupported Geometry Nodes interface socket type: " + socket_type)
    if hasattr(tree, "interface"):
        existing = [entry for entry in tree.interface.items_tree
                    if getattr(entry, "item_type", "") == "SOCKET"
                    and entry.name == name and entry.in_out == direction]
        if existing:
            raise ValueError("Interface socket already exists: " + name)
        socket = tree.interface.new_socket(name=name, in_out=direction, socket_type=socket_type)
    else:
        sockets = tree.inputs if direction == "INPUT" else tree.outputs
        if sockets.get(name):
            raise ValueError("Interface socket already exists: " + name)
        socket = sockets.new(socket_type, name)
    if "default_value" in item and hasattr(socket, "default_value"):
        value = _finite_value(item["default_value"])
        try:
            socket.default_value = value
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError("Interface default is incompatible: " + str(exc))
    return {"action": "add_interface_socket", "name": socket.name,
            "in_out": direction, "socket_type": socket_type}


def _interface_socket(tree, item):
    if getattr(tree, "bl_idname", "") != "GeometryNodeTree" or not hasattr(tree, "interface"):
        raise ValueError("Interface socket editing requires the modern Geometry Nodes interface API")
    token = str(item.get("socket_id") or item.get("name") or "")
    direction = str(item.get("in_out", "INPUT")).upper()
    matches = [entry for entry in tree.interface.items_tree
               if getattr(entry, "item_type", "") == "SOCKET"
               and entry.in_out == direction
               and (entry.identifier == token or entry.name == token)]
    if len(matches) != 1:
        raise ValueError("Geometry Nodes interface socket not found or ambiguous: " + token)
    return matches[0]


def _set_interface_default(tree, item):
    socket = _interface_socket(tree, item)
    if not hasattr(socket, "default_value"):
        raise ValueError("Interface socket does not support a default value")
    value = _finite_value(item.get("value"))
    try:
        socket.default_value = value
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("Interface default is incompatible: " + str(exc))
    return {"action": "set_interface_default", "socket_id": socket.identifier,
            "name": socket.name, "in_out": socket.in_out}


def _rename_interface_socket(tree, item):
    socket = _interface_socket(tree, item)
    new_name = item.get("new_name")
    if not isinstance(new_name, str) or not new_name.strip() or len(new_name) > 80:
        raise ValueError("New interface socket name must contain 1-80 characters")
    if any(entry != socket and getattr(entry, "item_type", "") == "SOCKET"
           and entry.in_out == socket.in_out and entry.name == new_name
           for entry in tree.interface.items_tree):
        raise ValueError("An interface socket with that name already exists")
    old_name = socket.name
    socket.name = new_name.strip()
    return {"action": "rename_interface_socket", "socket_id": socket.identifier,
            "old_name": old_name, "name": socket.name, "in_out": socket.in_out}


def _remove_interface_socket(tree, item, approved_effects):
    if "destructive" not in approved_effects:
        raise ValueError("remove_interface_socket requires explicit destructive approval")
    socket = _interface_socket(tree, item)
    result = {"action": "remove_interface_socket", "socket_id": socket.identifier,
              "name": socket.name, "in_out": socket.in_out}
    tree.interface.remove(socket)
    return result


def apply_node_graph_operations(spec):
    """Apply bounded node graph edits using Blender's native node API."""
    tree = _tree(spec.get("owner_kind"), spec.get("owner_name"), spec.get("tree_type"))
    operations = spec.get("operations")
    if not isinstance(operations, list) or not operations or len(operations) > MAX_NODE_OPS:
        raise ValueError("Node graph operations must contain 1-100 operations")
    results = []
    for item in operations:
        if not isinstance(item, dict):
            raise ValueError("Each node graph operation must be an object")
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
                node.location = tuple(float(_finite_value(part)) for part in location)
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
        elif action == "remove_link":
            results.append(_remove_link(tree, item))
        elif action == "set_node_property":
            results.append(_set_node_property(tree, item))
        elif action == "add_interface_socket":
            results.append(_add_interface_socket(tree, item))
        elif action == "set_interface_default":
            results.append(_set_interface_default(tree, item))
        elif action == "rename_interface_socket":
            results.append(_rename_interface_socket(tree, item))
        elif action == "remove_interface_socket":
            results.append(_remove_interface_socket(tree, item, spec.get("approved_effects", [])))
        elif action == "remove_node":
            if "destructive" not in spec.get("approved_effects", []):
                raise ValueError("remove_node requires explicit destructive approval")
            node = tree.nodes.get(str(item.get("node_name", "")))
            if node is None:
                raise ValueError("Node not found: " + str(item.get("node_name", "")))
            node_name = node.name
            tree.nodes.remove(node)
            results.append({"action": action, "node_name": node_name})
        else:
            raise ValueError("Unsupported node graph action: " + action)
    return {"owner_kind": str(spec["owner_kind"]).upper(),
            "owner_name": str(spec["owner_name"]), "tree_name": tree.name,
            "operation_count": len(results), "results": results}
