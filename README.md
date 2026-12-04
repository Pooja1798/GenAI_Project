# React + MUI Starter

A React document-chat UI using Material UI and Vite. Upload `.txt` and text-based
`.pdf` files, then enter questions in the conversation panel. PDF text is
extracted in the browser; scanned PDFs that need OCR are not supported.

## Requirements

- Node.js 24 or newer (see `.nvmrc`)
- npm

The project requires Node.js 24 or newer for the current PDF.js release.

The chat UI records questions locally. Connect an AI backend to generate
document-grounded answers.

## Getting started

```sh
nvm use
npm install
npm run dev
```

Create a production build with `npm run build`, or serve the build locally with
`npm run preview`.