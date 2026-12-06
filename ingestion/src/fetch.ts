import https from "https";
import { createHash } from "crypto";

import { config } from "./env";

export interface NpmPackage {
  name: string;
  description: string;
  keywords: string[];
  version: string;
}

const RAW_JSON_URL = config.rawJsonUrl;
const LIMIT = config.maxPackages;

function fetchJson(url: string): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    https.get(url, (res) => {
      if (res.statusCode === 301 || res.statusCode === 302) {
        return fetchJson(res.headers.location!).then(resolve).catch(reject);
      }
      if (res.statusCode !== 200) {
        return reject(new Error(`HTTP ${res.statusCode}`));
      }

      const chunks: Buffer[] = [];
      res.on("data", (chunk) => chunks.push(chunk));
      res.on("end", () => {
        try {
          resolve(Buffer.concat(chunks));
        } catch (e) {
          reject(e);
        }
      });
      res.on("error", reject);
    });
  });
}

export async function fetchCorpus(bytes?: Buffer, observedAt = new Date().toISOString()) {
  console.log("Fetching npm-rank JSON...");

  const source = bytes ?? await fetchJson(RAW_JSON_URL);
  const raw = JSON.parse(source.toString());
  if (!Array.isArray(raw)) throw new Error("Source must be a JSON array");

  const seen = new Set<string>();

  const eligible = raw
    .filter((pkg: any) => {
      if (!pkg.name || !pkg.description?.trim()) return false;
      if (seen.has(pkg.name)) return false;
      seen.add(pkg.name);
      return true;
    });
  const packages = eligible
    .slice(0, LIMIT)
    .map((pkg: any): NpmPackage => ({
      name: pkg.name,
      description: pkg.description,
      keywords: Array.isArray(pkg.keywords) ? pkg.keywords : [],
      version: pkg.version ?? "unknown",
    }));

  console.log(`Fetched ${packages.length} packages`);
  return { packages, source: { identity: RAW_JSON_URL, sha256: createHash("sha256").update(source).digest("hex"), observedAt, rawCount: raw.length, eligibleCount: eligible.length, selectedCount: packages.length } };
}

export async function fetchPackages(): Promise<NpmPackage[]> {
  return (await fetchCorpus()).packages;
}