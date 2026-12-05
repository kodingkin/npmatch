# npmatch ingestion

The optional pipeline populates Qdrant vectors and PostgreSQL package metadata for [npmatch](../README.md). It fetches the latest [npm-rank release](https://github.com/tristan-f-r/npm-rank), filters missing names/descriptions and duplicate names, and takes up to `PACKAGE_LIMIT` entries (default 10,000). The source size and deployed corpus count can differ from that limit. It embeds `name`, description and keywords using `text-embedding-3-small` by default, then upserts into both stores. Refresh happens when the script runs; the full GitHub workflow is manually dispatched.

From a clean checkout with Node.js 22, local PostgreSQL and Qdrant running, and a usable OpenAI key:

```bash
cd ingestion
npm ci
cp .env.example .env
# Edit .env: set OPENAI_API_KEY and check local database credentials/addresses.
npm run ingestion
```

The example points to `localhost:6333` and PostgreSQL at `localhost:5432`; these addresses are for a host-run process. Use the appropriate service names if running the script inside a container. Set `QDRANT_CLOUD_API_KEY` only if your Qdrant instance requires it. Ingestion calls external services, may incur charges, and writes to the configured stores; use disposable local stores for development. It does not remove packages absent from later snapshots.

`npm test` runs mocked tests; `npm run lint` checks the TypeScript sources. See the [root guide](../README.md#local-setup) for service setup.
