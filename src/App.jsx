import { useRef, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  Container,
  Divider,
  IconButton,
  LinearProgress,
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

const MAX_FILE_SIZE = 25 * 1024 * 1024;
const SUGGESTED_QUESTIONS = [
  'What is this document about?',
  'Summarize the key points',
  'Are there any important dates?',
];

function getFileKind(file) {
  const fileName = file.name.toLowerCase();

  if (fileName.endsWith('.pdf') || file.type === 'application/pdf') {
    return 'pdf';
  }

  if (fileName.endsWith('.txt') || file.type === 'text/plain') {
    return 'text';
  }

  return null;
}

async function extractDocument(file, kind) {
  if (kind === 'text') {
    return { text: await file.text(), pageCount: null };
  }

  const [pdfjsLib, workerUrl] = await Promise.all([
    import('pdfjs-dist'),
    import('pdfjs-dist/build/pdf.worker.min.mjs?url'),
  ]);
  pdfjsLib.GlobalWorkerOptions.workerSrc = workerUrl.default;
  const loadingTask = pdfjsLib.getDocument({ data: await file.arrayBuffer() });

  try {
    const pdf = await loadingTask.promise;
    const pages = [];

    for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber += 1) {
      const page = await pdf.getPage(pageNumber);
      const content = await page.getTextContent();
      const pageText = content.items
        .map((item) => ('str' in item ? item.str : ''))
        .filter(Boolean)
        .join(' ');

      pages.push(pageText);
    }

    return { text: pages.join('\n\n'), pageCount: pdf.numPages };
  } finally {
    await loadingTask.destroy();
  }
}

function App() {
  const fileInputRef = useRef(null);
  const [uploadedDocument, setUploadedDocument] = useState(null);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState('');
  const [uploadError, setUploadError] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  const uploadFile = async (file) => {
    setUploadError('');

    const kind = getFileKind(file);
    if (!kind) {
      setUploadError('Choose a plain text (.txt) or PDF (.pdf) document.');
      return;
    }

    if (file.size > MAX_FILE_SIZE) {
      setUploadError('This file is larger than 25 MB. Choose a smaller document.');
      return;
    }

    setIsLoading(true);
    try {
      const { text, pageCount } = await extractDocument(file, kind);
      if (!text.trim()) {
        setUploadError(
          kind === 'pdf'
            ? 'No selectable text was found. Scanned PDFs need OCR before they can be used.'
            : 'This text file is empty.',
        );
        return;
      }

      setUploadedDocument({
        name: file.name,
        kind,
        size: file.size,
        pageCount,
        text,
      });
      setMessages([]);
      setDraft('');
    } catch (error) {
      setUploadError(
        error instanceof Error
          ? `Could not read this document: ${error.message}`
          : 'Could not read this document. Try another file.',
      );
    } finally {
      setIsLoading(false);
    }
  };

  const handleFileInput = (event) => {
    const [file] = event.target.files ?? [];
    event.target.value = '';
    if (file) {
      void uploadFile(file);
    }
  };

  const handleDrop = (event) => {
    event.preventDefault();
    const [file] = event.dataTransfer.files;
    if (file) {
      void uploadFile(file);
    }
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    const question = draft.trim();

    if (!question || !uploadedDocument) {
      return;
    }

    setMessages((currentMessages) => [
      ...currentMessages,
      { id: `${Date.now()}-${currentMessages.length}`, text: question },
    ]);
    setDraft('');
  };

  const removeDocument = () => {
    setUploadedDocument(null);
    setMessages([]);
    setDraft('');
    setUploadError('');
  };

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
          <Stack direction="row" alignItems="center" justifyContent="space-between">
            <Stack direction="row" spacing={1.5} alignItems="center">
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
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={3} alignItems="stretch">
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
                <Typography variant="h6" fontWeight={700}>
                  Your documents
                </Typography>
              </Box>

              <input
                ref={fileInputRef}
                type="file"
                accept=".txt,.pdf,text/plain,application/pdf"
                hidden
                onChange={handleFileInput}
              />
              <Box
                onDragOver={(event) => event.preventDefault()}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                role="button"
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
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
                  cursor: 'pointer',
                  '&:hover': { borderColor: 'primary.main', bgcolor: '#f3f1ff' },
                }}
              >
                <CloudUploadOutlinedIcon color="primary" sx={{ fontSize: 32, mb: 0.5 }} />
                <Typography variant="body2" fontWeight={700}>
                  Drop a file here or browse
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  TXT or PDF, up to 25 MB
                </Typography>
              </Box>

              {isLoading && <LinearProgress aria-label="Reading document" />}
              {uploadError && (
                <Alert severity="error" onClose={() => setUploadError('')}>
                  {uploadError}
                </Alert>
              )}

              {uploadedDocument ? (
                <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2.5 }}>
                  <Stack direction="row" alignItems="center" spacing={1.25}>
                    {uploadedDocument.kind === 'pdf' ? (
                      <PictureAsPdfOutlinedIcon color="error" />
                    ) : (
                      <DescriptionOutlinedIcon color="primary" />
                    )}
                    <Box sx={{ minWidth: 0, flexGrow: 1 }}>
                      <Typography variant="body2" fontWeight={700} noWrap title={uploadedDocument.name}>
                        {uploadedDocument.name}
                      </Typography>
                      <Typography variant="caption" color="text.secondary">
                        {uploadedDocument.kind.toUpperCase()}
                        {uploadedDocument.pageCount
                          ? ` · ${uploadedDocument.pageCount} pages`
                          : ` · ${(uploadedDocument.size / 1024).toFixed(0)} KB`}
                      </Typography>
                    </Box>
                    <IconButton
                      size="small"
                      aria-label="Remove document"
                      onClick={removeDocument}
                    >
                      <DeleteOutlineRoundedIcon fontSize="small" />
                    </IconButton>
                  </Stack>
                  <Divider sx={{ my: 1.5 }} />
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{
                      display: '-webkit-box',
                      overflow: 'hidden',
                      WebkitBoxOrient: 'vertical',
                      WebkitLineClamp: 4,
                      whiteSpace: 'pre-wrap',
                    }}
                  >
                    {uploadedDocument.text}
                  </Typography>
                </Paper>
              ) : (
                <Box sx={{ py: 1, textAlign: 'center' }}>
                  <DescriptionOutlinedIcon sx={{ color: 'text.disabled', fontSize: 32 }} />
                  <Typography variant="body2" color="text.secondary">
                    Your uploaded document will appear here.
                  </Typography>
                </Box>
              )}

              <Divider />
              <Stack direction="row" spacing={1.25} alignItems="flex-start">
                <Typography aria-hidden="true" sx={{ color: 'success.main', lineHeight: 1.5 }}>
                  ●
                </Typography>
                <Box>
                  <Typography variant="body2" fontWeight={700}>
                    Private by default
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    Files are read in your browser and are not uploaded to a server.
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
              <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={2}>
                <Box>
                  <Typography variant="h6" fontWeight={700}>
                    Ask your document
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    {uploadedDocument
                      ? `Questions about ${uploadedDocument.name}`
                      : 'Upload a document to start a conversation'}
                  </Typography>
                </Box>
                {uploadedDocument && (
                  <Chip size="small" color="success" variant="outlined" label="Ready" />
                )}
              </Stack>
            </Box>

            <Stack spacing={2} sx={{ p: { xs: 2, sm: 3 }, flexGrow: 1 }}>
              <Alert severity="info" icon={<AutoAwesomeRoundedIcon fontSize="inherit" />}>
                Questions are saved in this chat, but AI-generated answers need a backend connection.
              </Alert>

              {!uploadedDocument ? (
                <Box
                  sx={{
                    flexGrow: 1,
                    display: 'grid',
                    placeItems: 'center',
                    textAlign: 'center',
                    px: 2,
                  }}
                >
                  <Stack alignItems="center" spacing={1.5} maxWidth={360}>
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
                      Start with a document
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      Upload a text file or PDF, then ask questions about its contents.
                    </Typography>
                    <Button
                      variant="contained"
                      startIcon={<CloudUploadOutlinedIcon />}
                      onClick={() => fileInputRef.current?.click()}
                    >
                      Upload a document
                    </Button>
                  </Stack>
                </Box>
              ) : messages.length === 0 ? (
                <Box
                  sx={{
                    flexGrow: 1,
                    display: 'grid',
                    placeItems: 'center',
                    textAlign: 'center',
                    px: 2,
                  }}
                >
                  <Stack alignItems="center" spacing={2} maxWidth={520}>
                    <Typography variant="h5" fontWeight={700}>
                      What would you like to know?
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      Ask a question or choose a suggestion to get started.
                    </Typography>
                    <Stack direction="row" flexWrap="wrap" justifyContent="center" gap={1}>
                      {SUGGESTED_QUESTIONS.map((question) => (
                        <Chip
                          key={question}
                          label={question}
                          variant="outlined"
                          clickable
                          onClick={() => setDraft(question)}
                        />
                      ))}
                    </Stack>
                  </Stack>
                </Box>
              ) : (
                <Stack spacing={2} sx={{ flexGrow: 1, alignItems: 'flex-end' }}>
                  {messages.map((message) => (
                    <Paper
                      key={message.id}
                      elevation={0}
                      sx={{
                        maxWidth: 'min(80%, 600px)',
                        px: 2,
                        py: 1.25,
                        bgcolor: 'primary.main',
                        color: 'common.white',
                        borderRadius: '16px 16px 4px 16px',
                      }}
                    >
                      <Typography variant="body2">{message.text}</Typography>
                    </Paper>
                  ))}
                </Stack>
              )}
            </Stack>

            <Box
              component="form"
              onSubmit={handleSubmit}
              sx={{ p: { xs: 2, sm: 3 }, pt: 0 }}
            >
              <Stack direction="row" spacing={1} alignItems="flex-end">
                <TextField
                  fullWidth
                  multiline
                  maxRows={4}
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  disabled={!uploadedDocument}
                  placeholder={
                    uploadedDocument ? 'Ask a follow-up question...' : 'Upload a document to ask questions'
                  }
                  inputProps={{ 'aria-label': 'Your question' }}
                  sx={{ '& .MuiOutlinedInput-root': { bgcolor: 'background.paper' } }}
                />
                <Button
                  type="submit"
                  variant="contained"
                  aria-label="Send question"
                  disabled={!uploadedDocument || !draft.trim()}
                  sx={{ minWidth: 52, height: 52, px: 1.5 }}
                >
                  <SendRoundedIcon />
                </Button>
              </Stack>
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ display: 'block', mt: 1, textAlign: 'center' }}
              >
                Uploaded content stays in this browser session.
              </Typography>
            </Box>
          </Paper>
        </Stack>
      </Container>
    </Box>
  );
}

export default App;
