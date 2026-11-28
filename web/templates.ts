import type { Step, Workflow } from "./model";

function template(name: string, trigger: Workflow["trigger"], steps: Omit<Step, "id" | "x" | "y">[],
  minutes = 30): Workflow {
  const nodes: Step[] = [{ id: "start", type: "trigger", x: 0, y: 0 },
    ...steps.map((step, index) => ({ ...step, id: "step-" + (index + 1), x: (index + 1) * 270, y: 0 }))];
  return {
    name, folder: "", trigger, minutes, enabled: false, notify: false,
    graph: {
      version: 1, nodes,
      edges: nodes.slice(1).map((node, index) => ({ source: nodes[index].id, target: node.id, port: "next" })),
    },
  };
}

export const templates = [
  {
    icon: "▦", description: "Sort new downloads into Documents, Images, Media, and more.",
    workflow: template("Sort Downloads", "watch", [{ type: "organize" }]),
  },
  {
    icon: "↗", description: "File PDFs in Receipts by their last-modified month.",
    workflow: template("File receipts by month", "manual", [
      { type: "filter", extensions: "pdf" }, { type: "move", destination: "Receipts", by_month: true },
    ]),
  },
  {
    icon: "▤", description: "Count files by extension every week and download the results as CSV.",
    workflow: template("Weekly folder report", "interval", [{ type: "report", title: "Weekly inventory" }], 10080),
  },
];

export function downloadFile(name: string, type: string, data: string) {
  const safeName = name.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_");
  const link = document.createElement("a");
  const url = URL.createObjectURL(new Blob([data], { type }));
  link.href = url;
  link.download = safeName;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function downloadReport(title: string, counts: Record<string, number>) {
  const rows = Object.entries(counts).map(([extension, count]) => {
    // Prefix formula-like text so spreadsheet software opens it as literal data.
    const label = /^[\s]*[=+\-@]/.test(extension) ? "'" + extension : extension;
    return '"' + label.replaceAll('"', '""') + '",' + count;
  });
  downloadFile(title + ".csv", "text/csv;charset=utf-8", "\uFEFF" + ["Extension,Count", ...rows].join("\r\n") + "\r\n");
}
