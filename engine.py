"""Plan and execute local file workflows."""

import hashlib
import json
import os
import re
import stat
import time
from collections import Counter, defaultdict
from contextlib import contextmanager
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from documents import extract_document, MAX_DOCUMENT_BYTES, SUPPORTED_DOCUMENTS
from file_conditions import file_evaluator
from route_review import move_destination, review_routes
from graph import OUTPUTS, graph_index, parse_extensions, required_text, to_graph, validate_graph
from path_policy import (
    FILE_WARNING,
    LOCATION_WARNING,
    ProtectedPathError,
    has_windows_attribute,
    is_protected_file,
    open_regular_file,
    resolve_workflow_folder,
)

CATEGORIES = {
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".heic"},
    "Documents": {".pdf", ".docx", ".doc", ".txt", ".md", ".xlsx", ".csv", ".pptx"},
    "Media": {".mp3", ".wav", ".mp4", ".mov", ".mkv"},
    "Archives": {".zip", ".7z", ".rar", ".tar", ".gz"},
}
SORTED_FOLDER = "Sorted files"


def validate(data, protected, partial=False):
    if not isinstance(data, dict):
        raise ValueError("Expected a workflow.")
    name = required_text(data, "name", "a workflow name")
    folder = Path(required_text(data, "folder", "an absolute folder path"))
    if not folder.is_absolute():
        raise ValueError("Enter an absolute folder path, such as C:\\Users\\You\\Downloads.")
    folder = resolve_workflow_folder(folder)
    if folder in protected or any(folder.is_relative_to(root / name) for root in protected
                                  for name in ("web", "tools", "pypdf", "runtime")):
        raise ValueError("Choose a folder outside the app's own files.")

    trigger = data.get("trigger")
    if trigger not in ("manual", "interval", "watch"):
        raise ValueError("Choose a trigger.")
    minutes = data.get("minutes", 30)
    if trigger == "interval" and (type(minutes) is not int or not 1 <= minutes <= 10080):
        raise ValueError("Enter a schedule interval between 1 and 10,080 minutes.")
    enabled = trigger != "manual" and data.get("enabled") is True

    workflow = {"name": name, "folder": str(folder), "trigger": trigger,
                "minutes": minutes if trigger == "interval" else 30, "enabled": enabled,
                "notify": data.get("notify") is True}
    if "graph" in data:
        return {**workflow, "graph": validate_graph(data["graph"], partial=partial)}

    raw_steps = data.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ValueError("Add at least one action.")
    steps = []
    for step in raw_steps:
        action = step.get("type") if isinstance(step, dict) else None
        if action == "filter":
            steps.append({"type": action, "extensions": parse_extensions(step)})
        elif action == "report":
            steps.append({"type": action, "title": required_text(step, "title", "a report title")})
        elif action == "organize":
            steps.append({"type": action})
        else:
            raise ValueError("Choose a supported action.")
    workflow = to_graph({**workflow, "steps": steps})
    workflow["graph"] = validate_graph(workflow["graph"])
    return workflow


def file_state(path):
    if is_protected_file(path):
        raise ProtectedPathError(FILE_WARNING)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or has_windows_attribute(info, stat.FILE_ATTRIBUTE_REPARSE_POINT):
        return None
    if is_protected_file(path, info):
        raise ProtectedPathError(FILE_WARNING)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
            getattr(info, "st_birthtime_ns", info.st_ctime_ns))


def check_directory(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if has_windows_attribute(info, stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ProtectedPathError(LOCATION_WARNING)
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"Choose a different folder. The destination is blocked by {path}.")
    if os.name == "nt":
        resolve_workflow_folder(path)


def category(extension):
    return next((name for name, types in CATEGORIES.items() if extension in types), "Other")


def scan_folder(path):
    folder = resolve_workflow_folder(Path(path))
    if not folder.is_dir():
        raise ValueError(f"Folder does not exist or is inaccessible: {folder}")
    files = {}
    protected_count = 0
    for path in sorted(folder.iterdir(), key=lambda item: (item.name.casefold(), item.name)):
        try:
            state = file_state(path)
        except FileNotFoundError:
            continue
        except ProtectedPathError:
            protected_count += 1
            continue
        if state is not None:
            files[path.name] = state
    return folder, files, protected_count


def plan(workflow, timings=None, scan=None, selected=None, approvals=None, *,
         explain=False, inspection=None, duplicate_approvals=None):
    scan_started = time.perf_counter()
    folder, files, protected_count = scan if scan is not None else scan_folder(workflow["folder"])
    if selected is not None:
        files = {name: state for name, state in files.items() if name in selected}
    output = {
        "folder": str(folder), "files_scanned": len(files), "steps": [], "moves": [], "skipped": [],
    }
    if protected_count:
        output["warnings"] = [FILE_WARNING]

    workflow = to_graph(workflow)
    nodes, outgoing, root = graph_index(workflow["graph"])
    duplicate_approvals = duplicate_approvals or {}
    seen_groups = set()
    document_checks = {}
    explanation_budget = 1000

    @lru_cache(maxsize=16)
    def read_text(name):
        if Path(name).suffix.casefold() not in SUPPORTED_DOCUMENTS:
            return None, "Document search supports PDF, DOCX and XLSX files."
        if files[name][2] > MAX_DOCUMENT_BYTES:
            return None, "The document is larger than the 24 MiB search limit."
        try:
            with read_scanned_file(folder, name, files[name]) as stream:
                contents = stream.read(MAX_DOCUMENT_BYTES + 1)
            if len(contents) > MAX_DOCUMENT_BYTES:
                return None, "The document is larger than the 24 MiB search limit."
            document_checks[name] = hashlib.sha256(contents).hexdigest()
            text = extract_document(BytesIO(contents), name)
        except ImportError:
            return None, "PDF search requires the pypdf dependency."
        except Exception as error:
            # Parser failures and changed files must never qualify an inverted rule.
            if type(error) is ValueError:
                return None, str(error)
            return None, "The document could not be read. It may be damaged or have changed."
        return text, None

    accepted, reviewed_nodes = {}, {}
    choices_by_file = {}
    if approvals is not None:
        choices, accepted, reviewed_nodes = review_routes(nodes, outgoing, root, files, approvals, read_text)
        if choices:
            output["route_choices"] = choices
            choices_by_file = {choice["source"]: choice for choice in choices}
    checked_destinations = set()
    reserved_targets = set()

    def add_change(node_id, name, relative, reason=None):
        for directory in destination_dirs(folder, relative.parent):
            if directory not in checked_destinations:
                check_directory(directory)
                checked_destinations.add(directory)
        row = {"node": node_id, "source": name, "destination": str(relative)}
        absolute = folder / relative
        if reason or absolute in reserved_targets or os.path.lexists(absolute):
            output["skipped"].append({**row, "reason": reason or "Destination already exists."})
        else:
            reserved_targets.add(absolute)
            output["moves"].append(row)

    scan_ms = (time.perf_counter() - scan_started) * 1000

    def execute_node(node_id, incoming):
        nonlocal explanation_budget
        started = time.perf_counter()
        node = nodes[node_id]
        action = node["type"]
        result = {"id": node_id, "type": action, "in_count": len(incoming),
                  "input_sample": incoming[:20]}
        streams = {"next": incoming}
        if action in ("condition", "filter"):
            decision = file_evaluator(node, read_text)
            matched, other = [], []
            rows, total = [], 0
            inspecting = inspection is not None and node_id == inspection["step"]
            offset = inspection["offset"] if inspecting else 0
            limit = 100 if inspecting else min(200, explanation_budget)
            for name in incoming:
                qualifies, reasons = decision(name, files[name][2])
                outcome = "matched" if qualifies else "skipped"
                choice = choices_by_file.get(name) if node_id in reviewed_nodes else None
                if name in accepted and node_id in reviewed_nodes:
                    qualifies = accepted[name] == reviewed_nodes[node_id]
                    outcome = "matched" if qualifies else "skipped"
                    reasons = ["Approved destination." if qualifies else "Left out by the route selection."]
                elif choice and choice["kind"] == "similar" and any(
                    option["node"] == reviewed_nodes[node_id] for option in choice["options"]
                ):
                    outcome = "review"
                    reasons = ["Possible filename typo. Approve a destination in Review file matches."]
                elif inspecting and qualifies is False:
                    near, detail = decision(name, files[name][2], typo=True)
                    if near:
                        outcome, reasons = "review", detail
                if qualifies is None:
                    outcome = "unreadable"
                    result["unreadable_count"] = result.get("unreadable_count", 0) + 1
                elif qualifies:
                    matched.append(name)
                else:
                    other.append(name)
                if explain and (inspection is None or inspecting):
                    if inspecting and (inspection["query"] not in name.casefold()
                                       or inspection["outcome"] not in ("", outcome)):
                        continue
                    if offset <= total < offset + limit:
                        rows.append({"file": name, "outcome": outcome, "reasons": reasons})
                    total += 1
            if explain and (inspection is None or inspecting):
                result.update(explanations=rows, explanation_count=total, explanation_offset=offset)
                explanation_budget -= len(rows)
            streams = {"yes": matched, "no": other} if action == "condition" else {"next": matched}
        elif action == "duplicates":
            groups, unreadable = duplicate_groups(folder, incoming, files)
            approved = duplicate_approvals.get(node_id, {})
            members_to_move = set()
            for group in groups:
                keeper = approved.get(group["id"])
                group["keeper"] = keeper or ""
                if keeper is not None:
                    if keeper not in group["files"]:
                        raise ValueError("The selected file is no longer in this duplicate group.")
                    seen_groups.add((node_id, group["id"]))
                    members_to_move.update(name for name in group["files"] if name != keeper)
            result.update(duplicate_groups=groups, unreadable_count=unreadable)
            streams = {"next": [name for name in incoming if name in members_to_move]}
        elif action == "report":
            counts = Counter(Path(name).suffix.casefold() or "(no extension)" for name in incoming)
            result.update(title=node["title"], counts=dict(sorted(counts.items())))
        elif action in ("move", "organize"):
            for name in incoming:
                relative = (move_destination(node, name, files[name]) if action == "move" else
                            Path(SORTED_FOLDER) / category(Path(name).suffix.casefold()) / name)
                add_change(node_id, name, relative)
        elif action == "rename":
            pattern = re.compile(re.escape(node["prefix"]) + r"-[0-9]{3,}", re.IGNORECASE)
            number = node["first"]
            for name in incoming:
                path = Path(name)
                if pattern.fullmatch(path.stem):
                    add_change(node_id, name, path, "Already follows this numbering pattern.")
                    continue
                while True:
                    relative = Path(f'{node["prefix"]}-{number:03d}{path.suffix}')
                    number += 1
                    if folder / relative not in reserved_targets and not os.path.lexists(folder / relative):
                        break
                add_change(node_id, name, relative)
        elif action == "leave":
            streams = {}

        result.update(count=sum(map(len, streams.values())) if streams else len(incoming),
                      outputs={port: {"count": len(names), "sample": names[:20]}
                               for port, names in streams.items()})
        output["steps"].append(result)
        if timings is not None:
            timings[node_id] = (time.perf_counter() - started) * 1000 + (scan_ms if node_id == root else 0)
        for port in OUTPUTS[action]:
            child = outgoing.get((node_id, port))
            if child is not None:
                execute_node(child, streams[port])

    execute_node(root, list(files))
    if seen_groups != {(node, group) for node, groups in duplicate_approvals.items() for group in groups}:
        raise ValueError("A duplicate group changed. Preview again before approving it.")
    if inspection is None:
        output["document_checks"] = {move["source"]: document_checks[move["source"]]
                                     for move in output["moves"] if move["source"] in document_checks}
        snapshot = json.dumps([workflow, files, output], sort_keys=True)
        output["token"] = hashlib.sha256(snapshot.encode()).hexdigest()
    return output, files


@contextmanager
def read_scanned_file(folder, name, expected):
    path, _ = operation_paths(folder, name, name)
    if file_state(path) != expected:
        raise ValueError("The file changed after scanning.")
    with open_regular_file(path) as file:
        info = os.fstat(file.fileno())
        if ((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != expected[:4]
                or not stat.S_ISREG(info.st_mode) or is_protected_file(path, info)
                or has_windows_attribute(info, stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            raise ValueError("The file changed while it was being opened.")
        yield file
    if file_state(path) != expected:
        raise ValueError("The file changed while it was being read.")


def duplicate_groups(folder, incoming, files):
    sizes = defaultdict(list)
    for name in incoming:
        sizes[files[name][2]].append(name)
    digests = defaultdict(list)
    unreadable = 0
    for size, names in sizes.items():
        if len(names) < 2:
            continue
        for name in names:
            try:
                with read_scanned_file(folder, name, files[name]) as stream:
                    digest = hashlib.sha256()
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                digests[size, digest.hexdigest()].append(name)
            except (OSError, ValueError):
                unreadable += 1
    groups = []
    for (size, digest), names in digests.items():
        if len(names) > 1:
            identity = json.dumps([digest, [(name, files[name]) for name in names]])
            groups.append({"id": hashlib.sha256(identity.encode()).hexdigest(), "files": names, "bytes": size})
    return groups, unreadable


def destination_dirs(folder, relative):
    directory = folder
    for part in relative.parts:
        directory /= part
        yield directory


def operation_paths(folder, source, destination):
    if resolve_workflow_folder(folder) != folder:
        raise ProtectedPathError(LOCATION_WARNING)
    paths = []
    for name in (source, destination):
        relative = Path(name)
        if relative.anchor or not relative.parts or ".." in relative.parts:
            raise ValueError("This file operation has an invalid relative path.")
        for directory in destination_dirs(folder, relative.parent):
            check_directory(directory)
        path = folder / relative
        if is_protected_file(path):
            raise ProtectedPathError(FILE_WARNING)
        paths.append(path)
    return tuple(paths)


def fingerprint(path, expected=None):
    before = file_state(path)
    if before is None or (expected is not None and before[:len(expected)] != tuple(expected)):
        raise ValueError("The file changed or was replaced after the plan was created.")
    with open_regular_file(path) as file:
        info = os.fstat(file.fileno())
        if ((info.st_dev, info.st_ino) != before[:2] or not stat.S_ISREG(info.st_mode)
                or is_protected_file(path, info) or has_windows_attribute(info, stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            raise ValueError("The file was replaced while it was being checked.")
        digest = hashlib.sha256()
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    if file_state(path) != before:
        raise ValueError("The file changed while it was being checked.")
    # Inode, size, modification time and contents survive a rename. Change time
    # can differ even when the operation itself was the only change.
    return [*before[:4], digest.hexdigest()]


def move_without_replace(folder, source, destination):
    if os.path.lexists(destination):
        raise FileExistsError("The destination already exists.")
    for directory in destination_dirs(folder, destination.parent.relative_to(folder)):
        check_directory(directory)
        directory.mkdir(exist_ok=True)
    if os.name == "nt":
        source.rename(destination)
    else:
        os.link(source, destination, follow_symlinks=False)
        source.unlink()
