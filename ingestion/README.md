# npmatch ingestion

The optional pipeline populates Qdrant vectors and PostgreSQL package metadata for [npmatch](../README.md). It fetches the latest [npm-rank release](https://github.com/tristan-f-r/npm-rank), filters missing names/descriptions and duplicate names, and takes up to `PACKAGE_LIMIT` entries (default 10,000). The source size and deployed corpus count can differ from that limit. It embeds `name`, description and keywords using `text-embedding-3-small` by default, then upserts into both stores. Refresh happens when the script runs; the full GitHub workflow is manually dispatched.

From a clean checkout with Node.js 22, local PostgreSQL and Qdrant running, and a usable OpenAI key:

```bash
cd ingestion
npm ci
cp .env.example .env
# Edit .env: set OPENAI_API_KEY and check local database credentials/addresses.
npm run ingestion
# Inspect the manifest as described in INDEX_OPERATIONS.md. Replace the example UUID
# below with the ready revision UUID printed by ingestion before running selection.
npx tsx src/select-index.ts 00000000-0000-0000-0000-000000000000 none
```

On a fresh install, set `INDEX_READER_MODE=versioned` in `backend/.env` and restart the backend before searching. Ingestion creates a versioned revision but does not select it; without selection and versioned mode, empty stores cannot serve searches. The `none` argument is only for an unset active pointer. See [index operations](INDEX_OPERATIONS.md) for manifest checks, selection and rollback. Existing legacy deployments should retain the default `legacy` mode until a compatible revision is ready and selected.

The example points to `localhost:6333` and PostgreSQL at `localhost:5432`; these addresses are for a host-run process. Use the appropriate service names if running the script inside a container. Set `QDRANT_CLOUD_API_KEY` only if your Qdrant instance requires it. Ingestion calls external services, may incur charges, and writes to the configured stores; use disposable local stores for development. It does not remove packages absent from later snapshots.

`npm test` runs mocked tests; `npm run lint` checks the TypeScript sources. See the [root guide](../README.md#local-setup) for service setup.
