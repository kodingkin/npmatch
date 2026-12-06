import { act, renderHook, waitFor } from "@testing-library/react";
import { TextDecoder, TextEncoder } from "node:util";
import { useSearch } from "@/hooks/useSearch";

Object.assign(globalThis, { TextDecoder, TextEncoder, fetch: jest.fn() });
const pkg = { name: "日本語", description: "d", version: "1", npm_url: "https://example.com" };
const cards = `event: packages\ndata: ${JSON.stringify([pkg])}\n\n`;
const done = "event: done\ndata: [DONE]\n\n";
function response(chunks: Uint8Array[]) {
  let index = 0;
  return { ok: true, body: { getReader: () => ({ read: async () => index < chunks.length ? { done: false, value: chunks[index++] } : { done: true }, cancel: jest.fn().mockResolvedValue(undefined) }) } } as unknown as Response;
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


test.each([
  ["partial done", cards + "event: done\ndata: [DONE]", 1],
  ["partial package", cards.slice(0, -1), 0],
  ["partial token", cards + "data: unfinished", 1],
])("discards %s at EOF", async (_label, stream, count) => {
  jest.spyOn(globalThis, "fetch").mockResolvedValue(response([encode(stream)]));
  const { result } = renderHook(() => useSearch());
  await act(async () => { await result.current.search("query"); });
  expect(result.current.state).toMatchObject({ status: "error", llmText: "" });
  expect(result.current.state.packages).toHaveLength(count);
});

test.each(["reset", "unmount"])("ignores an outstanding read after %s", async (action) => {
  let rejectRead!: (error: Error) => void;
  const pendingRead = new Promise<never>((_, reject) => { rejectRead = reject; });
  const read = jest.fn().mockReturnValue(pendingRead);
  jest.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, body: { getReader: () => ({ read }) } } as unknown as Response);
  const log = jest.spyOn(console, "error").mockImplementation(() => {});
  const { result, unmount } = renderHook(() => useSearch());
  let pending!: Promise<void>;
  await act(async () => { pending = result.current.search("query"); });
  expect(read).toHaveBeenCalled();
  if (action === "reset") act(() => result.current.reset());
  else unmount();
  await act(async () => { rejectRead(new Error("late failure")); await pending; });
  if (action === "reset") expect(result.current.state.status).toBe("idle");
  expect(log).not.toHaveBeenCalled();
});

test("reset discards late data from an outstanding read", async () => {
  let release!: (value: { done: boolean; value: Uint8Array }) => void;
  const pendingRead = new Promise<{ done: boolean; value: Uint8Array }>((resolve) => { release = resolve; });
  const read = jest.fn().mockReturnValue(pendingRead);
  jest.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, body: { getReader: () => ({ read }) } } as unknown as Response);
  const { result } = renderHook(() => useSearch());
  let pending!: Promise<void>;
  await act(async () => { pending = result.current.search("query"); });
  act(() => result.current.reset());
  await act(async () => { release({ done: false, value: encode(cards + done) }); await pending; });
  expect(result.current.state).toMatchObject({ status: "idle", packages: [] });
});

test("read failure preserves cards and terminates", async () => {
  const read = jest.fn().mockResolvedValueOnce({ done: false, value: encode(cards) }).mockRejectedValueOnce(new Error("interrupted"));
  jest.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, body: { getReader: () => ({ read }) } } as unknown as Response);
  jest.spyOn(console, "error").mockImplementation(() => {});
  const { result } = renderHook(() => useSearch());
  await act(async () => { await result.current.search("query"); });
  expect(result.current.state).toMatchObject({ status: "error", packages: [pkg] });
});


test.each(["fetch", "read before cards", "read after cards"])("active AbortError during %s ends the search", async (stage) => {
  const abortError = new DOMException("aborted", "AbortError");
  const fetchMock = jest.spyOn(globalThis, "fetch");
  if (stage === "fetch") fetchMock.mockRejectedValue(abortError);
  else {
    const read = jest.fn();
    if (stage === "read after cards") read.mockResolvedValueOnce({ done: false, value: encode(cards) });
    read.mockRejectedValueOnce(abortError);
    fetchMock.mockResolvedValue({ ok: true, body: { getReader: () => ({ read }) } } as unknown as Response);
  }
  jest.spyOn(console, "error").mockImplementation(() => {});
  const { result } = renderHook(() => useSearch());
  await act(async () => { await result.current.search("query"); });
  expect(result.current.state).toMatchObject({ status: "error", packages: stage === "read after cards" ? [pkg] : [] });
});

test.each(["reset", "supersede", "unmount"])("intentional %s cancellation ignores AbortError", async (action) => {
  jest.resetAllMocks();
  let signal!: AbortSignal;
  jest.spyOn(globalThis, "fetch").mockImplementationOnce((_url, options) => {
    signal = options!.signal as AbortSignal;
    return new Promise((_resolve, reject) => signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))));
  }).mockResolvedValueOnce(response([encode(done)]));
  const log = jest.spyOn(console, "error").mockImplementation(() => {});
  const { result, unmount } = renderHook(() => useSearch());
  let pending!: Promise<void>;
  act(() => { pending = result.current.search("old"); });
  if (action === "reset") act(() => result.current.reset());
  else if (action === "unmount") unmount();
  else await act(async () => { await result.current.search("new"); });
  await act(async () => { await pending; });
  expect(signal.aborted).toBe(true);
  if (action !== "unmount") expect(result.current.state.status).toBe(action === "reset" ? "idle" : "empty");
  expect(log).not.toHaveBeenCalled();
});
