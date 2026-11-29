# Workflow Builder release notes

## 0.8.0

- Explain file matches and skipped candidates, with a read-only Test step view.
- Search text in supported PDF, Word, and Excel files locally.
- Review exact duplicate groups and choose which copy stays in place.
- Compare published versions and restore a version as a draft.
- Keep the Windows app running in the tray and pause automatic work from the menu or workspace.
- Preserve a failed manual preview for review and recheck the file chosen to keep before moving a duplicate.

## 0.7.2

- Add a floating, rounded welcome navigation bar with a moving section highlight.
- Keep the welcome navigation available on narrow screens and follow reduced-motion preferences.

## 0.7.1

- Replace the welcome tabs with a single demo that cycles through the three workflows while it is visible.
- Keep the pause control inside the demo and let visitors who prefer reduced motion switch examples manually.

## 0.7.0

- Cycle through three animated workflow diagrams, with pause, replay, and support for reduced motion.
- Use a bright light theme by default and remember the optional dark theme across the welcome page and workspace.
- Switch example and inspector tabs with the keyboard and distinguish triggers, conditions, and actions by color.

## 0.6.0

- Add a product walkthrough with interactive examples and a shortcut to the receipt workflow.
- Introduce a searchable workflow library and a lighter workspace, editor, and run history.

## 0.5.0

- Describe several move routes in one request and review the planned files by destination.
- Change a destination when more than one route matches the same file.
- Review likely one-character filename typos and approve them individually for a manual run.

## 0.4.1

- Accept a quoted source path followed by a request such as pick matching files and put them into a new folder.
- Recognize Word files and space-separated file type lists in requests.

## 0.4.0

- Combine filename, file type, and size conditions in **If / Else** and **Filter files** steps.
- Use AND within an alternative, OR between alternatives, and invert a condition for exclusions.
- Describe compound rules in the request box using AND, OR, and parentheses.

## 0.4.0 downloads

- `Workflow-Builder-0.4.0-Windows-x64.zip`
- `Workflow-Builder-0.4.0-Windows-x64.zip.sha256`

## 0.3.0

- Build an editable draft from a plain-English move, group, rename, or report request.
- Match filenames by keyword, prefix, or exact name. Combine a name rule with a file extension.
- Dictate the request using a browser with speech recognition, then review the transcription before building.

The portable release uses the same [Windows setup steps](Quick%20start.txt).

## 0.2.0

Workflow Builder is a local Windows app for organizing files with a visual workflow. The portable x64 release includes the browser editor and a Python runtime.

- Build and publish workflows on a branching canvas with a searchable step library and autosaved drafts.
- Preview exact file moves and renames. Inspect per-step results, retry unfinished changes, and undo eligible changes from Run history.
- Run on demand, on a schedule, or when stable new files arrive. Enable Windows completion notifications for a workflow if wanted.
- Start with the Downloads, monthly receipts, and weekly inventory templates. Download reports as CSV and share workflows in a portable JSON format.
- Importing a workflow starts a draft. Set its source folder and enable any automatic trigger before publishing.

## Download and run

Extract the Windows x64 ZIP and double-click **Start Workflow Builder.cmd**. The included receipt workflow runs on sample files. Source setup and test commands are in the project README.

The runtime is the official CPython 3.14.9 Windows x64 embeddable package. Its license is inside the ZIP. The frontend’s bundled dependency notices are under `app/web/dist/.vite`. [CPython release and checksum](https://www.python.org/downloads/release/python-3149/)
