"""Review mutually exclusive move routes before a manual run."""

from datetime import datetime
from pathlib import Path

from file_conditions import file_matcher


def move_destination(node, source, state):
    folder = Path(node["destination"])
    if node.get("by_month"):
        folder /= datetime.fromtimestamp(state[3] / 1e9).strftime("%Y-%m")
    return folder / source


def move_routes(nodes, outgoing, root):
    """Recognize a first-match chain of condition-to-move routes."""
    routes = []
    current = outgoing.get((root, "next"))
    while current is not None and nodes[current]["type"] in ("condition", "filter"):
        rule = nodes[current]
        port = "yes" if rule["type"] == "condition" else "next"
        target = outgoing.get((current, port))
        if target is None or nodes[target]["type"] != "move" or (target, "next") in outgoing:
            return []
        routes.append((rule, nodes[target]))
        current = outgoing.get((current, "no"))
    if current is not None and nodes[current]["type"] != "leave":
        return []
    return routes


def review_routes(nodes, outgoing, root, files, approvals, read_text=None):
    routes = move_routes(nodes, outgoing, root)
    tests = [(move, file_matcher(rule, read_text=read_text), file_matcher(rule, typo=True, read_text=read_text))
             for rule, move in routes]
    choices, accepted = [], {}
    for name, state in files.items() if tests else ():
        exact = [move for move, matches, _ in tests if matches(name, state[2])]
        similar = [move for move, _, near in tests if near(name, state[2])] if not exact else []
        if len(exact) < 2 and not similar:
            continue
        options = [
            {"node": move["id"], "destination": str(move_destination(move, name, state))}
            for move in exact or similar
        ]
        default = exact[0]["id"] if exact else ""
        if name in approvals:
            selected = approvals[name]
            if selected and not any(option["node"] == selected for option in options):
                raise ValueError("A route selection is no longer available. Preview the workflow again.")
            accepted[name] = selected
        choices.append({"source": name, "kind": "overlap" if exact else "similar", "options": options,
                        "selected": accepted.get(name, default)})
    if accepted.keys() != approvals.keys():
        raise ValueError("The files or routes changed. Preview the workflow again.")
    return choices, accepted, {rule["id"]: move["id"] for rule, move in routes}
