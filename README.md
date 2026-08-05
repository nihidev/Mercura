# Mercura – Full-Stack Take-Home Challenge

Welcome! You've advanced to the stage where we want to understand how you approach a real-world full-stack engineering problem.

## Mission

Your task is to **design and build a simple web application** that allows users to upload PDF documents from construction specifications and extract project-related information using **Google Gemini**.

We want to see how you handle async workflows, manage scale, and think about maintainable architecture — all in the context of a realistic product feature.

---

## What to Build

Imagine you're part of a team that works on digitalizing construction specification documents.

Your goal is to:

- Let users upload one or more **PDFs** containing construction specs
- Extract structured information using Gemini, such as:
  - `Project ID`
  - `Project Name`
- Display the extracted information in a suitable user interface
- Let users **edit the extracted info** and **add comments**
- Ensure the UI remains **responsive and usable during the processing of specification files**
- Allow **multiple documents** to be uploaded and processed at the same time

You can think of this as a **mini production system**. What would you build if you were owning this feature?


- Process large documents (100s–1000s of pages) efficiently

---

## Tech Stack Provided

To help you get started, we provide:

- **Frontend**: React (Vite) + TypeScript  
- **Backend**: FastAPI + Python  
- **Gemini API Access**: API key and example PDF upload is provided in  `main.py`

You're free to use additional libraries or (AI) tools where you see fit. The goal is to showcase **how you tackle the problem**.

### This implementation

See [`PROJECT_CONTEXT.md`](PROJECT_CONTEXT.md) for product/architecture locks.

**Stack used:** hosted Supabase (Postgres + Storage + pgmq), separate Python worker, Gemini File API, SSE status stream, React Query.

#### 1. Supabase schema

```bash
supabase login
supabase link --project-ref <YOUR_PROJECT_REF>
supabase db push
```

Or run the SQL in `supabase/migrations/` in the SQL editor.

Enable the **pgmq** / Queues integration in the dashboard if the extension is not already available.

Fill `server/.env` from `server/.env.example` (DB URL + Storage S3 keys + `GOOGLE_API_KEY`).

**Security:** The Gemini API key that was hardcoded in the original `server/main.py` was exposed in git/conversation history. **Rotate it in Google AI Studio** and put only the new key in `.env`. Moving the old key into `.env` is not enough.

`CORS_ORIGINS` must list your frontend origin(s) (defaults cover local Vite). Wildcard `*` is rejected at API startup.

#### 2. Backend (two processes)

```bash
cd server
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
# other terminal:
python -m worker.main
```

#### 3. Frontend

```bash
cd app
npm i
cp .env.example .env
npm run dev
```

### Frontend (scaffold)

You can start the react frontend with:
````
cd app
npm i
npm run dev
````

### Server (scaffold)

You can start your server with the commands below. You might need to install some of the dependencies beforehand e.g. `pip install google-genai`.

````
cd server
uvicorn main:app --reload
````

The original `main.py` example used a static PDF and an inline Gemini call. The app now uses async upload → pgmq → worker → Gemini File API instead.

---

## How It Should Work

You decide the architecture and look of the app, but here are some key requirements:

- PDF uploads should **not block** the server or UI.
- The application needs to process large documents (100s–1000s of pages) efficiently. Large PDFs may take **minutes** — plan for that.

You can find example PDFs in the `specification_documents` dir.

Data should be persisted to local files or lightweight DB. That is up to you!


- Users should always have a clear view of:
  - What is processing
  - What is completed
  - If any errors occurred

Use Google Gemini to extract data from uploaded PDFs. You can prompt however you like.


## What We're Looking For

### Must-Haves

- Clean, maintainable code
- Clear, responsive, type-safe frontend UI
- Scalable and performant processing

### Nice-to-Haves

- Tests for key components
- Observability (e.g. logs, error handling)
- Data persistence (DB or file-based)
- Basic retry / error handling
- PDF preview or download options

## How We'll Evaluate

After your challenge, we’ll schedule a short session to discuss:

- Your approach and decisions
- What you’d do differently in production

We'll assess your submission based on:

- **Technical Execution**  
  Is the code functional and well-structured?

- **Architecture & Design**  
  Does the solution scale well? Can you explain tradeoffs.

- **Communication**  
  Can you clearly describe your design and decisions?

This challenge isn't about building *everything* — it's about how you **approach** real-world engineering problems.

---

We’re excited to see how you approach this — happy building!


