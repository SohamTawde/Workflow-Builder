import { useState } from "react";
import type { Workflow } from "./model";

const triggers: Record<Workflow["trigger"], string> = {
  manual: "On demand",
  interval: "Schedule",
  watch: "Folder watcher",
};

export function WorkflowLibrary({ flows, busy, onOpen }: {
  flows: Workflow[];
  busy: boolean;
  onOpen: (workflow: Workflow) => void;
}) {
  const [query, setQuery] = useState("");
  const list = flows.filter((flow) => flow.name.toLowerCase().includes(query.trim().toLowerCase()));
  return <section className="workspace-list" aria-label="Workflow library">
    <input className="workspace-search" aria-label="Search workflows" placeholder="Search workflows"
      value={query} onChange={(event) => setQuery(event.target.value)} />
    {list.length ? <table>
      <thead><tr><th scope="col">Workflow</th><th scope="col">Trigger</th><th scope="col">State</th></tr></thead>
      <tbody>{list.map((flow) => <tr key={flow.id}>
        <td><button className="workflow-open" disabled={busy} onClick={() => onOpen(flow)}>{flow.name}</button></td>
        <td>{triggers[flow.trigger]}</td>
        <td><span className={"status " + (flow.enabled ? "completed" : "waiting")}>
          {flow.enabled ? "Active" : flow.trigger === "manual" ? "Ready" : "Paused"}
        </span></td>
      </tr>)}</tbody>
    </table> : <p>{flows.length ? "No workflows match this search." : "Create a workflow or choose a template to get started."}</p>}
  </section>;
}
