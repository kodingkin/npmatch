import { act, renderHook, waitFor } from "@testing-library/react";
import { TextDecoder, TextEncoder } from "node:util";
import { useSearch } from "@/hooks/useSearch";

Object.assign(globalThis, { TextDecoder, TextEncoder, fetch: jest.fn() });
const pkg = { name: "日本語", description: "d", version: "1", npm_url: "https://example.com" };
const cards = `event: packages\ndata: ${JSON.stringify([pkg])}\n\n`;
const done = "event: done\ndata: [DONE]\n\n";
function response(chunks: Uint8Array[]) {
  let index = 0;
  return { ok: true, body: { getReader: () => ({ read: async () => index < chunks.length ? { done: false, value: chunks[index++] } : { done: true }, cancel: jest.fn() }) } } as unknown as Response;
}
const encode = (s: string) => new TextEncoder().encode(s);

afterEach(() => jest.restoreAllMocks());

test.each([
  ["EOF before cards", "", 0],
  ["EOF after cards", cards, 1],
  ["error event", cards + "event: error\ndata: failed\n\n" + done, 1],
  ["malformed packages", "event: packages\ndata: {}\n\n", 0],
])("%s preserves cards and ends in error", async (_label, stream, count) => {
  jest.spyOn(globalThis, "fetch").mockResolvedValue(response([encode(stream)]));
  const { result } = renderHook(() => useSearch());
  await act(async () => { await result.current.search("query"); });
  expect(result.current.state.status).toBe("error");
  expect(result.current.state.packages).toHaveLength(count);
});

test("handles split UTF-8 and event delimiters with clean completion", async () => {
  const bytes = encode(cards + "data: hello\n\n" + done);
  const split = bytes.indexOf(0xe6) + 1;
  jest.spyOn(globalThis, "fetch").mockResolvedValue(response([bytes.slice(0, split), bytes.slice(split, bytes.length - 1), bytes.slice(-1)]));
  const { result } = renderHook(() => useSearch());
  await act(async () => { await result.current.search("query"); });
  expect(result.current.state).toMatchObject({ status: "done", packages: [pkg], llmText: "hello" });
});

test("ignores a superseded response and reset while waiting", async () => {
  let release!: (value: Response) => void;
  const first = new Promise<Response>((resolve) => { release = resolve; });
  jest.spyOn(globalThis, "fetch").mockReturnValueOnce(first).mockResolvedValueOnce(response([encode(done)]));
  const { result } = renderHook(() => useSearch());
  let pending!: Promise<void>;
  act(() => { pending = result.current.search("old"); });
  await act(async () => { await result.current.search("new"); });
  await act(async () => { release(response([encode(cards + done)])); await pending; });
  expect(result.current.state.status).toBe("empty");
  expect(result.current.state.packages).toHaveLength(0);
  act(() => result.current.reset());
  await waitFor(() => expect(result.current.state.status).toBe("idle"));
});
