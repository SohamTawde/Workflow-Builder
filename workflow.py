"""Run a local file inventory workflow from a JSON definition."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from engine import file_state
from path_policy import FILE_WARNING, ProtectedPathError, resolve_workflow_folder


def read_workflow(path: Path) -> list[dict[str, str]]:
    workflow = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(workflow, dict) or workflow.get("trigger") != "manual":
        raise ValueError('The workflow must declare a "manual" trigger.')

    steps = workflow.get("steps")
    if not isinstance(steps, list) or len(steps) < 2:
        raise ValueError("Add a list_files step followed by at least one print_report step.")

    for index, step in enumerate(steps):
        action, field = ("list_files", "folder") if index == 0 else ("print_report", "title")
        if not isinstance(step, dict) or step.get("action") != action:
            raise ValueError(f'Step {index + 1} must use the "{action}" action.')
        value = step.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'Step {index + 1} requires a nonempty "{field}" string.')
    return steps


def run_workflow(path: Path) -> None:
    inventory, *reports = read_workflow(path)
    folder = resolve_workflow_folder(path.absolute().parent / inventory["folder"])
    if not folder.is_dir():
        raise ValueError(f"Folder does not exist or is inaccessible: {folder}")

    counts = Counter()
    protected_files_skipped = False
    for entry in folder.iterdir():
        try:
            state = file_state(entry)
        except FileNotFoundError:
            continue
        except ProtectedPathError:
            protected_files_skipped = True
            continue
        if state is not None:
            counts[entry.suffix.casefold() or "(no extension)"] += 1
    if protected_files_skipped:
        print(FILE_WARNING, file=sys.stderr)
    for report in reports:
        print(report["title"])
        print(f"Folder: {folder}")
        print(f"Total files: {sum(counts.values())}")
        for extension, count in sorted(counts.items()):
            print(f"  {extension}: {count}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workflow", type=Path, help="Path to the workflow JSON file")
    args = parser.parse_args()
    try:
        run_workflow(args.workflow)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Workflow error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
