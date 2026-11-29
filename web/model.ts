export type Kind = "trigger" | "condition" | "filter" | "move" | "rename" | "leave" | "report" | "organize" | "duplicates";
export type Port = "next" | "yes" | "no";

export interface FileCondition {
  field: "name" | "extension" | "size" | "content";
  op: "contains" | "starts_with" | "ends_with" | "equals" | "is" | "larger" | "smaller" | "at_least" | "at_most";
  value: string;
  exclude: boolean;
}

export interface Step {
  id: string;
  type: Kind;
  x: number;
  y: number;
  extensions?: string;
  filename?: string;
  name_match?: "contains" | "starts_with" | "ends_with" | "equals";
  rules?: FileCondition[][];
  destination?: string;
  by_month?: boolean;
  prefix?: string;
  first?: number;
  title?: string;
}

export interface Link {
  source: string;
  target: string;
  port: Port;
}

export interface Graph {
  version: 1;
  nodes: Step[];
  edges: Link[];
}

export interface Workflow {
  id?: string;
  name: string;
  folder: string;
  trigger: "manual" | "interval" | "watch";
  minutes: number;
  enabled: boolean;
  notify?: boolean;
  watch_error?: string | null;
  next_run?: number | null;
  graph: Graph;
}

export interface Stream {
  count: number;
  sample: string[];
}

export type StepStatus = "waiting" | "running" | "completed" | "failed" | "skipped" | "restored" | "interrupted";
export type RecoveryMode = "retry" | "undo";
export type RunStatus = "queued" | "running" | "completed" | "failed" | "partial" | "interrupted" | "reversed";

export const stepStatus: Record<StepStatus, string> = {
  waiting: "Waiting", running: "Running", completed: "Completed", failed: "Needs attention",
  skipped: "No files", restored: "Restored", interrupted: "Interrupted",
};
export const runStatus: Record<RunStatus, string> = {
  queued: "Queued", running: "Running", completed: "Completed", failed: "Failed",
  partial: "Completed with errors", interrupted: "Interrupted", reversed: "Moves undone",
};
export const activeRun = (status?: RunStatus) => status === "queued" || status === "running";
export const runMode: Record<RecoveryMode | "run", string> = {
  run: "Workflow run", retry: "Retry", undo: "Undo",
};

export interface Trace {
  id?: string;
  type: Kind;
  in_count?: number;
  input_sample?: string[];
  status?: StepStatus;
  duration_ms?: number | null;
  outputs?: Partial<Record<Port, Stream>>;
  count: number;
  counts?: Record<string, number>;
  title?: string;
  unreadable_count?: number;
  explanations?: MatchExplanation[];
  explanation_count?: number;
  explanation_offset?: number;
  duplicate_groups?: DuplicateGroup[];
}

export type MatchOutcome = "matched" | "skipped" | "review" | "unreadable";
export interface MatchExplanation {
  file: string;
  outcome: MatchOutcome;
  reasons: string[];
}
export interface MatchFilter {
  query: string;
  outcome: MatchOutcome | "";
  offset: number;
}
export interface DuplicateGroup {
  id: string;
  bytes: number;
  files: string[];
  keeper: string;
}
export type DuplicateApprovals = Record<string, Record<string, string>>;
export interface PublishedVersion {
  version: number;
  published: number;
}
export interface VersionDetail extends PublishedVersion {
  workflow: Workflow;
}

export interface Move {
  node?: string;
  source: string;
  destination: string;
  reason?: string;
}

export interface RouteChoice {
  source: string;
  kind: "overlap" | "similar";
  options: { node: string; destination: string }[];
  selected: string;
}

export interface Result {
  token?: string;
  folder?: string;
  files_scanned?: number;
  steps?: Trace[];
  moves?: Move[];
  route_choices?: RouteChoice[];
  moved?: Move[];
  skipped?: Move[];
  errors?: Move[];
  restored?: Move[];
  undo_errors?: Move[];
  retry_moves?: Move[];
  can_undo?: boolean;
  can_retry?: boolean;
  mode?: RecoveryMode | "run";
  attempts?: { mode: RecoveryMode | "run"; started: number; status: RunStatus; duration_ms?: number }[];
  error?: string;
  warnings?: string[];
  workflow?: Workflow;
}

export interface Run {
  id: number;
  workflow_name: string;
  trigger: "manual" | "schedule" | "watch";
  started: number;
  status: RunStatus;
  result?: Result | null;
}

export interface State {
  workflows: Workflow[];
  runs: Run[];
  demo_folder: string;
  automatic_paused?: boolean;
}

export const catalog = {
  trigger: { label: "Trigger", icon: "↳", description: "Start with the files in a folder", ports: ["next"] },
  condition: { label: "If / Else", icon: "⑂", description: "Route files by rules", ports: ["yes", "no"] },
  filter: { label: "Filter files", icon: "≋", description: "Keep files matching your rules", ports: ["next"] },
  move: { label: "Move to folder", icon: "↗", description: "Move files into a subfolder", ports: ["next"] },
  rename: { label: "Batch rename", icon: "✎", description: "Number files with a shared prefix", ports: ["next"] },
  leave: { label: "Leave in place", icon: "—", description: "Keep files where they are", ports: [] },
  report: { label: "Create report", icon: "▤", description: "Count files by extension", ports: ["next"] },
  organize: { label: "Organize files", icon: "▦", description: "Sort into folders by file type", ports: ["next"] },
  duplicates: { label: "Find exact duplicates", icon: "▣", description: "Review files with identical contents", ports: ["next"] },
} as const satisfies Record<Kind, {label: string; icon: string; description: string; ports: readonly Port[]}>;

export const actionKinds = (Object.keys(catalog) as Kind[]).filter((kind) => kind !== "trigger");
export const portLabel: Record<Port, string> = { next: "Next", yes: "Yes", no: "No" };

export function stepTitle(step: Step, workflow: Workflow) {
  if (step.type === "trigger") return { manual: "Manual trigger", interval: "Schedule trigger", watch: "Folder watcher" }[workflow.trigger];
  if (step.type === "move" && step.destination) return "Move to " + step.destination;
  return catalog[step.type].label;
}

export function stepDescription(step: Step) {
  if (step.type === "condition" || step.type === "filter") {
    if (step.rules) {
      return step.rules.length === 1 ? "All " + step.rules[0].length + " conditions" :
        "Any of " + step.rules.length + " alternatives";
    }
    const match = { contains: "contains", starts_with: "starts with", ends_with: "ends with", equals: "is" } as const;
    const name = step.filename?.trim() ? "Name " + match[step.name_match ?? "contains"] + " " + step.filename : "";
    return [name, step.extensions?.trim() ? "Extension " + step.extensions : ""].filter(Boolean).join(" · ") ||
      catalog[step.type].description;
  }
  if (step.type === "rename" && step.prefix) return step.prefix + "-001.ext";
  if (step.type === "move" && step.by_month) return "Group by last-modified month";
  if (step.type === "report" && step.title) return step.title;
  return catalog[step.type].description;
}

export function newWorkflow(): Workflow {
  return {
    name: "Untitled workflow", folder: "", trigger: "manual", minutes: 30, enabled: false,
    graph: { version: 1, nodes: [{ id: "start", type: "trigger", x: 0, y: 0 }], edges: [] },
  };
}

export function newStep(type: Kind, x: number, y: number): Step {
  const node: Step = { id: crypto.randomUUID(), type, x, y };
  if (type === "condition" || type === "filter") node.extensions = "pdf";
  if (type === "move") node.destination = "Receipts";
  if (type === "rename") Object.assign(node, { prefix: "File", first: 1 });
  if (type === "report") node.title = "Folder inventory";
  return node;
}

export const linkId = (edge: Link) => edge.source + "-" + edge.port + "-" + edge.target;

export function validLink(graph: Graph, link: Link) {
  const parent = graph.nodes.find((node) => node.id === link.source);
  const child = graph.nodes.find((node) => node.id === link.target);
  if (!parent || !child || child.type === "trigger" || parent.id === child.id ||
      !(catalog[parent.type].ports as readonly Port[]).includes(link.port) ||
      graph.edges.some((edge) => edge.target === link.target ||
        (edge.source === link.source && edge.port === link.port))) return false;

  let ancestor = link.source;
  const parents = new Map(graph.edges.map((edge) => [edge.target, edge.source]));
  while (parents.has(ancestor)) {
    ancestor = parents.get(ancestor)!;
    if (ancestor === link.target) return false;
  }
  return true;
}

export function arrange(graph: Graph): Graph {
  const children = new Map(graph.edges.map((edge) => [edge.source + ":" + edge.port, edge.target]));
  const byId = new Map(graph.nodes.map((node) => [node.id, node]));
  const locations = new Map<string, { x: number; y: number }>();
  let lane = 0;

  function place(id: string, depth: number) {
    const node = byId.get(id)!;
    const next = catalog[node.type].ports
      .map((port) => children.get(id + ":" + port))
      .filter((child): child is string => child !== undefined);
    const rows = next.map((child) => place(child, depth + 1));
    const row: number = rows.length ? (rows[0] + rows[rows.length - 1]) / 2 : lane++;
    locations.set(id, { x: depth * 270, y: row * 182 });
    return row;
  }

  const root = graph.nodes.find((node) => node.type === "trigger")!;
  const center = place(root.id, 0) * 182;
  const targets = new Set(graph.edges.map((edge) => edge.target));
  for (const node of graph.nodes) {
    if (node.id !== root.id && !targets.has(node.id)) place(node.id, 0);
  }
  return {
    ...graph,
    nodes: graph.nodes.map((node) => {
      const location = locations.get(node.id)!;
      return { ...node, x: location.x, y: location.y - center };
    }),
  };
}

export async function api<T>(path: string, payload?: unknown): Promise<T> {
  const options = payload === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Workflow-Editor": "1" },
    body: JSON.stringify(payload),
  };
  const response = await fetch("/api/" + path, options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "The app could not complete this request.");
  return body as T;
}
