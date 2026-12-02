# Architecture

```mermaid
flowchart LR
    Browser["Next.js workspace"] -->|"REST and SSE"| API["FastAPI"]
    API -->|"Per-user records"| DB[("PostgreSQL and pgvector")]
    API --> Worker["Single active scheduler"]
    Worker --> Graph["LangGraph"]
    Graph --> Model["Private Ollama or configured provider"]
    Graph --> Registry["Validated tool registry"]
    Registry --> Policy["Permission and risk checks"]
    Policy -->|"Medium or high risk"| Gate["Exact-argument approval"]
    Gate -->|"Wait and restore"| CP[("Persistent checkpoints")]
    Gate -->|"Approved"| Ledger["Action reservation and result ledger"]
    Policy -->|"Low risk"| Tools["Read-only tools"]
    Ledger --> Tools
    Tools --> RAG["Documents and semantic memory"]
    RAG --> DB
    Graph --> Verify["Evidence and output verification"]
    Verify --> DB
    DB -->|"Durable execution events"| API
```

1. Authentication establishes the owner for each task, document, approval, and memory operation. Submitted objectives either carry explicit validated tool arguments or enter the planner.
2. The planner routes specialized work to the tool registry or sends the objective to synthesis. Model-selected tools are restricted to a small read-only allowlist. Tool registry metadata exposes input and output schemas, risk, permissions, destination, and timeout.
3. A medium- or high-risk action causes a LangGraph interrupt. Approval records bind the authenticated owner, task, step, tool, and canonical arguments. Editing replaces the approval ID and binding. A changed or rejected action requires a valid new decision before execution.
4. The executor checks permission again and reserves the idempotency key before a sensitive tool starts. If a worker dies after reservation, the application surfaces an uncertain outcome instead of retrying an external write.
5. Observers record bounded retries and sanitized events. The verifier attaches retrieved citations and checks reference numbering, then stores the final outcome. Client graphs and timelines consume event replay through SSE.

## Data and execution

- PostgreSQL stores users, task state, logs, approvals, action reservations, indexed document chunks, integration grants, and memory. LangGraph uses its PostgreSQL saver in production and its SQLite saver in local development.
- Uploads are validated and queued. The worker extracts text and locations, chunks bounded text, stores vectors, retrieves candidates by cosine similarity, and reranks against query terms. SQLite performs the same ranking locally through its JSON vector representation.
- A PostgreSQL session lock allows one active scheduler during rollout and hands ownership to the replacement process after termination.
- Instances use bounded concurrency, configurable quotas, short-lived signed sessions, and a fixed provider endpoint. See [deployment and security](deployment.md).
