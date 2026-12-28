"""Read-only inspection of Blender material, world, compositor and Geometry Nodes graphs."""
import json


def _plain(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    try:
        return [_plain(item) for item in value]
    except TypeError:
        return str(value)


def _socket_report(socket):
    item = {
        "name": socket.name,
        "identifier": getattr(socket, "identifier", socket.name),
        "type": getattr(socket, "type", None),
        "enabled": getattr(socket, "enabled", True),
        "is_linked": bool(getattr(socket, "is_linked", False)),
    }
    if hasattr(socket, "default_value"):
        try:
            item["default_value"] = _plain(socket.default_value)
        except Exception:
            item["default_value"] = None
    return item


def inspect_node_tree(tree, owner_kind, owner_name):
    if tree is None:
        return None
    nodes = []
    for node in tree.nodes:
        nodes.append({
            "name": node.name,
            "label": node.label,
            "type": node.bl_idname,
            "location": [float(node.location.x), float(node.location.y)],
            "mute": bool(node.mute),
            "inputs": [_socket_report(socket) for socket in node.inputs],
            "outputs": [_socket_report(socket) for socket in node.outputs],
        })
    links = [{
        "from_node": link.from_node.name,
        "from_socket": link.from_socket.name,
        "to_node": link.to_node.name,
        "to_socket": link.to_socket.name,
        "is_valid": bool(getattr(link, "is_valid", True)),
    } for link in tree.links]
    interface_items = []
    if getattr(tree, "bl_idname", "") == "GeometryNodeTree":
        if hasattr(tree, "interface"):
            for socket in tree.interface.items_tree:
                if getattr(socket, "item_type", "") == "SOCKET":
                    entry = {
                        "name": socket.name,
                        "identifier": getattr(socket, "identifier", socket.name),
                        "in_out": getattr(socket, "in_out", None),
                        "socket_type": getattr(socket, "socket_type", None),
                    }
                    if hasattr(socket, "default_value"):
                        try:
                            entry["default_value"] = _plain(socket.default_value)
                        except Exception:
                            entry["default_value"] = None
                    interface_items.append(entry)
        else:
            for direction, sockets in (("INPUT", tree.inputs), ("OUTPUT", tree.outputs)):
                for socket in sockets:
                    entry = {"name": socket.name, "identifier": socket.identifier,
                             "in_out": direction, "socket_type": socket.bl_socket_idname}
                    if hasattr(socket, "default_value"):
                        entry["default_value"] = _plain(socket.default_value)
                    interface_items.append(entry)
    return {
        "owner_kind": owner_kind,
        "owner_name": owner_name,
        "tree_name": tree.name,
        "interface": interface_items,
        "tree_type": getattr(tree, "bl_idname", None),
        "node_count": len(nodes),
        "link_count": len(links),
        "nodes": nodes,
        "links": links,
    }


def build_node_graph_report():
    """Return a JSON-safe inventory of node graphs without changing Blender data."""
    import bpy

    graphs = []
    for material in bpy.data.materials:
        if material.use_nodes:
            graphs.append(inspect_node_tree(material.node_tree, "MATERIAL", material.name))
    for world in bpy.data.worlds:
        if world.use_nodes:
            graphs.append(inspect_node_tree(world.node_tree, "WORLD", world.name))
    scene = bpy.context.scene
    if scene.use_nodes:
        graphs.append(inspect_node_tree(scene.node_tree, "COMPOSITOR", scene.name))
    for obj in bpy.data.objects:
        for modifier in obj.modifiers:
            if modifier.type == "NODES" and modifier.node_group:
                graphs.append(inspect_node_tree(modifier.node_group, "GEOMETRY_NODES", obj.name + "/" + modifier.name))
    report = {
        "schema_version": "1.0",
        "report_kind": "blender_node_graph_inventory",
        "blender_version": bpy.app.version_string,
        "graph_count": len(graphs),
        "graphs": graphs,
    }
    json.dumps(report, allow_nan=False)
    return report
