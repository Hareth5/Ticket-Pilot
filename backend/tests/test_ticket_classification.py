from uuid import uuid4

import pytest

from app.services import ticket_classification


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_classification_uses_allowed_category_and_retries_invalid_output(monkeypatch):
    category_id = uuid4()
    categories = [{"id": category_id, "name": "Technical Support", "description": "Device problems"}]
    replies = iter([
        '{"category":"bad","priority":"medium"}',
        '{"category":"%s","priority":"high","sentiment":"negative",'
        '"summary":"Router has no power","confidence":0.81}' % category_id,
    ])
    prompts = []

    def fake_ollama(system_prompt, ticket_text):
        prompts.append((system_prompt, ticket_text))
        return next(replies)

    monkeypatch.setattr(ticket_classification, "_ask_ollama", fake_ollama)
    result = await ticket_classification.classify_ticket("Router issue", "The power light is off", categories)

    assert result.category == category_id
    assert result.priority.value == "high"
    assert len(prompts) == 2
    assert str(category_id) in prompts[0][0]
    assert "<ticket>" in prompts[0][1]


@pytest.mark.anyio
async def test_classification_rejects_category_outside_active_choices(monkeypatch):
    active_id = uuid4()
    other_id = uuid4()
    response = ('{"category":"%s","priority":"medium","sentiment":"neutral",'
                '"summary":"Account issue","confidence":0.90}' % other_id)

    monkeypatch.setattr(ticket_classification, "_ask_ollama", lambda *_: response)

    with pytest.raises(ValueError, match="unknown category"):
        await ticket_classification.classify_ticket(
            "Account issue", "Cannot sign in", [{"id": active_id, "name": "Accounts", "description": None}]
        )
