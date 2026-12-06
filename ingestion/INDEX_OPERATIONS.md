# Index revisions

Ingestion creates a new isolated revision and prints its UUID. It never selects it. A revision has an `index_revisions` manifest, rows in `index_packages`, and its own Qdrant collection. The legacy `packages` table and `npmatch` collection remain untouched. Page-view and search-event tables remain shared.

Before deploying a manifest-aware reader, build an isolated revision with `npm run ingestion` using the intended endpoints and source. Inspect `SELECT revision, state, manifest FROM index_revisions` and verify the source digest, counts, model, dimensions, format, and Qdrant collection before selecting it. This command calls the configured embedding provider; do not run it against a live environment without authorization.

The reader defaults to `INDEX_READER_MODE=legacy`, which continues to use the original stores without querying revision tables. After building and selecting a compatible revision, explicitly set `INDEX_READER_MODE=versioned` when deploying the manifest-aware reader. Versioned mode fails closed if its pointer or manifest is invalid.

Select a compatible ready revision using `npx tsx src/select-index.ts NEW_UUID EXPECTED_UUID`, using `none` when no revision is selected. The expected pointer is checked transactionally; inspect `SELECT revision FROM active_index WHERE singleton` and retry if another operator changed it. Deploy the compatible reader in versioned mode after selection. An unset pointer, legacy install, or incompatible manifest fails with an actionable 503 instead of searching mismatched data.

For later rollback, select a retained ready revision with the current UUID as the expected pointer. In-flight searches retain their starting revision. For rollback of the first reader deployment, restore the legacy application that reads the retained `packages` and `npmatch` stores. Do not delete revision data while any reader may use it. Cleanup and hosted cutover are outside this procedure.
