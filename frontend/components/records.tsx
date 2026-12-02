"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CalendarClock, Check, Database, Download, FileText, FolderUp, Plus, Search, ShieldCheck, Trash2, UploadCloud, X } from "lucide-react";
import { api, json, message } from "@/services/api";
import type { Approval, Citation, Doc, Memory, Objective, Task, Todo } from "@/types/nexus";
import { Badge, Sources } from "@/components/execution";
import { Button } from "@/components/ui/button";

export function ErrorLine({ error }: { error: string }) {
  return error ? <p role="alert" className="error-line">{error}</p> : null;
}

export function displayDate(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function empty(icon: React.ReactNode, heading: string, copy: string) {
  return <div className="empty">{icon}<h3>{heading}</h3><p>{copy}</p></div>;
}

export function ApprovalList({ selectedTask, refreshKey, onDecision }: { selectedTask?: string; refreshKey?: number; onDecision?: () => void }) {
  const [rows, setRows] = useState<Approval[]>([]);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState("");
  const [argumentsText, setArgumentsText] = useState("");
  const [busy, setBusy] = useState("");
  const refresh = useCallback(() => api<Approval[]>("/approvals").then(setRows).catch(error => setError(message(error))), []);
  useEffect(() => { void refresh(); }, [refresh, refreshKey]);
  const visible = rows.filter(row => !selectedTask || selectedTask === row.task_id);
  async function decide(row: Approval, action: "approve" | "reject" | "edit") {
    setBusy(row.id); setError("");
    try {
      if (action === "edit") await api("/approvals/" + row.id, json("PATCH", { arguments: JSON.parse(argumentsText) }));
      else await api("/approvals/" + row.id + "/" + action, json("POST"));
      setEditing(""); await refresh(); onDecision?.();
    } catch (error) { setError(message(error)); } finally { setBusy(""); }
  }
  if (selectedTask && !visible.length) return <ErrorLine error={error} />;
  return <div className="record-list"><ErrorLine error={error} />
    {!visible.length ? empty(<ShieldCheck size={26} />, "No approval requests", "Sensitive actions will appear here for review.") : visible.map(row =>
      <article className="panel approval-card" key={row.id}>
        <div className="row-between"><div className="record-title"><ShieldCheck size={17} /><h3>{row.action}</h3></div><Badge value={row.status} /></div>
        <div className="approval-meta"><span>{row.tool}</span><Badge value={row.risk} /></div>
        {row.tool === "simulate_approval" && <p className="muted">Simulation · no external action</p>}
        <dl>
          <div><dt>Expected outcome</dt><dd>{row.outcome}</dd></div><div><dt>Data accessed</dt><dd>{row.data}</dd></div>
          <div><dt>Destination</dt><dd>{row.destination}</dd></div><div><dt>Possible consequence</dt><dd>{row.consequence}</dd></div>
        </dl>
        {editing === row.id ? <label className="field">Exact arguments<textarea value={argumentsText} onChange={event => setArgumentsText(event.target.value)} rows={5} /></label> :
          <details open={row.status === "pending"}><summary>Exact arguments</summary><pre>{JSON.stringify(row.args, null, 2)}</pre></details>}
        {row.status === "pending" && <div className="actions">
          {editing === row.id ? <><Button variant="primary" disabled={!!busy} onClick={() => decide(row, "edit")}>Save and review</Button><Button onClick={() => setEditing("")}>Cancel edit</Button></> :
            <><Button variant="primary" disabled={!!busy} onClick={() => decide(row, "approve")}><Check size={15} /> Approve</Button>
              <Button variant="danger" disabled={!!busy} onClick={() => decide(row, "reject")}><X size={15} /> Reject</Button>
              <Button onClick={() => { setEditing(row.id); setArgumentsText(JSON.stringify(row.args, null, 2)); }}>Edit request</Button></>}
        </div>}
      </article>)}
  </div>;
}

export function Knowledge({ docs, refresh, run }: { docs: Doc[]; refresh: () => void; run: (objective: Objective) => void }) {
  const [selected, setSelected] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [preview, setPreview] = useState<Doc>();
  const [hits, setHits] = useState<Citation[]>();
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  async function upload(files: FileList | File[]) {
    setUploading(true); setError("");
    try {
      for (const file of Array.from(files)) {
        const payload = new FormData(); payload.append("file", file);
        await api("/documents/upload", { method: "POST", body: payload });
      }
    } catch (error) { setError(message(error)); } finally { refresh(); setUploading(false); }
  }
  async function search(event: FormEvent) {
    event.preventDefault(); setError("");
    try { setHits(await api<Citation[]>("/documents/search?q=" + encodeURIComponent(query) +
      (selected.length === 1 ? "&document_id=" + selected[0] : ""))); } catch (error) { setError(message(error)); }
  }
  return <div className="page-grid"><div className="record-list">
    <label className={"upload-zone" + (dragging ? " is-dragging" : "")}
      onDragOver={event => { event.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)}
      onDrop={event => { event.preventDefault(); setDragging(false); void upload(event.dataTransfer.files); }}>
      <UploadCloud size={25} /><strong>{uploading ? "Uploading files…" : "Drop files here or browse"}</strong><small>PDF, DOCX, TXT, Markdown, CSV, or source files</small>
      <input type="file" multiple disabled={uploading} accept=".pdf,.docx,.txt,.md,.csv,.py,.js,.ts,.json" aria-label="Upload documents"
        onChange={event => { if (event.target.files) void upload(event.target.files); event.target.value = ""; }} />
    </label>
    <ErrorLine error={error} />
    <section className="panel record-panel"><div className="row-between"><h2>Document library</h2><span className="muted">{docs.length} files</span></div>
      {!docs.length && empty(<FolderUp size={23} />, "No documents yet", "Upload a file to index and search its contents.")}
      {docs.map(doc => <div className="record-row" key={doc.id}>
        <input type="checkbox" aria-label={"Select " + doc.filename} checked={selected.includes(doc.id)} disabled={doc.status !== "ready"}
          onChange={event => setSelected(current => event.target.checked ? [...current, doc.id] : current.filter(id => id !== doc.id))} />
        <FileText size={18} /><button className="text-button truncate" onClick={() => api<Doc>("/documents/" + doc.id).then(setPreview).catch(error => setError(message(error)))}>{doc.filename}</button>
        <span className="spacer" /><Badge value={doc.status} />
        {doc.status === "processing" && <progress max={100} value={doc.progress} aria-label="Indexing progress" />}
        <button className="icon-button" aria-label={"Delete " + doc.filename} onClick={async () => {
          if (!window.confirm("Delete " + doc.filename + " and its indexed passages?")) return;
          try { await api("/documents/" + doc.id, json("DELETE")); setSelected(list => list.filter(id => id !== doc.id)); if (preview?.id === doc.id) setPreview(undefined); refresh(); }
          catch (error) { setError(message(error)); }
        }}><Trash2 size={15} /></button>
      </div>)}
      {!!selected.length && <div className="actions"><Button variant="primary" onClick={() => run({
        objective: selected.length > 1 ? "Compare these documents and cite key similarities and differences." :
          "Summarize this document, including its main findings and limitations, with page or section citations.",
        document_ids: selected,
      })}>Analyze {selected.length} selected</Button></div>}
    </section>
  </div><div className="record-list">
    <section className="panel record-panel"><h2>Search indexed passages</h2>
      <form className="input-row" onSubmit={search}><input aria-label="Search indexed passages" placeholder="Search your documents" value={query}
        onChange={event => setQuery(event.target.value)} required minLength={2} /><Button aria-label="Search"><Search size={17} /></Button></form>
      {hits && (hits.length ? <Sources citations={hits} /> : <p className="muted">No indexed passages matched.</p>)}
    </section>
    {preview && <section className="panel record-panel"><div className="row-between"><h2>{preview.filename}</h2>
      <button className="icon-button" aria-label="Close preview" onClick={() => setPreview(undefined)}><X size={16} /></button></div>
      {preview.error && <ErrorLine error={preview.error} />}
      {preview.passages?.length ? <Sources citations={preview.passages} /> : <p className="muted">The preview is available after indexing.</p>}
    </section>}
  </div></div>;
}

export function MemoryList({ retention }: { retention: number }) {
  const [rows, setRows] = useState<Memory[]>([]);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("long-term");
  const [content, setContent] = useState("");
  const [active, setActive] = useState("");
  const [error, setError] = useState("");
  const load = (q = "") => api<Memory[]>("/memory" + (q ? "?q=" + encodeURIComponent(q) : "")).then(setRows).catch(error => setError(message(error)));
  useEffect(() => { void load(); }, []);
  async function save(event: FormEvent) {
    event.preventDefault(); setError("");
    try { await api("/memory" + (active ? "/" + active : ""), json(active ? "PATCH" : "POST", { category, content }));
      setContent(""); setActive(""); await load(query); } catch (error) { setError(message(error)); }
  }
  return <div className="page-grid"><section className="panel record-panel"><div className="row-between"><h2>Saved memory</h2>
    <Button asChild><a href="/api/memory/export" download><Download size={15} /> Export JSON</a></Button></div>
    <form className="input-row" onSubmit={event => { event.preventDefault(); void load(query); }}><input value={query} onChange={event => setQuery(event.target.value)}
      aria-label="Search memory" placeholder="Search preferences, outcomes, and notes" /><Button aria-label="Search memory"><Search size={16} /></Button></form>
    {rows.length ? rows.map(row => <article className="memory-row" key={row.id}><div className="row-between"><Badge value={row.category} />
      <small>Saved {displayDate(row.created_at)}</small></div><p>{row.content}</p><div className="row-between"><small>Expires {displayDate(row.expires_at)}</small>
      <div className="actions"><Button onClick={() => { setActive(row.id); setContent(row.content); setCategory(row.category); }}>Edit</Button>
        <button className="icon-button" aria-label="Delete memory" onClick={async () => {
          if (!window.confirm("Delete this memory?")) return;
          try { await api("/memory/" + row.id, json("DELETE")); await load(query); } catch (error) { setError(message(error)); }
        }}><Trash2 size={15} /></button></div></div></article>) :
      empty(<Database size={25} />, "No saved memory", "Save a preference or note to retrieve it later with permission.")}
  </section><form className="panel record-panel form-stack" onSubmit={save}>
    <h2>{active ? "Edit memory" : "Add memory"}</h2><p className="muted">New entries expire after {retention} days.</p><ErrorLine error={error} />
    <label className="field">Category<select value={category} onChange={event => setCategory(event.target.value)}>
      <option value="long-term">Long-term preference</option><option value="episodic">Episodic outcome</option><option value="semantic">Semantic note</option>
    </select></label>
    <label className="field">Content<textarea value={content} onChange={event => setContent(event.target.value)} placeholder="For example, use concise project updates." minLength={3} maxLength={3000} required rows={5} /></label>
    <div className="actions"><Button variant="primary"><Plus size={15} /> {active ? "Save changes" : "Save memory"}</Button>
      {active && <Button type="button" onClick={() => { setActive(""); setContent(""); }}>Cancel</Button>}</div>
  </form></div>;
}

export function TaskManager({ tasks, choose, run, demo }: { tasks: Task[]; choose: (id: string) => void; run: (objective: Objective) => void; demo: boolean }) {
  const [filter, setFilter] = useState("all");
  const [objective, setObjective] = useState("");
  const [date, setDate] = useState("");
  const [todoRows, setTodoRows] = useState<Todo[]>([]);
  const [error, setError] = useState("");
  useEffect(() => { api<Todo[]>("/todos").then(setTodoRows).catch(error => setError(message(error))); }, [tasks]);
  const shown = tasks.filter(task => filter === "all" || task.status === filter);
  return <div className="page-grid"><section className="panel record-panel">
    <div className="row-between"><h2>Task history</h2><select value={filter} onChange={event => setFilter(event.target.value)} aria-label="Task status filter">
      {["all", "queued", "running", "waiting_approval", "scheduled", "completed", "failed", "cancelled"].map(text => <option key={text} value={text}>{text.replaceAll("_", " ")}</option>)}</select></div>
    {!shown.length && empty(<CalendarClock size={24} />, "No matching tasks", "Run an objective or schedule a task to see it here.")}
    {shown.map(task => <button className="task-row" key={task.id} onClick={() => choose(task.id)}>
      <span><strong>{task.objective}</strong><small>{displayDate(task.scheduled_at || task.created_at)}</small></span><Badge value={task.status} />
    </button>)}
  </section><div className="record-list"><form className="panel record-panel form-stack" onSubmit={event => {
    event.preventDefault(); run({ objective, scheduled_at: new Date(date).toISOString() });
  }}>
    <h2>Schedule an objective</h2>
    {demo ? <p className="muted">Scheduling is available in a signed-in workspace.</p> :
      <><label className="field">Objective<textarea rows={3} required value={objective} onChange={event => setObjective(event.target.value)} /></label>
      <label className="field">Run at<input type="datetime-local" required value={date} onChange={event => setDate(event.target.value)} /></label>
      <Button variant="primary"><CalendarClock size={15} /> Schedule</Button></>}
  </form><section className="panel record-panel"><h2>Private to-dos</h2><ErrorLine error={error} />
    {!todoRows.length && <p className="muted">Create a to-do from the command centre.</p>}
    {todoRows.map(row => <label className="todo-row" key={row.id}><input type="checkbox" checked={row.done}
      onChange={event => api<Todo>("/todos/" + row.id, json("PATCH", { done: event.target.checked })).then(next =>
        setTodoRows(previous => previous.map(item => item.id === row.id ? next : item))).catch(error => setError(message(error)))} />
      <span>{row.title}{row.due && <small>{row.due}</small>}</span></label>)}
  </section></div></div>;
}
