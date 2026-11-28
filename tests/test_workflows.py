import json
import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from engine import fingerprint, move_without_replace, operation_paths, plan, validate
from execution import execute_job
from portable import export_workflow, import_workflow
from server import Store, run_due


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name).resolve()
        self.store = Store(self.directory)
        self.addCleanup(lambda: self.store.db.close())
        self.sample = self.store.receipts

    def demo(self):
        return next(flow for flow in self.store.state()["workflows"] if flow["name"] == "File PDF receipts")

    def start(self, workflow=None):
        workflow = workflow or self.demo()
        timings = {}
        prepared = plan(workflow, timings)
        self.assertEqual(prepared[0]["token"], plan(workflow)[0]["token"])
        return self.store.ledger.create(workflow, "manual", prepared, timings)

    def work(self, run):
        execute_job(self.store.path, run["id"])
        return self.store.ledger.detail(run["id"])

    def recover(self, run, action):
        self.store.ledger.queue_recovery(run["id"], action)
        return self.work(run)

    def reopen(self):
        self.store.db.close()
        self.store = Store(self.directory)

    def test_saved_linear_workflow_migrates_and_keeps_its_schedule(self):
        source = self.store.demo
        body = {
            "name": "Existing organizer", "folder": str(source), "trigger": "interval",
            "minutes": 30, "enabled": True,
            "steps": [{"type": "report", "title": "Inventory"}, {"type": "organize"}],
        }
        with self.store.db:
            self.store.db.execute("INSERT INTO workflows VALUES (?, ?, ?, ?)",
                                  ("saved-id", json.dumps(body), 1.0, time.time() - 1))
        self.reopen()
        migrated = next(flow for flow in self.store.state()["workflows"] if flow["id"] == "saved-id")
        self.assertEqual([node["type"] for node in migrated["graph"]["nodes"]], ["trigger", "report", "organize"])
        self.assertTrue(migrated["enabled"])
        run_due(self.store.path)
        latest = self.store.state()["runs"][0]
        self.assertEqual((latest["trigger"], latest["status"]), ("schedule", "completed"))
        self.assertTrue((source / "Sorted files" / "Documents" / "Meeting notes.txt").is_file())

    def test_preview_collision_and_retry_preserve_existing_files(self):
        run = self.start()
        self.assertEqual(run["status"], "queued")
        self.assertTrue(all(step["status"] == "waiting" for step in run["result"]["steps"]))
        target = self.sample / "Receipts" / "Bookshop receipt.pdf"
        target.parent.mkdir()
        target.write_text("existing file", encoding="utf-8")
        outcome = self.work(run)
        self.assertEqual(outcome["status"], "partial")
        self.assertEqual(target.read_text(encoding="utf-8"), "existing file")
        self.assertEqual([row["source"] for row in outcome["result"]["retry_moves"]], [target.name])
        self.assertEqual(len(outcome["result"]["moved"]), 1)
        target.unlink()
        outcome = self.recover(run, "retry")
        self.assertEqual(len(outcome["result"]["moved"]), 2)
        self.assertFalse(outcome["result"]["can_retry"])
        self.assertTrue((self.sample / "Budget.csv").is_file())

    def test_restart_reconciles_a_move_after_the_file_was_already_moved(self):
        run = self.start()
        operation = self.store.ledger.operations(run["id"])[0]
        source, destination = operation_paths(self.sample, operation["source"], operation["destination"])
        evidence = fingerprint(source, json.loads(operation["expected"]))
        self.store.ledger.set_operation(operation, "moving", evidence=evidence)
        move_without_replace(self.sample, source, destination)
        self.reopen()
        outcome = self.store.ledger.detail(run["id"])
        self.assertEqual(outcome["status"], "interrupted")
        self.assertEqual([move["source"] for move in outcome["result"]["moved"]], [source.name])
        self.assertNotIn(source.name, [move["source"] for move in outcome["result"]["retry_moves"]])
        outcome = self.recover(run, "retry")
        self.assertEqual(len(outcome["result"]["moved"]), 2)

    def test_undo_refuses_modified_content_with_same_size_and_timestamp(self):
        run = self.start()
        self.work(run)
        target = self.sample / "Receipts" / "Coffee receipt.pdf"
        state = target.stat()
        new_content = b"!" * state.st_size
        target.write_bytes(new_content)
        os.utime(target, ns=(state.st_atime_ns, state.st_mtime_ns))
        outcome = self.recover(run, "undo")
        self.assertEqual(len(outcome["result"]["undo_errors"]), 1)
        self.assertEqual(len(outcome["result"]["restored"]), 1)
        self.assertEqual(target.read_bytes(), new_content)

    def test_folder_watcher_waits_for_stability_and_does_not_reprocess_renames_or_undo(self):
        workflow = self.demo()
        workflow.update(trigger="watch", enabled=True)
        workflow["graph"]["nodes"] = [
            {"id": "start", "type": "trigger", "x": 0, "y": 0},
            {"id": "rename", "type": "rename", "prefix": "Receipt", "first": 1, "x": 270, "y": 0},
        ]
        workflow["graph"]["edges"] = [{"source": "start", "port": "next", "target": "rename"}]
        self.store.save(workflow)
        run_due(self.store.path)
        self.assertFalse(self.store.state()["runs"])
        source = self.sample / "New receipt.pdf"
        source.write_bytes(b"incomplete")
        run_due(self.store.path)
        self.assertFalse(self.store.state()["runs"])
        source.write_bytes(b"complete receipt")
        run_due(self.store.path)
        self.assertFalse(self.store.state()["runs"])
        self.reopen()
        run_due(self.store.path)
        run = self.store.state()["runs"][0]
        self.assertEqual((run["trigger"], run["status"]), ("watch", "completed"))
        target = self.sample / "Receipt-001.pdf"
        self.assertEqual(target.read_bytes(), b"complete receipt")
        self.assertEqual(self.recover(run, "undo")["status"], "reversed")
        run_due(self.store.path)
        run_due(self.store.path)
        self.assertEqual(len(self.store.state()["runs"]), 1)
        self.assertTrue(source.is_file())

    def test_month_buckets_and_portable_round_trip(self):
        workflow = self.demo()
        workflow["graph"]["nodes"][2]["by_month"] = True
        time_ns = int(datetime(2024, 5, 15, 12).timestamp()) * 10**9
        path = self.sample / "Coffee receipt.pdf"
        os.utime(path, ns=(time_ns, time_ns))
        workflow = validate(workflow, self.store.protected)
        result, _ = plan(workflow)
        coffee = next(move for move in result["moves"] if move["source"] == path.name)
        self.assertEqual(Path(coffee["destination"]).parts, ("Receipts", "2024-05", path.name))
        exported = export_workflow({**workflow, "enabled": True, "notify": True})
        self.assertNotIn(str(self.sample), json.dumps(exported))
        imported = import_workflow(exported)
        self.assertEqual(imported["folder"], "")
        self.assertFalse(imported["enabled"] or imported["notify"])
        self.assertEqual(imported["graph"], workflow["graph"])

    def test_notifications_follow_opt_in(self):
        workflow = self.demo()
        workflow["notify"] = True
        run = self.start(workflow)
        with patch("execution.notify_run") as notify:
            outcome = self.work(run)
        notify.assert_called_once_with(outcome)
        self.assertTrue(outcome["result"]["workflow"]["notify"])


if __name__ == "__main__":
    unittest.main()
