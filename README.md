# Document Q&A Assistant

This repository contains a React document-chat UI and a FastAPI backend. The
frontend can upload PDF, DOCX, and UTF-8 TXT documents to the backend, where they
are extracted, split into searchable chunks, and stored per session. Keyword
search returns matching chunks with document and page references, and an
Azure OpenAI endpoint generates answers grounded in those chunks.

## Requirements

- Node.js 24 or newer (see `frontend/.nvmrc`)
- npm
- Python 3.10 or newer

## Run the frontend

From the repository root:

```sh
cd frontend
nvm use
npm install
npm run dev
```

The Vite development server proxies `/api` requests to `http://127.0.0.1:8000`.
Set `VITE_API_BASE_URL` in the frontend environment when the frontend and API
are hosted at different production URLs. Run a production build with
`npm run build`, or serve it locally with `npm run preview`.

## Run the backend

From the repository root:

```sh
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
backend/.venv/bin/uvicorn app.main:app --app-dir backend --reload
```

The API is available at `http://localhost:8000`; interactive API documentation
is at `http://localhost:8000/docs`. FastAPI generates OpenAPI documentation
automatically. The API supports document upload/list/delete, text search,
summaries, structured fact extraction, and chat.
Uploads are limited to 50 MB each and support text-based PDF, DOCX, and UTF-8
TXT. The frontend keeps the session token in `sessionStorage`; the API removes
session data when explicitly cleared or after 24 hours. Scanned PDFs requiring
OCR are not supported.

`POST /api/search` accepts a question and optional document IDs, then returns
the highest-ranked matching text chunks. `POST /api/ask` answers across the
session's documents without persistent conversation memory.
`POST /api/chat` accepts a document ID and question, and retains follow-up
history separately for each document in the session. `GET /api/chat/{document_id}`
returns that document's conversation history. Chat history expires with the
24-hour session and is removed when its document is deleted.

`POST /api/summarize` creates an executive summary from all uploaded text
chunks in the session (or supplied document IDs). `POST /api/extract-facts`
returns structured `parties`, `dates`, `claims`, `obligations`, `issues`, and
`action_items` arrays. Both responses include source labels mapped to document
and page references. Summaries and fact extraction support up to 100 chunks per
request and use batch reduction above 10 chunks; larger requests return an
error. Retrieval currently uses SQLite FTS5 keyword search rather than
semantic embeddings.

Uploaded file bytes are stored under `backend/data/` by default. Set
`DOCUMENT_DATA_DIR` to use another local directory and
`CORS_ALLOWED_ORIGINS` to configure the comma-separated frontend origins.
Azure OpenAI settings are loaded from `backend/.env` or the process environment:
`AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` are required.
`AZURE_OPENAI_CHAT_DEPLOYMENT` defaults to `gpt-4o-mini`, and
`AZURE_OPENAI_API_VERSION` defaults to `2024-10-21`. Keep the API key in the
backend environment; do not expose it to the frontend.
This local-storage setup is for development; production deployment needs
appropriately protected storage and session/authentication controls.

Run backend tests from the repository root:

```sh
backend/.venv/bin/python -m pytest backend/tests
```

Compare grounded-answer prompt templates at temperatures 0.0, 0.3, and 0.7
using the built-in synthetic benchmark:

```sh
backend/.venv/bin/python -m backend.evaluate_prompts
```

This makes 18 Azure OpenAI requests and writes
`backend/evaluation_report.md`. The report includes heuristic keyword recall,
citation compliance, abstention success, and latency; review the case outputs
manually before drawing quality conclusions. The report is generated on demand
so no live-model scores are fabricated or committed.
