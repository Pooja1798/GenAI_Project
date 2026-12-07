import { useEffect, useRef, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  Container,
  Divider,
  IconButton,
  LinearProgress,
  MenuItem,
  Paper,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import AutoAwesomeRoundedIcon from '@mui/icons-material/AutoAwesomeRounded';
import CloudUploadOutlinedIcon from '@mui/icons-material/CloudUploadOutlined';
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded';
import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined';
import PictureAsPdfOutlinedIcon from '@mui/icons-material/PictureAsPdfOutlined';
import SendRoundedIcon from '@mui/icons-material/SendRounded';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '';
const SESSION_STORAGE_KEY = 'document-qa-session-id';
const ALL_DOCUMENTS = 'all';
const MAX_FILE_SIZE = 50 * 1024 * 1024;
const ALLOWED_EXTENSIONS = new Set(['.pdf', '.docx', '.txt']);
const FACT_CATEGORIES = [
  ['parties', 'Parties'],
  ['dates', 'Dates'],
  ['claims', 'Claims'],
  ['obligations', 'Obligations'],
  ['issues', 'Issues'],
  ['action_items', 'Action items'],
];

class ApiError extends Error {
  constructor(message, statusCode) {
    super(message);
    this.statusCode = statusCode;
  }
}

async function apiRequest(path, { sessionId, ...options } = {}) {
  const headers = new Headers(options.headers);
  if (sessionId) {
    headers.set('X-Session-ID', sessionId);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });
  const responseText = response.status === 204 ? '' : await response.text();
  let payload = null;

  if (responseText) {
    try {
      payload = JSON.parse(responseText);
    } catch (error) {
      throw new Error(`The API returned an invalid response: ${error.message}`);
    }
  }

  if (!response.ok) {
    throw new ApiError(
      payload?.detail ?? `The API request failed (${response.status}).`,
      response.status,
    );
  }

  return payload;
}

let sessionInitialization;

function initializeSession() {
  if (!sessionInitialization) {
    sessionInitialization = (async () => {
      const savedSessionId = sessionStorage.getItem(SESSION_STORAGE_KEY);
      if (savedSessionId) {
        try {
          const result = await apiRequest('/api/documents', {
            sessionId: savedSessionId,
          });
          return { sessionId: savedSessionId, documents: result.documents };
        } catch (error) {
          if (!(error instanceof ApiError) || error.statusCode !== 401) {
            throw error;
          }
          sessionStorage.removeItem(SESSION_STORAGE_KEY);
        }
      }

      const session = await apiRequest('/api/sessions', { method: 'POST' });
      sessionStorage.setItem(SESSION_STORAGE_KEY, session.session_id);
      return { sessionId: session.session_id, documents: [] };
    })().catch((error) => {
      sessionInitialization = null;
      throw error;
    });
  }

  return sessionInitialization;
}

function getFileExtension(filename) {
  const lastDot = filename.lastIndexOf('.');
  return lastDot < 0 ? '' : filename.slice(lastDot).toLowerCase();
}

function formatFileSize(sizeBytes) {
  return sizeBytes >= 1024 * 1024
    ? `${(sizeBytes / (1024 * 1024)).toFixed(1)} MB`
    : `${Math.max(1, Math.round(sizeBytes / 1024))} KB`;
}

function getErrorMessage(error) {
  if (error instanceof Error) {
    return error.message;
  }
  return 'The request failed. Please try again.';
}

function App() {
  const fileInputRef = useRef(null);
  const chatLoadRequestRef = useRef(0);
  const [sessionId, setSessionId] = useState('');
  const [documents, setDocuments] = useState([]);
  const [selectedDocumentId, setSelectedDocumentId] = useState(ALL_DOCUMENTS);
  const [uploadError, setUploadError] = useState('');
  const [sessionError, setSessionError] = useState('');
  const [askError, setAskError] = useState('');
  const [summaryError, setSummaryError] = useState('');
  const [factsError, setFactsError] = useState('');
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState([]);
  const [executiveSummary, setExecutiveSummary] = useState('');
  const [summarySources, setSummarySources] = useState([]);
  const [extractedFacts, setExtractedFacts] = useState(null);
  const [factSources, setFactSources] = useState([]);
  const [isInitializing, setIsInitializing] = useState(true);
  const [isUploading, setIsUploading] = useState(false);
  const [isClearing, setIsClearing] = useState(false);
  const [isAsking, setIsAsking] = useState(false);
  const [isSummarizing, setIsSummarizing] = useState(false);
  const [isExtractingFacts, setIsExtractingFacts] = useState(false);
  const [isLoadingChat, setIsLoadingChat] = useState(false);

  useEffect(() => {
    let active = true;
    initializeSession()
      .then((session) => {
        if (active) {
          setSessionId(session.sessionId);
          setDocuments(session.documents);
          setSelectedDocumentId(ALL_DOCUMENTS);
        }
      })
      .catch((error) => {
        if (active) {
          setSessionError(getErrorMessage(error));
        }
      })
      .finally(() => {
        if (active) {
          setIsInitializing(false);
        }
      });

    return () => {
      active = false;
    };
  }, []);

  const uploadFiles = async (files) => {
    if (!sessionId || !files.length) {
      return;
    }

    setUploadError('');
    setIsUploading(true);
    const errors = [];

    for (const file of files) {
      const extension = getFileExtension(file.name);
      if (!ALLOWED_EXTENSIONS.has(extension)) {
        errors.push(`${file.name}: choose a PDF, DOCX, or TXT file.`);
        continue;
      }
      if (file.size > MAX_FILE_SIZE) {
        errors.push(`${file.name}: the file exceeds the 50 MB limit.`);
        continue;
      }

      const formData = new FormData();
      formData.append('file', file);
      try {
        const document = await apiRequest('/api/documents', {
          method: 'POST',
          sessionId,
          body: formData,
        });
        setDocuments((currentDocuments) => [...currentDocuments, document]);
        setExecutiveSummary('');
        setSummarySources([]);
        setExtractedFacts(null);
        setFactSources([]);
      } catch (error) {
        errors.push(`${file.name}: ${getErrorMessage(error)}`);
      }
    }

    if (errors.length) {
      setUploadError(errors.join('\n'));
    }
    setIsUploading(false);
  };

  const handleFileInput = (event) => {
    const files = Array.from(event.target.files ?? []);
    event.target.value = '';
    void uploadFiles(files);
  };

  const handleDrop = (event) => {
    event.preventDefault();
    void uploadFiles(Array.from(event.dataTransfer.files));
  };

  const removeDocument = async (documentId) => {
    setUploadError('');
    try {
      await apiRequest(`/api/documents/${documentId}`, {
        method: 'DELETE',
        sessionId,
      });
      setDocuments((currentDocuments) =>
        currentDocuments.filter((document) => document.id !== documentId),
      );
      setExecutiveSummary('');
      setSummarySources([]);
      setExtractedFacts(null);
      setFactSources([]);
      if (selectedDocumentId === documentId) {
        chatLoadRequestRef.current += 1;
        setSelectedDocumentId(ALL_DOCUMENTS);
        setMessages([]);
      }
    } catch (error) {
      setUploadError(getErrorMessage(error));
    }
  };

  const clearSession = async () => {
    setUploadError('');
    setAskError('');
    setSummaryError('');
    setFactsError('');
    setIsClearing(true);
    try {
      await apiRequest('/api/session', { method: 'DELETE', sessionId });
      sessionStorage.removeItem(SESSION_STORAGE_KEY);
      sessionInitialization = null;
      setSessionId('');
      setDocuments([]);
      setSelectedDocumentId(ALL_DOCUMENTS);
      setMessages([]);
      setQuestion('');
      setExecutiveSummary('');
      setSummarySources([]);
      setExtractedFacts(null);
      setFactSources([]);
      const newSession = await initializeSession();
      setSessionId(newSession.sessionId);
    } catch (error) {
      setUploadError(getErrorMessage(error));
    } finally {
      setIsClearing(false);
    }
  };

  const askQuestion = async (event) => {
    event.preventDefault();
    const submittedQuestion = question.trim();
    if (!sessionId || !documents.length || !submittedQuestion || isBusy) {
      return;
    }

    setAskError('');
    setIsAsking(true);
    try {
      const isDocumentChat = selectedDocumentId !== ALL_DOCUMENTS;
      const result = await apiRequest(isDocumentChat ? '/api/chat' : '/api/ask', {
        method: 'POST',
        sessionId,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: submittedQuestion,
          ...(isDocumentChat ? { document_id: selectedDocumentId } : {}),
        }),
      });
      setMessages((currentMessages) => [...currentMessages, result]);
      setQuestion('');
    } catch (error) {
      setAskError(getErrorMessage(error));
    } finally {
      setIsAsking(false);
    }
  };

  const changeConversationDocument = async (documentId) => {
    setSelectedDocumentId(documentId);
    setAskError('');
    const requestId = ++chatLoadRequestRef.current;
    if (documentId === ALL_DOCUMENTS) {
      setMessages([]);
      setIsLoadingChat(false);
      return;
    }

    setIsLoadingChat(true);
    try {
      const result = await apiRequest(`/api/chat/${documentId}`, { sessionId });
      if (chatLoadRequestRef.current === requestId) {
        setMessages(result.messages);
      }
    } catch (error) {
      if (chatLoadRequestRef.current === requestId) {
        setMessages([]);
        setAskError(getErrorMessage(error));
      }
    } finally {
      if (chatLoadRequestRef.current === requestId) {
        setIsLoadingChat(false);
      }
    }
  };

  const generateExecutiveSummary = async () => {
    if (!sessionId || !documents.length || isBusy) {
      return;
    }

    setSummaryError('');
    setIsSummarizing(true);
    try {
      const result = await apiRequest('/api/summarize', {
        method: 'POST',
        sessionId,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      setExecutiveSummary(result.summary);
      setSummarySources(result.sources);
    } catch (error) {
      setSummaryError(getErrorMessage(error));
    } finally {
      setIsSummarizing(false);
    }
  };

  const extractDocumentFacts = async () => {
    if (!sessionId || !documents.length || isBusy) {
      return;
    }

    setFactsError('');
    setIsExtractingFacts(true);
    try {
      const result = await apiRequest('/api/extract-facts', {
        method: 'POST',
        sessionId,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      setExtractedFacts(result.facts);
      setFactSources(result.sources);
    } catch (error) {
      setFactsError(getErrorMessage(error));
    } finally {
      setIsExtractingFacts(false);
    }
  };

  const isBusy =
    isInitializing ||
    isUploading ||
    isClearing ||
    isAsking ||
    isSummarizing ||
    isExtractingFacts ||
    isLoadingChat;
  const canUpload = Boolean(sessionId) && !isBusy;
  const canAsk = Boolean(sessionId && documents.length) && !isBusy;

  return (
    <Box sx={{ minHeight: '100vh', bgcolor: '#f7f8fc' }}>
      <Box
        component="header"
        sx={{
          height: 72,
          bgcolor: 'background.paper',
          borderBottom: '1px solid',
          borderColor: 'divider',
          display: 'flex',
          alignItems: 'center',
        }}
      >
        <Container maxWidth="xl">
          <Stack
            direction="row"
            sx={{ alignItems: 'center', justifyContent: 'space-between' }}
          >
            <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
              <Box
                sx={{
                  width: 38,
                  height: 38,
                  borderRadius: 2,
                  bgcolor: 'primary.main',
                  color: 'common.white',
                  display: 'grid',
                  placeItems: 'center',
                }}
              >
                <AutoAwesomeRoundedIcon fontSize="small" />
              </Box>
              <Typography variant="h6" fontWeight={700}>
                DocuChat
              </Typography>
            </Stack>
            <Chip
              size="small"
              icon={<AutoAwesomeRoundedIcon />}
              label="Document Q&A"
              variant="outlined"
            />
          </Stack>
        </Container>
      </Box>

      <Container maxWidth="xl" sx={{ py: { xs: 2, md: 4 } }}>
        <Stack
          direction={{ xs: 'column', md: 'row' }}
          spacing={3}
          sx={{ alignItems: 'stretch' }}
        >
          <Paper
            component="aside"
            variant="outlined"
            sx={{
              width: { xs: '100%', md: 320 },
              flexShrink: 0,
              p: 2.5,
              alignSelf: 'flex-start',
            }}
          >
            <Stack spacing={2.5}>
              <Box>
                <Typography variant="overline" color="text.secondary" fontWeight={700}>
                  WORKSPACE
                </Typography>
                <Stack
                  direction="row"
                  sx={{ alignItems: 'center', justifyContent: 'space-between' }}
                >
                  <Typography variant="h6" fontWeight={700}>
                    Your documents
                  </Typography>
                  <Button
                    size="small"
                    color="inherit"
                    startIcon={<DeleteOutlineRoundedIcon />}
                    disabled={!documents.length || isBusy}
                    onClick={() => void clearSession()}
                  >
                    Clear
                  </Button>
                </Stack>
              </Box>

              <input
                ref={fileInputRef}
                type="file"
                accept=".txt,.pdf,.docx,text/plain,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                multiple
                hidden
                disabled={!canUpload}
                onChange={handleFileInput}
              />
              <Box
                onDragOver={(event) => event.preventDefault()}
                onDrop={handleDrop}
                onClick={() => canUpload && fileInputRef.current?.click()}
                role="button"
                tabIndex={0}
                aria-disabled={!canUpload}
                onKeyDown={(event) => {
                  if (canUpload && (event.key === 'Enter' || event.key === ' ')) {
                    event.preventDefault();
                    fileInputRef.current?.click();
                  }
                }}
                sx={{
                  p: 2.5,
                  border: '1px dashed',
                  borderColor: 'primary.light',
                  borderRadius: 3,
                  bgcolor: '#f8f7ff',
                  textAlign: 'center',
                  cursor: canUpload ? 'pointer' : 'default',
                  '&:hover': { borderColor: 'primary.main', bgcolor: '#f3f1ff' },
                }}
              >
                <CloudUploadOutlinedIcon color="primary" sx={{ fontSize: 32, mb: 0.5 }} />
                <Typography variant="body2" fontWeight={700}>
                  Drop files here or browse
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  PDF, DOCX, or TXT, up to 50 MB each
                </Typography>
              </Box>

              {isBusy && <LinearProgress aria-label="Working with documents" />}
              {sessionError && (
                <Alert severity="error">
                  Could not connect to the document API: {sessionError}
                </Alert>
              )}
              {uploadError && (
                <Alert severity="error" onClose={() => setUploadError('')}>
                  {uploadError.split('\n').map((line) => (
                    <div key={line}>{line}</div>
                  ))}
                </Alert>
              )}

              {documents.length > 0 && (
                <TextField
                  select
                  fullWidth
                  size="small"
                  label="Conversation scope"
                  value={selectedDocumentId}
                  disabled={!sessionId || isBusy}
                  onChange={(event) => void changeConversationDocument(event.target.value)}
                >
                  <MenuItem value={ALL_DOCUMENTS}>All documents (no per-document memory)</MenuItem>
                  {documents.map((document) => (
                    <MenuItem key={document.id} value={document.id}>
                      {document.filename} (with conversation memory)
                    </MenuItem>
                  ))}
                </TextField>
              )}

              {documents.length ? (
                <Stack spacing={1}>
                  {documents.map((document) => (
                    <Paper key={document.id} variant="outlined" sx={{ p: 1.5, borderRadius: 2.5 }}>
                      <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center' }}>
                        {document.content_type === 'application/pdf' ? (
                          <PictureAsPdfOutlinedIcon color="error" />
                        ) : (
                          <DescriptionOutlinedIcon color="primary" />
                        )}
                        <Box sx={{ minWidth: 0, flexGrow: 1 }}>
                          <Typography
                            variant="body2"
                            fontWeight={700}
                            noWrap
                            title={document.filename}
                          >
                            {document.filename}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {document.content_type === 'application/pdf'
                              ? 'PDF'
                              : document.content_type === 'text/plain'
                                ? 'TXT'
                                : 'DOCX'}
                            {` · ${formatFileSize(document.size_bytes)}`}
                          </Typography>
                        </Box>
                        <IconButton
                          size="small"
                          aria-label={`Remove ${document.filename}`}
                          disabled={isBusy}
                          onClick={() => void removeDocument(document.id)}
                        >
                          <DeleteOutlineRoundedIcon fontSize="small" />
                        </IconButton>
                      </Stack>
                    </Paper>
                  ))}
                </Stack>
              ) : (
                <Box sx={{ py: 1, textAlign: 'center' }}>
                  <DescriptionOutlinedIcon sx={{ color: 'text.disabled', fontSize: 32 }} />
                  <Typography variant="body2" color="text.secondary">
                    Your uploaded documents will appear here.
                  </Typography>
                </Box>
              )}

              <Divider />
              <Stack direction="row" spacing={1.25} sx={{ alignItems: 'flex-start' }}>
                <Typography aria-hidden="true" sx={{ color: 'success.main', lineHeight: 1.5 }}>
                  ●
                </Typography>
                <Box>
                  <Typography variant="body2" fontWeight={700}>
                    Temporary storage
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    Files are sent to the backend and deleted when cleared or after 24 hours.
                  </Typography>
                </Box>
              </Stack>
            </Stack>
          </Paper>

          <Paper
            component="main"
            variant="outlined"
            sx={{
              flexGrow: 1,
              minWidth: 0,
              minHeight: { xs: 580, md: 'calc(100vh - 152px)' },
              display: 'flex',
              flexDirection: 'column',
              overflow: 'hidden',
            }}
          >
            <Box sx={{ px: { xs: 2, sm: 3 }, py: 2.5, borderBottom: '1px solid', borderColor: 'divider' }}>
              <Stack
                direction="row"
                spacing={2}
                sx={{ alignItems: 'center', justifyContent: 'space-between' }}
              >
                <Box>
                  <Typography variant="h6" fontWeight={700}>
                    Ask your documents
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    {documents.length
                      ? `Questions across ${documents.length} uploaded ${
                          documents.length === 1 ? 'document' : 'documents'
                        }`
                      : 'Upload documents to start a conversation'}
                  </Typography>
                </Box>
                {documents.length > 0 && (
                  <Chip
                    size="small"
                    color="success"
                    variant="outlined"
                    label={`${documents.length} ready`}
                  />
                )}
              </Stack>
            </Box>

            <Stack
              spacing={2}
              sx={{ p: { xs: 2, sm: 3 }, flexGrow: 1, minHeight: 0 }}
            >
              <Alert severity="info" icon={<AutoAwesomeRoundedIcon fontSize="inherit" />}>
                Ask questions or generate an executive summary grounded in your documents.
              </Alert>

              {!documents.length ? (
                <Box
                  sx={{
                    flexGrow: 1,
                    display: 'grid',
                    placeItems: 'center',
                    textAlign: 'center',
                    px: 2,
                  }}
                >
                  <Stack spacing={1.5} sx={{ alignItems: 'center', maxWidth: 360 }}>
                    <Box
                      sx={{
                        width: 64,
                        height: 64,
                        borderRadius: '50%',
                        bgcolor: '#efedff',
                        color: 'primary.main',
                        display: 'grid',
                        placeItems: 'center',
                      }}
                    >
                      <DescriptionOutlinedIcon />
                    </Box>
                    <Typography variant="h6" fontWeight={700}>
                      Start with your documents
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      Upload PDF, DOCX, or TXT files, then ask questions across them.
                    </Typography>
                    <Button
                      variant="contained"
                      startIcon={<CloudUploadOutlinedIcon />}
                      disabled={isBusy}
                      onClick={() => fileInputRef.current?.click()}
                    >
                      Upload documents
                    </Button>
                  </Stack>
                </Box>
              ) : (
                <>
                  {summaryError && (
                    <Alert severity="error" onClose={() => setSummaryError('')}>
                      {summaryError}
                    </Alert>
                  )}
                  {factsError && (
                    <Alert severity="error" onClose={() => setFactsError('')}>
                      {factsError}
                    </Alert>
                  )}
                  <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
                    <Button
                      variant="outlined"
                      startIcon={<AutoAwesomeRoundedIcon />}
                      disabled={!canAsk}
                      onClick={() => void generateExecutiveSummary()}
                    >
                      {isSummarizing ? 'Preparing summary...' : 'Generate executive summary'}
                    </Button>
                    <Button
                      variant="outlined"
                      startIcon={<DescriptionOutlinedIcon />}
                      disabled={!canAsk}
                      onClick={() => void extractDocumentFacts()}
                    >
                      {isExtractingFacts ? 'Extracting facts...' : 'Extract facts'}
                    </Button>
                  </Stack>
                  {(isSummarizing || isExtractingFacts) && <LinearProgress />}
                  {extractedFacts && (
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 2.5 }}>
                      <Stack spacing={2}>
                        <Typography variant="h6" fontWeight={700}>
                          Extracted facts
                        </Typography>
                        {FACT_CATEGORIES.map(([key, label]) => {
                          const facts = extractedFacts[key] ?? [];
                          return (
                            <Box key={key}>
                              <Typography variant="subtitle2" color="text.secondary">
                                {label}
                              </Typography>
                              {facts.length ? (
                                <Stack spacing={1} sx={{ mt: 0.75 }}>
                                  {facts.map((fact, index) => (
                                    <Box key={`${key}-${index}`}>
                                      <Typography variant="body2" fontWeight={700}>
                                        {fact.item}
                                      </Typography>
                                      <Typography variant="body2">{fact.details}</Typography>
                                      <Stack direction="row" spacing={0.5} sx={{ mt: 0.5 }}>
                                        {fact.source_ids.map((sourceId) => (
                                          <Chip
                                            key={sourceId}
                                            size="small"
                                            variant="outlined"
                                            label={sourceId}
                                            title={
                                              factSources.find(
                                                (source) => source.source_id === sourceId,
                                              )?.filename
                                            }
                                          />
                                        ))}
                                      </Stack>
                                    </Box>
                                  ))}
                                </Stack>
                              ) : (
                                <Typography variant="body2" color="text.secondary">
                                  No supported facts found.
                                </Typography>
                              )}
                            </Box>
                          );
                        })}
                      </Stack>
                    </Paper>
                  )}
                  {executiveSummary && (
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 2.5 }}>
                      <Stack spacing={1.5}>
                        <Typography variant="h6" fontWeight={700}>
                          Executive summary
                        </Typography>
                        <Typography sx={{ whiteSpace: 'pre-wrap' }}>
                          {executiveSummary}
                        </Typography>
                        <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap">
                          {summarySources.map((source) => (
                            <Chip
                              key={source.source_id}
                              size="small"
                              variant="outlined"
                              label={`${source.source_id} · ${source.filename}${
                                source.page_number != null ? ` · page ${source.page_number}` : ''
                              }`}
                            />
                          ))}
                        </Stack>
                      </Stack>
                    </Paper>
                  )}
                  <Stack
                    spacing={2}
                    sx={{ flexGrow: 1, minHeight: 220, overflowY: 'auto' }}
                  >
                    {!messages.length ? (
                      <Box
                        sx={{
                          flexGrow: 1,
                          display: 'grid',
                          placeItems: 'center',
                          textAlign: 'center',
                          px: 2,
                        }}
                      >
                        <Stack spacing={1} sx={{ alignItems: 'center' }}>
                          <Typography variant="h5" fontWeight={700}>
                            Documents ready
                          </Typography>
                          <Typography variant="body2" color="text.secondary">
                            Ask a question to get an answer grounded in your uploaded documents.
                          </Typography>
                        </Stack>
                      </Box>
                    ) : (
                      messages.map((message, index) => (
                        <Paper
                          key={`${index}-${message.question}`}
                          variant="outlined"
                          sx={{ p: 2, borderRadius: 2.5 }}
                        >
                          <Stack spacing={1.5}>
                            <Typography variant="subtitle2">
                              You: {message.question}
                            </Typography>
                            <Typography sx={{ whiteSpace: 'pre-wrap' }}>
                              {message.answer}
                            </Typography>
                            {message.sources.length > 0 ? (
                              <Stack spacing={1}>
                                <Typography variant="subtitle2" color="text.secondary">
                                  Sources
                                </Typography>
                                {message.sources.map((source) => (
                                  <Box
                                    key={`${index}-${source.source_id}`}
                                    sx={{
                                      p: 1.25,
                                      bgcolor: 'action.hover',
                                      borderRadius: 1.5,
                                    }}
                                  >
                                    <Typography variant="caption" fontWeight={700}>
                                      {source.source_id} · {source.filename}
                                      {source.page_number != null
                                        ? ` · page ${source.page_number}`
                                        : ''}
                                    </Typography>
                                    <Typography variant="body2" color="text.secondary">
                                      {source.text}
                                    </Typography>
                                  </Box>
                                ))}
                              </Stack>
                            ) : (
                              <Typography variant="caption" color="text.secondary">
                                No matching document passages were found.
                              </Typography>
                            )}
                          </Stack>
                        </Paper>
                      ))
                    )}
                  </Stack>

                  {askError && (
                    <Alert severity="error" onClose={() => setAskError('')}>
                      {askError}
                    </Alert>
                  )}
                  <Box component="form" onSubmit={(event) => void askQuestion(event)}>
                    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
                      <TextField
                        fullWidth
                        label="Ask a question about your documents"
                        value={question}
                        disabled={!sessionId || isBusy}
                        onChange={(event) => setQuestion(event.target.value)}
                      />
                      <Button
                        type="submit"
                        variant="contained"
                        endIcon={<SendRoundedIcon />}
                        disabled={!canAsk || !question.trim()}
                        sx={{ minWidth: { sm: 120 } }}
                      >
                        {isAsking ? 'Thinking…' : 'Ask'}
                      </Button>
                    </Stack>
                    {isAsking && <LinearProgress sx={{ mt: 1 }} />}
                  </Box>
                </>
              )}
            </Stack>
          </Paper>
        </Stack>
      </Container>
    </Box>
  );
}

export default App;
