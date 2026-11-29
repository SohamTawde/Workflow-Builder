"""Versioned workflow graphs and their structural validation."""

import math
import re
from pathlib import PureWindowsPath

from file_conditions import NAME_MATCHES, extensions_list, filename_text, validate_groups
from path_policy import PROTECTED_ROOT_NAMES, LOCATION_WARNING, ProtectedPathError, check_windows_path

VERSION = 1
OUTPUTS = {
    "trigger": ("next",),
    "filter": ("next",),
    "condition": ("yes", "no"),
    "report": ("next",),
    "organize": ("next",),
    "move": ("next",),
    "rename": ("next",),
    "duplicates": ("next",),
    "leave": (),
}
ID = re.compile(r"[a-zA-Z0-9_-]{1,64}")
INVALID_FOLDER_CHARACTERS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", re.I)


def required_text(obj, key, label):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Enter {label}.")
    return value.strip()


def parse_extensions(obj):
    return ", ".join(extensions_list(obj.get("extensions")))


def file_rules(obj):
    if "rules" in obj:
        return {"rules": validate_groups(obj["rules"])}
    rules = {}
    extensions = obj.get("extensions")
    if extensions is not None and (not isinstance(extensions, str) or extensions.strip()):
        rules["extensions"] = parse_extensions(obj)
    keyword = obj.get("filename")
    if keyword is not None and (not isinstance(keyword, str) or keyword.strip()):
        keyword = filename_text(keyword)
        mode = obj.get("name_match", "contains")
        if mode not in NAME_MATCHES:
            raise ValueError("Choose how the filename should match.")
        rules.update(filename=keyword, name_match=mode)
    if not rules:
        raise ValueError("Enter a file extension or filename match.")
    return rules


def child_folder(obj):
    name = required_text(obj, "destination", "a destination subfolder")
    windows_path = PureWindowsPath(name)
    if windows_path.is_absolute():
        check_windows_path(windows_path)
    if (len(name) > 100 or name.endswith(".") or INVALID_FOLDER_CHARACTERS.search(name)
            or RESERVED_DEVICE.fullmatch(name)):
        raise ValueError("Enter one folder name, such as Receipts.")
    if name.casefold() in PROTECTED_ROOT_NAMES | {"appdata"}:
        raise ProtectedPathError(LOCATION_WARNING)
    return name


def to_graph(workflow):
    """Adapt the original ordered list without changing its execution order."""
    if "graph" in workflow:
        return workflow
    steps = [{"type": "trigger"}, *workflow["steps"]]
    nodes = [
        {"id": f"step-{index}", **step, "x": index * 270, "y": 0}
        for index, step in enumerate(steps)
    ]
    edges = [
        {"source": parent["id"], "port": "next", "target": child["id"]}
        for parent, child in zip(nodes, nodes[1:])
    ]
    return {
        **{key: value for key, value in workflow.items() if key != "steps"},
        "graph": {"version": VERSION, "nodes": nodes, "edges": edges},
    }


def graph_index(graph):
    nodes = {node["id"]: node for node in graph["nodes"]}
    outgoing = {(edge["source"], edge["port"]): edge["target"] for edge in graph["edges"]}
    root = next(node["id"] for node in nodes.values() if node["type"] == "trigger")
    return nodes, outgoing, root


def validate_graph(raw, partial=False):
    if not isinstance(raw, dict) or raw.get("version") != VERSION:
        raise ValueError("This workflow graph version is unsupported.")
    raw_nodes, raw_edges = raw.get("nodes"), raw.get("edges")
    if not isinstance(raw_nodes, list) or not (1 if partial else 2) <= len(raw_nodes) <= 100:
        raise ValueError("Add a trigger and at least one action. A workflow supports up to 100 steps.")
    if not isinstance(raw_edges, list) or len(raw_edges) >= len(raw_nodes):
        raise ValueError("Connect each step to one input.")

    nodes = {}
    roots = []
    for raw_node in raw_nodes:
        if not isinstance(raw_node, dict):
            raise ValueError("Each step needs a valid configuration.")
        node_id, action = raw_node.get("id"), raw_node.get("type")
        if not isinstance(node_id, str) or not ID.fullmatch(node_id) or node_id in nodes:
            raise ValueError("Each step needs a unique ID.")
        if not isinstance(action, str) or action not in OUTPUTS:
            raise ValueError("Choose a supported action.")
        x, y = raw_node.get("x"), raw_node.get("y")
        if not all(type(value) in (float, int) and abs(value) <= 100000 and math.isfinite(value)
                   for value in (x, y)):
            raise ValueError("A step has an invalid canvas position.")
        node = {"id": node_id, "type": action, "x": x, "y": y}
        if action == "trigger":
            roots.append(node_id)
        elif action in ("condition", "filter"):
            node.update(file_rules(raw_node))
        elif action == "report":
            node["title"] = required_text(raw_node, "title", "a report title")
        elif action == "move":
            node["destination"] = child_folder(raw_node)
            node["by_month"] = raw_node.get("by_month") is True
        elif action == "rename":
            prefix = required_text(raw_node, "prefix", "a filename prefix")
            if len(prefix) > 60 or INVALID_FOLDER_CHARACTERS.search(prefix) or prefix.endswith("."):
                raise ValueError("Enter a filename prefix without Windows-reserved characters.")
            first = raw_node.get("first", 1)
            if type(first) is not int or not 1 <= first <= 99999:
                raise ValueError("Enter a starting number from 1 to 99,999.")
            node.update(prefix=prefix, first=first)
        nodes[node_id] = node

    if len(roots) != 1:
        raise ValueError("Use exactly one trigger.")
    root = roots[0]
    edges, inputs, outgoing = [], set(), {}
    for raw_edge in raw_edges:
        if not isinstance(raw_edge, dict):
            raise ValueError("Each connection needs a source and destination.")
        source, port, target = (raw_edge.get(key) for key in ("source", "port", "target"))
        if not all(isinstance(value, str) for value in (source, port, target)):
            raise ValueError("Each connection needs a source and destination.")
        if (source not in nodes or target not in nodes or source == target or target == root
                or target in inputs or port not in OUTPUTS[nodes[source]["type"]]
                or (source, port) in outgoing):
            raise ValueError("Each input and output can have one connection. The trigger has no input.")
        inputs.add(target)
        outgoing[source, port] = target
        edges.append({"source": source, "port": port, "target": target})

    visited = set()

    def visit(node_id, already_moves=False):
        node_type = nodes[node_id]["type"]
        moves = node_type in ("move", "organize", "rename")
        if already_moves and moves:
            raise ValueError("Use one move or rename action per route.")
        if already_moves and node_type == "duplicates":
            raise ValueError("Place Find exact duplicates before a move or rename on its route.")
        visited.add(node_id)
        for port in OUTPUTS[node_type]:
            child = outgoing.get((node_id, port))
            if child is not None:
                visit(child, already_moves or moves)
            elif not partial and node_type in ("trigger", "condition"):
                raise ValueError("Connect the trigger and both outputs of every If / Else step.")

    visit(root)
    if len(visited) != len(nodes):
        raise ValueError("Connect all steps to the trigger. Loops are unsupported.")
    return {"version": VERSION, "nodes": list(nodes.values()), "edges": edges}


def upstream_graph(raw, target):
    """Keep just the connected path from the trigger to the selected step."""
    if not isinstance(raw, dict) or raw.get("version") != VERSION:
        raise ValueError("This workflow graph version is unsupported.")
    nodes, edges = raw.get("nodes"), raw.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list) or len(nodes) > 100 or len(edges) > 100:
        raise ValueError("Choose a valid workflow graph.")
    if not isinstance(target, str):
        raise ValueError("Select a step to test.")
    path, connections = [], []
    cursor = target
    while cursor is not None:
        candidates = [node for node in nodes if isinstance(node, dict) and node.get("id") == cursor]
        if len(candidates) != 1 or any(node["id"] == cursor for node in path):
            raise ValueError("Connect the selected step to the trigger before testing it.")
        node = candidates[0]
        path.append(node)
        incoming = [edge for edge in edges if isinstance(edge, dict) and edge.get("target") == cursor]
        if node.get("type") == "trigger" and not incoming:
            break
        if len(incoming) != 1 or not isinstance(incoming[0].get("source"), str):
            raise ValueError("Connect the selected step to the trigger before testing it.")
        connections.append(incoming[0])
        cursor = incoming[0]["source"]
    return {"version": VERSION, "nodes": path[::-1], "edges": connections[::-1]}
