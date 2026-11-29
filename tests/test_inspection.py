import os
import tempfile
import time
import unittest
from pathlib import Path
from zipfile import ZipFile

from describe import make_draft
from engine import plan, validate
from execution import execute_job
from graph import upstream_graph
from path_policy import ProtectedPathError
from sample import receipt_pdf
from server import Store, run_due


class InspectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.store = Store(self.directory)
        self.addCleanup(self.store.db.close)
        self.folder = self.directory / "Test input"
        self.folder.mkdir()

    def create_file(self, name, content):
        (self.folder / name).write_bytes(content)

    def workflow(self, middle):
        move = {"id": "move", "type": "move", "x": 2, "y": 0, "destination": "Filed"}
        return {"name": "Review files", "folder": str(self.folder), "trigger": "manual", "graph": {
            "version": 1,
            "nodes": [{"id": "start", "type": "trigger", "x": 0, "y": 0}, middle, move],
            "edges": [{"source": "start", "target": middle["id"], "port": "next"},
                      {"source": middle["id"], "target": "move", "port": "next"}],
        }}

    def test_step_preserves_its_inputs_and_ignores_an_unfinished_downstream_step(self):
        for index in range(127):
            self.create_file(f"note-{index:03}.txt", b"sample")
        self.create_file("image.png", b"sample")
        raw = self.workflow({"id": "check", "type": "filter", "x": 1, "y": 0, "extensions": "txt"})
        raw["graph"]["nodes"][-1]["destination"] = ""
        subset = {**raw, "graph": upstream_graph(raw["graph"], "check")}
        workflow = validate(subset, self.store.protected, partial=True)
        output, _ = plan(workflow, explain=True, inspection={
            "step": "check", "query": "note", "outcome": "matched", "offset": 100,
        })
        result = output["steps"][-1]
        self.assertEqual(result["explanation_count"], 127)
        self.assertEqual(len(result["explanations"]), 27)
        self.assertEqual(result["explanations"][0]["file"], "note-100.txt")
        self.assertEqual(result["explanations"][0]["reasons"], ['File type is any of "txt"'])
        self.assertNotIn("token", output)
        self.assertEqual(output["moves"], [])
        self.assertFalse((self.folder / "Filed").exists())

    def test_pdf_docx_and_xlsx_search_and_unreadable_files_fail_closed(self):
        self.create_file("notice.pdf", receipt_pdf("Market Street"))
        self.create_file("damaged.pdf", b"not a PDF")
        self.create_file("memo.doc", b"Market Street")
        with ZipFile(self.folder / "letter.docx", "w") as archive:
            archive.writestr("word/document.xml", "<document><p><r><t>Market </t></r><r><t>Street</t></r></p></document>")
        with ZipFile(self.folder / "budget.xlsx", "w") as archive:
            archive.writestr("xl/sharedStrings.xml", "<sst><si><t>Market Street</t></si><si><t>Unused</t></si></sst>")
            archive.writestr("xl/worksheets/sheet1.xml", '<worksheet><c t="s"><v>0</v></c></worksheet>')
        raw = self.workflow({"id": "check", "type": "filter", "x": 1, "y": 0, "rules": [[{
            "field": "content", "op": "contains", "value": "market  street", "exclude": False,
        }]]})
        plan_output, _ = plan(validate(raw, self.store.protected), explain=True)
        self.assertEqual({move["source"] for move in plan_output["moves"]}, {"notice.pdf", "letter.docx", "budget.xlsx"})
        reasons = {row["file"]: row["outcome"] for row in plan_output["steps"][1]["explanations"]}
        self.assertEqual(reasons["damaged.pdf"], "unreadable")
        self.assertEqual(reasons["memo.doc"], "unreadable")
        raw["graph"]["nodes"][1]["rules"][0][0]["exclude"] = True
        self.assertEqual(plan(validate(raw, self.store.protected))[0]["moves"], [])
        described = make_draft('Move PDFs where document contains "Market Street" into Filed')
        self.assertTrue(any(rule["field"] == "content" for node in described["graph"]["nodes"]
                            for alternative in node.get("rules", []) for rule in alternative))

    def test_duplicate_groups_require_approval_and_recheck_the_keeper_before_moving(self):
        self.create_file("book copy.txt", b"shared")
        self.create_file("original.txt", b"shared")
        self.create_file("different.txt", b"unique")
        workflow = validate(self.workflow({"id": "copies", "type": "duplicates", "x": 1, "y": 0}),
                            self.store.protected)
        unapproved, _ = plan(workflow)
        self.assertEqual(unapproved["moves"], [])
        group = unapproved["steps"][1]["duplicate_groups"][0]
        self.assertEqual(group["files"], ["book copy.txt", "original.txt"])
        approvals = {"copies": {group["id"]: "original.txt"}}
        prepared = plan(workflow, duplicate_approvals=approvals)
        self.assertEqual([row["source"] for row in prepared[0]["moves"]], ["book copy.txt"])
        run = self.store.ledger.create(workflow, "manual", prepared)
        self.create_file("original.txt", b"edited")
        execute_job(self.store.path, run["id"])
        self.assertTrue((self.folder / "book copy.txt").exists())
        self.assertIn("chose to keep changed", self.store.ledger.detail(run["id"])["result"]["errors"][0]["reason"])
        with self.assertRaisesRegex(ValueError, "duplicate group changed"):
            plan(workflow, duplicate_approvals=approvals)

    def test_published_snapshots_are_distinct_and_pause_holds_due_work(self):
        raw = self.workflow({"id": "check", "type": "filter", "x": 1, "y": 0, "extensions": "txt"})
        self.create_file("notes.txt", b"text")
        saved = self.store.save({**raw, "trigger": "interval", "enabled": True, "minutes": 30})
        self.store.save(saved)
        updated = self.store.save({**saved, "name": "Updated workflow"})
        self.assertEqual([entry["version"] for entry in self.store.versions(updated["id"])], [2, 1])
        self.assertEqual(self.store.versions(updated["id"], 1)["workflow"]["name"], raw["name"])
        self.assertEqual(self.store.versions(updated["id"], 2)["workflow"]["name"], updated["name"])
        with self.store.db:
            self.store.db.execute("UPDATE workflows SET next_run = ? WHERE id = ?", (time.time() - 1, updated["id"]))
        self.store.set_paused(True)
        run_due(self.store.path)
        self.assertTrue(self.store.state()["automatic_paused"])
        self.assertTrue((self.folder / "notes.txt").exists())
        self.store.set_paused(False)
        run_due(self.store.path)
        self.assertTrue((self.folder / "Filed" / "notes.txt").exists())

    @unittest.skipUnless(os.name == "nt", "Windows protected paths")
    def test_test_step_validation_rejects_windows_root_before_inspection(self):
        raw = self.workflow({"id": "check", "type": "filter", "x": 1, "y": 0, "extensions": "pdf"})
        graph = upstream_graph(raw["graph"], "check")
        protected = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        with self.assertRaisesRegex(ProtectedPathError, "we do not recommend it"):
            validate({**raw, "folder": str(protected), "graph": graph}, self.store.protected, partial=True)
