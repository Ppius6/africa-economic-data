import { afterEach, expect, test, vi } from "vitest";
import { fetchAnswer, readEvents, type Turn } from "./api";

const RESULT = { type: "result", answer: "Côte d'Ivoire.", answered: true, queries: [], tables: [], notes: [], suggestions: [] };

/** A response body that arrives in pieces of the given number of bytes. */
function bodyOf(text: string, size = 1000) {
  const bytes = new TextEncoder().encode(text);
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (let start = 0; start < bytes.length; start += size) controller.enqueue(bytes.slice(start, start + size));
      controller.close();
    },
  });
}

function ask(response: Response, history: Turn[] = [], onStep = (_: string) => {}) {
  const fetch = vi.fn(async (_url: string, _options: RequestInit) => response);
  vi.stubGlobal("fetch", fetch);
  return { fetch, answer: fetchAnswer("How much?", history, new AbortController().signal, onStep) };
}

afterEach(() => vi.unstubAllGlobals());

// One byte at a time also splits the two bytes of "ô".
test.each([1, 7, 1000])("reads events that arrive in pieces of %i bytes", async (size) => {
  const step = { type: "step", text: "Reading" };
  const text = `data: ${JSON.stringify(step)}\n\n: keep-alive\n\ndata: ${JSON.stringify(RESULT)}\n\n`;

  expect(await Array.fromAsync(readEvents(bodyOf(text, size)))).toEqual([step, RESULT]);
});

test("reports the steps and returns the result", async () => {
  const steps: string[] = [];
  const text = `data: {"type": "step", "text": "Reading"}\n\ndata: ${JSON.stringify(RESULT)}\n\n`;

  expect(await ask(new Response(bodyOf(text)), [], (step) => steps.push(step)).answer).toEqual(RESULT);
  expect(steps).toEqual(["Reading"]);
});

test.each([
  ["an error event", new Response('data: {"type": "error", "text": "No database."}\n\n'), "No database."],
  ["a stream that ends early", new Response('data: {"type": "step", "text": "Reading"}\n\n'), "connection was lost"],
  ["a busy service", Response.json({ detail: "The assistant is busy." }, { status: 503 }), "The assistant is busy."],
  ["a refused request", Response.json({ detail: [{}] }, { status: 422 }), "Something went wrong"],
  ["an error page from a proxy", new Response("<html>", { status: 502 }), "Something went wrong"],
])("explains %s", async (_, response, message) => {
  await expect(ask(response).answer).rejects.toThrow(message);
});

test("sends only as many earlier turns as the service accepts", async () => {
  const history = Array.from({ length: 12 }, (_, index) => ({ question: `Q${index}`, answer: "", queries: [] }));

  const { fetch, answer } = ask(new Response(`data: ${JSON.stringify(RESULT)}\n\n`), history);
  await answer;

  const sent = JSON.parse(fetch.mock.calls[0][1].body as string).history;
  expect(sent).toHaveLength(10);
  expect(sent.at(-1).question).toBe("Q11");
});
