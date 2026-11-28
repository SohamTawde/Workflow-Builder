"""Validate a shareable workflow apart from its local folder and schedule state."""

from graph import required_text, validate_graph

FORMAT = "workflow-builder"
VERSION = 1


def portable_workflow(data):
    if not isinstance(data, dict):
        raise ValueError("Choose a workflow JSON file.")
    name = required_text(data, "name", "a workflow name")
    trigger = data.get("trigger")
    minutes = data.get("minutes", 30)
    if len(name) > 120 or trigger not in ("manual", "interval", "watch"):
        raise ValueError("The workflow name or trigger is invalid.")
    if trigger == "interval" and (type(minutes) is not int or not 1 <= minutes <= 10080):
        raise ValueError("Enter a schedule interval from 1 to 10,080 minutes.")
    return {
        "name": name, "trigger": trigger, "minutes": minutes if trigger == "interval" else 30,
        "graph": validate_graph(data.get("graph")),
    }


def export_workflow(data):
    return {"format": FORMAT, "version": VERSION, "workflow": portable_workflow(data)}


def import_workflow(data):
    if data.get("format") != FORMAT or type(data.get("version")) is not int or data["version"] != VERSION:
        raise ValueError("Choose a Workflow Builder JSON export with a supported version.")
    return {**portable_workflow(data.get("workflow")), "folder": "", "enabled": False, "notify": False}
