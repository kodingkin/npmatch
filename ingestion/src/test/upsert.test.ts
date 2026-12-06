import type { EmbeddedPackage } from "../embed";
const mockUpsert = jest.fn().mockResolvedValue(undefined);
const mockQuery = jest.fn().mockImplementation((sql: string) => Promise.resolve(sql.startsWith("SELECT count") ? {rows: [{count: 1}]} : {}));
const mockCount = jest.fn().mockResolvedValue({count: 1});
const mockEnd = jest.fn().mockResolvedValue(undefined);
jest.mock("@qdrant/js-client-rest", () => ({ QdrantClient: jest.fn().mockImplementation(() => ({getCollections: jest.fn().mockResolvedValue({collections: []}), createCollection: jest.fn(), upsert: mockUpsert, count: mockCount})) }));
jest.mock("pg", () => ({Pool: jest.fn().mockImplementation(() => ({query: mockQuery, end: mockEnd}))}));
import {upsertPackages} from "../upsert";
const embedded: EmbeddedPackage[] = [{pkg: {name: "react", description: "UI", keywords: [], version: "1"}, vector: Array(1536).fill(0.1)}];
const source = {identity: "fixture", sha256: "abc", observedAt: "2026-01-01T00:00:00Z", rawCount: 1, eligibleCount: 1, selectedCount: 1};
it("claims before writes and marks ready only after reconciling counts", async () => {
  await upsertPackages(embedded, source);
  const sql = mockQuery.mock.calls.map(c => c[0] as string);
  expect(sql.findIndex(x => x.startsWith("INSERT INTO index_revisions"))).toBeLessThan(sql.findIndex(x => x.includes("INSERT INTO index_packages")));
  expect(sql.some(x => x.includes("state = 'ready'"))).toBe(true);
});
it("marks failed when a store write fails", async () => {
  mockQuery.mockClear(); mockUpsert.mockRejectedValueOnce(new Error("write failed"));
  await expect(upsertPackages(embedded, source)).rejects.toThrow("write failed");
  expect(mockQuery.mock.calls.some(c => (c[0] as string).includes("state = 'failed'"))).toBe(true);
  expect(mockQuery.mock.calls.some(c => (c[0] as string).includes("state = 'ready'"))).toBe(false);
});
