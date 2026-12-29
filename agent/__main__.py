"""Asks the agent one question from the terminal.

Usage:
    python -m agent "What did Kenya export most in 2023?"
"""
import sys

from agent.agent import answer_question, connect_to_model
from agent.data.database import connect
from agent.data.schema import describe_schema

if len(sys.argv) != 2:
    sys.exit('usage: python -m agent "your question"')

database = connect()
answer = answer_question(sys.argv[1], connect_to_model(), database, describe_schema(database))

print(answer.text)
for number, query in enumerate(answer.queries, start=1):
    print(f"\n--- query {number}\n{query}")
print(f"\n--- tokens: {answer.input_tokens} in ({answer.cached_tokens} cached), {answer.output_tokens} out")