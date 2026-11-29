import { useEffect, useRef, useState } from "react";
import { api, linkId, portLabel, stepTitle } from "./model";
import type { MatchFilter, PublishedVersion, Result, Step, VersionDetail, Workflow } from "./model";
import { formatDate, RunData } from "./Panels";

const initialFilter: MatchFilter = { query: "", outcome: "", offset: 0 };

export function StepTest({ workflow, step, onClose }: {
  workflow: Workflow; step: Step; onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const request = useRef(0);
  const [result, setResult] = useState<Result>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  async function search(filter: MatchFilter) {
    const id = ++request.current;
    setBusy(true);
    setError("");
    try {
      const output = await api<Result>("test-step", { workflow, step: step.id, ...filter });
      if (id === request.current) setResult(output);
    } catch (problem) {
      if (id === request.current) setError((problem as Error).message);
    } finally {
      if (id === request.current) setBusy(false);
    }
  }
  useEffect(() => {
    dialog.current?.showModal();
    void search(initialFilter);
    return () => { request.current += 1; };
  }, []);
  return <dialog ref={dialog} className="recovery-dialog inspection-dialog" aria-labelledby="test-step-title"
    onCancel={onClose}>
    <header><h2 id="test-step-title">Test step</h2>
      <p>Preview {stepTitle(step, workflow)} using the files that reach it. No file changes are applied.</p>
    </header>
    <div className="inspection-body" aria-busy={busy}>
      {busy && !result && <p role="status">Testing step…</p>}
      {error && <p className="run-error" role="alert">{error}</p>}
      {result && <RunData workflow={workflow} selected={step.id} result={result}
        preview reviewBusy={busy} onSearch={search} />}
    </div>
    <footer><button onClick={onClose}>Close</button></footer>
  </dialog>;
}

const workflowFields = {
  name: "Workflow name", folder: "Source folder", trigger: "Trigger", minutes: "Schedule interval",
  enabled: "Automatic runs enabled", notify: "Windows notifications",
} as const;
const stepFields = {
  extensions: "File extensions", filename: "Filename text", name_match: "Filename comparison",
  rules: "Conditions", destination: "Destination", by_month: "Group by last-modified month",
  prefix: "Filename prefix", first: "Starting number", title: "Report title",
} as const;

function valueText(value: string | number | boolean | Step["rules"] | undefined) {
  if (Array.isArray(value)) return value.map((group) => group.map((rule) =>
    (rule.exclude ? "Exclude " : "") + rule.field + " " + rule.op.replaceAll("_", " ") + " " + rule.value,
  ).join(" AND ")).join(" OR ");
  if (typeof value === "boolean") return value ? "On" : "Off";
  return value === undefined || value === "" ? "—" : String(value);
}

function changedSettings(earlier: Workflow, later: Workflow) {
  const changes: { label: string; from: string; to: string }[] = [];
  function record(label: string, from: Parameters<typeof valueText>[0], to: Parameters<typeof valueText>[0]) {
    if (valueText(from) !== valueText(to)) changes.push({ label, from: valueText(from), to: valueText(to) });
  }
  for (const field of Object.keys(workflowFields) as (keyof typeof workflowFields)[]) {
    record(workflowFields[field], earlier[field], later[field]);
  }
  const oldSteps = new Map(earlier.graph.nodes.map((step) => [step.id, step]));
  const newSteps = new Map(later.graph.nodes.map((step) => [step.id, step]));
  let layoutChanged = false;
  for (const [id, step] of oldSteps) {
    const next = newSteps.get(id);
    const label = stepTitle(step, earlier);
    if (!next) record("Removed step", label, undefined);
    else {
      record("Step type", label, stepTitle(next, later));
      for (const field of Object.keys(stepFields) as (keyof typeof stepFields)[]) {
        record(label + " · " + stepFields[field], step[field], next[field]);
      }
      layoutChanged ||= step.x !== next.x || step.y !== next.y;
    }
  }
  for (const [id, step] of newSteps) if (!oldSteps.has(id)) record("Added step", undefined, stepTitle(step, later));
  const previousLinks = new Set(earlier.graph.edges.map(linkId));
  const nextLinks = new Set(later.graph.edges.map(linkId));
  for (const [old, workflow, opposite] of [[true, earlier, nextLinks], [false, later, previousLinks]] as const) {
    for (const edge of workflow.graph.edges) {
      if (opposite.has(linkId(edge))) continue;
      const source = workflow.graph.nodes.find((step) => step.id === edge.source)!;
      const target = workflow.graph.nodes.find((step) => step.id === edge.target)!;
      const description = stepTitle(source, workflow) + " · " + portLabel[edge.port] + " → " + stepTitle(target, workflow);
      record(old ? "Removed connection" : "Added connection", old ? description : undefined, old ? undefined : description);
    }
  }
  if (layoutChanged) record("Canvas layout", "Earlier positions", "Updated positions");
  return changes;
}

export function VersionHistory({ workflowId, onRestore, onClose }: {
  workflowId: string; onRestore: (workflow: Workflow) => void; onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [versions, setVersions] = useState<PublishedVersion[]>([]);
  const [older, setOlder] = useState<number>();
  const [newer, setNewer] = useState<number>();
  const [comparison, setComparison] = useState<[VersionDetail, VersionDetail]>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    dialog.current?.showModal();
    let open = true;
    api<PublishedVersion[]>("versions", { id: workflowId }).then((items) => {
      if (!open) return;
      setVersions(items);
      setOlder(items[1]?.version ?? items[0]?.version);
      setNewer(items[0]?.version);
    }).catch((problem: Error) => { if (open) setError(problem.message); })
      .finally(() => { if (open) setLoading(false); });
    return () => { open = false; };
  }, [workflowId]);
  useEffect(() => {
    if (older === undefined || newer === undefined) return;
    let open = true;
    setComparison(undefined);
    setError("");
    const load = (version: number) => api<VersionDetail>("version", { id: workflowId, version });
    const first = load(older);
    Promise.all([first, older === newer ? first : load(newer)]).then((pair) => {
      if (open) setComparison(pair);
    }).catch((problem: Error) => { if (open) setError(problem.message); });
    return () => { open = false; };
  }, [workflowId, older, newer]);
  const options = versions.map((item) => <option key={item.version} value={item.version}>
    Version {item.version} · {formatDate(item.published)}
  </option>);
  const changes = comparison ? changedSettings(comparison[0].workflow, comparison[1].workflow) : [];
  return <dialog ref={dialog} className="recovery-dialog inspection-dialog" aria-labelledby="versions-title" onCancel={onClose}>
    <header><h2 id="versions-title">Workflow versions</h2><p>Compare published snapshots or load one into the editor as a draft.</p></header>
    <div className="inspection-body">
      {loading && <p role="status">Loading versions…</p>}
      {error && <p className="run-error" role="alert">{error}</p>}
      {!loading && !error && !versions.length && <p>No published versions found.</p>}
      {!!versions.length && <div className="match-filters">
        <label>Compare version <select value={older} onChange={(event) => setOlder(Number(event.target.value))}>{options}</select></label>
        <label>Against version <select value={newer} onChange={(event) => setNewer(Number(event.target.value))}>{options}</select></label>
      </div>}
      {comparison && (changes.length ? <table className="version-comparison">
        <thead><tr><th scope="col">Setting</th><th scope="col">Version {older}</th><th scope="col">Version {newer}</th></tr></thead>
        <tbody>{changes.map((change, index) => <tr key={index}>
          <th scope="row">{change.label}</th><td>{change.from}</td><td>{change.to}</td>
        </tr>)}</tbody>
      </table> : <p className="help">These versions have the same settings.</p>)}
    </div>
    <footer><button onClick={onClose}>Close</button>
      <button className="primary" disabled={!comparison || comparison[0].version !== older}
        onClick={() => { if (comparison) onRestore(comparison[0].workflow); }}>Restore as draft</button>
    </footer>
  </dialog>;
}
