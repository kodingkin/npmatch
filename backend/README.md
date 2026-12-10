# npmatch backend

FastAPI service for [npmatch](../README.md), with concurrent Qdrant vector and PostgreSQL full-text retrieval, reciprocal rank fusion and GPT-4o streaming. See the [root guide](../README.md#how-search-works) for limits and the [API contract](../README.md#search-api).

For Python 3.13+, uv, local configuration and database prerequisites, follow the [host setup](../README.md#host-development). The backend `.env.example` uses Compose service addresses; replace them with `localhost` addresses when running the backend on the host. Local Qdrant does not need a cloud API key.

```bash
cd backend
uv sync --frozen
make dev
```

`GET http://localhost:8000/health` returns `{"status":"ok"}` without checking external dependencies. `make test`, `make lint` and `make bundle` run the existing tests, lint and import check. `make eval` replays the offline retrieval evaluation (lexical, dense and fused) on the frozen labeled fixture with recorded embeddings; see the [evaluation guide](app/evaluation/README.md) for the method, metrics and results. Search requires a populated index and a working OpenAI key. The [Terraform directory](../infra/terraform/README.md) is an unvalidated reference design, not evidence of the live deployment.
