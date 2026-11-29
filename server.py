"""Serve the workflow editor and run its local schedules."""

import argparse
import json
import logging
import os
import re
import time
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, RLock, Timer

from describe import make_draft
from engine import plan, validate
from execution import RunLedger, connect, execute_job
from graph import to_graph, upstream_graph
from path_policy import resolve_workflow_folder
from portable import export_workflow, import_workflow
from sample import receipt_sample
from watchers import process_watches, watch_baseline
from windows_tray import failure_notice, tray_session

PROJECT = Path(__file__).resolve().parent
WEB = PROJECT / "web" / "dist"
WEB_ASSET = re.compile(r"/assets/[a-zA-Z0-9_-]+\.(css|js)")
WEB_MIME = {"css": "text/css", "js": "text/javascript"}


class Store:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        self.protected = {PROJECT, directory}
        self.demo = directory / "Sample files"
        self.receipts = directory / "Receipt sample files"
        self.path = directory / "workflows.sqlite3"
        self.db = connect(self.path)
        self.db.execute("PRAGMA journal_mode = WAL")
        self.ledger = RunLedger(self.db)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS workflows (
                id TEXT PRIMARY KEY, body TEXT NOT NULL, updated REAL NOT NULL, next_run REAL
            );
            CREATE TABLE IF NOT EXISTS watch_state (
                workflow_id TEXT PRIMARY KEY, snapshot TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workflow_versions (
                workflow_id TEXT NOT NULL, version INTEGER NOT NULL, published REAL NOT NULL,
                body TEXT NOT NULL, PRIMARY KEY (workflow_id, version)
            );
        """)
        self.ledger.initialize()
        self.ledger.recover_startup()
        with self.db:
            self.seed()
            self.seed_receipts()
            self.migrate_workflows()
            self.db.execute("""
                INSERT OR IGNORE INTO workflow_versions
                SELECT id, 1, updated, body FROM workflows
            """)

    def migrate_workflows(self):
        rows = self.db.execute("SELECT id, body FROM workflows").fetchall()
        for row in rows:
            workflow = json.loads(row["body"])
            if "graph" not in workflow:
                self.db.execute("UPDATE workflows SET body = ? WHERE id = ?",
                                (json.dumps(to_graph(workflow)), row["id"]))

    def seed_receipts(self):
        if self.db.execute("SELECT 1 FROM settings WHERE name = 'seeded_receipts'").fetchone():
            return
        self.save(receipt_sample(self.receipts))
        self.db.execute("INSERT INTO settings VALUES ('seeded_receipts')")

    def seed(self):
        seeded = self.db.execute("SELECT 1 FROM settings WHERE name = 'seeded'").fetchone()
        if seeded:
            return
        self.demo.mkdir(exist_ok=True)
        examples = {"Meeting notes.txt": "Agenda\n- Review the workflow\n",
                    "Expenses.csv": "Item,Amount\nCoffee,4\n",
                    "Reading list.md": "# Reading list\n\n- Workflow design\n",
                    "Tasks.json": '[{"task":"Try the workflow"}]\n'}
        for name, content in examples.items():
            path = self.demo / name
            try:
                with path.open("x", encoding="utf-8") as file:
                    file.write(content)
            except FileExistsError:
                continue
        self.save({"name": "Organize sample files", "folder": str(self.demo), "trigger": "manual",
                   "steps": [{"type": "report", "title": "Folder inventory"}, {"type": "organize"}]})
        self.db.execute("INSERT INTO settings VALUES ('seeded')")

    def state(self):
        workflows = []
        rows = self.db.execute("""
            SELECT workflows.*, watch_state.snapshot FROM workflows
            LEFT JOIN watch_state ON workflows.id = watch_state.workflow_id ORDER BY updated DESC
        """)
        for row in rows:
            workflow = {**json.loads(row["body"]), "id": row["id"], "next_run": row["next_run"]}
            if row["snapshot"]:
                workflow["watch_error"] = json.loads(row["snapshot"]).get("error")
            workflows.append(workflow)
        runs = [dict(row) for row in self.db.execute(
            "SELECT id, workflow_name, trigger, started, status FROM runs ORDER BY id DESC LIMIT 30"
        )]
        return {"workflows": workflows, "runs": runs, "demo_folder": str(self.receipts),
                "automatic_paused": self.paused()}

    def versions(self, identifier, version=None):
        if not isinstance(identifier, str):
            raise ValueError("Select a saved workflow.")
        if version is not None:
            if type(version) is not int or version < 1:
                raise ValueError("Select a published version.")
            row = self.db.execute("""
                SELECT version, published, body FROM workflow_versions WHERE workflow_id = ? AND version = ?
            """, (identifier, version)).fetchone()
            if row is None:
                raise ValueError("This workflow version is unavailable.")
            return {"version": row["version"], "published": row["published"], "workflow": json.loads(row["body"])}
        return [dict(row) for row in self.db.execute("""
            SELECT version, published FROM workflow_versions WHERE workflow_id = ? ORDER BY version DESC
        """, (identifier,))]

    def paused(self):
        return self.db.execute("SELECT 1 FROM settings WHERE name = 'automatic_paused'").fetchone() is not None

    def set_paused(self, paused):
        if type(paused) is not bool:
            raise ValueError("Choose whether automatic workflows are paused.")
        with self.db:
            if paused:
                self.db.execute("INSERT OR IGNORE INTO settings VALUES ('automatic_paused')")
            else:
                self.db.execute("DELETE FROM settings WHERE name = 'automatic_paused'")
        return {"paused": paused}

    def save(self, data):
        workflow = validate(data, self.protected)
        identifier = data.get("id")
        previous = None
        if identifier is not None:
            if not isinstance(identifier, str):
                raise ValueError("Select a saved workflow.")
            previous = self.db.execute("SELECT * FROM workflows WHERE id = ?", (identifier,)).fetchone()
            if previous is None:
                raise ValueError("This workflow no longer exists.")
        identifier = identifier or uuid.uuid4().hex
        now = time.time()
        next_run = None
        if workflow["enabled"] and workflow["trigger"] == "interval":
            previous_schedule = previous and (
                json.loads(previous["body"])["minutes"], previous["next_run"]
            )
            next_run = now + workflow["minutes"] * 60
            if previous_schedule and previous_schedule[0] == workflow["minutes"] and previous_schedule[1]:
                next_run = previous_schedule[1]
        watching = workflow["enabled"] and workflow["trigger"] == "watch"
        current_watch = self.db.execute(
            "SELECT 1 FROM watch_state WHERE workflow_id = ?", (identifier,)
        ).fetchone()
        old_config = json.loads(previous["body"]) if previous else None
        baseline = None
        if watching and (not current_watch or old_config["folder"] != workflow["folder"]):
            baseline = watch_baseline(workflow["folder"])
        with self.db:
            body = json.dumps(workflow)
            self.db.execute("""
                INSERT INTO workflows VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    body=excluded.body, updated=excluded.updated, next_run=excluded.next_run
            """, (identifier, body, now, next_run))
            if old_config != workflow:
                self.db.execute("""
                    INSERT INTO workflow_versions
                    SELECT ?, COALESCE(MAX(version), 0) + 1, ?, ? FROM workflow_versions WHERE workflow_id = ?
                """, (identifier, now, body, identifier))
            if baseline is not None:
                self.db.execute("INSERT OR REPLACE INTO watch_state VALUES (?, ?)",
                                (identifier, json.dumps(baseline)))
            if not watching:
                self.db.execute("DELETE FROM watch_state WHERE workflow_id = ?", (identifier,))
        return {**workflow, "id": identifier, "next_run": next_run}

    def delete(self, identifier):
        if not isinstance(identifier, str):
            raise ValueError("Select a saved workflow.")
        with self.db:
            self.db.execute("DELETE FROM workflows WHERE id = ?", (identifier,))
            self.db.execute("DELETE FROM watch_state WHERE workflow_id = ?", (identifier,))
            self.db.execute("DELETE FROM workflow_versions WHERE workflow_id = ?", (identifier,))


def run_due(path):
    with closing(connect(path)) as db:
        now = time.time()
        due = db.execute("""
            SELECT * FROM workflows WHERE next_run <= ?
                AND NOT EXISTS (SELECT 1 FROM settings WHERE name = 'automatic_paused')
        """, (now,)).fetchall()
        ledger = RunLedger(db)
        for row in due:
            workflow = {**json.loads(row["body"]), "id": row["id"]}
            with db:
                claim = db.execute("""
                    UPDATE workflows SET next_run = ? WHERE id = ? AND next_run = ? AND body = ?
                        AND NOT EXISTS (SELECT 1 FROM settings WHERE name = 'automatic_paused')
                """, (now + workflow["minutes"] * 60, row["id"], row["next_run"], row["body"]))
            if claim.rowcount:
                run = ledger.create(workflow, "schedule")
                if run["status"] == "queued":
                    execute_job(path, run["id"])
        process_watches(db, path)


def log_job_failure(future):
    if not future.cancelled() and future.exception():
        logging.error("Workflow processing failed", exc_info=future.exception())


class Server(ThreadingHTTPServer):
    def __init__(self, address, store):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="workflow")
        self.store = store
        super().__init__(address, Handler)
        self.lock = RLock()
        self.planning = Lock()
        self.next_check = 0
        self.schedule_job = None
        self.authority = f"127.0.0.1:{self.server_port}"

    def submit(self, task, *args):
        future = self.worker.submit(task, self.store.path, *args)
        future.add_done_callback(log_job_failure)
        return future

    def service_actions(self):
        if time.monotonic() >= self.next_check:
            self.next_check = time.monotonic() + 2
            if self.schedule_job is None or self.schedule_job.done():
                self.schedule_job = self.submit(run_due)

    def server_close(self):
        super().server_close()
        self.worker.shutdown(wait=True, cancel_futures=True)


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, mime="application/json"):
        if mime == "application/json":
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def verify_host(self):
        if self.headers.get("Host") != self.server.authority:
            self.reply(403, {"error": f"Open http://{self.server.authority} to use the editor."})
            return False
        return True

    def do_GET(self):
        if not self.verify_host():
            return
        if self.path == "/":
            index = WEB / "index.html"
            if index.is_file():
                self.reply(200, index.read_bytes(), "text/html")
            else:
                self.reply(503, b"Build the editor first. See the project README.", "text/plain")
            return
        asset = WEB_ASSET.fullmatch(self.path)
        if asset:
            path = WEB / self.path[1:]
            if path.is_file():
                self.reply(200, path.read_bytes(), WEB_MIME[asset[1]])
            else:
                self.reply(404, {"error": "Editor asset not found."})
            return
        if self.path == "/api/state":
            with self.server.lock:
                self.reply(200, self.server.store.state())
        elif self.path.startswith("/api/run/") and self.path[9:].isdigit():
            with self.server.lock:
                try:
                    self.reply(200, self.server.store.ledger.detail(self.path[9:]))
                except ValueError as error:
                    self.reply(404, {"error": str(error)})
        else:
            self.reply(404, {"error": "Page not found."})

    def do_POST(self):
        if not self.verify_host():
            return
        origin = self.headers.get("Origin")
        if (origin not in (None, f"http://{self.server.authority}")
                or self.headers.get("X-Workflow-Editor") != "1"
                or self.headers.get_content_type() != "application/json"):
            self.reply(403, {"error": "Open the local workflow editor to make changes."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError("The workflow request is empty or too large.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected a workflow request.")
            lock = self.server.planning if self.path in ("/api/preview", "/api/run", "/api/test-step") else self.server.lock
            with lock:
                response = self.dispatch(data)
            self.reply(200, response)
        except (OSError, ValueError) as error:
            self.reply(400, {"error": str(error)})

    def dispatch(self, data):
        store = self.server.store
        if self.path == "/api/save":
            return store.save(data)
        if self.path == "/api/versions":
            return store.versions(data.get("id"))
        if self.path == "/api/version":
            version = data.get("version")
            if type(version) is not int:
                raise ValueError("Select a published version.")
            return store.versions(data.get("id"), version)
        if self.path == "/api/automatic-pause":
            return store.set_paused(data.get("paused"))
        if self.path == "/api/delete":
            store.delete(data.get("id"))
            return {"deleted": True}
        if self.path == "/api/describe":
            return make_draft(data.get("request"))
        if self.path == "/api/export":
            return export_workflow(data)
        if self.path == "/api/import":
            return import_workflow(data)
        if self.path == "/api/recover":
            run = store.ledger.queue_recovery(data.get("id"), data.get("mode"))
            self.server.submit(execute_job, run["id"])
            return run
        if self.path == "/api/test-step":
            raw = data.get("workflow")
            if not isinstance(raw, dict):
                raise ValueError("Expected a workflow.")
            step, query, outcome, offset = (data.get("step"), data.get("query", ""),
                                            data.get("outcome", ""), data.get("offset", 0))
            if (not isinstance(query, str) or len(query) > 260 or type(offset) is not int or offset < 0
                    or outcome not in ("", "matched", "skipped", "unreadable", "review")):
                raise ValueError("Choose a valid filter for the step results.")
            workflow = validate({**raw, "graph": upstream_graph(raw.get("graph"), step)}, store.protected, partial=True)
            output, _ = plan(workflow, explain=True,
                             inspection={"step": step, "query": query.casefold().strip(), "outcome": outcome,
                                         "offset": offset})
            for key in ("steps", "moves", "skipped"):
                node_key = "id" if key == "steps" else "node"
                output[key] = [row for row in output[key] if row[node_key] == step]
            return output
        if self.path in ("/api/preview", "/api/run"):
            workflow = validate(data.get("workflow"), store.protected)
            timings = {}
            approvals = data.get("approvals", {})
            if not isinstance(approvals, dict) or not all(isinstance(value, str) for value in approvals.values()):
                raise ValueError("Choose a valid destination for each reviewed file.")
            duplicates = data.get("duplicate_approvals", {})
            if (not isinstance(duplicates, dict) or not all(isinstance(groups, dict) and
                    all(isinstance(keeper, str) for keeper in groups.values()) for groups in duplicates.values())):
                raise ValueError("Choose a file to keep for each approved duplicate group.")
            prepared = plan(workflow, timings, approvals=approvals, explain=True, duplicate_approvals=duplicates)
            if self.path == "/api/preview":
                return {key: value for key, value in prepared[0].items() if key != "document_checks"}
            if data.get("token") != prepared[0]["token"]:
                raise ValueError("The folder or workflow changed. Preview the workflow again before running it.")
            with self.server.lock:
                run = store.ledger.create(workflow, "manual", prepared, timings)
                self.server.submit(execute_job, run["id"])
            return run
        raise ValueError("Unknown action.")

    def log_message(self, format, *args):
        if not (self.path.startswith("/api/") or self.path == "/"):
            return
        super().log_message(format, *args)


@contextmanager
def app_lock(directory):
    """Use one app process per data folder, including on alternate ports."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "app.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError("This data folder is already in use. Close the other app window first.") from error
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path, default=PROJECT / ".workflow-builder")
    parser.add_argument("--open", action="store_true", help="Open the editor in your browser")
    parser.add_argument("--tray", action="store_true", help="Run in the Windows notification area")
    args = parser.parse_args()
    try:
        directory = resolve_workflow_folder(args.data_dir.absolute())
        with app_lock(directory):
            store = Store(directory)
            with closing(store.db), Server(("127.0.0.1", args.port), store) as server:
                url = "http://" + server.authority
                print(f"Workflow Builder is running at {url}", flush=True)
                with tray_session(server, url) if args.tray else nullcontext():
                    if args.open:
                        Timer(0.2, webbrowser.open, args=(url,)).start()
                    try:
                        server.serve_forever()
                    except KeyboardInterrupt:
                        print("\nWorkflow Builder stopped.")
    except (OSError, ValueError) as error:
        if args.tray:
            failure_notice(str(error))
        parser.exit(1, f"Workflow Builder could not start: {error}\n")


if __name__ == "__main__":
    main()
