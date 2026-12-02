# NEXUS AI

**Beyond Conversation. Built for Action.**

NEXUS AI is an agentic personal assistant with durable execution, source citations, private memory, and exact-argument human approvals. It uses a Next.js command centre with a FastAPI and LangGraph backend. Ollama is the default inference provider.

**Deployment status** · The source and deployment configuration are available here. The application was verified locally with PostgreSQL, pgvector, and Ollama. A public application URL is pending verified model hosting and a Vercel connection. The local recruiter demo runs with `DEMO_MODE=true`.

![NEXUS landing page](docs/screenshots/landing.webp)

![NEXUS command centre running a workflow](docs/screenshots/command.webp)

[Inspect the execution graph](docs/screenshots/workflow.webp) · [View a live Ollama code review in Monaco](docs/screenshots/coding.webp)

## What you can do

- Submit an objective, inspect the generated plan and live SSE events, cancel work, or open the interactive workflow graph.
- Search public sources, calculate, plan study schedules, draft emails, prepare events, or create private to-dos.
- Upload PDF, DOCX, TXT, Markdown, CSV, Python, JavaScript, or TypeScript files. Find indexed passages and compare documents with page, line, or section citations.
- Review source in Monaco, read Python static checks, and inspect a model-generated code proposal in a diff.
- Store, search, edit, delete, and export user-permitted memory. Choose whether a task retrieves personal memory.
- Review sensitive actions in the Approval Centre. Approve, reject, or edit exact arguments and continue a saved workflow after a restart.
- Inspect recorded tool usage, completion, latency, approval rates, and the measured evaluation artifact.

## Architecture

```mermaid
flowchart LR
    A["Next.js command centre"] -->|"REST + SSE"| B["FastAPI"]
    B --> C["LangGraph planner and tools"]
    C --> D["Permission gate"]
    D -->|"Sensitive action"| E["Human approval + checkpoint"]
    D -->|"Read-only"| F["Tool execution"]
    E -->|"Approved and reserved"| F
    F --> G["Verification and citations"]
    C --> H["Private Ollama"]
    B --> I[("PostgreSQL + pgvector")]
    G --> I
    I -->|"Durable event replay"| B
```

Supervisor coordinates work and permitted memory. Planning creates or revises bounded steps. Research, Document Intelligence, Coding, and Productivity each own their tool responsibilities. Verification checks final status and source references before the workflow persists the outcome. See the [architecture and data flow](docs/architecture.md).

## Run locally

### Python and Node

Requires Python 3.11+, Node 22+, and [Ollama](https://ollama.com). Start Ollama before pulling the model.

```bash
git clone https://github.com/aryankumarmishra/Agentic-AI.git
cd Agentic-AI
cp .env.example .env
ollama pull qwen2.5:1.5b
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
cd backend
DEMO_MODE=true uvicorn main:app --host 127.0.0.1 --port 8010
```

In another terminal, from the repository root:

```bash
cd frontend
npm ci
npm run dev
```

Visit [localhost:3000](http://localhost:3000), open the workspace, and select **Open demo** or create an account. The backend OpenAPI UI is at [localhost:8010/docs](http://localhost:8010/docs). Set `LLM_PROVIDER=tools` for a lightweight test run without Ollama. General planning, model synthesis, and code proposals use a configured model.

### Docker Compose with PostgreSQL

```bash
cp .env.example .env
DEMO_MODE=true docker compose --profile local-model up -d --build
docker compose exec ollama ollama pull qwen2.5:1.5b
```

Set `DEMO_MODE=true` in `.env` to persist demo mode for Compose across restarts. Start the app with `docker compose up -d --build` and supply `COMPOSE_OLLAMA_BASE_URL` for an independently running model service. The database and Ollama have no public port bindings.

### A short verification run

1. Open **Knowledge Base**, wait for the sample study to show **ready**, select it, and click **Analyze**.
2. Run **Plan your week**, or start with `Calculate (12 + 8) * 6` and inspect the live timeline and graph.
3. Open **Tools**, choose **simulate approval**, enter a title, and create the request. Edit its title, review it, and approve. The result is labelled as simulated.
4. In a registered workspace, save a preference in **Memory Centre**, then opt into **Use memory** on a related question.
5. Add a Python file to the library, open **Coding Workspace**, select the file, and run a review. Inspect the static findings and the proposed diff when the model returns one.

## Environment and APIs

The complete [.env.example](.env.example) contains defaults for SQLite, local Ollama, uploads, steps, provider timeouts, retention, quotas, and optional integrations. The [deployment and security guide](docs/deployment.md) covers the production values, configuration boundaries, and costs.

| Area | Endpoint examples |
| --- | --- |
| Authentication | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me` |
| Tasks | `POST /api/chat`, `POST /api/tasks`, `GET /api/tasks/{id}`, `POST /api/tasks/{id}/cancel` |
| Execution | `GET /api/tasks/{id}/stream`, `GET /api/agents`, `GET /api/tools` |
| Approvals | `GET /api/approvals`, `PATCH /api/approvals/{id}`, `POST /api/approvals/{id}/approve` or `/reject` |
| Documents | `POST /api/documents/upload`, `GET /api/documents`, `GET /api/documents/search`, `DELETE /api/documents/{id}` |
| Memory | `GET /api/memory`, `POST /api/memory`, `PATCH /api/memory/{id}`, `DELETE /api/memory/{id}`, `GET /api/memory/export` |
| Operations | `GET /api/analytics`, `GET /api/models`, `GET /health`, `GET /ready`, `GET /docs`, `GET /openapi.json` |

Deployment uses [Railway for the API and PostgreSQL](docs/deployment.md#railway-backend-and-database) and [Vercel for Next.js](docs/deployment.md#vercel-frontend). The sample hosting estimate is **$0 locally** or **$20–55/month** for a small continuously available Railway CPU topology. The [cost breakdown](docs/deployment.md#cost-estimate) lists its assumptions and links to current provider limits.

## Tests and measured evaluation

The full local run with PostgreSQL, pgvector, and CPU Ollama `qwen2.5:1.5b` passed **65 of 65** automated cases. Mean end-to-end latency was **9.74 s** and p95 was **40.01 s**. Latency includes queueing, tool calls, and inference. The [case-level results](backend/evaluation/results.json) show which checks ran for each case.

```bash
cd backend
python -m pip install -r requirements-dev.txt
ruff check .
pytest -q
python -m evaluation.run --live
```

The evaluation runner accepts `--base` and `--output` and defaults to the local API. It creates an isolated test account and seeded artifacts, executes the [65-case dataset](backend/evaluation/dataset.json), checks observable outcomes, and writes the [measured artifact](backend/evaluation/results.json). Groundedness uses fixed presence/absence checks on sampled claims. Citation coverage checks source counts and supported reference numbers. These checks do not measure human judgement or full entailment.

```bash
cd frontend
npm ci
npm run lint
npm test
npm run build
npx playwright install chromium
npm run e2e
```

The tests cover approval before execution, rejection, changed arguments, duplicate approvals, lifespan restart, tenant isolation, cancellation, untrusted documents, bounded retry with replanning, demo restrictions, and browser flows. Browser screenshots use the running application. The local check passed ten backend tests, four component tests, and five Playwright tests. A separate PostgreSQL smoke test resumed a pending approval after a FastAPI process restart. Another verified page-level citations on an uploaded research paper. [Lewis et al., Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401)

## Security boundaries and roadmap

NEXUS uses owner-scoped authorization, Argon2id authentication, server-side tool allowlisting, strict tool validation, approval binding, and a durable execution ledger. Uploaded content and retrieved web pages are treated as untrusted. See [operating limits](docs/deployment.md#security-and-operating-limits) for database isolation, retention, input redaction, process boundaries, and external action uncertainty.

1. Verify Gmail and Google Calendar with a real OAuth test account and deploy an isolated execution worker.
2. Add database row-level security, dedicated upload workers, and end-to-end storage and backup controls.
3. Expand evaluation with human-rated claim grounding, dedicated reranking and retrieval benchmarks, and model regression checks.

[MIT License](LICENSE)
