# Morrow — AI Chatbot

A full-stack conversational assistant built with Next.js, FastAPI, Supabase Auth
and PostgreSQL, and Google's Gemini API. Conversations stream incrementally over
Server-Sent Events (SSE); durable history, preferences, and feedback are stored
in PostgreSQL.

> **Program requirements:** The Labmentix evaluation rubric was not available
> during implementation. Confirm whether it mandates a particular framework,
> database, or transport (for example Flask, MongoDB, or Socket.IO) before
> submission.

## Engineering highlights

- **Supabase JWT authentication:** the browser signs in with Supabase Auth and
  sends the short-lived access token to FastAPI. The API verifies asymmetric
  ES256/RS256 JWTs against Supabase JWKS (or legacy HS256 when explicitly
  configured).
- **User-scoped data:** thread access and feedback are checked against the
  authenticated subject; foreign and missing resources are not distinguishable
  through the thread API.
- **Idempotent streamed turns:** a client-generated idempotency key protects
  retries. Assistant rows link to their user turn with `reply_to_message_id`,
  backed by a partial unique index. User turns commit before generation;
  assistant turns commit only after a clean stream.
- **Bounded long conversations:** context assembly uses a
  `summary_until_message_id` watermark, summarizes older unsummarized turns
  when the token budget is exceeded, and preserves recent messages verbatim.
- **Feedback without N+1 reads:** each thread detail loads the current user's
  message feedback in one query; ratings can be upserted or removed.
- **Thread export:** owners can download a conversation as Markdown or JSON,
  including message timestamps and their feedback ratings.
- **Custom prompt presets:** users can save reusable system prompts and bind
  them to threads; deleting a preset safely restores each thread's built-in style.
- **API hardening:** per-user chat rate limiting, explicit CORS origins, security
  response headers, and a 64 KiB request-body limit (including chunked bodies).
- **Safe, responsive client:** Markdown is rendered with `react-markdown` and
  `remark-gfm` without raw HTML; the browser parses SSE from a buffered
  `ReadableStream`, supports abort/retry, and caches preferences locally.

## Architecture and data flow

```text
                         Supabase Auth
                      (sign-in / JWT issue)
                            ^       |
                            |       | Bearer access token
                            |       v
+------------------+   REST + SSE   +-----------------------+
| Next.js browser  | -------------> | FastAPI /api/v1        |
| App Router       | <------------- | auth, threads, chat,   |
| chat + settings  |  JSON / SSE    | feedback, rate limits |
+------------------+                +-----------+-----------+
        |                                       |       |
        | preference cache                      |       | async streaming /
        v                                       v       | summarization
  browser localStorage                 Supabase PostgreSQL  v
  (fast theme hydration)               (SQLAlchemy + Alembic) Google Gemini
```

### Stack

| Layer | Technology |
| --- | --- |
| Web client | Next.js App Router, React, TypeScript, Tailwind CSS |
| Authentication | Supabase Auth; Supabase-issued JWTs verified by FastAPI |
| API | FastAPI, Pydantic, SQLAlchemy async |
| Database | Supabase PostgreSQL, managed with Alembic |
| Model | Google Gemini via `google-genai` async streaming |
| Streaming | HTTP POST + SSE, parsed with `fetch()` and `ReadableStream` |

### Database model and migrations

Supabase Auth owns account credentials and identity. The application stores the
authenticated UUID as `user_id` rather than duplicating passwords or auth
records.

```text
user_preferences (user_id PK)
prompt_presets (id PK, user_id, name, system_prompt)
threads (id PK, user_id, preset_id FK, summary, summary_until_message_id)
  └── messages (id PK, thread_id FK, idempotency_key, reply_to_message_id)
        └── message_feedback (id PK, message_id FK, user_id, rating, comment)
```

- `user_preferences` stores the assistant name, theme, and default category.
- `prompt_presets` stores user-owned custom system prompts. Thread assignment is
  optional and deletion sets `threads.preset_id` to null.
- `threads` stores the built-in persona category, optional prompt preset, and
  rolling summary watermark. A bound custom prompt takes precedence over the
  built-in category while generating replies.
- `messages` stores user/assistant turns. A partial unique index on
  `reply_to_message_id` limits a user turn to one persisted assistant reply.
- `message_feedback` has a unique `(user_id, message_id)` pair and permits only
  ratings `1` and `-1`.
- The initial migration creates the schema; `4f61ad8c25b0` adds the reply link,
  assistant-role constraint, and partial unique index; `9a1f2c7d4b8e` adds
  prompt presets and optional thread bindings.

## API reference

All application endpoints except `GET /health` require:

```http
Authorization: Bearer <Supabase access token>
```

Base path: `/api/v1`. UUIDs in paths are scoped to the authenticated user.

| Method | Path | Purpose / behavior |
| --- | --- | --- |
| `GET` | `/health` | Process health check; returns `{"status":"ok"}`. Does not probe the database or Gemini. |
| `GET` | `/preferences` | Get or initialize the current user's preferences. |
| `PATCH` | `/preferences` | Update one or more of `bot_name`, `theme`, `default_category`; null/empty updates are rejected. |
| `POST` | `/presets` | Create an owned system-prompt preset (`name` up to 80 and `system_prompt` up to 4000 characters). Returns `201`. |
| `GET` | `/presets` | List owned presets, newest updates first. |
| `PATCH` | `/presets/{preset_id}` | Update an owned preset's name and/or system prompt. |
| `DELETE` | `/presets/{preset_id}` | Delete an owned preset; bound threads fall back to their built-in category. Returns `204`. |
| `POST` | `/threads` | Create a thread. `title`, `category`, and `preset_id` are optional; omitted category inherits the user's default. A foreign or missing preset returns `404`. Returns `201`. |
| `GET` | `/threads?limit=50&offset=0` | List owned threads, newest activity first (`limit` 1–100). |
| `GET` | `/threads/{thread_id}` | Get an owned thread and ordered messages, including this user's feedback per assistant message. |
| `GET` | `/threads/{thread_id}/export?format=markdown` | Download an owned thread as Markdown. Use `format=json` for the JSON export; both include message timestamps and feedback. |
| `PATCH` | `/threads/{thread_id}` | Update a non-empty `title`, `category`, and/or optional `preset_id`; set `preset_id` to null to unbind a preset. |
| `DELETE` | `/threads/{thread_id}` | Delete an owned thread and its dependent messages/feedback. Returns `204`. |
| `POST` | `/threads/{thread_id}/messages` | Submit a user message and stream the assistant response as SSE. |
| `PUT` | `/messages/{message_id}/feedback` | Upsert a rating (`1` or `-1`) and optional comment (up to 1000 characters) for an owned assistant message. |
| `DELETE` | `/messages/{message_id}/feedback` | Remove the current user's rating. Returns `204`; inaccessible/missing feedback returns `404`. |

Message creation accepts `content` (1–8000 non-whitespace characters) and an
optional `idempotency_key` (1–128 characters). Reusing a key with different
content returns `409`. If a stream is interrupted, retry with the same key;
the saved user message is reused. User-message feedback returns `422`; missing
or foreign messages return `404`.

### SSE protocol

The chat endpoint responds with `Content-Type: text/event-stream`,
`Cache-Control: no-cache`, and `X-Accel-Buffering: no`. Each event is a JSON
object in a `data:` frame terminated by a blank line:

```text
data: {"type":"user_saved","message":{"id":"…","role":"user","content":"…"}}

data: {"type":"chunk","content":"Hello"}

data: {"type":"done","message":{"id":"…","role":"assistant","content":"Hello there"}}

data: {"type":"error","code":"provider_error","message":"The model request failed"}
```

`user_saved` confirms the durable user turn; `chunk` carries incremental text;
`done` includes the persisted assistant message. An `error` frame ends an
unsuccessful generation; partial assistant text is not persisted.

Example:

```sh
curl -N https://YOUR_API_HOST/api/v1/threads/THREAD_UUID/messages \
  -H "Authorization: Bearer YOUR_SUPABASE_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"content":"Help me plan my week","idempotency_key":"client-generated-uuid"}'
```

## Local development

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Node.js 20.9+ and npm
- A Supabase project (Auth and PostgreSQL)
- A Google Gemini API key

### Configure and run the backend

From the repository root, copy `backend/.env.example` to `backend/.env` and
replace placeholders. Use the async SQLAlchemy driver in `DATABASE_URL`, for
example:

```text
DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@HOST:5432/postgres
SUPABASE_URL=https://YOUR_PROJECT.supabase.co
GEMINI_API_KEY=YOUR_GEMINI_API_KEY
```

URL-encode reserved characters in database credentials. For local PostgreSQL,
use its reachable host/port; when the API runs in Docker, `localhost` refers to
the container, not the host.

```powershell
cd backend
Copy-Item .env.example .env
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

The API is available at `http://localhost:8000`; OpenAPI docs are at
`http://localhost:8000/docs`. `backend/.env.example` documents the remaining
settings, including CORS, model/context budget, rate limit, and body-size limit.
`ALLOWED_ORIGINS` is a JSON array, for example
`["http://localhost:3000"]`.

### Configure and run the frontend

Copy `frontend/.env.example` to `frontend/.env.local` and set:

```text
NEXT_PUBLIC_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=YOUR_SUPABASE_PUBLISHABLE_OR_ANON_KEY
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
```

The Supabase anon/publishable key is intended for browser use; never put a
service-role key or Gemini key in a `NEXT_PUBLIC_` variable. Then:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm.cmd ci
npm.cmd run dev
```

Open `http://localhost:3000`. Add the local URL to Supabase Auth's allowed
redirect URLs if confirmation or recovery flows are enabled.

### Test and lint

```powershell
cd backend
uv run pytest
uv run ruff check .

cd ..\frontend
npm.cmd run lint
npm.cmd run build
```

To render the complete migration chain as PostgreSQL SQL without connecting to
a database, set a placeholder asyncpg URL and run:

```powershell
cd backend
$env:DATABASE_URL = "postgresql+asyncpg://user:password@localhost:5432/postgres"
uv run alembic upgrade head --sql
```

## Production deployment

Deploy in this order: **Supabase → Render → Vercel**.

### 1. Supabase: database and Auth

1. Create a Supabase project and configure the Auth providers and policies
   appropriate for the application.
2. Record the project URL and browser publishable/anon key. Configure Supabase
   Auth's Site URL and redirect allow-list for the eventual Vercel domain.
3. Obtain a PostgreSQL connection URI and convert it to the async SQLAlchemy
   form required by this API:
   `postgresql+asyncpg://...`.
   Use a Supabase direct connection when the host supports its network
   requirements, or a **session-mode** pooler URI where needed. Keep the
   database password secret.
4. The Render start command applies Alembic migrations before starting the API.
   Do not apply migrations concurrently from multiple replicas.

### 2. Render: FastAPI container

1. Create a Render Blueprint from this repository; `render.yaml` defines the
   Docker web service, health path, migration/start command, and environment
   contract.
2. Set the Blueprint's `sync: false` values:
   - `DATABASE_URL`: Supabase PostgreSQL URI using `postgresql+asyncpg`.
   - `SUPABASE_URL`: `https://<project-ref>.supabase.co`.
   - `GEMINI_API_KEY`: secret Google AI Studio key.
   - `ALLOWED_ORIGINS`: JSON array containing the exact frontend origin(s),
     e.g. `["https://your-app.vercel.app"]`.
3. `SUPABASE_JWT_AUDIENCE` defaults to `authenticated`. ES256/RS256 signing
   keys are resolved from Supabase JWKS. Set `SUPABASE_JWT_SECRET` only if the
   project uses legacy HS256 signing.
4. The service listens on Render's injected `PORT`; `/health` is the container
   and platform health check. Test it at `https://<service>.onrender.com/health`.
5. The Blueprint runs `alembic upgrade head` on each service start. This is
   convenient for a single-instance service, but concurrent deployments or
   multiple replicas can race migrations. For scaled production, run migrations
   once in a coordinated release/pre-deploy job, then start replicas without
   migration commands.

### 3. Vercel: Next.js client

1. Import the repository into Vercel and set the project **Root Directory** to
   `frontend`; retain Next.js framework defaults.
2. Add these environment variables for Preview/Production as appropriate:
   - `NEXT_PUBLIC_SUPABASE_URL`: Supabase project URL.
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY`: Supabase browser publishable/anon key;
     never use the service-role key.
   - `NEXT_PUBLIC_API_BASE_URL`: Render API origin, e.g.
     `https://<service>.onrender.com` (no `/api/v1` suffix; the client adds it).
3. Add the deployed Vercel URL to Supabase Auth's redirect allow-list.
4. Update Render's `ALLOWED_ORIGINS` to the exact Vercel origin, including
   `https://` and no trailing path; redeploy the API after changing it.
5. Sign in, load a thread, send a message, retry/stop a stream, and submit
   feedback to verify the end-to-end deployment.

## Operational notes and limitations

- The included Render manifest runs migrations at startup for a single service
  instance. Use a serialized migration job before scaling.
- `/health` is a liveness check only; it does not establish database or Gemini
  availability.
- Live cloud deployment requires project-owned Supabase, Gemini, Render, and
  Vercel accounts and credentials. No production secrets are included in this
  repository.
- The Labmentix rubric still needs confirmation for any framework/database/
  transport requirements not covered by this implementation.
