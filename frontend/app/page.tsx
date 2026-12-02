import Link from "next/link";
import { Activity, ArrowDown, ArrowRight, BookOpen, Boxes, BrainCircuit, Check, Code2, Database, GitBranch, Layers3, Network, Radar, ShieldCheck, Workflow } from "lucide-react";
import { Brand } from "@/components/brand";
import { HeroCore } from "@/components/hero-core";
import { Button } from "@/components/ui/button";

const features = [
  { icon: Workflow, name: "Multi-agent execution", body: "Turn a goal into an execution plan. Follow each agent and tool as the work happens." },
  { icon: BookOpen, name: "Document intelligence", body: "Search and compare your files. Trace answers to the pages and sections they came from." },
  { icon: ShieldCheck, name: "Human approvals", body: "Review the exact arguments an action will use before approving, editing, or rejecting it." },
  { icon: Code2, name: "Coding workspace", body: "Review source, inspect static findings, and compare the original with proposed changes." },
  { icon: BrainCircuit, name: "Persistent memory", body: "Choose which preferences the assistant can use. Search, edit, export, or delete them anytime." },
  { icon: Activity, name: "Execution analytics", body: "Inspect measured latency, completion, tool usage, and evaluation results." },
];

export default function Landing() {
  return <main className="landing">
    <header className="landing-header">
      <div className="landing-shell landing-nav">
        <Brand />
        <nav aria-label="Primary navigation"><a href="#capabilities">Capabilities</a><a href="#architecture">Architecture</a><a href="#demonstration">Demo</a></nav>
        <Button asChild><Link href="/workspace">Open workspace <ArrowRight size={15} /></Link></Button>
      </div>
    </header>
    <section className="landing-shell hero">
      <div className="hero-copy">
        <p className="eyebrow"><span /> AGENTIC PERSONAL ASSISTANT</p>
        <h1>Beyond conversation.<br /><em>Built for action.</em></h1>
        <p className="hero-description">Give NEXUS AI an objective and follow it through planning, research, and verification. You stay in control of sensitive actions.</p>
        <div className="hero-actions">
          <Button variant="primary" asChild><Link href="/workspace">Get started <ArrowRight size={18} /></Link></Button>
          <Button asChild><a href="#demonstration">Explore the demo <ArrowDown size={16} /></a></Button>
        </div>
      </div>
      <HeroCore />
    </section>
    <section className="landing-shell tech-strip" aria-label="Architecture highlights">
      <span><Network size={17} /> Seven specialized agents</span>
      <span><GitBranch size={17} /> LangGraph workflows</span>
      <span><Database size={17} /> Persistent checkpoints</span>
      <span><ShieldCheck size={17} /> Approval-based actions</span>
    </section>
    <section className="landing-shell landing-section" id="capabilities">
      <p className="eyebrow"><span /> CAPABILITIES</p>
      <h2>One workspace for the whole task.</h2>
      <div className="feature-grid">{features.map(({ icon: Icon, name, body }) => <article className="feature" key={name}>
        <span className="feature-icon"><Icon size={20} /></span><h3>{name}</h3><p>{body}</p>
      </article>)}</div>
    </section>
    <section className="landing-shell landing-section" id="architecture">
      <p className="eyebrow"><span /> ARCHITECTURE</p>
      <h2>See how the work gets done.</h2>
      <div className="architecture">{[
        [Radar, "Intake", "Capture the objective and context"],
        [Layers3, "Plan", "Select tools and order the work"],
        [Boxes, "Execute", "Request approval and run tools"],
        [Check, "Verify", "Check results and cite evidence"],
      ].map(([Icon, title, copy]) => {
        const Graphic = Icon as typeof Radar;
        return <article key={String(title)}><Graphic size={22} /><h3>{String(title)}</h3><p>{String(copy)}</p></article>;
      })}</div>
      <div className="stack-line">Next.js <span>·</span> FastAPI <span>·</span> LangGraph <span>·</span> Ollama <span>·</span> PostgreSQL + pgvector</div>
    </section>
    <section className="landing-shell landing-section" id="demonstration">
      <div className="demo-cta">
        <div><p className="eyebrow"><span /> INTERACTIVE DEMO</p><h2>Run an objective yourself.</h2>
          <p>Start with a sample document, a coding question, or a simulated approval and follow the live execution.</p></div>
        <Button variant="primary" asChild><Link href="/workspace?demo=1">Launch demo <ArrowRight size={17} /></Link></Button>
      </div>
    </section>
    <footer className="landing-shell landing-footer"><Brand /><span>Agentic personal assistant</span><a href="/api-docs">API documentation <ArrowRight size={14} /></a></footer>
  </main>;
}
