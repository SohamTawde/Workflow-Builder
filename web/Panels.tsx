import { useEffect, useRef, useState } from "react";
import { catalog, portLabel, runMode, runStatus, stepStatus, stepTitle } from "./model";
import type { Link, MatchFilter, MatchOutcome, Move, Port, RecoveryMode, Result, RouteChoice, Step, Stream, Trace, Workflow } from "./model";
import { downloadReport, templates } from "./templates";
import { Conditions } from "./Conditions";

export const formatDate = (seconds: number) =>
  new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(seconds * 1000);

export function Settings({ workflow, node, link, sampleFolder, onWorkflow, onStep, onDelete, onDisconnect }:
  { workflow: Workflow; node?: Step; link?: Link; sampleFolder: string;
    onWorkflow: (settings: Partial<Workflow>) => void; onStep: (settings: Partial<Step>) => void;
    onDelete: () => void; onDisconnect: () => void }) {
  if (link) {
    const source = workflow.graph.nodes.find((step) => step.id === link.source)!;
    const target = workflow.graph.nodes.find((step) => step.id === link.target)!;
    return <div className="inspector-body">
      <h2>{portLabel[link.port]} connection</h2>
      <p>{stepTitle(source, workflow)} → {stepTitle(target, workflow)}</p>
      <button className="danger panel-action" onClick={onDisconnect}>Disconnect</button>
    </div>;
  }
  if (!node) return <div className="inspector-body"><p>Select a step to edit its settings.</p></div>;

  return <div className="inspector-body">
    <div className="step-heading">
      <span className={"node-icon " + node.type} aria-hidden="true">{catalog[node.type].icon}</span>
      <div><h2>{stepTitle(node, workflow)}</h2><p>{catalog[node.type].description}</p></div>
    </div>

    {node.type === "trigger" && <>
      <label>Run this workflow
        <select value={workflow.trigger} onChange={(event) =>
          onWorkflow({ trigger: event.target.value as Workflow["trigger"], enabled: false })}>
          <option value="manual">On demand</option>
          <option value="interval">On a schedule</option>
          <option value="watch">When new files arrive</option>
        </select>
      </label>
      {workflow.trigger === "interval" && <>
        <label>Repeat every (minutes)
          <input type="number" min={1} max={10080} value={workflow.minutes || ""}
            onChange={(event) => onWorkflow({ minutes: Number(event.target.value) })} />
        </label>
        <label className="checkbox">
          <input type="checkbox" checked={workflow.enabled}
            onChange={(event) => onWorkflow({ enabled: event.target.checked })} /> Enable schedule
        </label>
        <p className="help">Publish to apply changes to the schedule. Scheduled runs apply file moves directly while the app is open.</p>
        {workflow.next_run && <p className="help">Next published run {formatDate(workflow.next_run)}</p>}
      </>}
      {workflow.trigger === "watch" && <>
        <label className="checkbox">
          <input type="checkbox" checked={workflow.enabled}
            onChange={(event) => onWorkflow({ enabled: event.target.checked })} /> Enable folder watcher
        </label>
        <p className="help">Publish to watch for stable new files while the app is open. Files already in the folder form the starting baseline.</p>
        {workflow.watch_error && <p className="run-warning">{workflow.watch_error}</p>}
      </>}
      <label>Source folder
        <input value={workflow.folder} onChange={(event) => onWorkflow({ folder: event.target.value })}
          spellCheck={false} placeholder={"C:\\Users\\You\\Downloads"} />
      </label>
      <p className="help">Paste a personal folder path from File Explorer.</p>
      {sampleFolder && <button className="text-button" onClick={() => onWorkflow({ folder: sampleFolder })}>Use sample folder</button>}
      <label className="checkbox">
        <input type="checkbox" checked={Boolean(workflow.notify)}
          onChange={(event) => onWorkflow({ notify: event.target.checked })} /> Windows completion notifications
      </label>
      <p className="help">Windows notification settings control whether alerts appear.</p>
    </>}

    {(node.type === "condition" || node.type === "filter") && <>
      <Conditions node={node} onStep={onStep} />
      {node.type === "condition" && <div className="branch-guidance">
        <p><strong className="yes">Yes</strong> Files match the rules above.</p>
        <p><strong className="no">No</strong> Files that fail the rules. Files the app cannot evaluate stay in place.</p>
      </div>}
    </>}

    {node.type === "move" && <>
      <label>Destination subfolder
        <input value={node.destination ?? ""} placeholder="Receipts"
          onChange={(event) => onStep({ destination: event.target.value })} />
      </label>
      <p className="help">Enter a single folder name. Files with a name already in the destination are skipped.</p>
      <label className="checkbox">
        <input type="checkbox" checked={Boolean(node.by_month)}
          onChange={(event) => onStep({ by_month: event.target.checked })} /> Group by last-modified month
      </label>
    </>}

    {node.type === "rename" && <>
      <label>Filename prefix
        <input value={node.prefix ?? ""} placeholder="Receipt" onChange={(event) => onStep({ prefix: event.target.value })} />
      </label>
      <label>Starting number
        <input type="number" min={1} max={99999} value={node.first || ""}
          onChange={(event) => onStep({ first: Number(event.target.value) })} />
      </label>
      <p className="help">Names are numbered in filename order and keep their extensions. Occupied numbers are passed over. Files already following this pattern stay in place.</p>
    </>}

    {node.type === "report" && <label>Report title
      <input value={node.title ?? ""} onChange={(event) => onStep({ title: event.target.value })} />
    </label>}

    {node.type === "organize" && <p className="help">Moves files into category folders inside Sorted files. Existing destinations are skipped.</p>}
    {node.type === "duplicates" && <p className="help">Preview to group identical files and choose one to keep. Other copies reach the next step only after you approve the group during a manual preview.</p>}
    {node.type !== "trigger" && <button className="danger panel-action" onClick={onDelete}>Remove step</button>}
  </div>;
}

function duration(milliseconds: number) {
  if (milliseconds < 1) return "<1 ms";
  if (milliseconds < 1000) return Math.round(milliseconds) + " ms";
  return (milliseconds / 1000).toFixed(1) + " s";
}

function FileList({ stream, fallback }: { stream: Stream; fallback: string }) {
  if (!stream.count) return <p className="help">{fallback}</p>;
  return <>
    <ul className="file-list">{stream.sample.map((file) => <li key={file}>{file}</li>)}</ul>
    {stream.count > stream.sample.length &&
      <p className="help">Showing {stream.sample.length} of {stream.count} files.</p>}
  </>;
}

function MoveList({ label, rows }: { label: string; rows?: Move[] }) {
  if (!rows?.length) return null;
  return <details open className="result-group">
    <summary>{label} <span>{rows.length}</span></summary>
    <ul className="move-list">{rows.map((row) => <li key={row.source + ":" + row.destination}>
      <strong>{row.source}</strong><small>{row.destination}</small>
      {row.reason && <small>{row.reason}</small>}
    </li>)}</ul>
  </details>;
}

function destinationFolder(path: string) {
  return path.replace(/(?:^|[/\\])[^/\\]+$/, "") || "Source folder";
}

function PreviewMoves({ rows, rename }: { rows?: Move[]; rename: boolean }) {
  const folders = new Map<string, Move[]>();
  for (const row of rows ?? []) {
    const folder = destinationFolder(row.destination);
    folders.set(folder, [...(folders.get(folder) ?? []), row]);
  }
  if (folders.size <= 1) return <MoveList label={rename ? "Renames to apply" : "Changes to apply"} rows={rows} />;
  return <section className="result-group">
    <h3>Changes by destination</h3>
    {[...folders].map(([name, moves]) => <MoveList key={name} label={name} rows={moves} />)}
  </section>;
}

function ReviewRoutes({ choices, onChoose, busy }: {
  choices: RouteChoice[]; onChoose?: (source: string, node: string) => void; busy?: boolean;
}) {
  if (!choices.length) return null;
  return <section className="result-group route-review" aria-label="Review file matches">
    <h3>Review file matches</h3>
    <p className="help">Possible typos stay in place unless you choose a folder. When two rules match, the first route is selected.</p>
    {choices.map((choice) => <div className="route-option" key={choice.source}>
      <span className="status">{choice.kind === "similar" ? "Possible typo" : "Matches multiple routes"}</span>
      <label>{choice.source}
        <select value={choice.selected} disabled={busy} onChange={(event) => onChoose?.(choice.source, event.target.value)}>
          <option value="">Leave in place</option>
          {choice.options.map((option) => <option key={option.node} value={option.node}>
            {destinationFolder(option.destination)}
          </option>)}
        </select>
      </label>
    </div>)}
  </section>;
}

const outcomes: Record<MatchOutcome, string> = {
  matched: "Matched", skipped: "Did not match", review: "Needs review", unreadable: "Could not check",
};

function MatchReasons({ trace, onSearch, busy }: {
  trace: Trace; onSearch?: (filter: MatchFilter) => void; busy?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [outcome, setOutcome] = useState<MatchOutcome | "">("");
  const [submitted, setSubmitted] = useState<MatchFilter>({ query: "", outcome: "", offset: 0 });
  const sample = trace.explanations ?? [];
  const rows = onSearch ? sample : sample.filter((row) => (!outcome || row.outcome === outcome) &&
    row.file.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const offset = trace.explanation_offset ?? 0;
  const total = trace.explanation_count ?? 0;
  return <details className="result-group" open={onSearch ? true : undefined}>
    <summary>Match explanations <span>{total}</span></summary>
    <form className="match-filters" onSubmit={(event) => {
      event.preventDefault();
      const filter = { query, outcome, offset: 0 };
      setSubmitted(filter);
      onSearch?.(filter);
    }}>
      <label>Find a file <input value={query} maxLength={260} placeholder="Search filenames"
        onChange={(event) => setQuery(event.target.value)} /></label>
      <label>Match result <select value={outcome} onChange={(event) => setOutcome(event.target.value as MatchOutcome | "")}>
        <option value="">All results</option>
        {Object.entries(outcomes).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      {onSearch && <button type="submit" disabled={busy}>Filter results</button>}
    </form>
    {!onSearch && total > sample.length && <p className="help">Preview shows {sample.length} of {total} files. Use Test step to search all its results.</p>}
    {rows.length ? <ul className="match-reasons">{rows.map((row) => <li key={row.file}>
      <strong>{row.file}</strong><span className={"match-outcome " + row.outcome}>{outcomes[row.outcome]}</span>
      <small>{row.reasons.join(" · ")}</small>
    </li>)}</ul> : <p className="help">No files match these filters.</p>}
    {onSearch && (offset > 0 || offset + rows.length < total) && <div className="match-pages">
      <button type="button" disabled={busy || offset === 0}
        onClick={() => onSearch({ ...submitted, offset: Math.max(0, offset - 100) })}>Previous results</button>
      <button type="button" disabled={busy || offset + rows.length >= total}
        onClick={() => onSearch({ ...submitted, offset: offset + 100 })}>Next results</button>
    </div>}
  </details>;
}

export function RunData({ workflow, selected, result, preview, reviewBusy, onRouteChoice, onDuplicateChoice, onSearch }: {
  workflow?: Workflow; selected?: string; result?: Result | null; preview: boolean;
  reviewBusy?: boolean; onRouteChoice?: (source: string, node: string) => void;
  onDuplicateChoice?: (node: string, group: string, keeper: string) => void;
  onSearch?: (filter: MatchFilter) => void;
}) {
  if (!result) return <div className="inspector-body"><p>No workflow result is available.</p></div>;
  if (result.error) return <div className="inspector-body"><p className="run-error">{result.error}</p></div>;

  const node = workflow?.graph.nodes.find((step) => step.id === selected);
  const trace = result.steps?.find((entry) => entry.id && entry.id === selected);
  const counts = trace?.counts;
  const primaryMoves = preview ? result.moves : result.moved;
  const changesFiles = node && ["move", "organize", "rename"].includes(node.type);
  const showMoves = (rows?: Move[]) => changesFiles ? rows?.filter((row) => row.node === node.id) : rows;
  const isRename = node?.type === "rename";
  const legacyReports = result.steps?.filter((step) => !step.id && step.type === "report") ?? [];

  return <div className="inspector-body">
    <div className="step-heading">
      <div>
        <h2>{node && workflow ? stepTitle(node, workflow) : "Run results"}</h2>
        {trace && <p>{trace.in_count} {trace.in_count === 1 ? "file" : "files"} received by this step</p>}
        {!trace && result.files_scanned !== undefined && <p>{result.files_scanned} files scanned</p>}
      </div>
    </div>
    {trace?.status && <div className="step-result">
      <span className={"status " + trace.status}>{stepStatus[trace.status]}</span>
      {trace.duration_ms != null && <span>{duration(trace.duration_ms)}</span>}
    </div>}
    {result.warnings?.map((warning) => <p key={warning} className="run-warning">{warning}</p>)}
    {!!trace?.unreadable_count && <p className="run-warning">{trace.unreadable_count} files could not be checked and stayed in place.</p>}
    {preview && <ReviewRoutes choices={result.route_choices ?? []} onChoose={onRouteChoice} busy={reviewBusy} />}
    {trace?.explanations && <MatchReasons key={trace.id} trace={trace} onSearch={onSearch} busy={reviewBusy} />}
    {trace?.duplicate_groups && <div className="result-group">
      <h3>Exact duplicate groups <span>{trace.duplicate_groups.length}</span></h3>
      {trace.duplicate_groups.length === 0 && <p className="help">No identical files found in this step’s input.</p>}
      {trace.duplicate_groups.map((group, index) => <div className="route-option" key={group.id}>
        <h3>Group {index + 1} · {group.bytes.toLocaleString()} bytes per file</h3>
        <ul className="file-list">{group.files.map((name) => <li key={name}>{name}</li>)}</ul>
        {preview && onDuplicateChoice && trace.id && <label>Keep this file
          <select value={group.keeper} disabled={reviewBusy}
            onChange={(event) => onDuplicateChoice(trace.id!, group.id, event.target.value)}>
            <option value="">Leave all copies in place</option>
            {group.files.map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>}
        {group.keeper && <p className="help">Keeping {group.keeper}. Other copies pass to the next step.</p>}
      </div>)}
    </div>}
    {node?.type === "condition" && trace?.outputs && <div className="branch-data">
      {(["yes", "no"] as Port[]).map((port) => {
        const stream = trace.outputs?.[port];
        return stream && <div className={"branch-card " + port} key={port}>
          <h3>{portLabel[port]} <span>{stream.count}</span></h3>
          <FileList stream={stream} fallback="No files on this branch." />
        </div>;
      })}
    </div>}
    {node?.type === "filter" && trace?.outputs?.next &&
      <div className="result-group"><h3>{trace.outputs.next.count} files matched</h3>
        <FileList stream={trace.outputs.next} fallback="No files matched." /></div>}
    {(node?.type === "leave" || node?.type === "trigger") && trace &&
      <div className="result-group"><h3>{node.type === "leave" ? "Files left in place" : "Source files"}</h3>
        <FileList stream={{ count: trace.in_count ?? 0, sample: trace.input_sample ?? [] }} fallback="No files received." />
      </div>}
    {trace && node?.type !== "trigger" && node?.type !== "leave" &&
      <details className="result-group">
        <summary>Input files <span>{trace.in_count}</span></summary>
        <FileList stream={{ count: trace.in_count ?? 0, sample: trace.input_sample ?? [] }}
          fallback="No files received." />
      </details>}
    {node && ["report", "move", "organize", "rename"].includes(node.type) && trace?.outputs?.next &&
      <details className="result-group">
        <summary>Files passed to next step <span>{trace.outputs.next.count}</span></summary>
        <FileList stream={trace.outputs.next} fallback="No files passed to the next step." />
      </details>}
    {counts && <div className="result-group"><h3>{trace?.title}</h3>
      {!preview && <button className="text-button" onClick={() => downloadReport(trace?.title || "Report", counts)}>Download CSV</button>}
      <ul className="file-list">{Object.entries(counts).map(([extension, count]) =>
        <li key={extension}>{extension} <strong>{count}</strong></li>)}</ul>
      {!Object.keys(counts).length && <p className="help">No files received.</p>}
    </div>}
    {legacyReports.map((report, index) => <div className="result-group" key={index}>
      <h3>{report.title}</h3>
      <button className="text-button" onClick={() => downloadReport(report.title || "Report", report.counts ?? {})}>Download CSV</button>
      <ul className="file-list">{Object.entries(report.counts ?? {}).map(([extension, count]) =>
        <li key={extension}>{extension} <strong>{count}</strong></li>)}</ul>
    </div>)}
    {preview ? <PreviewMoves rows={showMoves(primaryMoves)} rename={isRename} /> :
      <MoveList label={isRename ? "Files renamed" : "Files moved"} rows={showMoves(primaryMoves)} />}
    <MoveList label="Files skipped" rows={showMoves(result.skipped)} />
    <MoveList label="Move errors" rows={showMoves(result.errors)} />
    <MoveList label="Files restored" rows={showMoves(result.restored)} />
    <MoveList label="Undo errors" rows={showMoves(result.undo_errors)} />
    {result.attempts?.length ? <details className="result-group">
      <summary>Run attempts <span>{result.attempts.length}</span></summary>
      <ul className="attempt-list">{result.attempts.map((attempt, index) => <li key={index}>
        <span>{runMode[attempt.mode]}</span>
        <small>{runStatus[attempt.status]}{attempt.duration_ms != null ? " · " + duration(attempt.duration_ms) : ""}</small>
      </li>)}</ul>
    </details> : null}
    {changesFiles && !showMoves(primaryMoves)?.length &&
      !showMoves(result.skipped)?.length && !showMoves(result.errors)?.length && !showMoves(result.restored)?.length &&
      <p className="help">{preview ? "No changes to apply." : "No files changed."}</p>}
  </div>;
}


export function RecoveryReview({ mode, rows, onClose, onConfirm }: {
  mode: RecoveryMode; rows: Move[]; onClose: () => void; onConfirm: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  const undo = mode === "undo";
  const planned = undo ? rows.map((row) => ({ ...row, source: row.destination, destination: row.source })) : rows;

  return <dialog className="recovery-dialog" ref={dialog} aria-labelledby="recovery-heading" onClose={onClose}>
    <header>
      <h2 id="recovery-heading">{undo ? "Review undo" : "Review retry"}</h2>
      <p>{undo ? "Files will return to their original locations if they are unchanged and those paths are free." :
        "Only the remaining files below will be retried. Each file must still match the original run."}</p>
    </header>
    <section className="recovery-files">
      <MoveList label={undo ? "Files to restore" : "Moves to retry"} rows={planned} />
    </section>
    <footer>
      <button autoFocus onClick={() => dialog.current?.close()}>Cancel</button>
      <button className="primary" onClick={onConfirm}>{undo ? "Restore files" : "Retry these files"}</button>
    </footer>
  </dialog>;
}


export function TemplatePicker({ onClose, onUse }: { onClose: () => void; onUse: (workflow: Workflow) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  return <dialog className="recovery-dialog template-dialog" ref={dialog} aria-labelledby="template-heading" onClose={onClose}>
    <header>
      <h2 id="template-heading">Workflow templates</h2>
      <p>Choose a starting point, then set the source folder and preview it.</p>
    </header>
    <section className="recovery-files template-list">
      {templates.map(({ icon, description, workflow }) =>
        <button key={workflow.name} onClick={() => onUse(structuredClone(workflow))}>
          <span className="node-icon" aria-hidden="true">{icon}</span>
          <span><strong>{workflow.name}</strong><small>{description}</small></span>
        </button>)}
    </section>
    <footer><button autoFocus onClick={() => dialog.current?.close()}>Close</button></footer>
  </dialog>;
}
