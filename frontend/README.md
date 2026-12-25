# Morrow frontend

The frontend is the Next.js App Router client for the Morrow AI Chatbot. It
provides sign-in, streamed chat, conversation history, preferences, prompt
presets, and feedback. See the [root README](../README.md) for the architecture,
backend setup, API reference, migrations, and deployment instructions.

## Local development

From this directory, copy `.env.example` to `.env.local` and set the Supabase
project URL and browser publishable/anon key. Set
`NEXT_PUBLIC_API_BASE_URL` to the FastAPI origin (default:
`http://localhost:8000`). Do not put service-role or Gemini keys in frontend
environment variables.

```powershell
npm.cmd ci
npm.cmd run dev
```

Open `http://localhost:3000`. The backend and Supabase Auth must also be
configured for sign-in and API features to work.

## Verification

```powershell
npm.cmd run lint
npm.cmd exec -- tsc --noEmit
npm.cmd run build
```
