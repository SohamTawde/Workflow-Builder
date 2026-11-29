"""Watch personal folders for stable new arrivals using durable file identities."""

import json
import os

from engine import plan, scan_folder
from execution import RunLedger, execute_job


def file_identity(state):
    # Windows exposes the file's creation time in the scanned state. Including it
    # avoids treating a recycled identity as an arrival we already processed.
    fields = (state[0], state[1], state[5]) if os.name == "nt" else state[:2]
    return ":".join(map(str, fields))


def watch_baseline(folder):
    _, files, _ = scan_folder(folder)
    return {
        "seen": {file_identity(state): True for state in files.values()},
        "pending": {},
    }


def arrivals(snapshot, files):
    seen = dict(snapshot["seen"])
    previous = snapshot["pending"]
    pending, ready = {}, set()
    for name, state in files.items():
        identity = file_identity(state)
        if identity in seen:
            continue
        signature = list(state)
        if signature == previous.get(identity):
            seen[identity] = True
            ready.add(name)
        else:
            pending[identity] = signature
    return {"seen": seen, "pending": pending}, ready


def update_state(db, row, snapshot):
    updated = db.execute("""
        UPDATE watch_state SET snapshot = ?
        WHERE workflow_id = ? AND snapshot = ?
            AND EXISTS (SELECT 1 FROM workflows WHERE id = ? AND body = ?)
            AND NOT EXISTS (SELECT 1 FROM settings WHERE name = 'automatic_paused')
    """, (json.dumps(snapshot), row["id"], row["snapshot"], row["id"], row["body"]))
    return updated.rowcount == 1


def process_watches(db, path):
    rows = db.execute("""
        SELECT workflows.id, workflows.body, watch_state.snapshot
        FROM watch_state JOIN workflows ON workflows.id = watch_state.workflow_id
        WHERE NOT EXISTS (SELECT 1 FROM settings WHERE name = 'automatic_paused')
    """).fetchall()
    ledger = RunLedger(db)
    for row in rows:
        snapshot = json.loads(row["snapshot"])
        workflow = {**json.loads(row["body"]), "id": row["id"]}
        try:
            scan = scan_folder(workflow["folder"])
        except (OSError, ValueError) as error:
            state = {**snapshot, "error": str(error), "pending": {}}
            if state != snapshot:
                with db:
                    update_state(db, row, state)
            continue
        state, ready = arrivals(snapshot, scan[1])
        if not ready:
            if state != snapshot:
                with db:
                    update_state(db, row, state)
            continue
        timings = {}
        try:
            prepared = plan(workflow, timings, scan, ready)
            error = None
        except (OSError, ValueError) as exception:
            prepared, error = None, str(exception)
        run = ledger.create(workflow, "watch", prepared, timings, error=error,
                            acknowledge=lambda: update_state(db, row, state))
        if run and run["status"] == "queued":
            execute_job(path, run["id"])
