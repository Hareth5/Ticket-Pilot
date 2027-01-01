# TicketPilot

A customer-support ticket system built with **FastAPI**, **React**, **TypeScript**, and **PostgreSQL**. Customers submit issues, agents work through team queues, and administrators manage support teams, agents, categories, and knowledge-base articles.

Local AI classification uses **Qwen3 4B Q4 through Ollama**. Knowledge-base ingestion and internal similarity search use **all-MiniLM-L6-v2** embeddings and **pgvector**.

## Features

- Customer registration, login, refresh sessions, and logout.
- Ticket creation using a subject and description.
- Customer ticket history, conversations, and confirmation or reopening of resolved tickets.
- Agent team queues, ticket claiming, public replies, internal notes, and status history.
- Admin management of teams, agents, categories, and knowledge-base articles.
- Admin ticket statistics and response/closure timing for closed tickets.
- Background AI classification of category, priority, sentiment, and summary.
- Background article chunking and embedding, with processing status.
- Internal retrieval of up to five published, ready article chunks above a configurable similarity threshold.

**Development status:** classification integration is implemented, but final verification with the real local model is pending. Agent correction of AI classification and grounded reply drafting are still under development. Background tasks run inside FastAPI; interrupted tasks do not have a durable retry queue. Re-save an article to process it again.

## Architecture

The React client calls the FastAPI REST API. The backend uses routers, schemas, models, and services, with PostgreSQL as its database. Ollama runs as a separate local service.

```text
Ticket-Pilot/
  backend/
    app/             # API, models, schemas, and services
    alembic/         # Database migration history
    scripts/         # Optional local demo data
    tests/
  frontend/
    src/             # React pages and features
```

## Requirements

- Python 3.11 or later, with a compatible PyTorch/sentence-transformers build.
- Node.js 22.12 or later and npm.
- PostgreSQL with the server-side pgvector extension installed.
- Ollama and enough disk space for the Qwen3 model (approximately 2.6 GB), Python dependencies, and the embedding model.
- Internet access for installing dependencies and downloading models the first time.
- A modern web browser.

Install pgvector using its [official instructions](https://github.com/pgvector/pgvector#installation). Installing the Python `pgvector` package does not install the PostgreSQL extension. Install Ollama from [ollama.com](https://ollama.com/download).

## Installation

```bash
git clone https://github.com/Hareth5/Ticket-Pilot.git
cd Ticket-Pilot
cd backend
python -m venv .venv
```

Activate the environment on Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

On macOS/Linux:

```bash
source .venv/bin/activate
```

Install backend dependencies:

```bash
python -m pip install -r requirements.txt
```

Copy `backend/.env.example` to `backend/.env`. On PowerShell:

```powershell
Copy-Item .env.example .env
```

On macOS/Linux, use `cp .env.example .env`. Generate a JWT secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put that value into `JWT_SECRET` and configure your own database credentials:

```env
DATABASE_URL=postgresql+asyncpg://ticketpilot:YOUR_DATABASE_PASSWORD@localhost:5432/ticketpilot
JWT_SECRET=YOUR_GENERATED_SECRET
CORS_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173"]
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=qwen3:4b-q4_K_M
AI_CONFIDENCE_THRESHOLD=0.60
KB_SIMILARITY_THRESHOLD=0.50
```

Encode special characters in database URL credentials. Keep `.env` private.

## Database Setup

Start PostgreSQL. Open `psql` or pgAdmin as a database administrator and create a local account and database. Replace the example password:

```sql
CREATE USER ticketpilot WITH PASSWORD 'YOUR_DATABASE_PASSWORD';
CREATE DATABASE ticketpilot OWNER ticketpilot;
```

Connect to the new `ticketpilot` database as a database administrator and enable pgvector:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

From `backend/`, with the Python environment activated:

```bash
python -m alembic upgrade head
```

Migrations create the tables and apply the schema changes, including nullable teams during AI classification and unique team names. They do not create users or support teams.

## Local AI Setup

Start Ollama, then download the selected model:

```bash
ollama pull qwen3:4b-q4_K_M
ollama list
```

If the Ollama service is not running, run `ollama serve` in a separate terminal. On Windows the desktop app normally starts the service. The API uses port `11434` by default.

The embedding model `all-MiniLM-L6-v2` downloads automatically the first time the backend loads it and is then cached locally. If it cannot load, the API can still start, but article processing will fail until the model becomes available.

## Run

From `backend/`, with the environment activated:

```bash
python -m uvicorn app.main:app --reload
```

- Backend: http://localhost:8000
- API documentation: http://localhost:8000/docs
- Database health check: http://localhost:8000/health

In a second terminal, from `frontend/`:

```bash
npm ci
npm run dev -- --port 5173 --strictPort
```

Open http://localhost:5173. The frontend defaults to `http://localhost:8000`. To change that address, copy `frontend/.env.example` to `frontend/.env.local`, edit `VITE_API_URL`, and restart Vite. Add the frontend origin to backend `CORS_ORIGINS` if you change its host or port.

## First Admin and Support Team

1. Use **Create an account** in the frontend to register your own account. Registration creates a customer account.
2. As the database administrator, run the following in the `ticketpilot` database, replacing the email with your registered email:

   ```sql
   UPDATE users SET role = 'admin'
   WHERE email = 'your-admin@example.com';

   INSERT INTO teams (id, name)
   VALUES (gen_random_uuid(), 'Customer Support');
   ```

   Run the team insertion once on a fresh database. There are no shared admin credentials.

3. Sign out and sign in again. Your account opens the admin interface.
4. Create an agent in **Customer Support**, then create active categories assigned to staffed teams. You can add more teams and agents through administration.
5. Create knowledge-base articles and check their processing status before using retrieval.

Keep the exact team name **Customer Support**. AI failure or confidence below `0.60` routes tickets there with `medium` priority. Low-confidence tickets have no category until reviewed. The admin API prevents renaming or deleting this team and prevents duplicate team names.

For a customer account, register a separate user. Agent accounts are created by the admin and use the same login screen. Agents must belong to a team.

## Ticket Workflow

Customers submit a subject and description. The ticket starts without a category or team while classification runs in the background. A successful classification assigns the category's team and model-selected priority. AI summary and sentiment are available to agents only.

Agents claim open tickets, moving them to `in_progress`. The assigned agent can request customer input (`waiting_on_customer`) or mark the issue `resolved`. A customer reply resumes a waiting ticket. Customers can confirm a resolved ticket as `closed` or reopen it when its assigned agent remains eligible. Closed tickets are final.

## Demo Data

`backend/scripts/seed_demo_tickets.py` is an older local helper that creates
synthetic tickets rather than real AI classification results. It assumes a
specific demo-team ID and may conflict with a manually created Customer Support
team under the new unique-name rule. Use the normal customer form for a fresh
installation; this helper needs adaptation before using it with that setup.

## Development Checks

From `backend/`:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```

Some PostgreSQL integration tests are opt-in; see [backend test instructions](backend/README.md). Tests use mocked model responses rather than requiring local Qwen3 inference.

From `frontend/`:

```bash
npm run build
npm run lint
```

## Troubleshooting

- **Database unavailable / invalid password:** confirm PostgreSQL is running and `DATABASE_URL` matches your account and database.
- **Extension vector is not available:** install pgvector on the PostgreSQL server and enable it in the application database.
- **Could not reach the server:** start FastAPI and check `VITE_API_URL`, the backend port, and `CORS_ORIGINS`.
- **Classification fails:** check `ollama list`, the Ollama service, `OLLAMA_MODEL`, and the existing Customer Support team.
- **Article status failed:** check the embedding model download/availability, then save the article again.

Detailed backend notes are in [backend/README.md](backend/README.md); some older workflow descriptions there predate the current AI integration. Use this root guide for fresh setup.
