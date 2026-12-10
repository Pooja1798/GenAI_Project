import hashlib
import json
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from uuid import uuid4

from .constants import SESSION_TTL
from .documents import TextChunk


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DocumentStore:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.files_dir = data_dir / "documents"
        self.database_path = data_dir / "documents.sqlite3"

    def initialize(self) -> None:
        self.files_dir.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    session_token_hash TEXT NOT NULL REFERENCES sessions(token_hash)
                        ON DELETE CASCADE,
                    filename TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    uploaded_at TEXT NOT NULL,
                    storage_name TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'uploaded'
                );
                CREATE TABLE IF NOT EXISTS document_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL,
                    page_number INTEGER,
                    chunk_text TEXT NOT NULL,
                    UNIQUE(document_id, chunk_index)
                );
                CREATE TABLE IF NOT EXISTS document_chat_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_token_hash TEXT NOT NULL
                        REFERENCES sessions(token_hash) ON DELETE CASCADE,
                    document_id TEXT NOT NULL
                        REFERENCES documents(id) ON DELETE CASCADE,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    sources_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS document_chat_turns_lookup
                    ON document_chat_turns(session_token_hash, document_id, id);
                CREATE VIRTUAL TABLE IF NOT EXISTS document_chunks_fts
                    USING fts5(chunk_text, tokenize='unicode61');
                CREATE TRIGGER IF NOT EXISTS document_chunks_fts_insert
                    AFTER INSERT ON document_chunks
                    BEGIN
                        INSERT INTO document_chunks_fts(rowid, chunk_text)
                        VALUES (new.id, new.chunk_text);
                    END;
                CREATE TRIGGER IF NOT EXISTS document_chunks_fts_delete
                    AFTER DELETE ON document_chunks
                    BEGIN
                        DELETE FROM document_chunks_fts WHERE rowid = old.id;
                    END;
                """
            )
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(documents)").fetchall()
            }
            if "status" not in columns:
                connection.execute(
                    "ALTER TABLE documents ADD COLUMN status TEXT NOT NULL DEFAULT 'uploaded'"
                )

    def create_session(self) -> tuple[str, str]:
        token = secrets.token_urlsafe(32)
        now = utc_now()
        expires_at = (now + SESSION_TTL).isoformat()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO sessions(token_hash, created_at, expires_at) VALUES (?, ?, ?)",
                (self._hash_token(token), now.isoformat(), expires_at),
            )
        return token, expires_at

    def has_session(self, token: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT expires_at FROM sessions WHERE token_hash = ?",
                (self._hash_token(token),),
            ).fetchone()
        return row is not None and datetime.fromisoformat(row["expires_at"]) > utc_now()

    def add_document(
        self,
        token: str,
        filename: str,
        content_type: str,
        size_bytes: int,
        storage_name: str,
        chunks: list[TextChunk],
    ) -> dict:
        document = {
            "id": str(uuid4()),
            "filename": filename,
            "content_type": content_type,
            "size_bytes": size_bytes,
            "uploaded_at": utc_now().isoformat(),
            "status": "ready",
        }
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO documents(
                    id, session_token_hash, filename, content_type, size_bytes,
                    uploaded_at, storage_name, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document["id"],
                    self._hash_token(token),
                    filename,
                    content_type,
                    size_bytes,
                    document["uploaded_at"],
                    storage_name,
                    document["status"],
                ),
            )
            connection.executemany(
                """
                INSERT INTO document_chunks(document_id, chunk_index, page_number, chunk_text)
                VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        document["id"],
                        chunk.chunk_index,
                        chunk.page_number,
                        chunk.text,
                    )
                    for chunk in chunks
                ],
            )
        return document

    def list_documents(self, token: str) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, filename, content_type, size_bytes, uploaded_at, status
                FROM documents
                WHERE session_token_hash = ?
                ORDER BY uploaded_at, id
                """,
                (self._hash_token(token),),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "filename": row["filename"],
                "content_type": row["content_type"],
                "size_bytes": row["size_bytes"],
                "uploaded_at": row["uploaded_at"],
                "status": row["status"],
            }
            for row in rows
        ]

    def has_document(self, token: str, document_id: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT 1 FROM documents
                WHERE id = ? AND session_token_hash = ?
                """,
                (document_id, self._hash_token(token)),
            ).fetchone()
        return row is not None

    def get_chat_turns(
        self, token: str, document_id: str, limit: int = 8
    ) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT question, answer, sources_json
                FROM document_chat_turns
                WHERE session_token_hash = ? AND document_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (self._hash_token(token), document_id, limit),
            ).fetchall()
        return [
            {
                "question": row["question"],
                "answer": row["answer"],
                "sources": json.loads(row["sources_json"]),
            }
            for row in reversed(rows)
        ]

    def add_chat_turn(
        self,
        token: str,
        document_id: str,
        question: str,
        answer: str,
        sources: list[dict],
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO document_chat_turns(
                    session_token_hash, document_id, question, answer, sources_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    self._hash_token(token),
                    document_id,
                    question,
                    answer,
                    json.dumps(sources),
                    utc_now().isoformat(),
                ),
            )

    def get_document_chunks(
        self,
        token: str,
        document_ids: list[str] | None = None,
        limit: int = 101,
    ) -> list[dict]:
        if document_ids is not None and not document_ids:
            return []

        query = """
            SELECT d.id AS document_id, d.filename, dc.chunk_index,
                   dc.page_number, dc.chunk_text
            FROM document_chunks dc
            JOIN documents d ON d.id = dc.document_id
            WHERE d.session_token_hash = ?
        """
        parameters: list[str | int] = [self._hash_token(token)]
        if document_ids is not None:
            query += f" AND d.id IN ({','.join('?' for _ in document_ids)})"
            parameters.extend(document_ids)
        query += " ORDER BY d.uploaded_at, d.id, dc.chunk_index LIMIT ?"
        parameters.append(limit)

        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [
            {
                "document_id": row["document_id"],
                "filename": row["filename"],
                "chunk_index": row["chunk_index"],
                "page_number": row["page_number"],
                "text": row["chunk_text"],
            }
            for row in rows
        ]

    def search_chunks(
        self,
        token: str,
        question: str,
        document_ids: list[str] | None = None,
        limit: int = 5,
    ) -> list[dict]:
        terms = list(dict.fromkeys(re.findall(r"\w+", question, flags=re.UNICODE)))[:20]
        if not terms:
            return []

        match_query = " OR ".join(f'"{term}"' for term in terms)
        query = """
            SELECT d.id AS document_id, d.filename, dc.chunk_index,
                   dc.page_number, dc.chunk_text
            FROM document_chunks_fts
            JOIN document_chunks dc ON dc.id = document_chunks_fts.rowid
            JOIN documents d ON d.id = dc.document_id
            WHERE document_chunks_fts MATCH ?
              AND d.session_token_hash = ?
        """
        parameters: list[str | int] = [match_query, self._hash_token(token)]
        if document_ids:
            query += f" AND d.id IN ({','.join('?' for _ in document_ids)})"
            parameters.extend(document_ids)
        query += " ORDER BY bm25(document_chunks_fts), dc.id LIMIT ?"
        parameters.append(limit)

        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [
            {
                "document_id": row["document_id"],
                "filename": row["filename"],
                "chunk_index": row["chunk_index"],
                "page_number": row["page_number"],
                "text": row["chunk_text"],
            }
            for row in rows
        ]

    def remove_document(self, token: str, document_id: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT storage_name FROM documents
                WHERE id = ? AND session_token_hash = ?
                """,
                (document_id, self._hash_token(token)),
            ).fetchone()
            if row is None:
                return False
            connection.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        (self.files_dir / row["storage_name"]).unlink(missing_ok=True)
        return True

    def clear_session(self, token: str) -> None:
        token_hash = self._hash_token(token)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT storage_name FROM documents WHERE session_token_hash = ?",
                (token_hash,),
            ).fetchall()
            connection.execute("DELETE FROM documents WHERE session_token_hash = ?", (token_hash,))
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
        for row in rows:
            (self.files_dir / row["storage_name"]).unlink(missing_ok=True)

    def purge_expired_sessions(self) -> None:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT documents.storage_name
                FROM documents
                JOIN sessions ON sessions.token_hash = documents.session_token_hash
                WHERE sessions.expires_at <= ?
                """,
                (utc_now().isoformat(),),
            ).fetchall()
            connection.execute(
                "DELETE FROM sessions WHERE expires_at <= ?", (utc_now().isoformat(),)
            )
        for row in rows:
            (self.files_dir / row["storage_name"]).unlink(missing_ok=True)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()
