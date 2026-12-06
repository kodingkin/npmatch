import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TextDecoder, TextEncoder } from "node:util";
import Home from "@/app/page";

jest.mock("@/components/LlmPanel", () => ({ LlmPanel: () => null }));

Object.assign(globalThis, { TextDecoder, TextEncoder, fetch: jest.fn() });
window.matchMedia = jest.fn().mockReturnValue({ matches: true, addEventListener: jest.fn(), removeEventListener: jest.fn() });
HTMLElement.prototype.scrollIntoView = jest.fn();

test("shows retained results and retries original input after editing", async () => {
  const encoder = new TextEncoder();
  const event = 'event: packages\ndata: [{"name":"sample","description":"test","version":"1","npm_url":"https://example.com"}]\n\n';
  const fetchMock = jest.spyOn(globalThis, "fetch").mockImplementation(async () => {
    let sent = false;
    return { ok: true, body: { getReader: () => ({ read: async () => sent ? { done: true } : (sent = true, { done: false, value: encoder.encode(event) }), cancel: jest.fn() }) } } as unknown as Response;
  });
  const user = userEvent.setup();
  render(<Home />);
  const input = screen.getByRole("textbox");
  await user.type(input, "original{Enter}");
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.getByText("sample")).toBeInTheDocument();
  expect(screen.getAllByRole("alert")).toHaveLength(1);
  expect(input).toBeEnabled();
  await user.clear(input);
  await user.type(input, "edited");
  await user.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  expect(screen.getByRole("heading", { name: "Tell us what you need" })).toHaveFocus();
  expect(JSON.parse(fetchMock.mock.calls[1][1]?.body as string)).toEqual({ query: "original" });
});

test("does not submit Enter during IME composition", async () => {
  jest.restoreAllMocks();
  jest.clearAllMocks();
  const fetchMock = jest.spyOn(globalThis, "fetch");
  render(<Home />);
  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: "日本語" } });
  fireEvent.keyDown(input, { key: "Enter", isComposing: true, keyCode: 229 });
  expect(fetchMock).not.toHaveBeenCalled();
});
