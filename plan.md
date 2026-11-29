# Automated Workflow Builder roadmap

Build a Windows-first automation app for people who want to see exactly what a workflow will do to their files, inspect what happened, and undo supported changes. This keeps the project useful for personal workflows and realistic to maintain on GitHub.

## 0.8.0 preview status

The four milestones below are implemented in the local release. The portable Windows package, sample workflow, release notes, screenshots, architecture diagram, and automated checks are ready for review.

## Next candidates

1. **Workflow-wide file review.** Search all planned files in one table and see each file’s route through the canvas, final destination, and approval state. Start with large-folder paging and a preview progress indicator.
2. **Reusable workflow variables.** Let a template ask for values such as project name, destination, or cutoff date when imported or run. Validate and preview the resolved values together.
3. **Local OCR for scanned PDFs.** Offer it as an explicit option on document-text conditions. Show which pages could be read and hold ambiguous files for review.
4. **Prompt clarification.** Show one or two interpretations when a request leaves an action or condition ambiguous. Let the user resolve the ambiguity before building the draft.
5. **Calendar triggers and missed-run options.** Add weekly and monthly schedules with a visible local time and controls for what happens if Workflow Builder was closed.

## What to match from the market

| Product | What sets the bar | What to build |
| --- | --- | --- |
| Make | Conditional routes and fallback branches | A visual **If/Else** node with labeled paths and a preview showing which route each file takes. [Make router docs](https://help.make.com/router) |
| Zapier | Test individual steps with sample data | A **Test step** button with visible inputs and outputs. [Zapier step testing](https://help.zapier.com/hc/en-us/articles/18811411817741-Test-Zap-steps) |
| n8n | Inspect past executions and retry with saved data | A run timeline that highlights the failing node and lets users retry eligible steps. [n8n execution docs](https://docs.n8n.io/workflows/executions/all-executions/) |
| Power Automate Desktop | A Windows workflow designer with in-place debugging | A Windows folder picker, reusable local actions, and results users can inspect from the canvas. [Power Automate designer](https://learn.microsoft.com/en-us/power-automate/desktop-flows/designer-workspace) |

## Build in four releases

1. **Visual editor and branching.** Keep Python and SQLite, migrate existing saved workflows to a versioned graph, and build the editor in React, TypeScript, and React Flow. Use a searchable action picker, a canvas with drag-to-connect, pan, zoom, and auto-layout, and a right-side inspector for settings and validation. Add keyboard shortcuts, undo for edits, and autosaved drafts. A separate **Publish** action applies changes to active schedules. [React Flow controls](https://reactflow.dev/learn/concepts/built-in-components), [keyboard accessibility](https://reactflow.dev/learn/advanced-use/accessibility)
2. **Preview, run, and recover.** Show the exact proposed changes before a manual run. During execution, highlight each node’s status and record its inputs, outputs, duration, and errors. Journal completed moves and renames so they can be undone when the files are unchanged and their original paths are free. Verify that a restart or retry can’t repeat a completed move.
3. **Everyday automations.** Add a folder watcher, batch rename, CSV report export, and Windows notifications. Ship three editable templates for sorting Downloads, filing receipts by month, and producing a weekly folder report. Add JSON import and export so workflows can be shared on GitHub with machine-specific paths supplied during setup.
4. **Portfolio-ready release.** Package a Windows download and publish a short demo, screenshots, an architecture diagram, and setup instructions. Add automated checks for workflow migration, file collisions, interrupted runs, and keyboard navigation. The release goal is for someone on a clean Windows machine to run the sample and understand the result in under five minutes.

## File access boundary

Apply the same Windows path restrictions to the editor, imported workflows, the folder watcher, scheduled runs, retries, and undo. Reject protected locations with an explanation and direct users to a personal folder. Skip recognized system and program files in allowed folders.

## First build target

Make this workflow work end to end on the new canvas.

**Manual trigger → If file is a PDF → Move to Receipts. Otherwise, leave it in place.**

Open it with sample files, preview both branches, run it, and click each node to see what it processed. This verifies the editor, branching, preview, and run inspector together.
