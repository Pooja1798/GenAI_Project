from datetime import timedelta


MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024
MAX_DOCX_EXPANDED_SIZE_BYTES = 200 * 1024 * 1024
MAX_DOCX_XML_SIZE_BYTES = 50 * 1024 * 1024
UPLOAD_READ_CHUNK_SIZE = 1024 * 1024

TEXT_CHUNK_SIZE = 1200
TEXT_CHUNK_OVERLAP = 200
WORD_NAMESPACE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

SESSION_TTL = timedelta(hours=24)
MAX_SUMMARY_CHUNKS = 100
SUMMARY_BATCH_SIZE = 10

DEFAULT_AZURE_OPENAI_API_VERSION = "2024-10-21"
DEFAULT_AZURE_OPENAI_CHAT_DEPLOYMENT = "gpt-4o-mini"

ALLOWED_UPLOAD_TYPES = {
    ".pdf": ("application/pdf", "PDF"),
    ".docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "DOCX",
    ),
    ".txt": ("text/plain", "TXT"),
}
