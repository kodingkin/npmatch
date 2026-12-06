# npmatch

Describe a JavaScript development task and get npm package candidates with a streamed AI-generated explanation. The index is a snapshot, not the entire npm registry.

[Demo](https://npmatch.vercel.app/) · [Backend API documentation](https://npmatch-backend.vercel.app/redoc) · [Repository](https://github.com/kodingkin/npmatch)

## How search works

The browser posts to the Next.js `/api/search` proxy, which forwards to FastAPI. The backend concurrently embeds the query using `text-embedding-3-small` and searches Qdrant, while searching PostgreSQL full text. Each returns up to 20 names; reciprocal rank fusion selects up to six, and PostgreSQL supplies their metadata. The server emits package cards first, then streams GPT-4o text.

The prompt contains the query, framework, priorities, and retrieved package names, versions, descriptions, keywords and npm URLs. Framework and priorities guide the generated explanation; they do **not** filter retrieval. The prompt asks the model to recommend only retrieved packages, but the response is not validated against them. Compatibility, tradeoffs and other claims are not independently verified. Retrieval quality and answer faithfulness have not been benchmarked; check package documentation before relying on a recommendation.

## Data and hosting

The ingestion script reads the latest [npm-rank release](https://github.com/tristan-f-r/npm-rank), removes entries without a name or description and duplicates, and caps the resulting list at `PACKAGE_LIMIT` (default 10,000). This is a configured upper bound, not a count of the deployed corpus. It embeds package text and builds a revision in Qdrant and PostgreSQL. Building does not change the active revision; see [index operations](ingestion/INDEX_OPERATIONS.md) for verification, selection, legacy migration, and rollback. Refresh occurs when the ingestion script is run; the GitHub ingestion workflow runs the full pipeline only by manual dispatch, not on a weekly schedule. Ingestion uses external services and may incur charges.

The demo and backend documentation links above are documented public entry points. On 2026-12-04 the backend health endpoint returned HTTP 200; this established liveness only, not that retrieval, inference, or an end-to-end search worked. GitHub deployment history inspected on 2026-12-05 records Vercel production deployments for the frontend and backend at the reviewed revision. The deployed data-store providers and current end-to-end behavior were not verified. The [AWS Terraform guide](infra/terraform/README.md) describes a separate, unvalidated reference design, not proof of the live deployment.

## Local setup

The services have independent lockfiles. For host development use Node.js 22 (the ingestion CI runtime; Next.js 16 requires Node 20.9 or later), Python 3.13 or later, [uv](https://docs.astral.sh/uv/getting-started/installation/), Docker and Docker Compose. An actual search additionally requires an OpenAI key and a populated local index; it uses paid external inference. Never commit `.env` files.

### Containers

From a clean clone:

```bash
git clone https://github.com/kodingkin/npmatch.git
cd npmatch
cp backend/.env.example backend/.env
```

Edit `backend/.env`: set `OPENAI_API_KEY` to your key for real searches; set `QDRANT_CLOUD_API_KEY` to an empty value for the local Qdrant instance. The template's `QDRANT_URL=http://qdrant:6333` and `DATABASE_CONNECTION_STRING=postgresql://npmatch:npmatch@postgres:5432/npmatch` use Compose service names. Set `ANALYTICS_TOKEN` to a private value if using analytics.

Create `frontend/.env` with:

```dotenv
API_URL=http://backend:8000
ANALYTICS_TOKEN=replace-with-the-same-private-token
```

The token is needed for the analytics dashboard proxy, and must match the backend token; search and health do not require it. Then:

```bash
docker compose -f docker-compose.yml config --quiet
docker compose -f docker-compose.yml up -d --build
curl http://localhost:8000/health
```

Compose exposes frontend 3000, backend 8000, PostgreSQL 5432 and Qdrant 6333 on the host. Existing services on those ports conflict. For the runtime versions used by Compose, see the [frontend Dockerfile](frontend/Dockerfile) and [backend Dockerfile](backend/Dockerfile). The health response `{"status":"ok"}` only checks the handler, not dependencies or search. For a fresh index, follow the [ingestion guide](ingestion/README.md), set `INDEX_READER_MODE=versioned` in `backend/.env`, then recreate the backend with `docker compose -f docker-compose.yml up -d --force-recreate backend`.

### Host development

Start PostgreSQL and Qdrant separately, then configure `backend/.env` from its example with host addresses `QDRANT_URL=http://localhost:6333` and `DATABASE_CONNECTION_STRING=postgresql://npmatch:npmatch@localhost:5432/npmatch` (adjust credentials to your database). Empty `QDRANT_CLOUD_API_KEY` for local Qdrant. Set the OpenAI key for searches. From the repository root:

```bash
cd backend
uv sync --frozen
make dev
```

In another terminal create `frontend/.env` using `API_URL=http://localhost:8000` and, for analytics, the same `ANALYTICS_TOKEN` as the backend. Then:

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:3000. See [frontend](frontend/README.md), [backend](backend/README.md), and [ingestion](ingestion/README.md) for service commands. To search a fresh local installation, follow the [ingestion guide](ingestion/README.md) to build and select a revision with disposable stores and an OpenAI key. Set `INDEX_READER_MODE=versioned` in `backend/.env` and restart the backend. The default legacy mode serves existing legacy data and cannot search a new revision. Empty stores cannot provide meaningful recommendations.

## Search API

`POST /api/search` accepts JSON; `query` is required (1–1000 characters), `framework` is an optional string, and `priorities` an optional string array. For example:

```json
{"query":"parse markdown in React","framework":"react","priorities":["bundle size","TypeScript support"]}
```

A successful response is `text/event-stream`. Schematic example (metadata and text are illustrative):

```text
event: packages
data: [{"name":"example","description":"Example package","version":"1.0.0","npm_url":"https://www.npmjs.com/package/example"}]

data: Example explanation

event: done
data: [DONE]
```

Text chunks encode newlines as literal `\n`. If no packages are found, the stream contains only `event: done` and `data: [DONE]`. A generation failure after packages emits `event: error` with `data: LLM streaming failed` and ends without a done event. Retrieval failure returns HTTP 502 before streaming; invalid requests and rate limits can also return non-200 responses. Search is limited to 10 requests per minute per client IP.

## Verification status

Documentation was traced against the repository on 2026-12-05. Setup and actual provider-dependent search require the prerequisites above; a liveness response is not an end-to-end search. No availability, ranking quality, freshness or cost guarantees are implied.
