import { embedPackages } from "./embed";
import { fetchCorpus } from "./fetch";
import { upsertPackages } from "./upsert";

async function main() {
  try {
    const { packages, source } = await fetchCorpus();
    
    const embedded = await embedPackages(packages);

    await upsertPackages(embedded, source);
    
    console.log("\n✅ Ingestion complete.");
    process.exit(0);
  } catch (err) {
    console.error("❌ Failed:", err);
    process.exit(1);
  }
}

main();