import pg from "pg";
import { config } from "./env";

export async function selectIndex(revision: string, expected: string | null): Promise<void> {
  const pool = new pg.Pool({ connectionString: config.connectionString });
  const client = await pool.connect();
  try {
    await client.query("BEGIN");
    const pointer = await client.query("SELECT revision FROM active_index WHERE singleton = true FOR UPDATE");
    if (pointer.rows.length !== 1 || pointer.rows[0].revision !== expected) throw new Error("Active revision changed; inspect it and retry with the current expected revision");
    const candidate = await client.query("SELECT revision FROM index_revisions WHERE revision = $1 AND state = 'ready' AND manifest->'schemaVersion' = '1'::jsonb AND manifest->>'model' = 'text-embedding-3-small' AND manifest->'dimensions' = '1536'::jsonb AND manifest->'formatVersion' = '1'::jsonb AND manifest->>'revision' = revision::text AND manifest->>'collection' = collection", [revision]);
    if (!candidate.rowCount) throw new Error("Candidate revision is missing, not ready or incompatible");
    await client.query("UPDATE active_index SET revision = $1 WHERE singleton = true", [revision]);
    await client.query("COMMIT");
  } catch (error) {
    await client.query("ROLLBACK");
    throw error;
  } finally { client.release(); await pool.end(); }
}
if (require.main === module) {
  const [revision, expected] = process.argv.slice(2);
  if (!revision || !expected) throw new Error("Usage: tsx src/select-index.ts REVISION EXPECTED_REVISION|none");
  selectIndex(revision, expected === "none" ? null : expected).catch((error) => { console.error(error); process.exitCode = 1; });
}
