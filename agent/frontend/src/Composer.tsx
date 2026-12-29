import { type KeyboardEvent, useEffect, useLayoutEffect, useRef } from "react";
import { ArrowIcon, StopIcon } from "./icons";

interface ComposerProps {
  text: string;
  placeholder: string;
  isWorking: boolean;
  onChange: (text: string) => void;
  onSend: () => void;
  onStop: () => void;
}

/** The question box, with one button that sends the question or stops the answer. */
export function Composer({ text, placeholder, isWorking, onChange, onSend, onStop }: ComposerProps) {
  const input = useRef<HTMLTextAreaElement>(null);
  const canSend = !isWorking && text.trim() !== "";

  // The box grows with the text.
  useLayoutEffect(() => {
    const box = input.current!;
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight}px`;
  }, [text]);

  // This runs when the page opens, after every answer and after "New chat".
  useEffect(() => {
    if (!isWorking) input.current?.focus();
  }, [isWorking, placeholder]);

  function handleKey(event: KeyboardEvent) {
    // While someone composes a character, as in Japanese, Enter only confirms that character.
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    if (canSend) onSend();
  }

  return (
    <footer>
      <div id="composer">
        <label htmlFor="question" className="visually-hidden">Your question</label>
        <textarea
          id="question"
          ref={input}
          rows={1}
          maxLength={1000}
          value={text}
          placeholder={placeholder}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={handleKey}
        />
        {isWorking ? (
          <button id="send" type="button" className="stop" aria-label="Stop" onClick={onStop}><StopIcon /></button>
        ) : (
          <button id="send" type="button" aria-label="Send" disabled={!canSend} onClick={onSend}><ArrowIcon /></button>
        )}
      </div>
      <p>
        Data: <Link to="https://data.worldbank.org">World Bank</Link>{" "}
        (<Link to="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</Link>) and{" "}
        <Link to="https://comtradeplus.un.org">UN Comtrade</Link>. Independent project, not endorsed by either. AI
        writes the answers, so check important figures. Questions are sent to DeepSeek and kept here for 90 days to find
        mistakes, so please leave out personal information.
      </p>
    </footer>
  );
}

function Link({ to, children }: { to: string; children: string }) {
  return <a href={to} target="_blank" rel="noreferrer">{children}</a>;
}
