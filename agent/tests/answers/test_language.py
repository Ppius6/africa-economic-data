import json
from types import SimpleNamespace

import pytest
from openai import OpenAIError

from agent.answers.language import is_english, translate

NOTE = "Until 1992, Eritrea's trade is included in Ethiopia's figures."
QUESTION = "Quais foram as exportações da Etiópia em 1991?"
USAGE = SimpleNamespace(prompt_tokens=100, completion_tokens=10)


class FakeModel:
    def __init__(self, content):
        self.content, self.requests = content, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.requests.append(request)
        if isinstance(self.content, Exception):
            raise self.content
        message = SimpleNamespace(content=self.content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=USAGE)


@pytest.mark.parametrize("question, english", [
    ("What about Ghana?", True),
    ("How did Côte d'Ivoire's exports change?", True),
    ("Ghana?", False),
    ("O Quênia faz parte do COMESA (Common Market for Eastern and Southern Africa), e em 2023 exportou mais de "
     "US$ 7 bilhões para os países da região, sobretudo chá, flores e café.", False),
    ("Qual é o PIB do Quênia e do Gana?", False),
    ("Quelle était la population du Mali en 2022 ?", False),
    ("Muéstrame la población de Kenia", False),
    ("Wie hoch war die Inflation in Kenia?", False),
    ("Wat was de inflatie in Kenia?", False),
    ("Idadi ya watu nchini Kenya ni ngapi?", False),
    ("ما هو عدد سكان مصر؟", False),
])
def test_recognises_english(question, english):
    assert is_english(question) == english


def test_translates_into_the_language_of_the_question():
    model = FakeModel(json.dumps({"texts": ["Até 1992, a Eritreia está incluída."]}))

    texts, usage = translate([NOTE], ["Earlier?", QUESTION], model)

    assert texts == ["Até 1992, a Eritreia está incluída."]
    assert usage is USAGE
    assert QUESTION in model.requests[0]["messages"][1]["content"]


@pytest.mark.parametrize("texts, question", [([], QUESTION), ([NOTE], "What did Ethiopia export in 1991?")])
def test_does_not_call_the_model_without_a_need(texts, question):
    model = FakeModel("")

    assert translate(texts, [question], model) == (texts, None)
    assert model.requests == []


@pytest.mark.parametrize("content", [
    OpenAIError("down"),
    "not JSON",
    None,
    "[]",
    '{"other": []}',
    '{"texts": []}',
    '{"texts": [""]}',
    '{"texts": [5]}',
    '{"texts": ["Antes de 1993, a Eritreia está incluída."]}',  # Another year than the original.
])
def test_keeps_the_english_text_when_the_translation_is_not_usable(content):
    assert translate([NOTE], [QUESTION], FakeModel(content))[0] == [NOTE]
