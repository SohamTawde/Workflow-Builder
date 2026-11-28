"""Turn supported English file requests into editable, inactive workflow drafts."""

import re
from pathlib import Path, PureWindowsPath

from condition_prompt import file_selector, label
from graph import validate_graph
from path_policy import check_windows_path

HELP = (
    "Describe a file action or separate multiple move routes with semicolons. Try “Move PDFs with invoice in the name into Invoices”, "
    "“Group files that start with IMG into Photos”, or “Create a report of CSV files”."
)


def divide(text, separator):
    pieces = re.split(r"""("[^"]*"|'[^']*')""", text)
    for index in range(0, len(pieces), 2):
        match = re.search(separator, pieces[index], re.IGNORECASE)
        if match:
            return ("".join(pieces[:index]) + pieces[index][:match.start()],
                    pieces[index][match.end():] + "".join(pieces[index + 1:]))
    return text, ""


def source_folder(text):
    prefix = re.match(r"""from\s+(?:(?:this|the)\s+)?(?:(?:path|folder)\s+)?(["'])(.+?)\1\s*[,;:]?\s+""", text, re.I)
    if not prefix:
        if text.lower().startswith("from "):
            raise ValueError("Put the full source folder path in quotes, then describe the action.")
        return "", text
    folder = prefix[2]
    windows_path = PureWindowsPath(folder)
    if windows_path.is_absolute():
        check_windows_path(windows_path)
    elif not Path(folder).is_absolute():
        raise ValueError("Enter the full source folder path.")
    return folder, text[prefix.end():]


def make_draft(prompt):
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 500:
        raise ValueError("Enter a short request up to 500 characters.")
    text = prompt.strip().translate(str.maketrans("\u201c\u201d\u2018\u2019", chr(34) * 2 + chr(39) * 2)).rstrip(".?!")
    if len(text) > 2 and text[0] == text[-1] and text[0] in (chr(34), chr(39)) and text[1:6].lower() == "from ":
        text = text[1:-1].strip()
    pieces = re.split(r"""("[^"]*"|'[^']*')""", text)
    text = "".join(piece if index % 2 else re.sub(r"\s+", " ", piece)
                   for index, piece in enumerate(pieces)).strip()
    trigger, minutes = "manual", 30
    timing = re.match(r"(when new files arrive|every week|every day)\s*[,;:]\s*", text, re.I)
    if timing:
        trigger, minutes = {
            "when new files arrive": ("watch", 30), "every week": ("interval", 10080),
            "every day": ("interval", 1440),
        }[timing[1].lower()]
        text = text[timing.end():]

    folder, text = source_folder(text)
    clauses = split_routes(text)
    parsed = [parse_action(clause) for clause in clauses]
    if len(parsed) > 1:
        graph = route_graph(parsed)
        name = "Route files to " + ", ".join(action["destination"] for _, action, _ in parsed)
        return make_workflow(name, folder, trigger, minutes, graph)
    rules, action, name = parsed[0]

    nodes = [{"id": "start", "type": "trigger", "x": 0, "y": 0}]
    if rules:
        nodes.extend([
            {"id": "match", "type": "condition", "x": 270, "y": 0, **rules},
            {"id": "action", **action, "x": 560, "y": -103},
            {"id": "leave", "type": "leave", "x": 560, "y": 103},
        ])
        edges = [
            {"source": "start", "port": "next", "target": "match"},
            {"source": "match", "port": "yes", "target": "action"},
            {"source": "match", "port": "no", "target": "leave"},
        ]
    else:
        nodes.append({"id": "action", **action, "x": 270, "y": 0})
        edges = [{"source": "start", "port": "next", "target": "action"}]
    return make_workflow(name, folder, trigger, minutes, {"version": 1, "nodes": nodes, "edges": edges})


def make_workflow(name, folder, trigger, minutes, graph):
    return {
        "name": name[:120], "folder": folder, "trigger": trigger, "minutes": minutes, "enabled": False,
        "notify": False, "graph": validate_graph(graph),
    }


def split_routes(text):
    clauses = []
    separator = (r"(?:\s*;\s*(?:then\s+)?|,\s+(?:(?:and|then)\s+)?|\s+(?:and|then)\s+)"
                 r"(?=(?:move|put|place|group|sort|file|pick|select|leave)\s+(?!them\b))")
    while True:
        clause, remainder = divide(text, separator)
        clauses.append(clause.strip())
        if not remainder:
            return clauses
        if re.fullmatch(r"leave\s+(?:everything else|(?:all\s+)?(?:the\s+)?(?:other|remaining) files)"
                        r"\s+(?:alone|in place|where (?:it is|they are)|unchanged)", remainder, re.I):
            return clauses
        text = remainder


def move_selector(subject):
    subject = re.sub(r"^the\s+", "", subject.strip(), flags=re.I)
    if re.fullmatch(r"\S+\.[a-zA-Z0-9]{1,8}", subject):
        return {"filename": subject, "name_match": "equals"}
    # A quoted filename is an exact name, with the typo review still available.
    if re.fullmatch(r"""(?:file\s+)?(?:"[^"]+"|'[^']+')""", subject, re.I):
        filename = label(re.sub(r"^file\s+", "", subject, flags=re.I), "filename")
        return {"filename": filename, "name_match": "equals"}
    return file_selector(subject)


def route_graph(parsed):
    if len(parsed) > 8 or any(not rules or action["type"] != "move" for rules, action, _ in parsed):
        raise ValueError("Use up to eight move routes, each with its own file condition and destination.")
    nodes = [{"id": "start", "type": "trigger", "x": 0, "y": 0}]
    edges = [{"source": "start", "port": "next", "target": "route-1"}]
    for index, (rules, action, _) in enumerate(parsed, 1):
        route, move = f"route-{index}", f"move-{index}"
        y = (index - 1) * 150
        nodes.extend([
            {"id": route, "type": "condition", "x": 270, "y": y, **rules},
            {"id": move, **action, "x": 560, "y": y - 65},
        ])
        edges.extend([
            {"source": route, "port": "yes", "target": move},
            {"source": route, "port": "no", "target": f"route-{index + 1}" if index < len(parsed) else "leave"},
        ])
    nodes.append({"id": "leave", "type": "leave", "x": 560, "y": len(parsed) * 150 - 65})
    return {"version": 1, "nodes": nodes, "edges": edges}


def parse_action(text):
    move = re.fullmatch(r"(move|put|place|group|sort|file|pick|select)\s+(.+)", text, re.I)
    rename = re.fullmatch(r"rename\s+(.+)", text, re.I)
    report = re.fullmatch(r"(?:create|make|generate)\s+(?:a\s+)?(?:csv\s+)?report"
                          r"(?:\s+(?:of|for|on)\s+(.+))?", text, re.I)
    if move:
        subject, destination = divide(move[2], r"\s+and\s+(?:put|place|move)(?:\s+them)?\s+(?:in|into|to)\s+")
        if not destination and move[1].lower() not in ("pick", "select"):
            subject, destination = divide(move[2], r"\s+(?:into|to)\s+")
        if not destination and move[1].lower() in ("pick", "select"):
            raise ValueError("Add where to put the files, for example: and put them into Invoices.")
        rules = move_selector(subject)
        destination = re.sub(r"^(?:(?:a|the)\s+)?(?:new\s+)?(?:sub)?folder\s+(?:called|named)\s+",
                             "", destination, flags=re.I)
        if destination:
            destination = label(destination, "folder name")
        elif move[1].lower() == "group":
            destination = rules.get("filename", "")
        if not destination:
            raise ValueError("Include a destination folder, for example “into Invoices”.")
        action, name = {"type": "move", "destination": destination}, "File into " + destination
    elif rename:
        subject, prefix = divide(rename[1], r"\s+(?:using|with)\s+(?:the\s+)?prefix\s+")
        if not prefix:
            raise ValueError("Include a filename prefix, for example “using prefix Trip”.")
        rules = file_selector(subject)
        prefix = label(prefix, "filename prefix")
        action, name = {"type": "rename", "prefix": prefix, "first": 1}, "Rename as " + prefix
    elif report:
        rules = file_selector(report[1]) if report[1] else {}
        action, name = {"type": "report", "title": "File inventory"}, "File inventory report"
    else:
        raise ValueError(HELP)
    return rules, action, name
