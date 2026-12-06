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
  if (["switch", "rollback", "stale", "reject-failed"].includes(phase)) {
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
  const names = ["fixture-orbit", "fixture-river", "fixture-stone"];
  const vectors = [[1, 0], [0.8, 0.6], [0.6, 0.8]];
  const bytes = Buffer.from(JSON.stringify(names.map((name, i) => ({name, description: i === 0 ? "orbit utility" : "synthetic utility", keywords: ["fixture"], version: `${phase === "b" ? 2 : 1}.0.${i}`}))));
  const corpus = await fetchCorpus(bytes, "2026-01-01T00:00:00.000Z");
  corpus.source.identity = `fixture-${phase}`;
  const digest = phase === "b" ? "2dd17fe2d48df77707359e3537a09ddfd767a406f55dbd8d7f3e9604202b36a6" : "38d1499dd245601235033f4f7e37e0a4f6d0757d2471ae7b8aba0c3af787a9c8";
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
