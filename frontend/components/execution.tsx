"use client";

import { Background, Controls, ReactFlow, type Edge, type Node, type XYPosition } from "@xyflow/react";
import { Activity, ArrowRight, BookOpen, Check, Circle, Clock3, GitBranch, LoaderCircle, ShieldAlert, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import type { Citation, ExecutionEvent, Task } from "@/types/nexus";

export function Badge({ value }: { value: string }) {
  return <span className={"badge badge-" + value.replaceAll(" ", "-")}><span />{value.replaceAll("_", " ")}</span>;
}

export function Sources({ citations }: { citations: Citation[] }) {
  if (!citations.length) return null;
  return <section className="sources"><h3><BookOpen size={14} /> Sources</h3>
    {citations.map((source, index) => <details id={"source-" + (index + 1)} key={index}>
      <summary><span className="source-index">{index + 1}</span>{source.title}{source.locator && <small>{source.locator}</small>}</summary>
      {source.text && <p>{source.text}</p>}
      {source.url && /^https?:\/\//.test(source.url) && <a href={source.url} target="_blank" rel="noreferrer">Open source <ArrowRight size={12} /></a>}
    </details>)}
  </section>;
}

export function Timeline({ task, events, compact = false }: { task?: Task; events: ExecutionEvent[]; compact?: boolean }) {
  const visible = events.filter(event => event.data.message);
  const items = compact ? visible.slice(-9) : visible;
  const last = [...visible].reverse().find(event => event.kind === "tool_started" || event.kind === "agent_started");
  return <section className="panel execution-panel">
    <div className="panel-heading"><span className="panel-icon"><Activity size={16} /></span><div><h2>Execution timeline</h2><p>{task ? "Live workflow events" : "Agent and tool activity"}</p></div>{task && <Badge value={task.status} />}</div>
    {task && task.plan.length > 0 && <details className="plan-overview">
      <summary>Execution plan · {task.plan.length} {task.plan.length === 1 ? "step" : "steps"}</summary>
      <ol>{task.plan.map((step, index) => {
        const observed = [...events].reverse().find(event => event.data.step === index &&
          ["tool_started", "tool_completed", "tool_failed", "approval"].includes(event.kind));
        const status = observed?.kind === "tool_completed" ? "completed" : observed?.kind === "tool_failed" ? "failed" :
          observed?.kind === "tool_started" ? "running" : observed?.kind === "approval" ? "waiting_approval" : "pending";
        return <li key={index}><span>{step.title}</span><Badge value={status} /></li>;
      })}</ol>
    </details>}
    {items.length ? <ol className="timeline">{items.map(event => {
      const Icon = event.kind === "approval" ? ShieldAlert : event.kind === "tool_failed" || event.kind === "failed" ? X :
        event.kind === "completed" || event.kind === "tool_completed" ? Check : event.kind === "tool_started" ? LoaderCircle : Circle;
      return <li key={event.id} className={"timeline-" + event.kind}><span className="timeline-icon"><Icon size={13} /></span>
        <div><strong>{event.data.message}</strong><small>{event.data.agent || event.data.tool || "Supervisor"}</small>
          {event.data.latency_ms !== undefined && <small>{event.data.latency_ms} ms</small>}
          {event.data.inputs && Object.keys(event.data.inputs).length > 0 && <details><summary>Sanitized inputs</summary><pre>{JSON.stringify(event.data.inputs, null, 2)}</pre></details>}
        </div></li>;
    })}</ol> : <div className="timeline-empty"><Clock3 size={21} /><p>{task ? "Waiting for execution…" : "Run a task to see its steps here."}</p></div>}
    {task && last && <div className="timeline-footer"><span>Active agent</span><strong>{task.status === "running" ? last.data.agent || "Supervisor" : "—"}</strong></div>}
  </section>;
}

export function WorkflowGraph({ task, events }: { task?: Task; events: ExecutionEvent[] }) {
  const [positions, setPositions] = useState<Record<string, XYPosition>>({});
  if (!task) return <div className="empty"><GitBranch size={30} /><h3>Choose a task to inspect</h3><p>The graph shows its live plan, tool calls, and verification.</p></div>;
  const currentSteps = [...events].reverse().find(event => event.kind === "plan")?.data.steps ?? task.plan;
  const specs = [{ title: "Objective received", agent: "Supervisor" }, { title: "Prepare execution plan", agent: "Planning" }, ...currentSteps, { title: "Verify output", agent: "Verification" }];
  const nodes: Node[] = specs.map((step, index) => {
    const mark = [...events].reverse().find(item => (item.kind === "tool_started" || item.kind === "tool_completed" || item.kind === "tool_failed") && item.data.step === index - 2);
    const done = index === 0 || index === 1 && events.some(item => item.kind === "plan") || mark?.kind === "tool_completed" || index === specs.length - 1 && task.status === "completed";
    const failure = mark?.kind === "tool_failed";
    const active = !done && (mark?.kind === "tool_started" || task.status === "waiting_approval" && events.some(item => item.kind === "approval" && item.data.step === index - 2));
    return { id: String(index), position: positions[task.id + ":" + index] || { x: 45 + (index % 2) * 45, y: index * 100 }, draggable: true,
      className: "flow-node" + (done ? " flow-done" : "") + (failure ? " flow-failed" : "") + (active ? " flow-active" : ""),
      data: { label: <div><small>{step.agent}</small><strong>{step.title}</strong></div> } };
  });
  const edges: Edge[] = nodes.slice(1).map((node, index) => ({
    id: "edge-" + node.id, source: String(index), target: node.id, animated: task.status === "running",
    style: { stroke: "#3a7692" },
  }));
  return <div className="workflow-graph"><ReactFlow key={task.id + ":" + nodes.length} edges={edges}
    onNodeDragStop={(_, node) => setPositions(current => ({ ...current, [task.id + ":" + node.id]: node.position }))}
    nodes={nodes} fitView fitViewOptions={{ padding: 0.18 }} minZoom={0.2} colorMode="dark" nodesConnectable={false}
    proOptions={{ hideAttribution: true }}><Background color="#294057" gap={24} /><Controls showInteractive={false} /></ReactFlow></div>;
}

export function ApiLink() {
  return <Link href="/api-docs" target="_blank" className="inline-link">API documentation <ArrowRight size={13} /></Link>;
}
