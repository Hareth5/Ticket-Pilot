# TicketPilot backend

Requires Python 3.11 or later. Install runtime dependencies with
`python -m pip install -r requirements.txt`, configure `backend/.env` using
`.env.example`, then run `python -m uvicorn app.main:app --reload` from this
backend directory. Settings load the backend's `.env` regardless of the shell's
working directory. Environment variables take precedence.

## Database access

Use PostgreSQL installed directly on your computer. On Windows, its PostgreSQL
service must be running. No Docker service is required. Set `DATABASE_URL` in
`backend/.env` to your local server, database and PostgreSQL account.

Database access uses SQLAlchemy `AsyncSession` and the asyncpg PostgreSQL driver.
Use a URL such as
`postgresql+asyncpg://ticketpilot:password@localhost:5432/ticketpilot`.
Use the explicit `postgresql+asyncpg://` driver in `.env`. Special characters in
URL credentials must be encoded.

The database and account must exist on your local server. You can check the
credentials in pgAdmin, then check the backend connection through `/health`.
PostgreSQL error `28P01` means the configured password was rejected; correct the
credentials in `.env`. The example account and password are placeholders.

Each request gets its own async session through `get_db()`. Routes await queries,
commits and refreshes; sessions close after the request. Password hashing and
verification run in a worker thread so Argon2id does not block the event loop.

## Database migrations

Install the dependencies and apply the migration history from this backend directory:

```powershell
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m alembic current
```

Alembic uses `DATABASE_URL` from the same settings as the application. Credentials
stay in `.env`; `alembic.ini` contains no database password. Migration commands
work with the async PostgreSQL driver.

The migration history has two revisions:

- `0001_revoked_tokens` creates the logout table on a fresh database, or adopts
  the existing table without deleting its records.
- `0002_application_tables` creates all ten application tables, enables pgvector,
  creates shared PostgreSQL enum types once, and creates the ticket-number
  sequence before the tickets table.

The PostgreSQL server must have pgvector installed before upgrading to the
second revision. The local PostgreSQL 18 installation has pgvector 0.8.7 installed.
On another machine, follow the [pgvector installation instructions](https://github.com/pgvector/pgvector#installation).
Installing the Python `pgvector` dependency alone does not install the server extension.

Tables are created by migrations, not at application startup. These migrations
create the structure only; users can register afterward, while sample teams,
categories and knowledge-base articles require separate seed data.

For later model changes:

```powershell
python -m alembic revision --autogenerate -m "Describe the schema change"
# Review the generated upgrade() and downgrade() before applying them.
python -m alembic upgrade head
python -m alembic check
```

`check` reports whether the database matches the models. Shared enum types and
standalone sequences require explicit migration operations; autogeneration does
not manage every dependency automatically. The initial revision shows how to
create and drop them. Vector types are rendered with the correct Python import.

`python -m alembic downgrade -1` undoes the latest schema revision. Downgrading
the initial application revision deletes its application tables and their data;
use it only when you intend to undo that database structure. Rollback was tested
only on disposable databases, not on the project database.

The older files in `migrations/` are legacy SQL scripts. They are no longer needed
for a database managed by the Alembic history above.

## Authentication endpoints

- `POST /api/auth/register`: JSON body with `email`, `full_name` and `password`.
  Returns the public profile with HTTP 201. The server always creates an active
  customer with no team. Duplicate emails return 409. Extra fields such as
  `role`, `team_id` and `is_active` are rejected.
- `POST /api/auth/login`: OAuth2 form fields `username` (the email) and `password`.
  Returns `access_token` and `token_type: "bearer"`. `/api/auth/token` remains a
  deprecated alias for existing clients. Swagger uses `/api/auth/login`.
- `GET /api/auth/me`: send `Authorization: Bearer <access_token>`. Returns the
  authenticated user's public profile and role. Passwords and password hashes
  are never included in profile responses.
- `POST /api/auth/logout`: send the same Bearer header, with no request body.
  Returns HTTP 204 and immediately revokes that access token on the server.
  Reusing it for `/me` or another logout returns 401. Other login tokens remain
  valid. Missing, invalid or expired tokens return 401.
- `GET /health`: checks the database with `SELECT 1`; returns `{"status":"ok"}`
  or HTTP 503 with `{"detail":"Database unavailable"}`.

Registration requires a nonblank full name and a password of at least eight
characters, at most 1024 characters. Password hashing uses Argon2id only.
Login verifies the stored hash without automatically replacing it.
Accounts with hashes from unsupported algorithms need their passwords
reset; stored hashes cannot be converted without the original password.
Email matching is case-insensitive, and new emails are stored lowercase.

Access tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES` (default: 60). Users
log in again after expiration. Every new token has a unique `jti` identifier.
Tokens issued before this change lack that identifier and require a fresh login.
After calling logout, the client should discard its token. Revocations are stored
in PostgreSQL rather than process memory and are checked by `get_current_user`.
Expired revocation rows may be deleted once their `expires_at` has passed.

## Request schemas

Create and update requests reject unknown fields. Required text rejects empty
and whitespace-only input while preserving the original nonblank text.
`latency_ms` and `chunk_index` reject negative numbers. Suggestion `kind` is
restricted to `classification` or `draft_reply`.

Partial updates may omit unchanged fields. Fields backed by non-nullable
columns reject explicit nulls, and their generated JSON schemas advertise the
same rule. Apply updates with `model_dump(exclude_unset=True)`; genuinely
nullable fields retain explicit null so clients can clear them.

Schemas distinguish client inputs from administrative and server-owned data:

- `UserCreate` and `UserUpdate` contain only email and full name.
  `RegisterRequest` adds the password. `AdminUserCreate` and `AdminUserUpdate`
  separately hold administrative fields for future protected routes.
- `TicketCreate` accepts subject, body and an optional category hint.
  The backend must supply customer identity, initial status/priority, routing
  and AI fields. `TicketUpdate` accepts only status, priority, category and
  assignee for future workflow endpoints.
- Customer message schemas accept body only. Agent message schemas separately
  accept `is_internal_note`. Ticket identity comes from the route path and
  author identity must come from the authenticated user.
- Knowledge-base creation excludes `created_by`; feedback excludes `agent_id`
  and `suggestion_id`. These identities must be supplied by the future route
  implementation, rather than copied from a request body.
- Audit-event and AI-suggestion schemas are internal persistence inputs.
  `TicketEventCreate` includes both `old_value` and `new_value`.

These schema boundaries do not implement role, ownership, team or internal-note
visibility checks. No admin, ticket, message, knowledge-base or feedback routes
are exposed yet. Role-based authorization is the next implementation step.

## Configuration

`DEBUG` and `SQL_ECHO` default to false. SQL parameters remain hidden even when
SQL echo is enabled. Set these flags deliberately for local debugging.

`CORS_ORIGINS` is a JSON list of allowed frontend origins; it defaults to
`["http://localhost:5173"]`. For example:

```text
CORS_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173"]
```

## Tests

Install development dependencies with
`python -m pip install -r requirements-dev.txt`, then run from this directory:

```text
python -B -m pytest -q -p no:cacheprovider
```

Tests use an isolated async SQLite database and make no changes to your real
PostgreSQL database. They cover registration, login, logout, current user, Argon2id,
long passwords, Argon2id verification, validation, schema boundaries, CORS
and health checks. To verify your real local PostgreSQL connection, configure
its credentials and call `/health` against the running backend.

Migration tests also generate offline SQL. To run the two PostgreSQL integration
tests, set `TICKETPILOT_MIGRATION_TEST_URL` to a local PostgreSQL connection URL
whose account can create databases. The tests create and drop their own randomly
named databases; they never reset the database named in that URL. They verify
upgrade, downgrade, re-upgrade, vector dimensions, model alignment and preservation
of pre-existing logout records.
