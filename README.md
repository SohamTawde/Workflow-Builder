# Workflow Builder

A local Windows app for organizing files with a visual workflow. Connect steps, preview exactly what will change, and use Run history to inspect, retry, or undo a run.

![Workflow Builder 0.8.0 walkthrough. Open the receipt sample, test the filter, inspect a skipped file, preview and run the workflow, then undo the moves.](docs/demo.gif)

## Try the sample

1. [Build the editor from source](#run-from-source), or extract a portable Windows x64 build if you already have one. Double-click **Start Workflow Builder.cmd**.
2. On the welcome page, select **Try the sample**, then click **Preview run**. The Yes route takes the sample PDFs to `Receipts`. The No route leaves the CSV and text file in place.
3. Select **Run and apply changes**. Click a step to see its inputs, outputs, duration, and result.
4. Open the run in **Run history**, select **Undo file moves**, and review the restoration paths before confirming.

Choose **Open workspace** to browse your saved workflows. Keep the launcher window open for automatic workflows. Data is saved in `.workflow-builder` beside the launcher. The portable build includes Python and works offline.

The welcome diagram cycles through three workflows automatically. Pause it from the demo header. With reduced motion enabled, use **Next example** to browse at your own pace. Use the theme button in the header or sidebar to switch between light and dark mode. Workflow Builder remembers your choice.

## Build your own workflow

| Feature | How it works |
| --- | --- |
| Visual editor | Drag between connection points. Use **+ Add step** to search actions, **Auto-layout** to arrange the graph, and **Publish** to save it. Draft edits are stored in the browser. |
| Manual, scheduled, and folder triggers | Run on demand, set an interval, or watch for new files. A watcher uses existing files as its starting baseline and waits for two matching observations of new files. |
| File actions | Filter and branch by filename or extension, organize by category, move to a subfolder or month, and batch rename with a prefix and sequential numbers. |
| Reports | Add **Create report** to count files by extension. Select that step in a completed run to download a CSV. |
| Recovery | Review retry or undo in Run history. Undo requires an unchanged file and a free original path. Recovery applies to journaled runs. |
| Step testing and match explanations | Select a node and choose **Test step** to see its inputs, outputs, and file decisions without applying changes. Filter or page through the results by filename and decision. |
| Local document text search | Add a **Document text** condition for text-based PDF, DOCX, and XLSX files. The app leaves unreadable files in place. |
| Duplicate review | Add **Find exact duplicates** before a file action. Choose which original to keep during a manual preview. Only the approved extra copies reach the next action. |
| Published versions | Open **Versions** in a saved workflow to compare published settings and load an earlier version as a draft. |
| Windows tray | Use **Start Workflow Builder in tray.cmd** in the portable ZIP to keep automatic runs active when the browser closes. Open recent runs, pause or resume automatic runs, and exit from the tray menu. |
| Describe a workflow | Type an English request to build an editable draft, or dictate it with a supported browser. |
| Templates and sharing | Try **Sort Downloads**, **File receipts by month**, or **Weekly folder report**. Export JSON shares the graph without the source folder or activation state. An import opens as a draft. |
| Windows notifications | Turn on completion notifications in trigger settings. Windows manages alert delivery. |

The app blocks protected Windows locations and skips recognized system and program files. Choose a personal folder such as Documents or Downloads. Preview a new workflow before turning on an automatic trigger.

[Welcome page](docs/welcome.png) · [Run preview](docs/preview.png) · [Duplicate review](docs/duplicate-review.png) · [Version comparison](docs/workflow-versions.png) · [Undo](docs/recovery.png) · [Architecture](docs/architecture.md) · [Release notes](docs/release-notes.md)

## Describe a workflow

Select **Describe a workflow** and try a request such as “Move PDFs with invoice in the name into Invoices” or “Group files that start with IMG into Photos.” The local builder recognizes common English move, group, rename, and report requests. Add “When new files arrive,” “Every day,” or “Every week,” at the start to set up a paused automatic trigger.

Start with a quoted source folder path to fill it in automatically. Review the steps and source folder, then select **Preview run**. Use **Add more conditions** in an **If / Else** or **Filter files** step to combine file types, filename rules, exclusions, and size checks. All conditions within an alternative must match. A file can match any one of the alternatives.

Try “Move PDFs or CSVs with (invoice or receipt) and not draft into Billing”. Use parentheses when mixing AND and OR. For distinct branches, try “Move files where (extension is PDF and name contains invoice) or (extension is CSV and size under 5 MB) into Billing”.

**Use microphone** fills the request box for review in browsers with speech recognition. The browser may send audio to its transcription service. Typed requests are processed locally. [Browser speech recognition details](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition)

## Route files to several folders

Describe each move in the same request, for example:

> Move PDFs with invoice into Invoices; move CSVs with budget into Reports.

Preview shows the moves grouped by destination. If a file matches several routes, the first listed route is selected. **Review file matches** lets you change its destination or leave it in place.

Straightforward move routes can suggest a filename one edit away from the requested name. Possible typos stay in place until you select a destination. Scheduled and watched runs use exact rules.

Use an explicit content rule such as `Move PDFs where document contains "Payment due" into Invoices` to search inside files. The search reads text already present in supported documents. Scanned pages need OCR. Password-protected, unreadable, or oversized documents are listed in the match results and remain in place.

## Run from source

Install Python 3.10 or newer and Node.js 22.12 or newer. Clone the repository and build the editor.

```powershell
git clone https://github.com/SohamTawde/Workflow-Builder.git
cd Workflow-Builder
python -m pip install -r requirements.txt
cd web
npm ci
npm run build
cd ..
python server.py --open
```

You can also double-click **Start Workflow Builder.cmd** after building. The welcome page opens at `http://127.0.0.1:8765`. Add `--tray` to the server command to use the Windows tray from source. Run `python workflow.py example.workflow.json` for the command-line inventory example.

## Repository layout

| Path | Purpose |
| --- | --- |
| `server.py` and the root Python modules | Local HTTP service, workflow planning, file protections, and run recovery |
| `web/` | React and TypeScript editor, welcome page, and browser tests |
| `tests/` | Python tests using temporary sample folders |
| `docs/` | Demo, screenshots, architecture, release notes, and Windows quick start |
| `tools/` | Portable Windows packaging |
| `.github/workflows/` | Windows CI for the build and tests |

## Tests

Run the Python tests from the project root:

```powershell
python -B -m unittest discover -s tests -v
```

Run the browser tests from `web` after building:

```powershell
npx playwright install chromium
npm test
```

Set `WORKFLOW_TEST_BROWSER` to an installed Edge or Chromium executable to use it for the browser tests. The repository includes a Windows CI workflow that builds the editor and runs both suites.

## Build the portable release

Build the editor, then download the official **Windows embeddable package (64-bit)** for CPython 3.14.9. The packaging script verifies its SHA-256 and produces both the ZIP and a checksum file. [Python release downloads](https://www.python.org/downloads/release/python-3149/)

```powershell
python -m pip download --only-binary=:all: -r requirements.txt
python tools/package_windows.py python-3.14.9-embed-amd64.zip Workflow-Builder-0.8.0-Windows-x64.zip --pdf-wheel pypdf-7.2.0-py3-none-any.whl
```

The [roadmap](plan.md) records the implementation milestones.

The packager verifies the new archive before removing older Workflow Builder Windows release ZIPs and their checksums from the output folder. To keep a second copy, run with `--copy-to DIRECTORY` or add a local `.release-local.json` file in the project root with a `copy_to` setting. The copy is verified before cleanup in that folder. Use `--local-only` for a standalone local build.
