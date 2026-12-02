"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Activity, ArrowRight, ArrowUp, BarChart3, BookOpen, CalendarDays, Check, ChevronDown, CircleHelp, Code2, Command, Database, FileText, FlaskConical, GitBranch, Globe2, ListTodo, LoaderCircle, LogOut, Menu, MessageSquare, Paperclip, Plus, Settings, ShieldCheck, Sparkles, Square, X } from "lucide-react";
import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { motion, useReducedMotion } from "framer-motion";
import { Brand } from "@/components/brand";
import { Badge, Sources, Timeline, WorkflowGraph } from "@/components/execution";
import { Coding, Metrics, SettingsPanel } from "@/components/operational";
import { ApprovalList, ErrorLine, Knowledge, MemoryList, TaskManager } from "@/components/records";
import { Button } from "@/components/ui/button";
import { useExecution } from "@/hooks/use-execution";
import { api, ApiError, json, message } from "@/services/api";
import type { Account, Agent, Analytics, Doc, Integrations, Models, Objective, Task, Tool } from "@/types/nexus";

const views = {
  command: { icon: MessageSquare, name: "Command Centre", description: "Run an objective and follow its execution." },
  agents: { icon: GitBranch, name: "Agent Workspace", description: "Inspect live workflows, agent status, and tool execution." },
  knowledge: { icon: BookOpen, name: "Knowledge Base", description: "Upload, search, and analyze documents with citations." },
  coding: { icon: Code2, name: "Coding Workspace", description: "Review code and compare proposed changes." },
  memory: { icon: Database, name: "Memory Centre", description: "Manage the preferences and notes you permit NEXUS to retrieve." },
  approvals: { icon: ShieldCheck, name: "Approval Centre", description: "Review sensitive actions and exact arguments." },
  tasks: { icon: ListTodo, name: "Task Manager", description: "Review task history, scheduled objectives, and private to-dos." },
  analytics: { icon: BarChart3, name: "Analytics", description: "Inspect measured execution and evaluation data." },
  settings: { icon: Settings, name: "Settings", description: "Configure your workspace, integrations, privacy, and theme." },
};
type View = keyof typeof views;
const viewKeys = Object.keys(views) as View[];
const live = ["queued", "running", "waiting_approval", "scheduled"];
const ideas = [
  { title: "Research a topic", description: "Find technical sources", icon: Globe2, className: "cyan", objective: "Research retrieval-augmented generation and write a concise report with sources." },
  { title: "Analyze a document", description: "Get a cited summary", icon: FileText, className: "violet", destination: "knowledge" as View },
  { title: "Review some code", description: "Find bugs and propose fixes", icon: Code2, className: "blue", destination: "coding" as View },
  { title: "Plan your week", description: "Break a goal into steps", icon: CalendarDays, className: "green", objective: "Create a seven-day examination preparation plan with daily review, practice, and rest." },
];
const actionTools = ["task_create", "email_draft", "email_send", "calendar_prepare", "calendar_create", "sandbox_execute", "simulate_approval", "memory_retrieve", "github_read"];

function SignIn({ demo, highlight, done }: { demo: boolean; highlight: boolean; done: (account: Account) => void }) {
  const [register, setRegister] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(mode: string) {
    setBusy(true); setError("");
    try { done(await api<Account>("/auth/" + mode, json("POST", mode === "demo" ? undefined : { email, password }))); }
    catch (error) { setError(message(error)); } finally { setBusy(false); }
  }
  return <div className="auth-stage"><section className="panel auth-card">
    <span className="auth-emblem"><Command size={28} /></span>
    <h2>{register ? "Create a workspace" : "Enter the command centre"}</h2>
    <p>Sign in to access your tasks, files, and approvals.</p>
    <ErrorLine error={error} />
    {demo && highlight && <Button variant="primary" disabled={busy} onClick={() => submit("demo")}><FlaskConical size={16} /> Start demo session</Button>}
    <form className="form-stack" onSubmit={event => { event.preventDefault(); void submit(register ? "register" : "login"); }}>
      <label className="field">Email<input type="email" value={email} onChange={event => setEmail(event.target.value)} autoComplete="email" required /></label>
      <label className="field">Password<input type="password" value={password} onChange={event => setPassword(event.target.value)}
        minLength={10} autoComplete={register ? "new-password" : "current-password"} required /></label>
      <Button variant={highlight ? "secondary" : "primary"} disabled={busy}>{busy && <LoaderCircle size={16} className="spin" />}
        {register ? "Create account" : "Sign in"} <ArrowRight size={16} /></Button>
    </form>
    <div className="actions auth-alternatives"><Button variant="ghost" onClick={() => setRegister(value => !value)}>
      {register ? "Back to sign in" : "Create an account"}</Button>
      {demo && !highlight && <Button variant="ghost" disabled={busy} onClick={() => submit("demo")}><FlaskConical size={15} /> Open demo</Button>}</div>
  </section></div>;
}

function ToolForm({ tools, integrations, run, close }: { tools: Tool[]; integrations?: Integrations; run: (objective: Objective) => void; close: () => void }) {
  const choices = tools.filter(tool => tool.enabled && actionTools.includes(tool.name) &&
    (!["email_send", "calendar_create"].includes(tool.name) || integrations?.google_connected) &&
    (tool.name !== "sandbox_execute" || integrations?.sandbox_available));
  const [name, setName] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const tool = choices.find(choice => choice.name === name) ?? choices[0];
  if (!tool) return null;
  const properties = (tool.input_schema.properties || {}) as Record<string, { type?: string; default?: string; format?: string; enum?: string[] }>;
  const required = (tool.input_schema.required || []) as string[];
  return <form className="tool-form form-stack" onSubmit={event => {
    event.preventDefault();
    const args = Object.fromEntries(Object.entries(values).filter(([, value]) => value.length));
    run({ objective: tool.description, tool: tool.name, arguments: args });
  }}>
    <div className="row-between"><h3>Run a tool</h3><button type="button" className="icon-button" aria-label="Close tool form" onClick={close}><X size={16} /></button></div>
    <label className="field">Action<select value={tool.name} onChange={event => { setName(event.target.value); setValues({}); }}>
      {choices.map(choice => <option key={choice.name} value={choice.name}>{choice.name.replaceAll("_", " ")}</option>)}</select></label>
    <p className="muted">{tool.description}</p>
    {Object.entries(properties).map(([field, schema]) => <label className="field" key={field}>
      {field.replaceAll("_", " ")} {schema.format === "date-time" && <small>ISO 8601, including time zone</small>}
      {schema.enum ? <select value={values[field] || schema.default || ""} onChange={event => setValues(prior => ({ ...prior, [field]: event.target.value }))}>
        {schema.enum.map(value => <option key={value}>{value}</option>)}</select> :
        ["body", "code", "description"].includes(field) ? <textarea rows={4} value={values[field] || ""} required={required.includes(field)}
          onChange={event => setValues(prior => ({ ...prior, [field]: event.target.value }))} /> :
          <input value={values[field] || ""} required={required.includes(field)} placeholder={schema.default || undefined}
            onChange={event => setValues(prior => ({ ...prior, [field]: event.target.value }))} />}</label>)}
    <div className="actions"><Button variant="primary">{tool.risk === "low" ? "Run tool" : "Create approval request"} <ArrowRight size={15} /></Button>
      <Badge value={tool.risk} /></div>
  </form>;
}

export function Workspace({ initialView, showDemo }: { initialView?: string; showDemo: boolean }) {
  const [view, setView] = useState<View>(viewKeys.includes(initialView as View) ? initialView as View : "command");
  const [account, setAccount] = useState<Account>();
  const [demo, setDemo] = useState(false);
  const [ready, setReady] = useState(false);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [tools, setTools] = useState<Tool[]>([]);
  const [models, setModels] = useState<Models>();
  const [integrations, setIntegrations] = useState<Integrations>();
  const [stats, setStats] = useState<Analytics>();
  const [selected, setSelected] = useState<string | null>(null);
  const [objective, setObjective] = useState("");
  const [attachments, setAttachments] = useState<string[]>([]);
  const [useMemory, setUseMemory] = useState(false);
  const [attachOpen, setAttachOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  const [pending, setPending] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const textArea = useRef<HTMLTextAreaElement>(null);
  const reduced = useReducedMotion();
  const { events, task } = useExecution(selected);
  const recent = tasks.slice(0, 4);
  const active = task && live.includes(task.status);
  const statusText = models?.online ? "Model online" : models ? "Model offline" : "Status checking";

  function navigate(destination: View) {
    setView(destination); setMobileNav(false); setError("");
    const url = new URL(window.location.href);
    url.searchParams.set("view", destination);
    window.history.replaceState(null, "", url);
  }
  const loadDocs = useCallback(() => { api<Doc[]>("/documents").then(setDocs).catch(error => setError(message(error))); }, []);
  const loadCore = useCallback(() => {
    api<Task[]>("/tasks").then(setTasks).catch(error => setError(message(error)));
    api<unknown[]>("/approvals").then(rows => setPending(rows.filter(row => (row as { status: string }).status === "pending").length)).catch(() => undefined);
  }, []);
  const loadSettings = useCallback(() => {
    api<Models>("/models").then(setModels).catch(error => setError(message(error)));
    api<Integrations>("/integrations").then(setIntegrations).catch(error => setError(message(error)));
    api<Tool[]>("/tools").then(setTools).catch(error => setError(message(error)));
  }, []);

  useEffect(() => {
    api<{ demo: boolean }>("/config").then(config => setDemo(config.demo)).catch(error => setError(message(error)));
    api<Account>("/auth/me").then(setAccount).catch(error => { if (!(error instanceof ApiError && error.status === 401)) setError(message(error)); })
      .finally(() => setReady(true));
  }, []);
  useEffect(() => {
    if (!account) return;
    loadCore(); loadDocs(); loadSettings();
    api<Agent[]>("/agents").then(setAgents).catch(error => setError(message(error)));
  }, [account, loadCore, loadDocs, loadSettings]);
  useEffect(() => {
    if (!account || !docs.some(doc => ["queued", "processing"].includes(doc.status))) return;
    const id = setTimeout(loadDocs, 900); return () => clearTimeout(id);
  }, [account, docs, loadDocs]);
  useEffect(() => {
    if (task?.status) loadCore();
  }, [task?.status, loadCore]);
  useEffect(() => {
    if (account && view === "analytics") api<Analytics>("/analytics").then(setStats).catch(error => setError(message(error)));
    if (account && view === "tasks") {
      const refresh = setInterval(loadCore, 3000); return () => clearInterval(refresh);
    }
  }, [account, view, loadCore]);

  async function submit(input: Objective, preserveView = false) {
    setBusy(true); setError("");
    try {
      const created = await api<Task>("/tasks", json("POST", input));
      if (!preserveView) navigate("command");
      setSelected(created.id); setObjective(""); setAttachments([]); setAttachOpen(false); setToolsOpen(false);
      loadCore();
    } catch (error) { setError(message(error)); } finally { setBusy(false); }
  }

  function newTask() {
    setSelected(null); setObjective(""); setAttachments([]); setUseMemory(false); setToolsOpen(false); navigate("command");
    requestAnimationFrame(() => textArea.current?.focus());
  }

  function select(id: string, target: View = "command") {
    setSelected(id); setObjective(""); setAttachments([]); navigate(target);
  }

  const composer = <form className="composer" onSubmit={(event: FormEvent) => {
    event.preventDefault();
    if (!objective.trim() || busy) return;
    void submit({ objective, document_ids: attachments, use_memory: useMemory, parent_task: task?.status === "completed" ? task.id : undefined });
  }}>
    <textarea ref={textArea} aria-label="Objective" placeholder={task?.status === "completed" ? "Send a follow-up objective…" : "Describe the objective you want to accomplish…"}
      value={objective} onChange={event => setObjective(event.target.value)} rows={3} maxLength={6000}
      onKeyDown={event => { if ((event.metaKey || event.ctrlKey) && event.key === "Enter") event.currentTarget.form?.requestSubmit(); }} />
    {attachments.length > 0 && <div className="attachment-list">{docs.filter(doc => attachments.includes(doc.id)).map(doc =>
      <Button type="button" key={doc.id} onClick={() => setAttachments(ids => ids.filter(id => id !== doc.id))}><FileText size={13} /> {doc.filename} <X size={12} /></Button>)}</div>}
    <div className="composer-toolbar"><div className="actions">
      <Button type="button" variant="ghost" onClick={() => setAttachOpen(value => !value)} aria-expanded={attachOpen}><Paperclip size={16} /> Attach</Button>
      <Button type="button" variant="ghost" onClick={() => setToolsOpen(value => !value)} aria-expanded={toolsOpen}><Activity size={15} /> Tools <ChevronDown size={13} /></Button>
      {!account?.demo && <label className="memory-toggle"><input type="checkbox" checked={useMemory} onChange={event => setUseMemory(event.target.checked)} /> Use memory</label>}
    </div><button className="submit-task" disabled={!objective.trim() || busy || !!active} aria-label="Run objective">
      {busy ? <LoaderCircle size={18} className="spin" /> : <ArrowUp size={19} />}</button></div>
    {attachOpen && <div className="attachments-picker">
      <strong>Indexed documents</strong>
      {docs.filter(doc => doc.status === "ready").map(doc => <label key={doc.id}><input type="checkbox" checked={attachments.includes(doc.id)}
        onChange={event => setAttachments(ids => event.target.checked ? [...ids, doc.id] : ids.filter(id => id !== doc.id))} />{doc.filename}</label>)}
      <Button type="button" onClick={() => navigate("knowledge")}>Open Knowledge Base <ArrowRight size={14} /></Button>
    </div>}
  </form>;

  return <div className={"workstation" + (account?.preferences.theme === "contrast" ? " high-contrast" : "")}>
    <aside className={"sidebar" + (mobileNav ? " sidebar-open" : "")}>
      <Brand />
      <Button variant="primary" className="new-task" onClick={newTask}><Plus size={17} /> New objective <span>+</span></Button>
      <p className="sidebar-caption">WORKSPACE</p>
      <nav aria-label="Workspace navigation">{viewKeys.map(key => {
        const Icon = views[key].icon; return <button key={key} className={view === key ? "nav-item current" : "nav-item"} onClick={() => navigate(key)}
          aria-current={view === key ? "page" : undefined}><Icon size={17} /> {views[key].name}{key === "approvals" && pending > 0 && <b>{pending}</b>}</button>;
      })}</nav>
      {account && recent.length > 0 && <div className="recent"><p className="sidebar-caption">RECENT OBJECTIVES</p>
        {recent.map(item => <button key={item.id} onClick={() => select(item.id)} title={item.objective}><MessageSquare size={13} /><span>{item.objective}</span></button>)}</div>}
      <div className="sidebar-bottom"><span className="avatar">{account?.demo ? <FlaskConical size={17} /> : account ? account.email.slice(0, 1).toUpperCase() : <Command size={15} />}</span>
        <div><strong>{account?.demo ? "Demo session" : account ? "Personal workspace" : "NEXUS workspace"}</strong><small>{account?.email || "Sign-in required"}</small></div>
        {account && <button className="icon-button" aria-label="Sign out" onClick={async () => {
          try { await api("/auth/logout", json("POST")); setAccount(undefined); setTasks([]); setSelected(null); } catch (error) { setError(message(error)); }
        }}><LogOut size={16} /></button>}</div>
    </aside>
    <main className="workspace-main">
      <header className="workspace-bar"><div className="row-between">
        <button className="icon-button mobile-menu" aria-label="Toggle navigation" onClick={() => setMobileNav(value => !value)}><Menu size={19} /></button>
        <Link href="/" className="workspace-crumb">Workspace</Link><span className="crumb-slash">/</span><strong>{views[view].name}</strong>
      </div><div className="header-status">{account?.demo && <Badge value="demo" />}{account && <span><i className={models?.online ? "online" : ""} />{statusText}</span>}
        <Link href="/api-docs" target="_blank" aria-label="API documentation"><CircleHelp size={18} /></Link></div></header>
      {!ready ? <div className="auth-stage"><div className="skeleton chart-skeleton" aria-label="Loading workspace" /></div> : !account ?
        <><ErrorLine error={error} /><SignIn demo={demo} highlight={showDemo} done={setAccount} /></> :
        <motion.div key={view} className="workspace-content" initial={reduced ? false : { opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
          <ErrorLine error={error} />
          {view !== "command" && <header className="page-heading"><h1>{views[view].name}</h1><p>{views[view].description}</p></header>}
          {view === "command" && <div className="command-grid">
            <section className="command-main">
              {task ? <div className="conversation">
                <div className="row-between"><h1>Objective</h1>{active && <Button variant="danger" onClick={async () => {
                  try { await api("/tasks/" + task.id + "/cancel", json("POST")); loadCore(); } catch (error) { setError(message(error)); }
                }}><Square size={14} /> Cancel task</Button>}</div>
                <p className="user-objective">{task.objective}</p>
                {task.status === "waiting_approval" && <ApprovalList selectedTask={task.id} refreshKey={events.length} onDecision={loadCore} />}
                {task.error && <ErrorLine error={task.error} />}
                {task.answer && <div className="assistant-output"><div className="assistant-heading"><Sparkles size={16} /><strong>NEXUS AI</strong><Badge value={task.status} /></div>
                  <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm]} disallowedElements={["img"]} components={{
                    a: props => <a {...props} target="_blank" rel="noreferrer" />,
                  }}>{task.answer}</ReactMarkdown></div><Sources citations={task.citations} /></div>}
                {active && task.status !== "waiting_approval" && <p className="working"><LoaderCircle size={15} className="spin" /> {task.status === "scheduled" ? "Scheduled" : "Executing objective…"}</p>}
              </div> : <div className="command-welcome">
                <span className="welcome-mark"><Sparkles size={27} strokeWidth={1.5} /></span>
                <p className="eyebrow"><span /> NEXUS AI WORKSPACE</p><h1>What would you like<br />to accomplish?</h1>
                <p>Set an objective to begin. NEXUS will plan the work and show you what happens at each step.</p>
              </div>}
              {!task && <div className="quick-grid">{ideas.map(({ title, description, icon: Icon, className, objective, destination }) =>
                <button key={title} className="quick-action" onClick={() => {
                  if (destination) navigate(destination); else { setObjective(objective ?? ""); textArea.current?.focus(); }
                }}><span className={"quick-icon " + className}><Icon size={17} /></span><span><strong>{title}</strong><small>{description}</small></span><ArrowRight size={15} /></button>)}</div>}
              {toolsOpen && <ToolForm tools={tools} integrations={integrations} run={input => { if (!active) void submit(input); }} close={() => setToolsOpen(false)} />}
              {composer}
              <div className="composer-note"><ShieldCheck size={14} /> Sensitive actions require your approval.<span>Ctrl ↵ to run</span></div>
            </section>
            <aside className="command-side"><Timeline task={task} events={events} compact />
              <section className="panel agents-panel"><div className="panel-heading"><span className="panel-icon violet"><GitBranch size={16} /></span>
                <div><h2>Agent network</h2><p>{agents.length} specialized agents</p></div></div>
                <ul>{agents.slice(0, 5).map(agent => <li key={agent.name}><span /><span>{agent.name}</span></li>)}</ul>
                <Button variant="ghost" onClick={() => navigate("agents")}>Open workflow graph <ArrowRight size={14} /></Button></section>
            </aside>
          </div>}
          {view === "agents" && <div className="page-grid workflow-grid">
            <section className="panel record-panel"><div className="row-between"><h2>Execution graph</h2>
              <select aria-label="Choose a task" value={selected || ""} onChange={event => setSelected(event.target.value || null)}>
                <option value="">Select a task</option>{tasks.map(task => <option key={task.id} value={task.id}>{task.objective.slice(0, 70)}</option>)}</select></div>
              <WorkflowGraph task={task} events={events} /></section>
            <div className="record-list"><Timeline task={task} events={events} /><section className="panel record-panel"><h2>Agents</h2>
              {agents.map(agent => <div className="agent-row" key={agent.name}><Check size={14} /><div><strong>{agent.name}</strong><small>{agent.description}</small></div></div>)}
            </section></div></div>}
          {view === "knowledge" && <Knowledge docs={docs} refresh={loadDocs} run={input => void submit(input)} />}
          {view === "coding" && <Coding docs={docs} events={task?.workspace === "coding" ? events : []} result={task?.workspace === "coding" ? task.answer || task.error : undefined}
            run={input => void submit(input, true)} />}
          {view === "memory" && <MemoryList retention={account.preferences.retention_days || 90} />}
          {view === "approvals" && <ApprovalList refreshKey={events.length} onDecision={loadCore} />}
          {view === "tasks" && <TaskManager tasks={tasks} choose={select} run={input => void submit(input)} demo={account.demo} />}
          {view === "analytics" && <Metrics stats={stats} />}
          {view === "settings" && <SettingsPanel account={account} models={models} integrations={integrations} tools={tools} refresh={loadSettings} update={setAccount} />}
        </motion.div>}
    </main>
  </div>;
}
