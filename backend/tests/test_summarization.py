from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.app import summarization


def make_completion(text):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
    )


def test_summarize_documents_reduces_batches_and_preserves_citations(monkeypatch):
    create_completion = Mock(
        side_effect=[
            make_completion("Notes from first batch [S1]."),
            make_completion("Notes from second batch [S11]."),
            make_completion("Executive summary [S1] [S11]."),
        ]
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=create_completion),
        )
    )
    monkeypatch.setattr(summarization, "create_azure_client", lambda: client)
    monkeypatch.setenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "test-deployment")
    sources = [
        {
            "source_id": f"S{index}",
            "filename": "report.txt",
            "page_number": None,
            "text": f"Excerpt {index}",
        }
        for index in range(1, 12)
    ]

    result = summarization.summarize_documents(sources)

    assert result == "Executive summary [S1] [S11]."
    assert create_completion.call_count == 3
    assert create_completion.call_args.kwargs["model"] == "test-deployment"
    assert "[S11] report.txt" in create_completion.call_args_list[1].kwargs["messages"][1]["content"]
    assert "Notes from first batch [S1]." in create_completion.call_args_list[2].kwargs["messages"][1]["content"]


def test_summarize_documents_rejects_too_many_chunks_without_calling_model(monkeypatch):
    monkeypatch.setattr(
        summarization,
        "create_azure_client",
        lambda: pytest.fail("The model should not be called for oversized input."),
    )
    sources = [
        {
            "source_id": f"S{index}",
            "filename": "report.txt",
            "page_number": None,
            "text": "Excerpt",
        }
        for index in range(summarization.MAX_SUMMARY_CHUNKS + 1)
    ]

    with pytest.raises(summarization.SummaryLimitError):
        summarization.summarize_documents(sources)
