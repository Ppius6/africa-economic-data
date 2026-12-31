const EXAMPLES = [
  {
    topic: "Trade",
    questions: [
      "Which country bought the most from Nigeria in 2023?",
      "How much did trade between African countries grow from 2010 to 2023?",
    ],
  },
  {
    topic: "Products",
    questions: [
      "What did Kenya export most in 2023?",
      "Which African countries exported the most coffee and tea in 2023?",
    ],
  },
  {
    topic: "Economy",
    questions: [
      "Which African country had the highest GDP per person in 2023?",
      "How has inflation in Egypt changed since 2015?",
    ],
  },
  {
    topic: "People",
    questions: [
      "Which African country has the highest life expectancy?",
      "How much has Ethiopia's population grown since 2000?",
    ],
  },
  {
    topic: "Visas",
    questions: [
      "Which African countries are the most open to African visitors?",
      "How has Kenya's visa openness changed since 2016?",
    ],
  },
];

/** What a visitor sees before the first question. */
export function Welcome({ onAsk }: { onAsk: (question: string) => void }) {
  return (
    <section id="welcome">
      <h1>What do you want to know about Africa's economies?</h1>
      <p>Ask in your own words. Every figure comes from the World Bank, UN trade data or the Africa Visa Openness Index.</p>
      <div id="starters">
        {EXAMPLES.map(({ topic, questions }) => (
          <div key={topic}>
            <h2>{topic}</h2>
            {questions.map((question) => (
              <button key={question} type="button" onClick={() => onAsk(question)}>{question}</button>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}
