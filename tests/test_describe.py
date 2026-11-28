import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from describe import make_draft
from engine import plan, validate
from portable import export_workflow, import_workflow


class DescribeTests(unittest.TestCase):
    def test_combines_name_and_extension_and_previews_only_matches(self):
        workflow = make_draft('Move PDFs with "invoice" in the name into "Invoices"')
        self.assertEqual((workflow["folder"], workflow["trigger"], workflow["enabled"]), ("", "manual", False))
        with TemporaryDirectory(dir=Path.cwd()) as directory:
            folder = Path(directory)
            for file in ("May INVOICE.pdf", "invoice.csv", "photo.pdf"):
                (folder / file).touch()
            workflow["folder"] = str(folder)
            result, _ = plan(validate(workflow, set()))
            self.assertEqual([move["source"] for move in result["moves"]], ["May INVOICE.pdf"])
            self.assertEqual(Path(result["moves"][0]["destination"]).parts, ("Invoices", "May INVOICE.pdf"))
            match = next(step for step in result["steps"] if step["id"] == "match")
            self.assertEqual(match["outputs"]["no"]["count"], 2)
            self.assertFalse((folder / "Invoices").exists())

    def test_infers_group_destination_and_leaves_watcher_paused(self):
        draft = make_draft("When new files arrive, group files that start with IMG")
        self.assertEqual(draft["trigger"], "watch")
        self.assertFalse(draft["enabled"])
        self.assertEqual(draft["graph"]["nodes"][1]["name_match"], "starts_with")
        self.assertEqual(draft["graph"]["nodes"][2]["destination"], "IMG")

    def test_rename_and_schedule_report(self):
        rename = make_draft('Rename images with summer in their names using prefix "Trip to Goa"')
        self.assertEqual(rename["graph"]["nodes"][2]["prefix"], "Trip to Goa")
        report = make_draft("Every week, create a report of CSV files")
        self.assertEqual(report["minutes"], 10080)
        self.assertEqual(report["graph"]["nodes"][2]["type"], "report")
        self.assertFalse(report["enabled"])

    def test_exact_and_quoted_words(self):
        draft = make_draft('Move files named "Trial and Error" into "Notes to Keep"')
        self.assertEqual(draft["graph"]["nodes"][1]["filename"], "Trial and Error")
        self.assertEqual(draft["graph"]["nodes"][1]["name_match"], "equals")
        self.assertEqual(draft["graph"]["nodes"][2]["destination"], "Notes to Keep")

    def test_rejects_unsupported_or_unsafe_requests(self):
        for request in ("Delete old files", "Move everything", "Move files where name contains invoice and into Bills",
                        r"Move PDFs into ..\Elsewhere", "Move PDFs into Windows"):
            with self.subTest(request=request), self.assertRaises(ValueError):
                make_draft(request)


    def test_type_list_combines_with_grouped_names_and_exclusion(self):
        draft = make_draft("Move PDFs, CSVs, and TXT files with (invoice or receipt) and not draft into Billing")
        filters = draft["graph"]["nodes"][1]["rules"]
        self.assertEqual(len(filters), 2)
        for group in filters:
            self.assertEqual(group[0]["value"], "csv, pdf, txt")
            self.assertTrue(group[-1]["exclude"])
        fixtures = {
            "Invoice.pdf": 10, "receipt.CSV": 20, "receipt.txt": 30, "draft Invoice.pdf": 40,
            "invoice.jpg": 50, "record.csv": 60,
        }
        self.assert_routes(draft, fixtures, {"Invoice.pdf", "receipt.CSV", "receipt.txt"})

    def test_distinct_alternatives_size_and_suffix_round_trip(self):
        draft = make_draft("Move files where (extension is PDF and name ends with final) "
                           "or (extension is CSV and size under 20 bytes) into Billing")
        imported = import_workflow(export_workflow(draft))
        self.assertEqual(imported["graph"], draft["graph"])
        self.assert_routes(imported, {"invoice-final.pdf": 55, "file.pdf": 10, "small.csv": 19,
                                     "large.csv": 20, "final.txt": 2},
                           {"invoice-final.pdf", "small.csv"})

    def test_bad_size_and_dangling_operator_are_rejected(self):
        for text in (
            "Move files where name contains invoice and size over into Billing",
            "Move files where size over 8 bundles into Billing",
            "Move files where (name contains invoice or name contains receipt into Billing",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                make_draft(text)


    def test_quoted_source_pick_and_put_with_repeated_file_types(self):
        source = r"C:\Users\Sample User\OneDrive\Documents"
        prompt = (f'from this path "{source}" pick all pdf word file xlsx file containing names '
                  'Milind or vicky and put them into a new folder named MilindT')
        draft = make_draft(prompt)
        self.assertEqual(draft["folder"], source)
        self.assertEqual(make_draft('"' + prompt + '"'), draft)
        self.assertFalse(draft["enabled"])
        self.assertEqual(draft["graph"]["nodes"][2]["destination"], "MilindT")
        fixtures = {"Milind.pdf": 10, "Vicky overview.docx": 10, "MiliND.doc": 10,
                    "Report Vicky.xlsx": 10, "Milind.csv": 10, "Someone else.docx": 10}
        self.assert_routes(draft, fixtures, {"Milind.pdf", "Vicky overview.docx", "MiliND.doc", "Report Vicky.xlsx"})

    def assert_routes(self, draft, fixtures, selected):
        with TemporaryDirectory(dir=Path.cwd()) as directory:
            folder = Path(directory)
            for filename, size in fixtures.items():
                (folder / filename).write_bytes(b"X" * size)
            draft["folder"] = str(folder)
            result, _ = plan(validate(draft, set()))
            self.assertEqual({move["source"] for move in result["moves"]}, selected)
            outputs = next(step["outputs"] for step in result["steps"] if step["id"] == "match")
            self.assertEqual(set(outputs["yes"]["sample"]), selected)
            self.assertEqual(set(outputs["no"]["sample"]), fixtures.keys() - selected)
