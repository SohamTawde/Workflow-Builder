"""Persist workflow attempts and reconcile interrupted file operations."""

import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from engine import file_state, fingerprint, move_without_replace, operation_paths, plan
from graph import to_graph
from path_policy import ProtectedPathError
from windows_notifications import notify_run

ACTIVE = ("queued", "running")
TRANSITIONAL = ("moving", "undoing")
RETRYABLE = ("pending", "failed")


def connect(path):
    db = sqlite3.connect(path, timeout=10, check_same_thread=False)
    db.row_factory = sqlite3.Row
    return db


class RunLedger:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, workflow_name TEXT NOT NULL, trigger TEXT NOT NULL,
                started REAL NOT NULL, status TEXT NOT NULL, result TEXT
            );
            CREATE TABLE IF NOT EXISTS file_operations (
                run_id INTEGER NOT NULL, sequence INTEGER NOT NULL, node TEXT NOT NULL,
                source TEXT NOT NULL, destination TEXT NOT NULL, expected TEXT NOT NULL,
                phase TEXT NOT NULL, evidence TEXT, error TEXT, undo_error TEXT,
                PRIMARY KEY (run_id, sequence)
            );
        """)

    def create(self, workflow, trigger, prepared=None, timings=None, *, error=None, acknowledge=None):
        try:
            if error is not None:
                raise ValueError(error)
            if prepared is None:
                timings = {}
                prepared = plan(workflow, timings)
            output, files = prepared
            moves = output["moves"]
            document_checks = output.get("document_checks", {})
            result = {
                **{key: value for key, value in output.items() if key not in ("token", "moves", "document_checks")},
                "workflow": to_graph(workflow), "mode": "run", "attempts": [],
            }
            for step in result["steps"]:
                step.update(status="waiting", plan_ms=round((timings or {}).get(step["id"], 0), 2))
            keepers = {}
            for step in result["steps"]:
                for group in step.get("duplicate_groups", ()):
                    keeper = group["keeper"]
                    if keeper:
                        for source in group["files"]:
                            if source != keeper:
                                keepers.setdefault(source, {})[keeper] = files[keeper]
            status = "queued"
        except (OSError, ValueError) as error:
            result, status = {"error": str(error), "workflow": to_graph(workflow)}, "failed"
        with self.db:
            if acknowledge is not None and not acknowledge():
                return None
            identifier = self.db.execute(
                "INSERT INTO runs (workflow_name, trigger, started, status, result) VALUES (?, ?, ?, ?, ?)",
                (workflow["name"], trigger, time.time(), status, json.dumps(result)),
            ).lastrowid
            if status == "queued":
                self.db.executemany("""
                    INSERT INTO file_operations
                        (run_id, sequence, node, source, destination, expected, phase)
                    VALUES (?, ?, ?, ?, ?, ?, 'pending')
                """, [(identifier, sequence, move["node"], source, move["destination"],
                       json.dumps({"source": files[source], "keepers": keepers.get(source, {}),
                                   "sha256": document_checks.get(source)}
                                  if source in keepers or source in document_checks else files[source]))
                      for sequence, move in enumerate(moves) for source in (move["source"],)])
        run = self.detail(identifier)
        if status == "failed":
            notify_run(run)
        return run

    def row(self, identifier):
        row = self.db.execute("SELECT * FROM runs WHERE id = ?", (identifier,)).fetchone()
        if row is None:
            raise ValueError("Run not found.")
        return row

    def operations(self, identifier):
        return self.db.execute(
            "SELECT * FROM file_operations WHERE run_id = ? ORDER BY sequence", (identifier,)
        ).fetchall()

    def detail(self, identifier):
        row = self.row(identifier)
        result = json.loads(row["result"]) if row["result"] else None
        if result and "mode" in result:
            result.update(moved=[], errors=[], restored=[], undo_errors=[], retry_moves=[])
            for op in self.operations(identifier):
                move = {key: op[key] for key in ("node", "source", "destination")}
                phase = op["phase"]
                if phase == "moved":
                    result["moved"].append(move)
                elif phase == "undone":
                    result["restored"].append({**move, "source": move["destination"], "destination": move["source"]})
                if phase in RETRYABLE:
                    result["retry_moves"].append(move)
                if op["error"]:
                    result["errors"].append({**move, "reason": op["error"]})
                if op["undo_error"]:
                    result["undo_errors"].append({**move, "source": move["destination"],
                                                  "destination": move["source"], "reason": op["undo_error"]})
            result["can_retry"] = row["status"] not in ACTIVE and bool(result["retry_moves"])
            result["can_undo"] = row["status"] not in ACTIVE and bool(result["moved"])
        return {**dict(row), "result": result}

    def save_result(self, identifier, status, result):
        with self.db:
            self.db.execute("UPDATE runs SET status = ?, result = ? WHERE id = ?",
                            (status, json.dumps(result), identifier))

    def set_operation(self, op, phase, *, evidence=None, error=None, undo_error=None):
        with self.db:
            self.db.execute("""
                UPDATE file_operations SET phase = ?, evidence = ?, error = ?, undo_error = ?
                WHERE run_id = ? AND sequence = ?
            """, (phase, json.dumps(evidence) if evidence else op["evidence"], error, undo_error,
                  op["run_id"], op["sequence"]))

    def queue_recovery(self, identifier, mode):
        if type(identifier) is not int or mode not in ("retry", "undo"):
            raise ValueError("Choose a run and recovery action.")
        row = self.row(identifier)
        if row["status"] in ACTIVE:
            raise ValueError("Wait for the current run to finish.")
        result = json.loads(row["result"]) if row["result"] else None
        if not result or "mode" not in result:
            raise ValueError("This run has no file journal.")
        phases = RETRYABLE if mode == "retry" else ("moved",)
        eligible = {op["node"] for op in self.operations(identifier) if op["phase"] in phases}
        if not eligible:
            raise ValueError("There are no eligible files for this recovery action.")
        for step in result["steps"]:
            if step["id"] in eligible:
                step.update(status="waiting", duration_ms=None)
        result["mode"] = mode
        self.save_result(identifier, "queued", result)
        return self.detail(identifier)

    def transfer(self, folder, op, undo):
        error_field = "undo_error" if undo else "error"
        try:
            original, target = operation_paths(folder, op["source"], op["destination"])
            source, destination = (target, original) if undo else (original, target)
            if os.path.lexists(destination):
                raise FileExistsError("The original location is occupied." if undo else "The destination already exists.")
            expected = None if undo else json.loads(op["expected"])
            evidence = fingerprint(source, expected["source"] if isinstance(expected, dict) else expected)
            if isinstance(expected, dict):
                if expected.get("sha256") and expected["sha256"] != evidence[-1]:
                    raise ValueError("The document text changed after it was checked. The file was left in place.")
                for name, state in expected["keepers"].items():
                    keeper, _ = operation_paths(folder, name, name)
                    try:
                        if fingerprint(keeper, state)[-1] != evidence[-1]:
                            raise ValueError("The files have different contents.")
                    except (OSError, ValueError) as error:
                        raise ValueError("The file you chose to keep changed. The copy was left in place.") from error
            if undo and evidence != json.loads(op["evidence"]):
                raise ValueError("The moved file changed or was replaced. It was left in place.")
        except (OSError, ValueError) as error:
            self.set_operation(op, "moved" if undo else "failed",
                               **{error_field: str(error) or "The file is unavailable."})
            return

        self.set_operation(op, "undoing" if undo else "moving", evidence=evidence)
        try:
            operation_paths(folder, op["source"], op["destination"])
            state = file_state(source)
            if state is None or list(state[:4]) != evidence[:4]:
                raise ValueError("The file changed while the operation was being prepared.")
            move_without_replace(folder, source, destination)
        except (OSError, ValueError) as error:
            current = self.db.execute("SELECT * FROM file_operations WHERE run_id = ? AND sequence = ?",
                                      (op["run_id"], op["sequence"])).fetchone()
            self.reconcile_operation(folder, current, str(error))
        else:
            self.set_operation(op, "undone" if undo else "moved", evidence=evidence)

    def reconcile_operation(self, folder, op, reason):
        undo = op["phase"] == "undoing"
        phase = "review"
        try:
            source, destination = operation_paths(folder, op["source"], op["destination"])
            if undo:
                source, destination = destination, source
            evidence = json.loads(op["evidence"])
            source_matches = fingerprint_matches(source, evidence)
            destination_matches = fingerprint_matches(destination, evidence)
            if source_matches and not destination_matches:
                phase = "moved" if undo else "failed"
            elif destination_matches and not source_matches:
                phase = "undone" if undo else "moved"
        except ProtectedPathError as error:
            self.set_operation(op, "review", **{"undo_error" if undo else "error": str(error)})
            return
        except (OSError, ValueError):
            pass
        if phase == "review":
            reason = "The file locations changed and need manual review. No automatic retry or undo is available."
        failures = ("review", "moved" if undo else "failed")
        fields = {"undo_error" if undo else "error": reason} if phase in failures else {}
        self.set_operation(op, phase, **fields)

    def recover_startup(self):
        rows = self.db.execute("SELECT * FROM runs WHERE status IN ('queued', 'running')").fetchall()
        for row in rows:
            self.interrupt(row["id"])

    def interrupt(self, identifier):
        row = self.row(identifier)
        if row["status"] not in ACTIVE:
            return
        result = json.loads(row["result"]) if row["result"] else None
        if result and "mode" in result:
            for op in self.operations(identifier):
                if op["phase"] in TRANSITIONAL:
                    self.reconcile_operation(Path(result["folder"]), op, "The app closed during this operation.")
            for step in result["steps"]:
                if step["status"] in ("waiting", "running"):
                    step["status"] = "interrupted"
            if result["attempts"] and result["attempts"][-1]["status"] == "running":
                self.end_attempt(result["attempts"][-1], "interrupted")
        self.save_result(identifier, "interrupted", result)

    def work(self, identifier):
        row = self.row(identifier)
        if row["status"] != "queued":
            return
        result = json.loads(row["result"])
        mode = result["mode"]
        attempt = {"mode": mode, "started": time.time(), "status": "running"}
        result["attempts"].append(attempt)
        self.save_result(identifier, "running", result)
        folder = Path(result["folder"])
        phases = ("moved",) if mode == "undo" else RETRYABLE
        by_node = {}
        for op in self.operations(identifier):
            if op["phase"] in phases:
                by_node.setdefault(op["node"], []).append(op)

        for step in result["steps"]:
            node = step["id"]
            operations = by_node.get(node, ())
            if mode != "run" and not operations:
                continue
            start = time.perf_counter()
            step["status"] = "running"
            self.save_result(identifier, "running", result)
            for op in reversed(operations) if mode == "undo" else operations:
                self.transfer(folder, op, mode == "undo")
            errors = [
                op for op in self.operations(identifier)
                if op["node"] == node and
                (op["undo_error"] if mode == "undo" else op["error"])
            ] if operations else []
            step["status"] = ("failed" if errors else "restored" if mode == "undo" else
                              "skipped" if not step["in_count"] else "completed")
            step["duration_ms"] = round((time.perf_counter() - start) * 1000 +
                                        (step["plan_ms"] if mode == "run" else 0), 2)
            self.save_result(identifier, "running", result)

        final = self.operations(identifier)
        failures = any(op["error"] or op["undo_error"] for op in final)
        moved = any(op["phase"] == "moved" for op in final)
        restored = any(op["phase"] == "undone" for op in final)
        status = ("partial" if moved or restored else "failed") if failures else (
            "reversed" if restored and not moved else "completed"
        )
        self.end_attempt(attempt, status)
        self.save_result(identifier, status, result)

    @staticmethod
    def end_attempt(attempt, status):
        attempt.update(status=status, duration_ms=round((time.time() - attempt["started"]) * 1000, 2))


def fingerprint_matches(path, evidence):
    try:
        state = file_state(path)
        return state is not None and list(state[:4]) == evidence[:4] and fingerprint(path) == evidence
    except FileNotFoundError:
        return False


def execute_job(path, identifier):
    with closing(connect(path)) as db:
        ledger = RunLedger(db)
        try:
            ledger.work(identifier)
            notify_run(ledger.detail(identifier))
        except Exception:
            ledger.interrupt(identifier)
            raise
