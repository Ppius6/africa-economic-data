interface SuggestionsProps {
  questions: string[];
  onAsk: (question: string) => void;
}

/** Questions to ask next, below the latest answer. */
export function Suggestions({ questions, onAsk }: SuggestionsProps) {
  if (questions.length === 0) return null;
  return (
    <div className="suggestions" role="group" aria-label="Suggested questions">
      {questions.map((question) => (
        <button key={question} type="button" onClick={() => onAsk(question)}>{question}</button>
      ))}
    </div>
  );
}
