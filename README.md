# AskTheDocs

Ask questions about PDFs, Word documents, and text files. Compare selected documents, inspect the retrieved passages, and share files with a study group. Conversations can be renamed, exported as text, or deleted.

[Web application](https://askthedocs-theta.vercel.app/) · [API health](https://askthedocs.onrender.com/health) · [Local setup](#local-setup) · [Verification](#verification)

## Project history

Manish Sapkota and Sushan Paudel built AskTheDocs for CEG 7370 Distributed Computing at Wright State University in summer 2026. Manish led backend and AI/data development. Sushan led frontend development. The [team page](frontend/src/pages/AboutPage.tsx) and Git history document the original collaboration.

Manish continues the project independently on `portfolio/production-upgrade`. This branch adds shared document authorization, startup configuration checks, credential validation, bounded uploads, usage limits, and an updated Gemini integration. The deployed application may differ from this branch.

## How a question gets answered

```mermaid
flowchart LR
    UI[React and TypeScript] --> API[FastAPI]
    API -->|Save original| Files[Local uploads]
    API -->|Schedule| Task[In-process background task]
    Task -->|Read| Files
    Task -->|Text chunks| Emb[OpenAI embeddings]
    API -->|Question| Emb
    Emb -->|Question vector| API
    Emb -->|Chunk vectors| Task
    Task -->|Text and vectors| DB[(PostgreSQL and pgvector)]
    API -->|Authorized cosine search| DB
    DB -->|Excerpts| API
    API -->|Question and excerpts| GPT[OpenAI chat]
    API -. Optional fallback .-> Gemini[Google Gemini]
```

1. **Upload.** The [document route](backend/app/routes/documents.py) checks the file and records its owner. The API returns a pending document while a background task processes it.
2. **Index.** The [processor](backend/app/worker/processor.py) reads PDF pages, DOCX paragraphs, or UTF-8 text. It splits text into non-overlapping blocks of up to 500 words. OpenAI's `text-embedding-3-small` produces a 1,536-dimensional vector for each block.
3. **Retrieve.** The [conversation route](backend/app/routes/conversations.py) embeds the question. PostgreSQL ranks chunks by cosine distance. Default search covers the user's own documents. Explicit selections can include files shared through a group. The API also accepts a group scope.
4. **Generate.** For a single document, default search, or a group, the backend requests up to three matches. For multiple selections it interleaves each document's first chunk and closest matches. It sends that context and the question to `gpt-4o-mini`.
5. **Review.** The backend saves the messages and returns the answer and source excerpts together. Sources show retrieved context. Check the excerpts before relying on a claim. Only PDFs retain actual page numbers. The generation prompt omits prior conversation turns.

## Local setup

Use Python 3.11, Node.js 22.13+ on the 22.x line, npm, and a development PostgreSQL database with pgvector. The commands below assume a macOS or Linux shell.

> **Database prerequisite:** The [base schema](backend/app/db/schema.sql) and [group migration](backend/migrations/week8_groups.sql) are incomplete for a fresh database. An existing development schema must also include `users` with UUID `id`, unique `email`, and `password_hash`, plus `user_id` ownership references on `documents` and `conversations`. The group migration depends on `users`. A complete bootstrap migration is planned.
>
> Use a separate development database. Startup marks all documents in the processing state as failed.

### Backend

```sh
git clone --branch portfolio/production-upgrade https://github.com/imaniespk/askthedocs.git
cd askthedocs
python3.11 -m venv .venv
source .venv/bin/activate
cd backend
python -m pip install -r requirements.txt
cp -n .env.example .env
```

Edit [the example settings](backend/.env.example) in your local `backend/.env` copy. Keep secrets out of Git and the frontend.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection URI for the development database |
| `OPENAI_API_KEY` | Required for document and question embeddings and primary generation |
| `JWT_SECRET` | Generate a random secret per environment with `openssl rand -hex 32`. Rotation invalidates existing tokens. |
| `JWT_EXPIRE_MINUTES` | Access token lifetime, default 60 minutes |
| `CORS_ORIGINS` | Comma-separated frontend origins without spaces, default `http://localhost:5173` |
| `GEMINI_API_KEY` | Optional secret enabling answer generation fallback |
| `GEMINI_MODEL` | Fallback model, default `gemini-3.5-flash-lite` |

From `backend/`, run `python -m uvicorn app.main:app --reload`. Open [API docs](http://localhost:8000/docs) or [health](http://localhost:8000/health). The health endpoint reports the API version and process availability.

### Frontend

In a second terminal starting at the repository root:

```sh
cd frontend
npm ci
cp -n .env.example .env
npm run dev
```

Open [localhost:5173](http://localhost:5173). The [Axios client](frontend/src/api/client.ts) uses `VITE_API_URL`, which defaults in the example to `http://localhost:8000`.

## Access and data handling

Passwords are hashed with bcrypt. The browser stores a signed JWT in local storage and sends it as a Bearer token. The [read policy](backend/app/db/document_access.py) checks ownership or current group membership. Revoking access prevents future retrieval of shared excerpts. Previously saved answer text remains in the conversation.

OpenAI receives document chunks and questions for embedding. Answer generation sends the question and retrieved text to OpenAI. When configured, Gemini receives that prompt after a connection failure, timeout, HTTP 408, rate limit, or server error. Each generation attempt has a 30-second deadline. Embedding failures have no fallback. Use non-sensitive example documents for demos. Live requests can incur provider charges.

### Usage limits

Login and registration share 15 attempts per client IP per minute. Configure
trusted proxy addresses in Uvicorn before relying on forwarded client IPs.
Each account gets 180 authenticated requests per minute, 10 upload attempts
per hour and 10 questions per minute with a rolling 100-question daily limit.
Upload attempts include rejected files. Questions count once authorized for
embedding, including provider failures. HTTP 429 responses include `Retry-After`
in seconds. See `backend/.env.example` for configurable defaults.

Each question allows 4,000 characters and five selected documents. Retrieved
text is limited to 100,000 UTF-8 bytes and answers to 1,024 output tokens.
Documents exceeding 100 chunks enter the error state before embedding.
Counters reset on restart and apply separately to each process. Use shared
counters for multiple workers and independent provider spending controls.

Uploads default to 10 MiB per file. DOCX archives are limited to 1,000 entries and 50 MiB unpacked. Image-only PDFs require OCR outside this application.

## Verification

Run from the repository root after installing dependencies. Backend tests use synthetic data and mock provider calls. SQLite tests cover access predicates but omit vector ranking. Live PostgreSQL, pgvector, and provider behavior require separate integration checks.

```sh
(cd backend && ../.venv/bin/python -m unittest discover -s tests -v)
(cd frontend && npm run lint)
(cd frontend && npm run build)
```

For a manual check, upload a sample document containing a unique date. Ask for the date using different wording, open the source excerpt, and compare it to the original. Share the document with a second test account and verify that revoking access removes it from subsequent retrieval.

## Deployment and limitations

- [Render](render.yaml) runs Uvicorn from `backend/` with `ENV=production`. Supply the database URL, JWT secret, OpenAI key, and allowed frontend origin through the service environment. Add the optional Gemini key there only when intended.
- [Vercel](frontend/vercel.json) serves the single-page application from `frontend/`. Set `VITE_API_URL` to the deployed backend before building.
- PostgreSQL stores metadata, extracted text, embeddings, group membership, and chat history. Originals remain in `backend/uploads/`. The Render configuration has no persistent disk, so redeployments can break file previews.
- Background processing runs inside the API process. Planned improvements include durable jobs, private object storage, reproducible migrations, and measured retrieval quality.

### Profile and password changes

Apply [account_security.sql](backend/migrations/account_security.sql) before deploying
the account routes. It adds a version counter to each user. Changing a password
requires the current password, increments the counter, and issues a new token for
the current session. Other sessions are rejected on their next authenticated request.
Email recovery is not enabled.
