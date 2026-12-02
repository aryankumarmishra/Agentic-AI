# Deployment and security

## Railway backend and database

1. Create a project only under an authorized plan. Provision a private PostgreSQL 16 service from `pgvector/pgvector:0.8.1-pg16` with a persistent volume at `/var/lib/postgresql/data`. Use the configured private connection string. The pgvector extension must be available and the migration user must have permission to install it.
2. Connect the repository with Railway’s service root set to `backend`, Dockerfile at `Dockerfile`, and configuration file set to `/backend/railway.json`. Use a single replica. The pre-deploy command runs Alembic, and the app pings its database at `/ready`.
3. Set `ENVIRONMENT=production`, `DATABASE_URL`, a random `SECRET_KEY`, `FRONTEND_URL`, and private model settings. Keep Ollama and PostgreSQL off public domains. Give only the API a Railway domain. Keep development demo seed data and test accounts in a separate database.
4. If using Railway for Ollama, provision a separate private model service with persistent model storage and enough capacity. Bind Ollama to `[::]:11434` for private IPv6 networking, pull the configured model into its volume, and set `OLLAMA_BASE_URL=http://<service>.railway.internal:11434` on the API. Alternatively use a TLS-authenticated inference endpoint and set its server-supplied bearer value in `LLM_API_KEY` if needed.
5. Verify the API’s public `/health`, `/ready`, `/docs`, and `/openapi.json` endpoints. Verify a signed-in workflow and SSE from the frontend origin before distributing the frontend URL.

## Vercel frontend

1. Import the repository and set the project’s root directory to `frontend`, framework to Next.js, and Node to 22 or a supported newer version.
2. Supply `NEXUS_API_ORIGIN=https://<railway-api-domain>` at build time. Next.js forwards API requests, cookies, and SSE on the frontend origin. Set Railway’s `FRONTEND_URL` to the exact Vercel HTTPS origin and redeploy after changing it.
3. Enable `DEMO_MODE=true` on the API for an anonymous recruiter demo. Set a conservative `DEMO_DAILY_TASKS`, monitor usage, and verify that test sign-in, sample documents, the model, and a simulated approval work before sharing.
4. The CI workflow runs lint, tests, a Next.js build, and Docker image builds. Configure the Railway project token and service ID as well as Vercel token, project ID, and organization ID in GitHub Actions only if automatic deployment is desired.

## Inference and credentials

- A 16 GB laptop with an RTX 4060 can start with the default quantized `qwen2.5:1.5b` or try a larger instruction-tuned model such as `qwen2.5:3b`. Select an installed model in Settings. For the Compose Ollama profile, enable the NVIDIA Container Toolkit and attach a GPU on an appropriate local Compose override if desired.
- `LLM_PROVIDER=tools` provides a local low-resource profile for deterministic validation. General synthesis, original planning prose, and model-generated diffs require inference. External OpenAI-compatible inference requires explicit endpoint, model, and key configuration. Task objectives and selected source fragments reach that provider.
- `EMBEDDING_MODEL=hashing` is a lightweight lexical hashing baseline. To use semantic transformer embeddings, install `requirements-embeddings.txt` or build the backend with `INSTALL_EMBEDDINGS=true`, then set a Sentence Transformers model such as `sentence-transformers/all-MiniLM-L6-v2`. Re-upload files when changing the embedding model.
- `SEARCH_API_KEY` enables Brave Search. Without it, Research uses Wikipedia’s search endpoint. Public GitHub metadata uses GitHub’s fixed API origin without private repository access.
- To enable Google OAuth, configure your Google console credentials and the exact HTTPS callback URI in `GOOGLE_REDIRECT_URI`. Generate `INTEGRATION_KEY` as a Fernet key. Gmail send and Google Calendar writes require an exact approval. Disconnect removes NEXUS’s local grant. Revoke Google-side consent separately in the Google account.
- `SANDBOX_URL` and `SANDBOX_TOKEN` point to a separately operated sandbox supporting the JSON execution contract in `backend/app/tools.py`. The worker must enforce the requested resource limits and disable network and filesystem access independently. The API never executes user source directly.

## Environment variables

| Variables | Purpose |
| --- | --- |
| `ENVIRONMENT`, `FRONTEND_URL` | Enable production checks and secure cookies, and set the allowed browser origin. |
| `DATABASE_URL`, `CHECKPOINT_PATH`, `AUTO_MIGRATE` | Choose the application database. SQLite uses the separate local checkpoint path. Alembic runs on startup by default. |
| `SECRET_KEY`, `INTEGRATION_KEY` | Sign sessions and action bindings. Encrypt optional OAuth grants with a separate Fernet key. |
| `NEXUS_API_ORIGIN`, `NEXT_PUBLIC_API_URL` | Set the API origin for Next.js rewrites at build time. The server-only setting takes precedence. |
| `LLM_PROVIDER`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Select Ollama, OpenAI-compatible inference, or tools-only mode. Configure the Ollama endpoint and default installed model. |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Configure an explicitly selected OpenAI-compatible provider. The API key can also supply a bearer token to an authenticated Ollama gateway. |
| `MODEL_CONTEXT`, `INFERENCE_TIMEOUT_SECONDS` | The Ollama context window and provider request timeout. |
| `EMBEDDING_MODEL`, `CHUNK_SIZE` | Choose the embedding backend and the number of characters per document chunk. |
| `SEARCH_API_KEY` | Enable Brave web search. Wikipedia is the default when the key is empty. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | Configure the optional Google OAuth client and callback. |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | Reserved for a future private-repository OAuth option. Current GitHub reads use the public API. |
| `SANDBOX_URL`, `SANDBOX_TOKEN` | Enable the optional authenticated, isolated execution service. |
| `MAX_AGENT_STEPS`, `TOOL_TIMEOUT_SECONDS` | Set a tool-step budget and an individual tool timeout. |
| `MAX_UPLOAD_MB`, `MAX_DOCUMENTS` | Limit upload size and indexed document count per account. Demo quotas are lower. |
| `MAX_DAILY_TASKS`, `DEMO_MODE`, `DEMO_DAILY_TASKS` | Configure task quotas and anonymous demo access. |
| `MEMORY_RETENTION_DAYS` | Default expiry for memory written without a user-specific retention setting. |
| `POSTGRES_PASSWORD`, `COMPOSE_OLLAMA_BASE_URL` | Configure the Compose database password and the optional model endpoint override. |

## Security and operating limits

- Authentication uses Argon2id and signed HTTP-only cookies. Integration grants are encrypted at rest. Use TLS at the hosting boundary and rotate keys through platform secrets.
- Per-user queries enforce tenant authorization in the API and tools. PostgreSQL row-level security and application-independent tenant separation are future work. JWT expiration is 30 minutes for registered users, and logout clears the browser cookie.
- Private task, document, and approval data requires deployment-level encryption, backups, retention, and access controls. This release filters common credential patterns. Do not upload secrets or use raw model output as security guidance.
- Ingested pages and documents are untrusted input. The planner excludes document content, model-selected tools are read-only, and write operations require separately validated user-authorized arguments. Groundedness still requires review. PDF OCR, bulk indexing, distributed workers, and full claim-level citation entailment are outside this release.
- During an external action timeout or process crash, the remote outcome may be uncertain. The action ledger blocks retries with the same execution key. Inspect the destination before issuing a new task.
- Enforce platform quotas and egress policy for a public instance. A shared reverse proxy can cause clients to share ingress rate limits unless trusted forwarding is configured. The system parses document formats in a bounded worker on the API host. Harden ingestion in a dedicated process before accepting uploads from a large untrusted audience.

## Cost estimate

- Local SQLite, PostgreSQL, and Ollama have no hosting bill. Model downloads, device resources, and electricity are local costs.
- Vercel Hobby can host the frontend under its personal-use and usage limits. Railway Free offers $1 monthly usage and caps services at 0.5 GB RAM with one 0.5 GB volume per project. That envelope cannot run the verified 1.5B Ollama model alongside a persistent database.
- A small continuously available Railway CPU topology with 1.5–3 GB model RAM, a small API service, and PostgreSQL is roughly **$20–55/month**, before traffic spikes, commercial frontend plans, or external inference charges. This estimate assumes modest average CPU, database storage under 1 GB, and published usage rates. Review current pricing and measure the selected model under your traffic before provisioning.
- [Railway Free limits](https://docs.railway.com/pricing/free-plan) · [Railway pricing](https://railway.com/pricing) · [Vercel Hobby](https://vercel.com/docs/plans/hobby)
