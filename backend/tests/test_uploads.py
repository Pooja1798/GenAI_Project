import logging
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from backend.app.answering import AnswerConfigurationError
from backend.app.documents import chunk_pages
from backend.app.main import create_app


def create_pdf(text: str | None = None) -> bytes:
    output = BytesIO()
    pdf = canvas.Canvas(output)
    if text:
        pdf.drawString(72, 720, text)
    pdf.save()
    return output.getvalue()


def create_text_docx(text: str) -> bytes:
    output = BytesIO()
    document_xml = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'
        f"{escape(text)}"
        "</w:t></w:r></w:p></w:body></w:document>"
    )
    with ZipFile(output, "w", ZIP_DEFLATED) as document:
        document.writestr("[Content_Types].xml", "<Types/>")
        document.writestr("word/document.xml", document_xml)
    return output.getvalue()


def test_chunk_pages_splits_long_text_and_preserves_page_reference():
    text = " ".join(f"term{index}" for index in range(500))

    chunks = chunk_pages([(3, text)])

    assert len(chunks) > 1
    assert all(len(chunk.text) <= 1200 for chunk in chunks)
    assert all(chunk.page_number == 3 for chunk in chunks)
    assert "term0" in chunks[0].text
    assert "term499" in chunks[-1].text


def test_upload_list_and_delete_document(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        response = client.post(
            "/api/documents",
            headers=headers,
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )

        assert response.status_code == 201
        document = response.json()
        assert document["filename"] == "notes.txt"
        assert document["status"] == "ready"
        assert len(client.get("/api/documents", headers=headers).json()["documents"]) == 1

        search = client.post(
            "/api/search",
            headers=headers,
            json={"question": "hello"},
        )
        assert search.status_code == 200
        assert search.json()["results"][0]["filename"] == "notes.txt"
        assert search.json()["results"][0]["text"] == "hello"

        deleted = client.delete(f"/api/documents/{document['id']}", headers=headers)
        assert deleted.status_code == 204
        assert client.get("/api/documents", headers=headers).json()["documents"] == []
        assert client.post(
            "/api/search", headers=headers, json={"question": "hello"}
        ).json()["results"] == []


def test_accepts_docx_and_rejects_mismatched_content(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        accepted = client.post(
            "/api/documents",
            headers=headers,
            files={
                "file": (
                    "report.docx",
                    create_text_docx("Report contains readable text"),
                    "application/octet-stream",
                )
            },
        )
        rejected = client.post(
            "/api/documents",
            headers=headers,
            files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
        )

        assert accepted.status_code == 201
        assert rejected.status_code == 415


def test_rejects_docx_with_forbidden_xml_entities(tmp_path):
    output = BytesIO()
    malicious_xml = (
        '<!DOCTYPE w:document [<!ENTITY payload "blocked">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>&payload;</w:t>'
        "</w:r></w:p></w:body></w:document>"
    )
    with ZipFile(output, "w", ZIP_DEFLATED) as document:
        document.writestr("[Content_Types].xml", "<Types/>")
        document.writestr("word/document.xml", malicious_xml)

    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        response = client.post(
            "/api/documents",
            headers=headers,
            files={"file": ("untrusted.docx", output.getvalue(), "application/octet-stream")},
        )

        assert response.status_code == 422
        assert response.json()["detail"] == "The document could not be read."
        assert client.get("/api/documents", headers=headers).json()["documents"] == []


def test_extracts_docx_and_indexes_pdf_with_page_citations(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        docx_upload = client.post(
            "/api/documents",
            headers=headers,
            files={
                "file": (
                    "report.docx",
                    create_text_docx("Quarterly revenue increased"),
                    "application/octet-stream",
                )
            },
        )
        pdf_upload = client.post(
            "/api/documents",
            headers=headers,
            files={
                "file": (
                    "plan.pdf",
                    create_pdf("Project launch is scheduled for June"),
                    "application/pdf",
                )
            },
        )

        assert docx_upload.status_code == 201
        assert pdf_upload.status_code == 201

        docx_search = client.post(
            "/api/search",
            headers=headers,
            json={"question": "revenue"},
        ).json()["results"]
        pdf_search = client.post(
            "/api/search",
            headers=headers,
            json={"question": "launch"},
        ).json()["results"]
        assert docx_search[0]["text"] == "Quarterly revenue increased"
        assert pdf_search[0]["filename"] == "plan.pdf"
        assert pdf_search[0]["page_number"] == 1


def test_rejects_documents_without_extractable_text(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        response = client.post(
            "/api/documents",
            headers=headers,
            files={"file": ("scanned.pdf", create_pdf(), "application/pdf")},
        )

        assert response.status_code == 422
        assert "Scanned PDFs require OCR" in response.json()["detail"]
        assert client.get("/api/documents", headers=headers).json()["documents"] == []


def test_session_cannot_access_another_sessions_documents(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        first_session = client.post("/api/sessions").json()["session_id"]
        second_session = client.post("/api/sessions").json()["session_id"]
        uploaded = client.post(
            "/api/documents",
            headers={"X-Session-ID": first_session},
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )

        response = client.delete(
            f"/api/documents/{uploaded.json()['id']}",
            headers={"X-Session-ID": second_session},
        )
        assert response.status_code == 404
        assert len(
            client.get(
                "/api/documents", headers={"X-Session-ID": first_session}
            ).json()["documents"]
        ) == 1
        search = client.post(
            "/api/search",
            headers={"X-Session-ID": second_session},
            json={"question": "hello"},
        )
        assert search.status_code == 200
        assert search.json()["results"] == []


def test_sql_like_filename_and_search_input_are_treated_as_data(tmp_path):
    injected_filename = "report'); DROP TABLE documents;--.txt"
    injected_question = "' OR 1=1; DROP TABLE documents;--"
    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        uploaded = client.post(
            "/api/documents",
            headers=headers,
            files={"file": (injected_filename, b"ordinary document text", "text/plain")},
        )
        search = client.post(
            "/api/search",
            headers=headers,
            json={"question": injected_question},
        )
        documents = client.get("/api/documents", headers=headers)

    assert uploaded.status_code == 201
    assert search.status_code == 200
    assert search.json()["results"] == []
    assert documents.status_code == 200
    assert documents.json()["documents"][0]["filename"] == injected_filename


def test_rejects_upload_without_a_session(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post(
            "/api/documents",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )

        assert response.status_code == 401


def test_ask_returns_generated_answer_with_session_sources(tmp_path, monkeypatch):
    def fake_generate_answer(question, sources):
        assert question == "revenue"
        assert sources[0]["filename"] == "report.txt"
        return "Revenue increased. [S1]"

    monkeypatch.setattr("backend.app.main.generate_answer", fake_generate_answer)

    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        uploaded = client.post(
            "/api/documents",
            headers=headers,
            files={
                "file": (
                    "report.txt",
                    b"Quarterly revenue increased by 12 percent.",
                    "text/plain",
                )
            },
        )
        response = client.post(
            "/api/ask",
            headers=headers,
            json={"question": "revenue"},
        )

    assert uploaded.status_code == 201
    assert response.status_code == 200
    assert response.json()["answer"] == "Revenue increased. [S1]"
    assert response.json()["sources"][0]["source_id"] == "S1"
    assert response.json()["sources"][0]["filename"] == "report.txt"


def test_ask_without_matching_chunks_does_not_call_model(tmp_path, monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("The model should not be called without retrieved context.")

    monkeypatch.setattr("backend.app.main.generate_answer", fail_if_called)

    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        response = client.post(
            "/api/ask",
            headers=headers,
            json={"question": "revenue"},
        )

    assert response.status_code == 200
    assert response.json()["sources"] == []
    assert "couldn't find relevant information" in response.json()["answer"]


def test_ai_configuration_error_is_user_friendly_and_api_event_is_logged(
    tmp_path, monkeypatch, caplog
):
    def fail_with_configuration_error(*args, **kwargs):
        raise AnswerConfigurationError(
            "Set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY in backend/.env."
        )

    monkeypatch.setattr(
        "backend.app.main.generate_answer", fail_with_configuration_error
    )

    with caplog.at_level(logging.INFO):
        with TestClient(create_app(tmp_path)) as client:
            session = client.post("/api/sessions").json()["session_id"]
            headers = {"X-Session-ID": session}
            client.post(
                "/api/documents",
                headers=headers,
                files={"file": ("notes.txt", b"revenue increased", "text/plain")},
            )
            response = client.post(
                "/api/ask", headers=headers, json={"question": "revenue"}
            )

    assert response.status_code == 503
    assert "Azure" not in response.json()["detail"]
    assert "AZURE_OPENAI" not in response.text
    assert (
        "api_event method=POST path=/api/ask status=503"
        in caplog.text
    )


def test_summarize_returns_session_document_citations(tmp_path, monkeypatch):
    def fake_summarize_documents(sources):
        assert sources[0]["filename"] == "report.txt"
        assert sources[0]["source_id"] == "S1"
        return "## Overview\nRevenue grew. [S1]"

    monkeypatch.setattr("backend.app.main.summarize_documents", fake_summarize_documents)

    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        uploaded = client.post(
            "/api/documents",
            headers=headers,
            files={
                "file": (
                    "report.txt",
                    b"Quarterly revenue increased by 12 percent.",
                    "text/plain",
                )
            },
        )
        response = client.post("/api/summarize", headers=headers, json={})

    assert uploaded.status_code == 201
    assert response.status_code == 200
    assert response.json()["summary"] == "## Overview\nRevenue grew. [S1]"
    assert response.json()["sources"] == [
        {
            "source_id": "S1",
            "document_id": uploaded.json()["id"],
            "filename": "report.txt",
            "chunk_index": 0,
            "page_number": None,
        }
    ]


def test_summarize_rejects_empty_session_without_calling_model(tmp_path, monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("The model should not be called without document chunks.")

    monkeypatch.setattr("backend.app.main.summarize_documents", fail_if_called)

    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        response = client.post(
            "/api/summarize",
            headers={"X-Session-ID": session},
            json={},
        )

    assert response.status_code == 404


def test_extract_facts_returns_structured_results_and_citations(tmp_path, monkeypatch):
    def fake_extract_facts(sources):
        assert sources[0]["filename"] == "agreement.txt"
        return {
            "parties": [
                {
                    "item": "Northstar Ltd",
                    "details": "Buyer",
                    "source_ids": ["S1"],
                }
            ],
            "dates": [],
            "claims": [],
            "obligations": [],
            "issues": [],
            "action_items": [],
        }

    monkeypatch.setattr("backend.app.main.extract_facts", fake_extract_facts)

    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        uploaded = client.post(
            "/api/documents",
            headers=headers,
            files={
                "file": (
                    "agreement.txt",
                    b"Northstar Ltd is the buyer.",
                    "text/plain",
                )
            },
        )
        response = client.post("/api/extract-facts", headers=headers, json={})

    assert uploaded.status_code == 201
    assert response.status_code == 200
    assert response.json()["facts"]["parties"][0]["item"] == "Northstar Ltd"
    assert response.json()["sources"][0]["source_id"] == "S1"


def test_chat_keeps_history_scoped_to_the_selected_document(tmp_path, monkeypatch):
    observed_history = []

    def fake_generate_answer(question, sources, history=(), **kwargs):
        observed_history.append(history)
        return f"Answer to: {question}"

    monkeypatch.setattr("backend.app.main.generate_answer", fake_generate_answer)

    with TestClient(create_app(tmp_path)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        headers = {"X-Session-ID": session}
        uploaded = client.post(
            "/api/documents",
            headers=headers,
            files={
                "file": (
                    "agreement.txt",
                    b"Northstar Ltd revenue date is January 5 2025.",
                    "text/plain",
                )
            },
        )
        second_uploaded = client.post(
            "/api/documents",
            headers=headers,
            files={
                "file": (
                    "other.txt",
                    b"A separate document has a different topic.",
                    "text/plain",
                )
            },
        )
        document_id = uploaded.json()["id"]
        second_document_id = second_uploaded.json()["id"]
        first = client.post(
            "/api/chat",
            headers=headers,
            json={"document_id": document_id, "question": "revenue"},
        )
        follow_up = client.post(
            "/api/chat",
            headers=headers,
            json={"document_id": document_id, "question": "what date revenue"},
        )
        history = client.get(f"/api/chat/{document_id}", headers=headers)
        other_document_history = client.get(
            f"/api/chat/{second_document_id}", headers=headers
        )
        other_session = client.post("/api/sessions").json()["session_id"]
        inaccessible_history = client.get(
            f"/api/chat/{document_id}",
            headers={"X-Session-ID": other_session},
        )

    assert first.status_code == 200
    assert follow_up.status_code == 200
    assert second_uploaded.status_code == 201
    assert observed_history[0] == []
    assert observed_history[1][0]["question"] == "revenue"
    assert len(history.json()["messages"]) == 2
    assert history.json()["messages"][0]["answer"] == "Answer to: revenue"
    assert other_document_history.json()["messages"] == []
    assert inaccessible_history.status_code == 404
