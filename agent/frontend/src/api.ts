// Talks to the Python service. The types match the models in agent/web/server.py.

import type { Cell } from "./columns";

const MAX_EARLIER_TURNS = 10; // The service refuses more.
const CONNECTION_LOST = "The connection was lost. Please try again.";
const FAILED = "Something went wrong. Please try again.";

export interface ResultTable {
  columns: string[];
  rows: Cell[][];
  truncated: boolean;
  incomplete_from: number | null;
}

export interface Result {
  answer: string;
  answered: boolean;
  queries: string[]; // Not shown. They go back with the next question, as part of the Turn.
  tables: ResultTable[];
  notes: string[];
  suggestions: string[];
}

/** An earlier question and its answer, sent along so that the agent understands a follow-up. */
export interface Turn {
  question: string;
  answer: string;
  queries: string[];
}

type StreamEvent =
  | { type: "step"; text: string }
  | { type: "error"; text: string }
  | ({ type: "result" } & Result);

/** Sends the question, reports each step, and returns the result. */
export async function fetchAnswer(
  question: string,
  history: Turn[],
  signal: AbortSignal,
  onStep: (step: string) => void,
): Promise<Result> {
  const response = await fetch("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, history: history.slice(-MAX_EARLIER_TURNS) }),
    signal,
  }).catch(() => {
    throw new Error(CONNECTION_LOST);
  });

  if (!response.ok || !response.body) {
    const { detail } = await response.json().catch(() => ({}));
    throw new Error(typeof detail === "string" ? detail : FAILED);
  }

  for await (const event of readEvents(response.body)) {
    if (event.type === "step") onStep(event.text);
    if (event.type === "error") throw new Error(event.text);
    if (event.type === "result") return event;
  }
  throw new Error(CONNECTION_LOST);
}

/** Reads events of the form "data: {...}", each followed by an empty line. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<StreamEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let text = "";
  while (true) {
    const chunk = await reader.read().catch(() => null); // Null means that the connection broke.
    if (!chunk || chunk.done) return;
    // One chunk may hold part of an event or several events, so the last piece waits for the rest.
    const pieces = (text + decoder.decode(chunk.value, { stream: true })).split("\n\n");
    text = pieces.pop() ?? "";
    for (const piece of pieces) {
      if (piece.startsWith("data: ")) yield JSON.parse(piece.slice("data: ".length));
    }
  }
}
