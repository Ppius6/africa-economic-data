import { Fragment, useEffect, useRef, useState } from "react";
import { Answer } from "./Answer";
import { fetchAnswer, type Result } from "./api";
import { Composer } from "./Composer";
import { Header } from "./Header";
import { Suggestions } from "./Suggestions";
import { Welcome } from "./Welcome";

type Outcome =
  | { kind: "working"; step: string }
  | { kind: "answer"; result: Result }
  | { kind: "note"; text: string }; // Why there is no answer.

interface Exchange {
  id: number;
  question: string;
  outcome: Outcome;
}

// A link such as /?q=Inflation+in+Ghana fills in the question. Sending it costs money, so the
// visitor does that.
const questionFromLink = new URLSearchParams(location.search).get("q") ?? "";
if (questionFromLink) history.replaceState(null, "", location.pathname);

/** The whole page. It keeps the conversation in memory, so a reload starts a new one. */
export function App() {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [text, setText] = useState(questionFromLink);
  const request = useRef<AbortController>(null);
  const lastQuestion = useRef<HTMLParagraphElement>(null);
  const isWorking = exchanges.at(-1)?.outcome.kind === "working";

  useEffect(() => {
    // The last question goes to the top, so that a long answer shows its beginning.
    lastQuestion.current?.scrollIntoView();
  }, [exchanges]);

  async function ask(question: string) {
    const controller = new AbortController();
    request.current = controller;
    const id = Date.now();
    // After "New chat" the exchange is gone, and a late outcome then changes nothing.
    const setOutcome = (outcome: Outcome) =>
      setExchanges((all) => all.map((exchange) => (exchange.id === id ? { ...exchange, outcome } : exchange)));

    setText("");
    setExchanges([...exchanges, { id, question, outcome: { kind: "working", step: "Sending your question" } }]);
    try {
      const result = await fetchAnswer(question, earlierTurns(exchanges), controller.signal, (step) =>
        setOutcome({ kind: "working", step }),
      );
      setOutcome({ kind: "answer", result });
    } catch (error) {
      const reason = controller.signal.aborted ? "Stopped. Ask again whenever you like." : (error as Error).message;
      setOutcome({ kind: "note", text: reason });
    }
  }

  function startNewChat() {
    request.current?.abort();
    setExchanges([]);
    setText("");
  }

  return (
    <>
      <Header hasConversation={exchanges.length > 0} onNewChat={startNewChat} />
      <main>
        {exchanges.length === 0 && <Welcome onAsk={ask} />}
        <div id="thread" aria-live="polite">
          {exchanges.map(({ id, question, outcome }, index) => (
            <Fragment key={id}>
              <p className="question" ref={index === exchanges.length - 1 ? lastQuestion : null}>{question}</p>
              {outcome.kind === "working" && <p className="progress">{outcome.step}</p>}
              {outcome.kind === "answer" && <Answer {...outcome.result} />}
              {outcome.kind === "answer" && index === exchanges.length - 1 && (
                <Suggestions questions={outcome.result.suggestions} onAsk={ask} />
              )}
              {outcome.kind === "note" && <p className="note">{outcome.text}</p>}
            </Fragment>
          ))}
        </div>
      </main>
      <Composer
        text={text}
        placeholder={exchanges.length > 0 ? "Ask a follow-up" : "Ask about any African country"}
        isWorking={isWorking}
        onChange={setText}
        onSend={() => ask(text.trim())}
        onStop={() => request.current?.abort()}
      />
    </>
  );
}

function earlierTurns(exchanges: Exchange[]) {
  return exchanges.flatMap(({ question, outcome }) =>
    outcome.kind === "answer" ? [{ question, answer: outcome.result.answer, queries: outcome.result.queries }] : [],
  );
}
