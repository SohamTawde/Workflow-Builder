import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "@xyflow/react/style.css";
import "./styles.css";
import "./workspace.css";
import { BrandMark, Landing } from "./Landing";
import { panelId, tabId, Tabs, ThemeButton } from "./InterfaceControls";
import type { Appearance, Theme } from "./InterfaceControls";
import { WorkflowLibrary } from "./WorkflowLibrary";
import { formatDate, RecoveryReview, RunData, Settings, TemplatePicker } from "./Panels";
import { Describe } from "./Describe";
import { StepTest, VersionHistory } from "./WorkflowReview";
import { actionKinds, activeRun, api, arrange, catalog, linkId, newStep, newWorkflow, runStatus, validLink } from "./model";
import type { DuplicateApprovals, Kind, Link, Port, RecoveryMode, Result, Run, State, Step, Workflow } from "./model";
import { downloadFile } from "./templates";

const Canvas = lazy(() => import("./Canvas").then((module) => ({ default: module.Canvas })));

const WORKING_COPY = "workflow-builder:draft:1:";
const ACTIVE = "workflow-builder:active";
const THEME = "workflow-builder:theme";
function storage(key: string, value?: string | null) {
  try {
    if (value === undefined) return window.localStorage.getItem(key);
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // The editor can still run when the browser has disabled local storage.
  }
  return null;
}

const keyFor = (workflow: Workflow) => WORKING_COPY + (workflow.id ?? "new");
const firstNode = (workflow: Workflow) => workflow.graph.nodes.find((node) => node.type === "trigger")!.id;
const displayName = (workflow: Workflow) => workflow.name.trim() || "Untitled workflow";
const triggerLabels: Record<Run["trigger"], string> = {
  manual: "Manual run", schedule: "Scheduled run", watch: "Folder arrival",
};

function configKey(workflow?: Workflow) {
  if (!workflow) return "";
  const { next_run: _nextRun, watch_error: _watchError, ...config } = workflow;
  return JSON.stringify(config);
}

function workingCopy(workflow: Workflow): Workflow {
  const stored = storage(keyFor(workflow));
  if (!stored) return workflow;
  try {
    const copy = JSON.parse(stored) as Workflow;
    if (copy.graph.version === 1 && copy.graph.nodes.some((node) => node.type === "trigger")) {
      return { ...copy, id: workflow.id, next_run: workflow.next_run, watch_error: workflow.watch_error };
    }
  } catch {
    return workflow;
  }
  return workflow;
}

type WorkspaceEntry = "library" | "editor" | "sample" | "history";

type InspectorTab = "settings" | "data";

function App({ entry, ...appearance }: { entry: WorkspaceEntry } & Appearance) {
  const [state, setState] = useState<State>({ workflows: [], runs: [], demo_folder: "" });
  const [draft, setDraft] = useState<Workflow>();
  const [history, setHistory] = useState<Run>();
  const [view, setView] = useState<"library" | "editor" | "history" | "run">(entry === "sample" ? "editor" : entry);
  const [selected, setSelected] = useState("start");
  const [selectedEdge, setSelectedEdge] = useState("");
  const [undo, setUndo] = useState<Workflow[]>([]);
  const [tab, setTab] = useState<InspectorTab>("settings");
  const [palette, setPalette] = useState(false);
  const [showTemplates, setShowTemplates] = useState(false);
  const [showDescribe, setShowDescribe] = useState(false);
  const [showTest, setShowTest] = useState(false);
  const [showVersions, setShowVersions] = useState(false);
  const importField = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<Result>();
  const [preview, setPreview] = useState<{
    workflow: Workflow; token: string; approvals?: Record<string, string>; duplicate_approvals?: DuplicateApprovals;
  }>();
  const [lastStatus, setLastStatus] = useState<Run["status"]>();
  const [runId, setRunId] = useState<number>();
  const [review, setReview] = useState<RecoveryMode>();
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState<{ text: string; error?: boolean }>();
  const nameField = useRef<HTMLInputElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const working = view === "run" ? history?.result?.workflow : draft;
  const runResult = view === "run" ? history?.result ?? undefined : result;
  const runTarget = view === "run" ? history?.id : runId;
  const running = activeRun(view === "run" ? history?.status : lastStatus);
  const watchedRun = running && (view === "editor" || view === "run") ? runTarget : undefined;
  const locked = Boolean(busy) || running;
  const recoveryActions = runResult && runTarget && !running && <>
    {runResult.can_retry && <button disabled={Boolean(busy)} onClick={() => setReview("retry")}>Retry remaining moves</button>}
    {runResult.can_undo && <button disabled={Boolean(busy)} onClick={() => setReview("undo")}>
      {runResult.workflow?.graph.nodes.some((node) => node.type === "rename") ? "Undo file changes" : "Undo file moves"}
    </button>}
  </>;
  const step = working?.graph.nodes.find((node) => node.id === selected);
  const edge = working?.graph.edges.find((link) => linkId(link) === selectedEdge);
  const published = draft?.id ? state.workflows.find((workflow) => workflow.id === draft.id) : undefined;
  const dirty = draft && configKey(draft) !== configKey(published);

  function openWorkflow(saved: Workflow, screen: "editor" | "library" | "history" = "editor") {
    const next = workingCopy(saved);
    setDraft(next);
    setSelected(firstNode(next));
    setSelectedEdge("");
    setUndo([]);
    setResult(undefined);
    setPreview(undefined);
    setLastStatus(undefined);
    setRunId(undefined);
    setTab("settings");
    setView(screen);
    setPalette(false);
    setShowTemplates(false);
    setShowDescribe(false);
    setShowTest(false);
    setShowVersions(false);
    setNotice(undefined);
    storage(ACTIVE, saved.id ?? "new");
  }

  useEffect(() => {
    let open = true;
    api<State>("state").then((loaded) => {
      if (!open) return;
      setState(loaded);
      const preferred = storage(ACTIVE);
      const sample = loaded.workflows.find((workflow) => workflow.name === "File PDF receipts");
      const saved = preferred === "new" ? newWorkflow() :
        loaded.workflows.find((workflow) => workflow.id === preferred);
      openWorkflow((entry === "sample" ? sample : saved) ?? loaded.workflows[0] ?? newWorkflow(),
        entry === "sample" ? "editor" : entry);
    }).catch((error: Error) => { if (open) setNotice({ text: error.message, error: true }); });
    return () => { open = false; };
  }, []);

  useEffect(() => {
    if (!draft) return;
    storage(keyFor(draft), dirty ? JSON.stringify(draft) : null);
  }, [draft, dirty]);

  useEffect(() => {
    if (palette) picker.current?.focus();
  }, [palette]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void api<State>("state").then((loaded) => setState((old) => ({
        ...old, automatic_paused: loaded.automatic_paused,
        runs: view === "history" ? loaded.runs : old.runs,
        workflows: old.workflows.map((workflow) => {
          const current = loaded.workflows.find((record) => record.id === workflow.id);
          return current ? { ...workflow, watch_error: current.watch_error } : workflow;
        }),
      }))).catch(() => {});
    }, 5000);
    return () => window.clearInterval(timer);
  }, [view]);

  function selectStep(id: string) {
    setSelected(id);
    setSelectedEdge("");
  }

  function commit(next: Workflow) {
    if (!draft || locked || JSON.stringify(next) === JSON.stringify(draft)) return;
    setUndo((stack) => [...stack.slice(-39), draft]);
    setDraft(next);
    setResult(undefined);
    setPreview(undefined);
    setLastStatus(undefined);
    setRunId(undefined);
    setTab("settings");
    setNotice(undefined);
  }

  function undoEdit() {
    const previous = undo.at(-1);
    if (!previous || locked || view !== "editor") return;
    setUndo((stack) => stack.slice(0, -1));
    setDraft(previous);
    selectStep(previous.graph.nodes.some((node) => node.id === selected) ? selected : firstNode(previous));
    setResult(undefined);
    setPreview(undefined);
    setLastStatus(undefined);
    setRunId(undefined);
    setTab("settings");
    setNotice(undefined);
  }

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (review || showTemplates || showDescribe) return;
      if (event.key === "Escape") setPalette(false);
      const target = event.target as HTMLElement;
      const editing = target.matches("input, textarea, select, [contenteditable=true]");
      if (!editing && (event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === "z") {
        if (!undo.length || locked || view !== "editor") return;
        event.preventDefault();
        undoEdit();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [undo, locked, view, selected, review, showTemplates, showDescribe]);

  async function perform(label: string, task: () => Promise<void>) {
    if (busy) return;
    setBusy(label);
    setNotice(undefined);
    try {
      await task();
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : String(error), error: true });
    } finally {
      setBusy("");
    }
  }

  function openNewDraft(workflow: Workflow) {
    const stored = workingCopy(newWorkflow());
    if ((stored.folder || stored.graph.nodes.length > 1 || stored.name !== "Untitled workflow") &&
      !window.confirm("Replace your current unpublished new draft with this workflow?")) return;
    storage(keyFor(workflow), null);
    openWorkflow(workflow);
  }

  function importFile(file?: File) {
    if (!file) return;
    void perform("Importing…", async () => {
      if (file.size > 65536) throw new Error("Choose a workflow JSON file under 64 KB.");
      let payload: unknown;
      try { payload = JSON.parse(await file.text()); }
      catch { throw new Error("This file does not contain valid JSON."); }
      const workflow = await api<Workflow>("import", payload);
      openNewDraft(workflow);
    });
  }

  function exportDraft() {
    if (!draft) return;
    void perform("Exporting…", async () => {
      const portable = await api("export", draft);
      downloadFile(displayName(draft) + ".workflow.json", "application/json",
        JSON.stringify(portable, null, 2) + "\n");
      setNotice({ text: "Workflow exported. Add a source folder when you import it." });
    });
  }

  function publish() {
    if (!draft) return;
    void perform("Publishing…", async () => {
      const saved = await api<Workflow>("save", draft);
      storage(keyFor(draft), null);
      storage(ACTIVE, saved.id ?? null);
      setState((old) => ({ ...old, workflows: [saved, ...old.workflows.filter((workflow) => workflow.id !== saved.id)] }));
      setDraft(saved);
      setNotice({ text: "Workflow published." });
    });
  }

  function removeWorkflow() {
    if (!draft?.id || !window.confirm("Delete this workflow and stop its automatic runs? Run history will remain.")) return;
    void perform("Deleting…", async () => {
      await api("delete", { id: draft.id });
      storage(keyFor(draft), null);
      const loaded = await api<State>("state");
      setState(loaded);
      openWorkflow(loaded.workflows[0] ?? newWorkflow());
      setNotice({ text: "Workflow deleted." });
    });
  }

  function previewRun() {
    if (!draft) return;
    void perform("Planning…", async () => {
      setResult(undefined);
      setPreview(undefined);
      setLastStatus(undefined);
      setRunId(undefined);
      const planned = await api<Result>("preview", { workflow: draft });
      if (!planned.token) throw new Error("The preview did not return a run plan.");
      setPreview({ workflow: draft, token: planned.token });
      setResult(planned);
      setTab("data");
      selectStep(draft.graph.nodes.find((node) => node.type === "duplicates")?.id ??
        draft.graph.nodes.find((node) => node.type === "condition" || node.type === "filter")?.id ?? firstNode(draft));
    });
  }

  function updateRouteChoice(source: string, node: string) {
    if (!preview || locked) return;
    void perform("Updating preview...", async () => {
      const approvals = { ...preview.approvals, [source]: node };
      const next = { ...preview, approvals };
      const planned = await api<Result>("preview", next);
      if (!planned.token) throw new Error("The preview did not return a run plan.");
      setPreview({ ...next, token: planned.token });
      setResult(planned);
    });
  }

  function updateDuplicateChoice(node: string, group: string, keeper: string) {
    if (!preview || locked) return;
    void perform("Updating preview…", async () => {
      const groups = { ...preview.duplicate_approvals?.[node] };
      if (keeper) groups[group] = keeper;
      else delete groups[group];
      const next = { ...preview, duplicate_approvals: { ...preview.duplicate_approvals, [node]: groups } };
      const planned = await api<Result>("preview", next);
      if (!planned.token) throw new Error("The preview did not return a run plan.");
      setPreview({ ...next, token: planned.token });
      setResult(planned);
    });
  }

  function toggleAutomaticRuns() {
    void perform("Updating automatic runs…", async () => {
      const { paused } = await api<{ paused: boolean }>("automatic-pause", { paused: !state.automatic_paused });
      setState((old) => ({ ...old, automatic_paused: paused }));
    });
  }

  function acceptRun(run: Run, target: "editor" | "run") {
    if (target === "editor") {
      setRunId(run.id);
      setLastStatus(run.status);
      setResult(run.result ?? undefined);
    } else {
      setHistory(run);
    }
    setState((old) => ({ ...old, runs: [run, ...old.runs.filter((row) => row.id !== run.id)]
      .sort((a, b) => b.id - a.id).slice(0, 30) }));
  }

  useEffect(() => {
    if (watchedRun === undefined || (view !== "editor" && view !== "run")) return;
    const identifier = watchedRun;
    const target = view;
    let watching = true;
    let timer: number;
    async function poll() {
      try {
        const run = await api<Run>("run/" + identifier);
        if (!watching) return;
        acceptRun(run, target);
        if (activeRun(run.status)) timer = window.setTimeout(poll, 180);
      } catch {
        if (watching) timer = window.setTimeout(poll, 1000);
      }
    }
    void poll();
    return () => { watching = false; window.clearTimeout(timer); };
  }, [watchedRun, view]);

  function runWorkflow() {
    if (!preview) return;
    void perform("Starting run…", async () => {
      const run = await api<Run>("run", preview);
      setPreview(undefined);
      acceptRun(run, "editor");
      setTab("data");
    });
  }

  function startRecovery() {
    if (!review || !runTarget || (view !== "editor" && view !== "run")) return;
    const mode = review;
    const id = runTarget;
    const target = view;
    setReview(undefined);
    void perform("Starting recovery…", async () => {
      acceptRun(await api<Run>("recover", { id, mode }), target);
      setTab("data");
    });
  }

  function showHistory() {
    setView("history");
    setPalette(false);
    void perform("Loading history…", async () => setState(await api<State>("state")));
  }

  function openRun(run: Run) {
    void perform("Loading run…", async () => {
      const loaded = await api<Run>("run/" + run.id);
      setHistory(loaded);
      setView("run");
      setTab("data");
      const workflow = loaded.result?.workflow;
      if (workflow) selectStep(workflow.graph.nodes.find((node) => node.type === "condition")?.id ?? firstNode(workflow));
    });
  }

  function updateNode(values: Partial<Step>) {
    if (!draft || !step) return;
    commit({ ...draft, graph: { ...draft.graph, nodes: draft.graph.nodes.map((node) =>
      node.id === step.id ? { ...node, ...values } : node) } });
  }

  function addStep(kind: Kind) {
    if (!draft) return;
    const parent = step ?? draft.graph.nodes.find((node) => node.type === "trigger")!;
    const available = (catalog[parent.type].ports as readonly Port[]).find((port) =>
      !draft.graph.edges.some((link) => link.source === parent.id && link.port === port));
    const node = newStep(kind, parent.x + 270, parent.y + (available === "yes" ? -105 : available === "no" ? 105 : 0));
    const edges = available ? [...draft.graph.edges, { source: parent.id, target: node.id, port: available }] : draft.graph.edges;
    commit({ ...draft, graph: { ...draft.graph, nodes: [...draft.graph.nodes, node], edges } });
    selectStep(node.id);
    setPalette(false);
  }

  function removeStep() {
    if (!draft || !step || step.type === "trigger") return;
    commit({ ...draft, graph: { ...draft.graph, nodes: draft.graph.nodes.filter((node) => node.id !== step.id),
      edges: draft.graph.edges.filter((link) => link.source !== step.id && link.target !== step.id) } });
    selectStep(firstNode(draft));
  }

  function connect(link: Link) {
    if (!draft || !validLink(draft.graph, link)) return;
    commit({ ...draft, graph: { ...draft.graph, edges: [...draft.graph.edges, link] } });
  }

  function showEditor() {
    setView("editor");
    setNotice(undefined);
    if (draft) selectStep(firstNode(draft));
    setTab("settings");
  }

  function showLibrary() {
    setView("library");
    setNotice(undefined);
    setPalette(false);
  }

  function createWorkflow() {
    openWorkflow(newWorkflow());
    requestAnimationFrame(() => nameField.current?.select());
  }

  const visibleActions = actionKinds.filter((kind) => (catalog[kind].label + " " + catalog[kind].description)
    .toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <div className="workspace">
      <aside className="sidebar">
        <div className="workspace-brand-row">
          <a className="brand brand-link" href="#top" aria-label="Workflow Builder home"><BrandMark /><span>Workflow <br/>Builder</span></a>
          <ThemeButton {...appearance} />
        </div>
        <nav className="main-nav" aria-label="Workspace">
          <button className={view === "editor" || view === "library" ? "active" : ""} aria-current={view === "editor" || view === "library" ? "page" : undefined}
            onClick={showLibrary} disabled={!draft || Boolean(busy)}>
            <span aria-hidden="true">⑂</span> Workflows
          </button>
          <button className={view === "history" || view === "run" ? "active" : ""} aria-current={view === "history" || view === "run" ? "page" : undefined}
            onClick={showHistory} disabled={Boolean(busy)}>
            <span aria-hidden="true">◷</span> Run history
          </button>
        </nav>
        {view !== "library" && <div className="library">
          <div className="library-header"><h2>Saved workflows</h2>
            <button className="icon-button" aria-label="New workflow" title="New workflow" disabled={Boolean(busy) || !draft}
              onClick={createWorkflow}>+</button>
          </div>
          {state.workflows.map((workflow) => <button key={workflow.id} className={"library-row " +
            (view === "editor" && draft?.id === workflow.id ? "active" : "")}
            aria-current={view === "editor" && draft?.id === workflow.id ? "page" : undefined}
            disabled={Boolean(busy)}
            onClick={() => workflow.id === draft?.id ? showEditor() : openWorkflow(workflow)}>
            <span aria-hidden="true" />{displayName(workflow)}
          </button>)}
        </div>}
        <div className="library-utilities">
          {view !== "editor" && <button className="describe-button" onClick={() => setShowDescribe(true)} disabled={!draft || locked}>Describe a workflow</button>}
          <button onClick={() => setShowTemplates(true)} disabled={!draft || locked}>Templates</button>
          <button onClick={() => importField.current?.click()} disabled={!draft || locked}>Import JSON</button>
          <button onClick={toggleAutomaticRuns} disabled={locked || !draft}>
            {state.automatic_paused ? "Resume automatic runs" : "Pause automatic runs"}
          </button>
          <input type="file" accept=".json,application/json" ref={importField} hidden
            onChange={(event) => {
              importFile(event.target.files?.[0]);
              event.target.value = "";
            }} />
        </div>
        <p className="device"><span /> {state.automatic_paused ? "Automatic runs paused" : "Local workspace"}</p>
      </aside>

      <main aria-label={view === "editor" ? "Workflow editor" : view === "library" ? "Workflows" : "Run history"}>
        {view === "library" && <>
          <header className="workspace-header">
            <div><h1>Workflows</h1><p>Build and manage automations on this computer.</p></div>
            <button className="primary" onClick={createWorkflow} disabled={!draft || Boolean(busy)}>New workflow</button>
          </header>
          {draft && <WorkflowLibrary flows={state.workflows} busy={Boolean(busy)} onOpen={(workflow) =>
            workflow.id === draft.id ? showEditor() : openWorkflow(workflow)} />}
        </>}
        {view === "editor" && draft && <header className="workspace-header">
          <div className="workspace-name">
            <input aria-label="Workflow name" maxLength={120} ref={nameField}
              placeholder="Untitled workflow" value={draft.name} disabled={locked}
              onChange={(event) => commit({ ...draft, name: event.target.value })} />
            <p>{draft.id ? (dirty ? "Unpublished draft" : draft.enabled ? (draft.trigger === "watch" ? "Published · Watching folder" : "Published · Schedule active") : "Published") : "New draft"}</p>
          </div>
          <div className="top-actions">
            {recoveryActions}
            <button className="describe-toolbar" onClick={() => setShowDescribe(true)} disabled={locked}>Describe a workflow</button>
            <button disabled={locked} onClick={exportDraft}>Export JSON</button>
            {draft.id && <button disabled={locked} onClick={() => setShowVersions(true)}>Versions</button>}
            <button disabled={!dirty || locked} onClick={publish}>Publish</button>
            <button className={preview ? "secondary" : "primary"} disabled={locked} onClick={previewRun}>Preview run</button>
            {preview && <button className="primary" disabled={Boolean(busy)} onClick={runWorkflow}>
              {result?.moves?.length ? (
                result.moves.every((move) => draft.graph.nodes.some((node) => node.id === move.node && node.type === "rename"))
                  ? "Run and rename files" : "Run and apply changes"
              ) : "Run workflow"}
            </button>}
          </div>
        </header>}

        {view === "history" && <>
          <header className="workspace-header">
            <div><h1>Run history</h1><p>Open a run to inspect what happened at each step.</p></div>
            <button onClick={showHistory} disabled={Boolean(busy)}>Refresh</button>
          </header>
          <section className="history-list" aria-label="Recent runs">
            {state.runs.length ? state.runs.map((run) => <button key={run.id} className="run-row"
              onClick={() => openRun(run)} disabled={Boolean(busy)}>
              <span><strong>{run.workflow_name}</strong><small>{triggerLabels[run.trigger]}</small></span>
              <time dateTime={new Date(run.started * 1000).toISOString()}>{formatDate(run.started)}</time>
              <span className={"status " + run.status}>{runStatus[run.status]}</span>
            </button>) : <p>Run a workflow to see its results here.</p>}
          </section>
        </>}

        {view === "run" && history && <header className="workspace-header">
          <div><h1>{history.workflow_name}</h1>
            <p>{runStatus[history.status]} · {formatDate(history.started)}</p></div>
          <div className="top-actions">{recoveryActions}
            <button onClick={showHistory} disabled={Boolean(busy)}>All runs</button>
          </div>
        </header>}

        {!draft && view === "editor" && <header className="workspace-header"><h1>Workflow Builder</h1></header>}
        {notice && <p className={"notice " + (notice.error ? "error" : "")} role={notice.error ? "alert" : "status"}>
          {notice.text}<button aria-label="Dismiss message" onClick={() => setNotice(undefined)}>×</button>
        </p>}

        {working && (view === "editor" || view === "run") && <div className="studio" aria-busy={Boolean(busy)}>
          <section className="canvas" aria-label="Workflow canvas">
            <div className="canvas-toolbar">
              <div className="canvas-label">
                <strong>{view === "run" ? "Run snapshot" : "Canvas"}</strong>
                {preview && view === "editor" && <span className="status preview">Preview</span>}
                {!preview && lastStatus && view === "editor" && <span className={"status " + lastStatus}>{runStatus[lastStatus]}</span>}
              </div>
              {view === "editor" && <div className="canvas-actions">
                <button aria-label="Undo edit" title="Undo edit (Ctrl+Z)" disabled={!undo.length || locked} onClick={undoEdit}>↶</button>
                <button disabled={locked} onClick={() => draft && commit({ ...draft, graph: arrange(draft.graph) })}>Auto-layout</button>
                <button className="add-button" aria-expanded={palette} disabled={locked}
                  onClick={() => { setPalette(!palette); setQuery(""); }}>+ Add step</button>
              </div>}
            </div>
            <div className="flow-frame">
              <Suspense fallback={<p className="canvas-loading">Loading canvas…</p>}>
              <Canvas key={view === "run" ? "run:" + history?.id : draft?.id ?? "new"} workflow={working} result={runResult}
                dark={appearance.theme === "dark"}
                selected={selected} edge={selectedEdge} readOnly={view === "run" || locked}
                onSelect={selectStep} onEdge={(id) => { setSelectedEdge(id); if (view === "editor") setTab("settings"); }}
                onConnect={connect} onPosition={(positions) => draft && commit({ ...draft, graph: {
                  ...draft.graph, nodes: draft.graph.nodes.map((node) =>
                    ({ ...node, ...positions.find((item) => item.id === node.id) })),
                } })} />
              </Suspense>
              {palette && view === "editor" && <div className="palette" aria-label="Add a workflow step">
                <input ref={picker} aria-label="Search actions" placeholder="Search actions…" value={query}
                  onChange={(event) => setQuery(event.target.value)} />
                {visibleActions.length ? visibleActions.map((kind) => <button key={kind}
                  disabled={Boolean(busy)} onClick={() => addStep(kind)}>
                  <span className={"node-icon " + kind} aria-hidden="true">{catalog[kind].icon}</span>
                  <span><strong>{catalog[kind].label}</strong><small>{catalog[kind].description}</small></span>
                </button>) : <p className="help">No matching actions.</p>}
              </div>}
            </div>
            <footer className="canvas-footer">
              <span>{working.graph.nodes.length} steps <span className="dot">·</span> {working.graph.edges.length} connections</span>
              <span role="status">{busy || (running ? "Run in progress" : view === "editor" && preview ? "Preview ready" : "")}</span>
            </footer>
          </section>
          <aside className="inspector" aria-label="Step inspector">
            {view === "editor" ? <div className="inspector-tabs">
              <Tabs<InspectorTab> group="inspector" label="Step inspector views" value={tab} onChange={setTab} tabs={[
                { value: "settings", label: "Settings", disabled: Boolean(busy) },
                { value: "data", label: "Run data", disabled: Boolean(busy) || !runResult },
              ]} />
              <button className="test-step-button" disabled={!step || !!edge || locked}
                onClick={() => setShowTest(true)}>Test step</button>
            </div> : <div className="inspector-tabs inspector-title"><h2>Run data</h2></div>}
            {view === "editor" && <div className="inspector-scroll" role="tabpanel" inert={locked}
              id={panelId("inspector", "settings")} aria-labelledby={tabId("inspector", "settings")} hidden={tab !== "settings"}>
              {tab === "settings" && draft && <>
              <Settings workflow={{ ...draft, watch_error: published?.watch_error }} node={step} link={edge} sampleFolder={state.demo_folder}
                onWorkflow={(settings) => commit({ ...draft, ...settings })} onStep={updateNode} onDelete={removeStep}
                onDisconnect={() => {
                  commit({ ...draft, graph: { ...draft.graph, edges: draft.graph.edges.filter((item) => item !== edge) } });
                  setSelectedEdge("");
                }} />
              {draft.id && step?.type === "trigger" && !edge &&
                <div className="workflow-management"><button className="danger" onClick={removeWorkflow}>Delete workflow</button></div>}
              </>}
            </div>}
            <div className="inspector-scroll" role={view === "editor" ? "tabpanel" : undefined}
              id={view === "editor" ? panelId("inspector", "data") : undefined}
              aria-labelledby={view === "editor" ? tabId("inspector", "data") : undefined}
              hidden={view === "editor" && tab !== "data"}>
              {(view === "run" || tab === "data") && <RunData workflow={working} selected={selected} result={runResult}
                preview={Boolean(preview) && view === "editor"} reviewBusy={locked}
                onRouteChoice={updateRouteChoice} onDuplicateChoice={updateDuplicateChoice} />}
            </div>
          </aside>
        </div>}

        {showDescribe && <Describe onClose={() => setShowDescribe(false)} onDraft={openNewDraft} />}
        {showTemplates && <TemplatePicker onClose={() => setShowTemplates(false)} onUse={openNewDraft} />}
        {showTest && draft && step && <StepTest workflow={draft} step={step} onClose={() => setShowTest(false)} />}
        {showVersions && draft?.id && <VersionHistory workflowId={draft.id} onClose={() => setShowVersions(false)}
          onRestore={(workflow) => {
            const restored = { ...workflow, id: draft.id };
            commit(restored);
            selectStep(firstNode(restored));
            setShowVersions(false);
            setNotice({ text: "Version loaded as a draft. Publish to apply it." });
          }} />}
        {review && runResult && <RecoveryReview mode={review}
          rows={(review === "undo" ? runResult.moved : runResult.retry_moves) ?? []}
          onClose={() => setReview(undefined)} onConfirm={startRecovery} />}
        {view === "run" && !working && <section className="history-list">
          <RunData result={history?.result} preview={false} />
        </section>}
      </main>
    </div>
  );
}

function entryFromHash(): WorkspaceEntry | null {
  if (window.location.hash === "#/workspace") return "library";
  if (window.location.hash === "#/workspace/sample") return "sample";
  if (window.location.hash === "#/workspace/editor") return "editor";
  if (window.location.hash === "#/workspace/history") return "history";
  return null;
}

function Root() {
  const [entry, setEntry] = useState(entryFromHash);
  const [theme, setTheme] = useState<Theme>(() => storage(THEME) === "dark" ? "dark" : "light");
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#151729" : "#fff9fc");
  }, [theme]);
  const appearance: Appearance = {
    theme,
    onToggleTheme: () => {
      const next = theme === "light" ? "dark" : "light";
      storage(THEME, next);
      setTheme(next);
    },
  };
  useEffect(() => {
    const update = () => setEntry(entryFromHash());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  useEffect(() => {
    if (entry || window.location.hash === "#top") window.scrollTo(0, 0);
  }, [entry]);
  return entry ? <App key={entry} entry={entry} {...appearance} /> : <Landing {...appearance} />;
}

createRoot(document.getElementById("root")!).render(<Root />);
