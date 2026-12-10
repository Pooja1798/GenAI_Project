export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '';
export const SESSION_STORAGE_KEY = 'document-qa-session-id';
export const ALL_DOCUMENTS = 'all';
export const MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024;
export const ALLOWED_EXTENSIONS = new Set(['.pdf', '.docx', '.txt']);
export const FACT_CATEGORIES = [
  ['parties', 'Parties'],
  ['dates', 'Dates'],
  ['claims', 'Claims'],
  ['obligations', 'Obligations'],
  ['issues', 'Issues'],
  ['action_items', 'Action items'],
];
