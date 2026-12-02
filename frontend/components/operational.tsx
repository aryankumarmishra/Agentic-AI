"use client";

import dynamic from "next/dynamic";
import { useState, type FormEvent } from "react";
import { Activity, BarChart3, Braces, Code2, Cpu, Gauge, GitCompare, Play, RefreshCw, Save, Shield, Timer, Workflow } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Account, Analytics, Doc, ExecutionEvent, Integrations, Models, Objective, Tool } from "@/types/nexus";
import { api, json, message } from "@/services/api";
import { ApiLink, Badge } from "@/components/execution";
import { empty, ErrorLine } from "@/components/records";
import { Button } from "@/components/ui/button";

const Monaco = dynamic(() => import("@monaco-editor/react").then(module => module.Editor), { ssr: false });
const Diff = dynamic(() => import("@monaco-editor/react").then(module => module.DiffEditor), { ssr: false });

export function Coding({ run, docs, events, result }: { run: (objective: Objective) => void; docs: Doc[]; events: ExecutionEvent[]; result?: string }) {
  const [code, setCode] = useState("");
  const [baseline, setBaseline] = useState("");
  const [objective, setObjective] = useState("Review this code, identify bugs, and propose a corrected version.");
  const [language, setLanguage] = useState("python");
  const [diff, setDiff] = useState(false);
  const [fallback, setFallback] = useState(false);
  const [file, setFile] = useState("");
  const [error, setError] = useState("");
  const proposal = [...events].reverse().find(event => event.kind === "code_proposal")?.data.code;
  function submit(event: FormEvent) {
    event.preventDefault();
    setBaseline(code); setDiff(false);
    run(code.trim() ? { objective, workspace: "coding", tool: "code_analysis", arguments: { code, language } } :
      { objective, workspace: "coding", language, document_ids: file ? [file] : [] });
  }
  return <div className="page-grid coding-grid"><section className="panel coding-panel">
    <div className="row-between editor-toolbar"><div className="record-title"><Code2 size={18} /><h2>Source editor</h2></div>
      <div className="actions"><Button variant="ghost" onClick={() => setFallback(value => !value)}>{fallback ? "Monaco editor" : "Plain editor"}</Button>
      <select aria-label="Editor language" value={language} onChange={event => setLanguage(event.target.value)}>
        <option value="python">Python</option><option value="typescript">TypeScript</option><option value="javascript">JavaScript</option><option value="plaintext">Plain text</option>
      </select></div>
    </div>
    {diff && proposal ? <Diff height="420px" language={language} original={baseline} modified={proposal} theme="vs-dark" options={{ readOnly: true, renderSideBySide: true }} /> :
      fallback ? <textarea className="code-fallback" aria-label="Source code" value={code} onChange={event => setCode(event.target.value)} /> :
      <Monaco height="420px" language={language} value={code} onChange={value => setCode(value ?? "")} theme="vs-dark" loading={<div className="skeleton editor-skeleton" />}
        options={{ minimap: { enabled: false }, fontFamily: "JetBrains Mono", fontSize: 13, automaticLayout: true, ariaLabel: "Source code" }} />}
    <div className="actions editor-toolbar">
      {proposal && <><Button onClick={() => setDiff(value => !value)}><GitCompare size={15} /> {diff ? "Show editor" : "View proposed diff"}</Button>
      <Button onClick={() => { setCode(proposal); setDiff(false); }}>Apply to editor</Button></>}
    </div>
  </section><div className="record-list">
    <form className="panel record-panel form-stack" onSubmit={submit}>
      <h2>Code assistance</h2>
      <label className="field">Objective<textarea value={objective} onChange={event => setObjective(event.target.value)} minLength={2} required rows={4} /></label>
      <Button variant="primary"><Play size={14} /> Run review</Button>
      <p className="muted">Review uses static checks and model analysis. Execution requires the configured sandbox and explicit approval.</p>
    </form>
    <section className="panel record-panel"><h2>Source files</h2><ErrorLine error={error} />
      {docs.filter(doc => /\.(py|ts|js|json)$/.test(doc.filename) && doc.status === "ready").map(doc => <button className="task-row" key={doc.id}
        onClick={async () => {
          setError("");
          try {
            const detail = await api<Doc>("/documents/" + doc.id);
            setFile(doc.id); setCode(detail.source || "");
            setLanguage(doc.filename.endsWith(".py") ? "python" : doc.filename.endsWith(".ts") ? "typescript" : "javascript");
          } catch (error) { setError(message(error)); }
        }}><span><strong>{doc.filename}</strong></span><Braces size={16} /></button>)}
      {!docs.some(doc => /\.(py|ts|js|json)$/.test(doc.filename) && doc.status === "ready") && <p className="muted">Upload source files in the Knowledge Base.</p>}
    </section>
    {result && <section className="panel record-panel"><h2>Review and test results</h2><pre>{result}</pre></section>}
  </div></div>;
}

export function Metrics({ stats }: { stats?: Analytics }) {
  if (!stats) return <div className="skeleton chart-skeleton" aria-label="Loading analytics" />;
  const cards = [
    [Activity, "Completion rate", stats.completion_rate + "%"], [Timer, "Mean latency", stats.latency_ms + " ms"],
    [Gauge, "Error rate", stats.error_rate + "%"], [Shield, "Approval rate", stats.approval_rate + "%"],
    [Workflow, "Memory retrievals", stats.memory_retrievals], [Cpu, "Model output tokens", stats.output_tokens],
  ] as const;
  return <div className="record-list">
    <div className="stat-grid">{cards.map(([Icon, label, value]) => <article className="panel stat" key={label}><Icon size={17} /><p>{label}</p><strong>{value}</strong></article>)}</div>
    <div className="page-grid"><section className="panel record-panel"><h2>Task volume · last 30 days</h2>
      {stats.series.length ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={stats.series}>
        <CartesianGrid vertical={false} stroke="#26374e" /><XAxis dataKey="date" stroke="#94a3b8" /><YAxis allowDecimals={false} stroke="#94a3b8" />
        <Tooltip cursor={{ fill: "#1b2c42" }} contentStyle={{ background: "#101827", borderColor: "#30435c" }} />
        <Bar dataKey="count" fill="#00bcd9" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer></div> :
        empty(<BarChart3 size={26} />, "No recorded tasks", "Counts appear after you run objectives.")}
    </section><section className="panel record-panel"><h2>Tool usage</h2>
      {stats.tools.length ? stats.tools.map(tool => <div className="record-row" key={tool.name}><span>{tool.name.replaceAll("_", " ")}</span><span className="spacer" /><strong>{tool.count}</strong></div>) :
        <p className="muted">No tool calls recorded yet.</p>}
    </section></div>
    <section className="panel record-panel"><h2>Measured evaluation</h2>
      {stats.evaluation ? <><p className="muted">{stats.evaluation.profile}</p>
        <p>{stats.evaluation.passed} of {stats.evaluation.total} checks passed · {stats.evaluation.mean_latency_ms} ms mean end-to-end latency</p>
        <div className="evaluation-grid">{Object.entries(stats.evaluation.metrics).map(([label, value]) => <div key={label}>
          <span>{label.replaceAll("_", " ")}</span><strong>{value === null ? "Unmeasured" : value + "%"}</strong></div>)}</div></> :
        <p className="muted">No evaluation artifact is installed on this server.</p>}
    </section>
  </div>;
}

export function SettingsPanel({ account, models, integrations, tools, refresh, update }: {
  account: Account; models?: Models; integrations?: Integrations; tools: Tool[]; refresh: () => void; update: (account: Account) => void;
}) {
  const [days, setDays] = useState(account.preferences.retention_days || 90);
  const [disabled, setDisabled] = useState(account.preferences.disabled_tools || []);
  const [theme, setTheme] = useState(account.preferences.theme || "midnight");
  const [model, setModel] = useState(account.preferences.model || "");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  async function save(event: FormEvent) {
    event.preventDefault(); setError(""); setNotice("");
    try { update(await api<Account>("/settings", json("PATCH", { retention_days: days, disabled_tools: disabled, theme, model: model || null }))); setNotice("Settings saved."); refresh(); }
    catch (error) { setError(message(error)); }
  }
  return <form onSubmit={save} className="record-list"><ErrorLine error={error} />{notice && <p role="status" className="success-line">{notice}</p>}
    <div className="page-grid"><div className="record-list"><section className="panel record-panel form-stack"><div className="row-between">
      <div className="record-title"><Cpu size={17} /><h2>Model and API</h2></div><Badge value={models?.online ? "online" : "offline"} /></div>
      <p className="muted">{models?.provider || "Checking provider"} · {models?.configured || "No default model"}</p>
      <label className="field">Installed model<select value={model} onChange={event => setModel(event.target.value)}>
        <option value="">Server default</option>{models?.available.map(item => <option key={item}>{item}</option>)}</select></label>
      <div className="actions"><Button type="button" onClick={refresh}><RefreshCw size={14} /> Test connection</Button><ApiLink /></div>
      {models?.reason && <p className="muted">{models.reason}</p>}
      <p className="muted">The deployment operator configures provider endpoints, credentials, and context limits.</p>
    </section><section className="panel record-panel form-stack"><h2>Privacy and interface</h2>
      <label className="field">Memory retention (days)<input type="number" min={1} max={3650} required value={days} onChange={event => setDays(Number(event.target.value))} /></label>
      <label className="field">Theme<select value={theme} onChange={event => setTheme(event.target.value as "midnight" | "contrast")}>
        <option value="midnight">Midnight</option><option value="contrast">High contrast</option></select></label>
      <p className="muted">The command composer asks before retrieving saved memory.</p>
    </section></div><div className="record-list"><section className="panel record-panel form-stack"><h2>Integrations</h2>
      <div className="row-between"><span>Gmail and Google Calendar</span><Badge value={integrations?.google_connected ? "connected" : "offline"} /></div>
      {integrations?.google_connected ? <Button type="button" onClick={async () => {
        try { await api("/integrations/google", json("DELETE")); refresh(); } catch (error) { setError(message(error)); }
      }}>Disconnect Google</Button> : integrations?.google_available ? <Button asChild><a href="/api/integrations/google/connect">Connect Google</a></Button> :
        <p className="muted">Google OAuth requires deployment credentials and a signed-in account.</p>}
      <p className="muted">Search via {integrations?.search_provider || "the configured provider"} · Embeddings: {integrations?.embedding_model || "checking"}</p>
      <p className="muted">{integrations?.sandbox_available ? "Isolated sandbox configured." : "Isolated execution is unavailable."}</p>
    </section><section className="panel record-panel"><h2>Tool permissions</h2>
      <div className="tool-options">{tools.filter(tool => !account.demo || tool.demo).map(tool => <label key={tool.name} className="permission-row">
        <input type="checkbox" checked={!disabled.includes(tool.name)} onChange={event => setDisabled(items =>
          event.target.checked ? items.filter(item => item !== tool.name) : [...items, tool.name])} />
        <span>{tool.name.replaceAll("_", " ")}</span><Badge value={tool.risk} />
      </label>)}</div>
    </section></div></div>
    <div className="actions"><Button variant="primary"><Save size={16} /> Save settings</Button></div>
  </form>;
}
