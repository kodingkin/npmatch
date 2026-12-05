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
  const names = ["fixture-orbit", "fixture-river", "fixture-stone"];
  const vectors = [[1, 0], [0.8, 0.6], [0.6, 0.8]];
  await upsertPackages(names.map((name, i) => ({
    pkg: { name, description: i === 0 ? "orbit utility" : "synthetic utility", keywords: ["fixture"], version: `1.0.${i}` },
    vector: [...vectors[i], ...Array(1534).fill(0)],
  })));
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
