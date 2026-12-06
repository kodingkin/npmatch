# Offline search smoke test

With Docker Engine, Compose, and OpenSSL installed, prepare images once while online:

```sh
make smoke-search-prepare
```

Then run `make smoke-search` without internet access or provider credentials. The run starts isolated, disposable PostgreSQL and Qdrant containers, starts a separate clean-store project, builds synthetic packages through ingestion's normal upsert, selects the ready revision with the operator CLI, and sends a request through the real Next proxy and FastAPI. A local provider returns a fixed embedding and explanation. It checks ordered package metadata, URLs, SSE stages and provider calls. It separately verifies legacy search before revision tables exist. It also interrupts a build after the vector write, rejects the failed revision and a stale pointer update, selects a second revision, and rolls back to the first. The private Docker network has no external egress or published ports. Each run uses a unique Compose project and removes only its own containers and volumes on exit.

Preparation downloads base images and lockfile dependencies. Re-run preparation after changing source or dependencies; execution uses only already-built images. No developer `.env` files or existing service data are used. The fixture does not test the browser UI, live providers, or retrieval quality.
