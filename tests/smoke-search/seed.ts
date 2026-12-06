// Validate endpoints before importing upsert, which creates its clients eagerly.
const allowed: Record<string, string> = {
  DATABASE_CONNECTION_STRING: "postgresql://fixture:fixture@postgres:5432/fixture",
  QDRANT_URL: "http://qdrant:6333",
  OPENAI_BASE_URL: "http://provider:9000/v1",
  OPENAI_API_KEY: "fixture-key",
  QDRANT_CLOUD_API_KEY: "",
};
for (const [key, expected] of Object.entries(allowed)) {
  if (process.env[key] !== expected) throw new Error(`Unsafe fixture configuration: ${key}`);
}

async function main() {
  const { upsertPackages } = await import("./upsert");
  const { fetchCorpus } = await import("./fetch");
  const { selectIndex } = await import("./select-index");
  const pg = await import("pg");
  const phase = process.argv[2] || "a";
  if (phase === "legacy") {
    const { QdrantClient } = await import("@qdrant/js-client-rest");
    const pool = new pg.default.Pool({ connectionString: process.env.DATABASE_CONNECTION_STRING });
    await pool.query(`CREATE TABLE packages (name TEXT PRIMARY KEY, description TEXT, keywords TEXT, version TEXT, search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(name, '') || ' ' || coalesce(description, ''))) STORED)`);
    await pool.query("INSERT INTO packages(name, description, keywords, version) VALUES('fixture-orbit', 'orbit utility', 'fixture', '1.0.0')");
    const qdrant = new QdrantClient({ url: process.env.QDRANT_URL });
    await qdrant.createCollection("npmatch", { vectors: { size: 1536, distance: "Cosine" } });
    await qdrant.upsert("npmatch", { wait: true, points: [{ id: "00000000-0000-0000-0000-000000000001", vector: [1, ...Array(1535).fill(0)], payload: { name: "fixture-orbit" } }] });
    const result = await pool.query("SELECT to_regclass('active_index') AS active");
    if (result.rows[0].active !== null) throw new Error("Legacy fixture unexpectedly has revision schema");
    await pool.end();
    return;
  }
  if (["switch", "rollback", "stale", "reject-failed", "reject-incompatible"].includes(phase)) {
    const pool = new pg.default.Pool({ connectionString: process.env.DATABASE_CONNECTION_STRING });
    const rows = await pool.query("SELECT revision, state, manifest->'source'->>'identity' AS identity FROM index_revisions");
    const find = (identity: string) => {
      const row = rows.rows.find((entry) => entry.identity === identity);
      if (!row) throw new Error(`Missing ${identity}`);
      return row.revision as string;
    };
    const a = find("fixture-a");
    if (phase === "reject-failed") {
      try { await selectIndex(find("fixture-failed"), a); throw new Error("Selected a failed revision"); }
      catch (error) { if (!(error instanceof Error) || !error.message.includes("not ready")) throw error; }
    } else if (phase === "reject-incompatible") {
      for (const [key, value] of [["model", "wrong-model"], ["dimensions", 42], ["dimensions", "1536"], ["schemaVersion", "1"], ["formatVersion", 99], ["formatVersion", "1"]]) {
        const original = await pool.query("SELECT manifest FROM index_revisions WHERE revision = $1", [a]);
        try {
          await pool.query("UPDATE index_revisions SET manifest = jsonb_set(manifest, ARRAY[$2]::text[], $3::jsonb) WHERE revision = $1", [a, key, JSON.stringify(value)]);
          try { await selectIndex(a, a); throw new Error("Selected incompatible revision"); }
          catch (error) { if (!(error instanceof Error) || !error.message.includes("incompatible")) throw error; }
        } finally {
          await pool.query("UPDATE index_revisions SET manifest = $2 WHERE revision = $1", [a, JSON.stringify(original.rows[0].manifest)]);
        }
      }
    } else {
      const b = find("fixture-b");
      if (phase === "switch") await selectIndex(b, a);
      if (phase === "rollback") await selectIndex(a, b);
      if (phase === "stale") {
        try { await selectIndex(b, null); throw new Error("Accepted stale pointer"); }
        catch (error) { if (!(error instanceof Error) || !error.message.includes("changed")) throw error; }
      }
    }
    await pool.end();
    return;
  }
  const names = (phase === "b" ? ["fixture-b-orbit", "fixture-b-river", "fixture-b-stone"] : ["fixture-orbit", "fixture-river", "fixture-stone"]);
  const vectors = [[1, 0], [0.8, 0.6], [0.6, 0.8]];
  const bytes = Buffer.from(JSON.stringify(names.map((name, i) => ({name, description: i === 0 ? "orbit utility" : "synthetic utility", keywords: ["fixture"], version: `${phase === "b" ? 2 : 1}.0.${i}`}))));
  const corpus = await fetchCorpus(bytes, "2026-01-01T00:00:00.000Z");
  corpus.source.identity = `fixture-${phase}`;
  const digest = phase === "b" ? "5cf9dd3e3a6f02c03bc6a1e5e7f0fe48ace4d1890ebee214c9ed4840735632cf" : "38d1499dd245601235033f4f7e37e0a4f6d0757d2471ae7b8aba0c3af787a9c8";
  if (corpus.source.sha256 !== digest) throw new Error("Unexpected fixture source digest");
  const data = corpus.packages.map((pkg, i) => ({ pkg, vector: [...vectors[i], ...Array(1534).fill(0)] }));
  if (phase === "failed") {
    try { await upsertPackages(data, corpus.source, () => { throw new Error("fixture interruption"); }); throw new Error("Expected interruption"); }
    catch (error) { if (!(error instanceof Error) || error.message !== "fixture interruption") throw error; }
    return;
  }
  const revision = await upsertPackages(data, corpus.source);
  const pool = new pg.default.Pool({ connectionString: process.env.DATABASE_CONNECTION_STRING });
  const check = await pool.query("SELECT state, manifest, (SELECT count(*)::int FROM index_packages WHERE revision = $1) AS count FROM index_revisions WHERE revision = $1", [revision]);
  const row = check.rows[0];
  if (row.state !== "ready" || row.count !== 3 || row.manifest.indexedCount !== 3 || row.manifest.source.sha256 !== digest || row.manifest.model !== "text-embedding-3-small" || row.manifest.dimensions !== 1536 || row.manifest.formatVersion !== 1) throw new Error("Unexpected fixture manifest or Postgres count");
  await pool.end();
  if (phase === "a") await selectIndex(revision, null);
  console.log("Fixture manifest:", corpus.source, revision);
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
