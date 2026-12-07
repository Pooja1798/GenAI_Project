from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.app import fact_extraction


def create_client_with_json_response(response):
    create_completion = Mock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=response))]
        )
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=create_completion),
        )
    )
    return client, create_completion


def test_extract_facts_returns_required_categories_and_source_labels(monkeypatch):
    response = (
        '{"parties":[{"item":"Northstar Ltd","details":"Buyer","source_ids":["S1"]}],'
        '"dates":[{"item":"2025-01-05","details":"Effective date","source_ids":["S1"]}],'
        '"claims":[],"obligations":[],"issues":[],"action_items":[]}'
    )
    client, create_completion = create_client_with_json_response(response)
    monkeypatch.setattr(fact_extraction, "create_azure_client", lambda: client)
    monkeypatch.setenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "test-deployment")

    facts = fact_extraction.extract_facts(
        [
            {
                "source_id": "S1",
                "filename": "agreement.txt",
                "page_number": None,
                "text": "Northstar Ltd is the buyer. Effective 2025-01-05.",
            }
        ]
    )

    assert facts["parties"][0]["item"] == "Northstar Ltd"
    assert facts["dates"][0]["source_ids"] == ["S1"]
    assert all(category in facts for category in fact_extraction.FACT_FIELDS)
    assert create_completion.call_args.kwargs["response_format"] == {"type": "json_object"}
    assert create_completion.call_args.kwargs["temperature"] == 0


def test_extract_facts_rejects_unknown_source_labels(monkeypatch):
    response = (
        '{"parties":[{"item":"Northstar Ltd","details":"Buyer","source_ids":["S99"]}],'
        '"dates":[],"claims":[],"obligations":[],"issues":[],"action_items":[]}'
    )
    client, _ = create_client_with_json_response(response)
    monkeypatch.setattr(fact_extraction, "create_azure_client", lambda: client)

    with pytest.raises(fact_extraction.FactExtractionError, match="unknown source"):
        fact_extraction.extract_facts(
            [
                {
                    "source_id": "S1",
                    "filename": "agreement.txt",
                    "page_number": None,
                    "text": "Northstar Ltd is the buyer.",
                }
            ]
        )
