import codecs
import logging
import os
import time
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAIError
from pydantic import BaseModel, Field

from .answering import (
    AnswerConfigurationError,
    AnswerGenerationError,
    CHAT_ANSWER_PROMPT,
    generate_answer,
)
from .constants import (
    ALLOWED_UPLOAD_TYPES,
    MAX_DOCX_EXPANDED_SIZE_BYTES,
    MAX_DOCX_XML_SIZE_BYTES,
    MAX_FILE_SIZE_BYTES,
    MAX_SUMMARY_CHUNKS,
    UPLOAD_READ_CHUNK_SIZE,
)
from .documents import DocumentExtractionError, extract_and_chunk
from .fact_extraction import (
    FactExtractionError,
    extract_facts,
)
from .storage import DocumentStore
from .summarization import SummaryLimitError, summarize_documents


load_dotenv(dotenv_path=Path(__file__).resolve().parents[1] / ".env")

logger = logging.getLogger(__name__)


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    document_ids: list[UUID] | None = None
    limit: int = Field(default=5, ge=1, le=10)


class SummaryRequest(BaseModel):
    document_ids: list[UUID] | None = None


class FactExtractionRequest(BaseModel):
    document_ids: list[UUID] | None = None


class ChatRequest(BaseModel):
    document_id: UUID
    question: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=5, ge=1, le=10)


def validate_file(path: Path, extension: str) -> None:
    if extension == ".pdf":
        with path.open("rb") as document:
            if b"%PDF-" not in document.read(1024):
                raise HTTPException(status_code=415, detail="The file is not a valid PDF.")
    elif extension == ".txt":
        decoder = codecs.getincrementaldecoder("utf-8-sig")()
        try:
            with path.open("rb") as document:
                while chunk := document.read(UPLOAD_READ_CHUNK_SIZE):
                    decoder.decode(chunk)
                decoder.decode(b"", final=True)
        except UnicodeDecodeError as error:
            raise HTTPException(
                status_code=415, detail="Text files must use UTF-8 encoding."
            ) from error
    else:
        try:
            with zipfile.ZipFile(path) as document:
                entries = document.infolist()
                xml_entry = next(
                    (entry for entry in entries if entry.filename == "word/document.xml"),
                    None,
                )
                if xml_entry is None:
                    raise HTTPException(
                        status_code=415, detail="The file is not a valid DOCX document."
                    )
                if (
                    xml_entry.file_size > MAX_DOCX_XML_SIZE_BYTES
                    or sum(entry.file_size for entry in entries)
                    > MAX_DOCX_EXPANDED_SIZE_BYTES
                ):
                    raise HTTPException(
                        status_code=413,
                        detail="The uncompressed DOCX content exceeds the processing limit.",
                    )
        except zipfile.BadZipFile as error:
            raise HTTPException(
                status_code=415, detail="The file is not a valid DOCX document."
            ) from error


def create_app(data_dir: Path | None = None) -> FastAPI:
    resolved_data_dir = data_dir or Path(
        os.environ.get("DOCUMENT_DATA_DIR", Path(__file__).resolve().parents[1] / "data")
    )
    store = DocumentStore(resolved_data_dir)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        store.initialize()
        store.purge_expired_sessions()
        yield

    app = FastAPI(title="Document Q&A API", version="0.1.0", lifespan=lifespan)
    app.state.document_store = store

    @app.middleware("http")
    async def log_api_event(request, call_next):
        # Log request metadata only; never include session tokens, request bodies, or headers.
        started_at = time.perf_counter()
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed_ms = (time.perf_counter() - started_at) * 1000
            logger.info(
                "api_event method=%s path=%s status=%s duration_ms=%.2f",
                request.method,
                request.url.path,
                status_code,
                elapsed_ms,
            )

    allowed_origins = os.environ.get(
        "CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in allowed_origins.split(",") if origin.strip()],
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-Session-ID"],
    )

    def require_session(x_session_id: str | None = Header(default=None)) -> str:
        if not x_session_id:
            raise HTTPException(status_code=401, detail="A valid session is required.")
        store.purge_expired_sessions()
        if not store.has_session(x_session_id):
            raise HTTPException(status_code=401, detail="Session is invalid or has expired.")
        return x_session_id

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/sessions", status_code=status.HTTP_201_CREATED)
    def create_session():
        store.purge_expired_sessions()
        token, expires_at = store.create_session()
        return {"session_id": token, "expires_at": expires_at}

    @app.post("/api/documents", status_code=status.HTTP_201_CREATED)
    def upload_document(
        file: UploadFile = File(...),
        session_id: str = Depends(require_session),
    ):
        filename = (file.filename or "").replace("\\", "/")
        filename = PurePosixPath(filename).name
        extension = Path(filename).suffix.lower()
        if extension not in ALLOWED_UPLOAD_TYPES:
            raise HTTPException(
                status_code=415, detail="Only PDF, DOCX, and TXT files are supported."
            )
        if not filename:
            raise HTTPException(status_code=400, detail="A filename is required.")

        content_type, _ = ALLOWED_UPLOAD_TYPES[extension]
        storage_name = f"{uuid4()}{extension}"
        destination = store.files_dir / storage_name
        size_bytes = 0
        saved = False
        try:
            with destination.open("xb") as output:
                while chunk := file.file.read(UPLOAD_READ_CHUNK_SIZE):
                    size_bytes += len(chunk)
                    if size_bytes > MAX_FILE_SIZE_BYTES:
                        raise HTTPException(
                            status_code=413, detail="The file exceeds the 50 MB limit."
                        )
                    output.write(chunk)
            if size_bytes == 0:
                raise HTTPException(status_code=400, detail="The uploaded file is empty.")
            validate_file(destination, extension)
            try:
                chunks = extract_and_chunk(destination, extension)
            except DocumentExtractionError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
            document = store.add_document(
                session_id, filename, content_type, size_bytes, storage_name, chunks
            )
            saved = True
            return document
        finally:
            file.file.close()
            if not saved:
                destination.unlink(missing_ok=True)

    @app.get("/api/documents")
    def list_documents(session_id: str = Depends(require_session)):
        return {"documents": store.list_documents(session_id)}

    @app.post("/api/search")
    def search_documents(
        request: SearchRequest,
        session_id: str = Depends(require_session),
    ):
        results = store.search_chunks(
            session_id,
            request.question,
            [str(document_id) for document_id in request.document_ids]
            if request.document_ids is not None
            else None,
            request.limit,
        )
        return {"question": request.question, "results": results}

    @app.post("/api/ask")
    def ask_documents(
        request: SearchRequest,
        session_id: str = Depends(require_session),
    ):
        sources = store.search_chunks(
            session_id,
            request.question,
            [str(document_id) for document_id in request.document_ids]
            if request.document_ids is not None
            else None,
            request.limit,
        )
        if not sources:
            return {
                "question": request.question,
                "answer": "I couldn't find relevant information in the uploaded documents.",
                "sources": [],
            }

        cited_sources = [
            {"source_id": f"S{index}", **source}
            for index, source in enumerate(sources, start=1)
        ]
        try:
            answer = generate_answer(request.question, cited_sources)
        except AnswerConfigurationError as error:
            logger.error("AI provider configuration is unavailable.")
            raise HTTPException(
                status_code=503,
                detail="The answer service is temporarily unavailable. Please try again later.",
            ) from error
        except (AnswerGenerationError, OpenAIError) as error:
            logger.exception("Azure OpenAI answer generation failed")
            raise HTTPException(
                status_code=502,
                detail="The answer could not be generated. Please try again.",
            ) from error

        return {
            "question": request.question,
            "answer": answer,
            "sources": cited_sources,
        }

    @app.get("/api/chat/{document_id}")
    def get_document_chat(
        document_id: UUID,
        session_id: str = Depends(require_session),
    ):
        if not store.has_document(session_id, str(document_id)):
            raise HTTPException(status_code=404, detail="Document not found.")
        return {
            "document_id": str(document_id),
            "messages": store.get_chat_turns(session_id, str(document_id)),
        }

    @app.post("/api/chat")
    def chat_with_document(
        request: ChatRequest,
        session_id: str = Depends(require_session),
    ):
        document_id = str(request.document_id)
        if not store.has_document(session_id, document_id):
            raise HTTPException(status_code=404, detail="Document not found.")

        history = store.get_chat_turns(session_id, document_id)
        retrieval_question = " ".join(
            [turn["question"] for turn in history[-2:]] + [request.question]
        )
        sources = store.search_chunks(
            session_id,
            retrieval_question,
            [document_id],
            request.limit,
        )
        cited_sources = [
            {"source_id": f"S{index}", **source}
            for index, source in enumerate(sources, start=1)
        ]
        if not cited_sources:
            answer = "I couldn't find relevant information in this document."
        else:
            try:
                answer = generate_answer(
                    request.question,
                    cited_sources,
                    history=history[-6:],
                    system_prompt=CHAT_ANSWER_PROMPT,
                )
            except AnswerConfigurationError as error:
                logger.error("AI provider configuration is unavailable.")
                raise HTTPException(
                    status_code=503,
                    detail="The answer service is temporarily unavailable. Please try again later.",
                ) from error
            except (AnswerGenerationError, OpenAIError) as error:
                logger.exception("Azure OpenAI chat generation failed")
                raise HTTPException(
                    status_code=502,
                    detail="The answer could not be generated. Please try again.",
                ) from error

        store.add_chat_turn(
            session_id, document_id, request.question, answer, cited_sources
        )
        return {
            "document_id": document_id,
            "question": request.question,
            "answer": answer,
            "sources": cited_sources,
        }

    @app.post("/api/extract-facts")
    def extract_document_facts(
        request: FactExtractionRequest,
        session_id: str = Depends(require_session),
    ):
        sources = store.get_document_chunks(
            session_id,
            [str(document_id) for document_id in request.document_ids]
            if request.document_ids is not None
            else None,
            limit=MAX_SUMMARY_CHUNKS + 1,
        )
        if not sources:
            raise HTTPException(
                status_code=404, detail="No uploaded document text is available for extraction."
            )
        if len(sources) > MAX_SUMMARY_CHUNKS:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Fact extraction supports up to {MAX_SUMMARY_CHUNKS} text chunks at a time. "
                    "Select fewer documents and try again."
                ),
            )

        cited_sources = [
            {"source_id": f"S{index}", **source}
            for index, source in enumerate(sources, start=1)
        ]
        try:
            facts = extract_facts(cited_sources)
        except AnswerConfigurationError as error:
            logger.error("AI provider configuration is unavailable.")
            raise HTTPException(
                status_code=503,
                detail="The fact extraction service is temporarily unavailable. Please try again later.",
            ) from error
        except FactExtractionError as error:
            logger.exception("Azure OpenAI fact extraction failed")
            raise HTTPException(
                status_code=502,
                detail="Facts could not be extracted from these documents. Please try again.",
            ) from error
        except OpenAIError as error:
            logger.exception("Azure OpenAI fact extraction failed")
            raise HTTPException(
                status_code=502,
                detail="Facts could not be extracted from these documents. Please try again.",
            ) from error

        return {
            "facts": facts,
            "sources": [
                {
                    "source_id": source["source_id"],
                    "document_id": source["document_id"],
                    "filename": source["filename"],
                    "chunk_index": source["chunk_index"],
                    "page_number": source["page_number"],
                }
                for source in cited_sources
            ],
        }

    @app.post("/api/summarize")
    def summarize_session_documents(
        request: SummaryRequest,
        session_id: str = Depends(require_session),
    ):
        sources = store.get_document_chunks(
            session_id,
            [str(document_id) for document_id in request.document_ids]
            if request.document_ids is not None
            else None,
            limit=MAX_SUMMARY_CHUNKS + 1,
        )
        if not sources:
            raise HTTPException(
                status_code=404, detail="No uploaded document text is available to summarize."
            )
        if len(sources) > MAX_SUMMARY_CHUNKS:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Summaries support up to {MAX_SUMMARY_CHUNKS} text chunks at a time. "
                    "Select fewer documents and try again."
                ),
            )

        cited_sources = [
            {"source_id": f"S{index}", **source}
            for index, source in enumerate(sources, start=1)
        ]
        try:
            summary = summarize_documents(cited_sources)
        except AnswerConfigurationError as error:
            logger.error("AI provider configuration is unavailable.")
            raise HTTPException(
                status_code=503,
                detail="The summary service is temporarily unavailable. Please try again later.",
            ) from error
        except SummaryLimitError as error:
            raise HTTPException(status_code=413, detail=str(error)) from error
        except (AnswerGenerationError, OpenAIError) as error:
            logger.exception("Azure OpenAI document summarization failed")
            raise HTTPException(
                status_code=502,
                detail="The documents could not be summarized. Please try again.",
            ) from error

        return {
            "summary": summary,
            "sources": [
                {
                    "source_id": source["source_id"],
                    "document_id": source["document_id"],
                    "filename": source["filename"],
                    "chunk_index": source["chunk_index"],
                    "page_number": source["page_number"],
                }
                for source in cited_sources
            ],
        }

    @app.delete("/api/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_document(
        document_id: str, session_id: str = Depends(require_session)
    ):
        try:
            UUID(document_id)
        except ValueError as error:
            raise HTTPException(status_code=404, detail="Document not found.") from error
        if not store.remove_document(session_id, document_id):
            raise HTTPException(status_code=404, detail="Document not found.")

    @app.delete("/api/session", status_code=status.HTTP_204_NO_CONTENT)
    def clear_session(session_id: str = Depends(require_session)):
        store.clear_session(session_id)

    return app


app = create_app()
