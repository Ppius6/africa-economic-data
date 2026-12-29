import { type ReactNode, useState } from "react";
import type { Result } from "./api";
import { Results } from "./Results";

export function Answer({ answer, notes, queries, tables }: Result) {
  return (
    <article className="answer">
      <FormattedText text={answer} />
      {notes.map((note) => <p key={note} className="caution"><strong>Note:</strong> {note}</p>)}
      <Results tables={tables} />
      {queries.length > 0 && <SqlBlock queries={queries} />}
    </article>
  );
}

/**
 * Shows the two kinds of formatting that the agent may use: bullets and **bold**. React adds
 * everything else as plain text, so nothing that the model writes can run in the page.
 */
export function FormattedText({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let bullets: ReactNode[] = [];
  const endList = () => {
    if (bullets.length > 0) blocks.push(<ul key={blocks.length}>{bullets}</ul>);
    bullets = [];
  };

  for (const line of text.split("\n").filter((line) => line.trim())) {
    const bullet = line.match(/^\s*[-*] (.*)/);
    if (bullet) {
      bullets.push(<li key={bullets.length}>{withBold(bullet[1])}</li>);
    } else {
      endList();
      blocks.push(<p key={blocks.length}>{withBold(line)}</p>);
    }
  }
  endList();
  return blocks;
}

function withBold(text: string): ReactNode[] {
  // The brackets make split() keep the bold parts, at the odd positions.
  return text.split(/\*\*(.+?)\*\*/).map((part, index) => (index % 2 ? <strong key={index}>{part}</strong> : part));
}

function SqlBlock({ queries }: { queries: string[] }) {
  const [copyLabel, setCopyLabel] = useState("Copy");

  async function copy() {
    const copied = await navigator.clipboard.writeText(queries.join(";\n\n")).then(() => true, () => false);
    setCopyLabel(copied ? "Copied" : "Could not copy");
    setTimeout(() => setCopyLabel("Copy"), 1500);
  }

  return (
    <details>
      <summary>
        SQL used <span>{queries.length === 1 ? "1 query" : `${queries.length} queries`}</span>
      </summary>
      <button type="button" className="copy" onClick={copy}>{copyLabel}</button>
      {queries.map((query, index) => <pre key={index}>{query}</pre>)}
    </details>
  );
}
