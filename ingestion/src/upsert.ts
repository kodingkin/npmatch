import { QdrantClient } from "@qdrant/js-client-rest";
import pg from "pg";
import type { EmbeddedPackage } from "./embed";
import { config } from "./env";
import { randomUUID } from "crypto";
import { EMBEDDING_FORMAT_VERSION, VECTOR_DIM } from "./embed";

const BATCH_SIZE = 100;

const qdrant = new QdrantClient({
  url: config.qdrantUrl,
  apiKey: config.qdrantApiKey
});

const pool = new pg.Pool({
  connectionString: config.connectionString,
});

async function ensureQdrantCollection(collection: string): Promise<void> {
  const collections = await qdrant.getCollections();
  const exists = collections.collections.some((c) => c.name === collection);

  if (!exists) {
    await qdrant.createCollection(collection, {
      vectors: { size: VECTOR_DIM, distance: "Cosine" },
    });
    console.log(`Created Qdrant collection: ${collection}`);
  } else {
    const info = await qdrant.getCollection(collection);
    const vectors = info.config.params.vectors;
    if (!vectors || !("size" in vectors) || vectors.size !== VECTOR_DIM || vectors.distance !== "Cosine") throw new Error("Incompatible collection schema");
  }
}

async function upsertToQdrant(batch: EmbeddedPackage[], collection: string): Promise<void> {
  const points = batch.map(({ pkg, vector }) => ({
    id: stringToUuid(pkg.name),
    vector,
    payload: { name: pkg.name },
  }));

  await qdrant.upsert(collection, { points, wait: true });
}

async function ensurePgTable(): Promise<void> {
  // await pool.query(`DROP TABLE IF EXISTS packages`);

  await pool.query(`
    CREATE TABLE IF NOT EXISTS packages (
      name TEXT PRIMARY KEY,
      description TEXT,
      keywords TEXT,
      version TEXT,

      search_vector tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(name, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(description, '')), 'B') ||
        setweight(to_tsvector('english', coalesce(keywords, '')), 'C')
      ) STORED
    )
  `);

  await pool.query(`
    CREATE INDEX IF NOT EXISTS idx_packages_search_vector
    ON packages USING GIN(search_vector)
  `);

  await pool.query(`
    CREATE TABLE IF NOT EXISTS page_views (
      id BIGSERIAL PRIMARY KEY,
      visited_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      ip_hash TEXT,
      user_agent TEXT,
      referrer TEXT
    )
  `);

  await pool.query(`
    CREATE INDEX IF NOT EXISTS idx_page_views_visited_at
    ON page_views (visited_at DESC)
  `);

  await pool.query(`
    CREATE TABLE IF NOT EXISTS search_events (
      id BIGSERIAL PRIMARY KEY,
      searched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      query TEXT NOT NULL,
      framework TEXT,
      priorities TEXT,
      result_count INTEGER,
      ip_hash TEXT,
      user_agent TEXT
    )
  `);

  await pool.query(`
    CREATE INDEX IF NOT EXISTS idx_search_events_searched_at
    ON search_events (searched_at DESC)
  `);

  console.log("Postgres table ready");
}

async function upsertToPg(batch: EmbeddedPackage[], revision: string): Promise<void> {
  const values = batch.map(({ pkg }) => [
    pkg.name,
    pkg.description,
    pkg.keywords.join(", "),
    pkg.version,
  ]);

  await pool.query(`
    INSERT INTO index_packages (revision, name, description, keywords, version)
    SELECT $5, * FROM unnest(
      $1::text[], $2::text[], $3::text[], $4::text[]
    )
    ON CONFLICT (revision, name) DO UPDATE SET
      description = EXCLUDED.description,
      keywords    = EXCLUDED.keywords,
      version     = EXCLUDED.version
  `, [
    values.map((v) => v[0]),
    values.map((v) => v[1]),
    values.map((v) => v[2]),
    values.map((v) => v[3]),
    revision,
  ]);
}

function stringToUuid(str: string): string {
  const hash = Array.from(str).reduce((acc, c) => {
    const h = (acc << 5) - acc + c.charCodeAt(0);
    return h & h;
  }, 0);
  const hex = Math.abs(hash).toString(16).padStart(8, "0");
  return `${hex}-0000-0000-0000-${"0".repeat(12)}`;
}

export interface SourceInfo {
  identity: string; sha256: string; observedAt: string;
  rawCount: number; eligibleCount: number; selectedCount: number;
}

export async function ensureIndexSchema(): Promise<void> {
  await pool.query(`CREATE TABLE IF NOT EXISTS index_revisions (
    revision UUID PRIMARY KEY, collection TEXT NOT NULL UNIQUE, state TEXT NOT NULL,
    manifest JSONB NOT NULL
  )`);
  await pool.query(`CREATE TABLE IF NOT EXISTS active_index (
    singleton BOOLEAN PRIMARY KEY DEFAULT true CHECK (singleton), revision UUID REFERENCES index_revisions(revision)
  )`);
  await pool.query(`INSERT INTO active_index(singleton, revision) VALUES(true, NULL) ON CONFLICT DO NOTHING`);
  await pool.query(`CREATE TABLE IF NOT EXISTS index_packages (
    revision UUID NOT NULL REFERENCES index_revisions(revision), name TEXT NOT NULL,
    description TEXT, keywords TEXT, version TEXT,
    search_vector tsvector GENERATED ALWAYS AS (
      setweight(to_tsvector('english', coalesce(name, '')), 'A') ||
      setweight(to_tsvector('english', coalesce(description, '')), 'B') ||
      setweight(to_tsvector('english', coalesce(keywords, '')), 'C')
    ) STORED, PRIMARY KEY(revision, name)
  )`);
  await pool.query(`CREATE INDEX IF NOT EXISTS idx_index_packages_search ON index_packages USING GIN(search_vector)`);
}

export async function upsertPackages(embedded: EmbeddedPackage[], source: SourceInfo, afterVectorWrite?: () => void): Promise<string> {
  if (embedded.length !== source.selectedCount || embedded.some(({vector}) => vector.length !== VECTOR_DIM || vector.some(v => !Number.isFinite(v)))) throw new Error("Invalid vectors or selected count");
  const revision = randomUUID();
  const collection = `npmatch_${revision.replace(/-/g, "")}`;
  const manifest = { schemaVersion: 1, revision, collection, source, model: config.openaiEmbeddingModel, dimensions: VECTOR_DIM, formatVersion: EMBEDDING_FORMAT_VERSION, indexedCount: 0 };
  await ensureIndexSchema();
  await pool.query("INSERT INTO index_revisions(revision, collection, state, manifest) VALUES($1, $2, 'building', $3)", [revision, collection, JSON.stringify(manifest)]);
  try {
    await ensureQdrantCollection(collection);
    await ensurePgTable();
    for (let i = 0; i < embedded.length; i += BATCH_SIZE) {
      const batch = embedded.slice(i, i + BATCH_SIZE);
      await upsertToQdrant(batch, collection);
      afterVectorWrite?.();
      await upsertToPg(batch, revision);
    }
    const pgCount = await pool.query("SELECT count(*)::int AS count FROM index_packages WHERE revision = $1", [revision]);
    const qCount = await qdrant.count(collection, { exact: true });
    if (pgCount.rows[0].count !== embedded.length || qCount.count !== embedded.length) throw new Error("Index count reconciliation failed");
    manifest.indexedCount = embedded.length;
    await pool.query("UPDATE index_revisions SET state = 'ready', manifest = $2 WHERE revision = $1 AND state = 'building'", [revision, JSON.stringify(manifest)]);
    console.log(`Ready index revision: ${revision}`);
    return revision;
  } catch (error) {
    await pool.query("UPDATE index_revisions SET state = 'failed' WHERE revision = $1 AND state = 'building'", [revision]);
    throw error;
  } finally { await pool.end(); }
}
