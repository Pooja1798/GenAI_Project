from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.app import answering


def test_generate_answer_uses_configured_deployment_and_source_context(monkeypatch):
    create_completion = Mock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Revenue increased. [S1]"))]
        )
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=create_completion),
        )
    )
    create_client = Mock(return_value=client)
    monkeypatch.setattr(answering, "AzureOpenAI", create_client)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "test-deployment")

    answer = answering.generate_answer(
        "What happened to revenue?",
        [
            {
                "source_id": "S1",
                "filename": "report.pdf",
                "page_number": 2,
                "text": "Revenue increased by 12%.",
            }
        ],
    )

    assert answer == "Revenue increased. [S1]"
    assert create_client.call_args.kwargs["api_version"] == "2024-10-21"
    assert create_completion.call_args.kwargs["model"] == "test-deployment"
    assert "[S1] report.pdf, page 2" in create_completion.call_args.kwargs["messages"][1]["content"]


def test_generate_answer_requires_azure_credentials(monkeypatch):
    monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)

    with pytest.raises(answering.AnswerConfigurationError):
        answering.generate_answer("Question", [])
