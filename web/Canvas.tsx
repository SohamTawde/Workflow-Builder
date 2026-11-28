import { memo, useEffect, useMemo, useState } from "react";
import {
  Background, Controls, Handle, MarkerType, Position, ReactFlow,
} from "@xyflow/react";
import type { Connection, Edge, Node, NodeProps, OnNodesChange } from "@xyflow/react";
import { catalog, linkId, portLabel, stepDescription, stepStatus, stepTitle, validLink } from "./model";
import type { Link, Port, Result, Step, Trace, Workflow } from "./model";

type DrawingNode = Node<{
  step: Step;
  title: string;
  summary: string;
  trace?: Trace;
}, "workflow">;

const WorkflowNode = memo(function WorkflowNode({ data, selected }: NodeProps<DrawingNode>) {
  const { step, title, summary, trace } = data;
  const ports: readonly Port[] = catalog[step.type].ports;
  return (
    <div className={"flow-node " + step.type + (selected ? " selected" : "")}
      data-node={step.id} data-trace={trace?.status ?? (trace ? "ready" : undefined)}>
      {step.type !== "trigger" && <Handle type="target" position={Position.Left} />}
      <span className="node-icon" aria-hidden="true">{catalog[step.type].icon}</span>
      <div className="node-copy">
        <strong>{title}</strong>
        <small title={summary}>{summary}</small>
      </div>
      {trace && <span className="node-count" title={[trace.status && stepStatus[trace.status],
        trace.in_count + " files received"].filter(Boolean).join(" · ")}>
        {trace.status === "running" ? "…" : trace.in_count}
      </span>}
      {ports.map((port) => (
        <Handle key={port} type="source" position={Position.Right} id={port}
          aria-label={portLabel[port] + " output"} className={"output-" + port} />
      ))}
    </div>
  );
});

const nodeTypes = { workflow: WorkflowNode };
const lightConnections: Record<Port, string> = { yes: "#a93a77", no: "#9b581f", next: "#5670b9" };
const darkConnections: Record<Port, string> = { yes: "#ff9ecd", no: "#ffb780", next: "#a3b6ff" };

function toLink(connection: Connection | Edge): Link {
  return { source: connection.source, target: connection.target, port: (connection.sourceHandle || "next") as Port };
}

interface CanvasProps {
  workflow: Workflow;
  result?: Result;
  dark: boolean;
  selected: string;
  edge: string;
  readOnly: boolean;
  onSelect: (node: string) => void;
  onEdge: (edge: string) => void;
  onPosition: (positions: { id: string; x: number; y: number }[]) => void;
  onConnect: (link: Link) => void;
}

export function Canvas(props: CanvasProps) {
  const { workflow, result, dark, selected, edge, readOnly, onSelect, onEdge, onPosition, onConnect } = props;
  const graph = workflow.graph;
  const drawnNodes = useMemo<DrawingNode[]>(() => graph.nodes.map((step) => ({
    id: step.id, type: "workflow", position: { x: step.x, y: step.y },
    selected: step.id === selected, deletable: false, ariaLabel: stepTitle(step, workflow),
    data: {
      step, title: stepTitle(step, workflow), summary: stepDescription(step),
      trace: result?.steps?.find((trace) => trace.id === step.id),
    },
  })), [graph.nodes, workflow, selected, result]);
  const [nodes, setNodes] = useState(drawnNodes);
  useEffect(() => setNodes(drawnNodes), [drawnNodes]);

  const edges = useMemo<Edge[]>(() => graph.edges.map((link) => {
    const id = linkId(link);
    const color = (dark ? darkConnections : lightConnections)[link.port];
    const count = result?.steps?.find((trace) => trace.id === link.source)?.outputs?.[link.port]?.count;
    const branch = link.port !== "next";
    return {
      id, source: link.source, target: link.target, sourceHandle: link.port, type: "smoothstep",
      selected: edge === id,
      label: branch ? portLabel[link.port] + (count === undefined ? "" : " · " + count) : undefined,
      ariaLabel: portLabel[link.port] + " connection",
      markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16, color },
      style: { stroke: color, strokeWidth: edge === id ? 3.3 : 2, opacity: count === 0 ? 0.54 : 1 },
      labelStyle: { fontSize: 12, fontWeight: 700, fill: color },
      labelBgStyle: { fill: "var(--canvas)" },
      labelBgPadding: [7, 4],
      labelBgBorderRadius: 5,
    };
  }), [graph.edges, edge, result, dark]);

  const nodeChanges: OnNodesChange<DrawingNode> = (changes) => {
    setNodes((old) => changes.applyTo(old));
    const active = changes.getByType("select").find((change) => change.selected);
    if (active) onSelect(active.id);
    if (readOnly) return;
    const moved = changes.getByType("position").flatMap((change) =>
      change.position && change.dragging === undefined
        ? [{ id: change.id, ...change.position }]
        : [],
    );
    if (moved.length) onPosition(moved);
  };

  return (
    <ReactFlow<DrawingNode, Edge>
      nodes={nodes} edges={edges} nodeTypes={nodeTypes} onNodesChange={nodeChanges}
      onNodeClick={(_, node) => onSelect(node.id)}
      onNodeDragStop={(_, node, moved) => onPosition((moved.length ? moved : [node]).map((item) => ({
        id: item.id, x: item.position.x, y: item.position.y,
      })))}
      onEdgeClick={(_, item) => onEdge(item.id)}
      onEdgesChange={(changes) => {
        const active = changes.getByType("select").find((change) => change.selected);
        if (active) onEdge(active.id);
      }}
      onConnect={(connection) => onConnect(toLink(connection))}
      isValidConnection={(connection) => !readOnly && validLink(graph, toLink(connection))}
      nodesDraggable={!readOnly} nodesConnectable={!readOnly} deleteKeyCode={null}
      fitView fitViewOptions={{ padding: 40, maxZoom: 1.02 }} minZoom={0.2} maxZoom={1.85}
      onlyRenderVisibleElements={false}
      proOptions={{ hideAttribution: true }}
      ariaLabelConfig={{ "node.a11yDescription.default": "Press Enter to inspect this step." }}>
      <Background gap={18} size={1.15} color={dark ? "#4b5478" : "#c7d1eb"} />
      <Controls position="bottom-left" showInteractive={false} />
    </ReactFlow>
  );
}
