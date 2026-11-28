import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from describe import make_draft
from engine import plan, validate
from file_conditions import one_edit


class RouteReviewTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)

    def workflow(self, text, names):
        for name in names:
            (self.folder / name).write_text("fixture")
        return validate({**make_draft(text), "folder": str(self.folder)}, set())

    def test_multiple_routes_flag_overlap_and_allow_explicit_destination(self):
        workflow = self.workflow(
            "Move PDFs with Milind into Milind, put PDFs or Word files with Vicky into Vicky, and leave everything else alone.",
            ("Milind.pdf", "Vicky.docx", "Milind Vicky.pdf", "Other.pdf"),
        )
        initial = plan(workflow, approvals={})[0]
        self.assertEqual(initial["route_choices"][0]["kind"], "overlap")
        self.assertEqual(initial["route_choices"][0]["selected"], "move-1")
        updated = plan(workflow, approvals={"Milind Vicky.pdf": "move-2"})[0]
        self.assertNotEqual(initial["token"], updated["token"])
        destinations = {row["source"]: Path(row["destination"]).parent.name for row in updated["moves"]}
        self.assertEqual(destinations, {"Milind.pdf": "Milind", "Vicky.docx": "Vicky", "Milind Vicky.pdf": "Vicky"})
        skipped = plan(workflow, approvals={"Milind Vicky.pdf": ""})[0]
        self.assertNotIn("Milind Vicky.pdf", {row["source"] for row in skipped["moves"]})

    def test_typo_needs_approval_and_respects_all_other_conditions(self):
        workflow = self.workflow(
            "Move PDFs with Vicky and not draft into Approved",
            ("Vicky.pdf", "Viky.pdf", "Vikcy.pdf", "Viky.txt", "Viky draft.pdf", "Other.pdf"),
        )
        automatic = plan(workflow)[0]
        self.assertNotIn("route_choices", automatic)
        preview = plan(workflow, approvals={})[0]
        self.assertEqual([row["source"] for row in preview["moves"]], ["Vicky.pdf"])
        for choice in preview["route_choices"]:
            self.assertEqual((choice["kind"], choice["selected"]), ("similar", ""))
        self.assertEqual({row["source"] for row in preview["route_choices"]}, {"Viky.pdf", "Vikcy.pdf"})
        approved = plan(workflow, approvals={"Viky.pdf": "action"})[0]
        self.assertEqual({row["source"] for row in approved["moves"]}, {"Vicky.pdf", "Viky.pdf"})
        with self.assertRaises(ValueError):
            plan(workflow, approvals={"Viky.txt": "action"})

    def test_single_named_file_can_suggest_missing_letter_without_changing_type(self):
        workflow = self.workflow('Move "Quarterly.pdf" into Archive', ("Quaterly.pdf", "Quarterly.txt"))
        preview = plan(workflow, approvals={})[0]
        self.assertFalse(preview["moves"])
        self.assertEqual([row["source"] for row in preview["route_choices"]], ["Quaterly.pdf"])

    def test_typo_checks(self):
        for alternative in ("viky", "vickky", "vickx", "vikcy"):
            self.assertTrue(one_edit("vicky", alternative))
        self.assertFalse(one_edit("vicky", "vic"))
        self.assertFalse(one_edit("vicky", "vicky"))
