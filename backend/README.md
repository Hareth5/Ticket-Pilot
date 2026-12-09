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

The migration history has four revisions:

- `0001_revoked_tokens` creates the logout table on a fresh database, or adopts
  the existing table without deleting its records.
- `0002_application_tables` creates all ten application tables, enables pgvector,
  creates shared PostgreSQL enum types once, and creates the ticket-number
  sequence before the tickets table.
- `0003_refresh_tokens` creates login sessions and hashed refresh-token history.
- `0004_remove_optional_indexes` removes the four optional indexes on session
  ownership, expiration and refresh-token session references. Index selection is
  deferred until access patterns are reviewed. Primary-key and unique-constraint
  indexes remain in place to enforce record identity and uniqueness.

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
  Returns `access_token`, `refresh_token`, `refresh_expires_at` and
  `token_type: "bearer"`. Swagger uses `/api/auth/login`.
- `POST /api/auth/refresh`: JSON body containing `refresh_token`. No access token
  or password is needed. Returns a new token pair and consumes the submitted
  refresh token. The replacement retains the original session expiration.
- `GET /api/auth/me`: send `Authorization: Bearer <access_token>`. Returns the
  authenticated user's public profile and role. Passwords and password hashes
  are never included in profile responses.
- `POST /api/auth/logout`: send the same Bearer header, with no request body.
  Returns HTTP 204 and revokes the associated login session, including its
  refresh tokens and all access tokens issued by that login. Other independent
  logins remain valid. Missing, invalid or expired access tokens return 401.
- `GET /health`: checks the database with `SELECT 1`; returns `{"status":"ok"}`
  or HTTP 503 with `{"detail":"Database unavailable"}`.

Registration requires a nonblank full name and a password of at least eight
characters, at most 1024 characters. Password hashing uses Argon2id only.
Login verifies the stored hash without automatically replacing it.
Accounts with hashes from unsupported algorithms need their passwords
reset; stored hashes cannot be converted without the original password.
Email matching is case-insensitive, and new emails are stored lowercase.

Access tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES` (default: 60), capped
by the associated session's remaining lifetime. Every access token has a unique
`jti`, and tokens from new logins also carry a `sid` identifying the login session.
`get_current_user` checks revocation, session state and the user's current active
status against PostgreSQL. Existing unexpired access-only tokens without `sid`
continue to work until expiry/logout but cannot obtain refresh tokens; log in
again to start a refresh-enabled session. Tokens without `jti` require login again.

## Seven-day refresh sessions

`REFRESH_TOKEN_EXPIRE_DAYS` defaults to **7**. A login starts an absolute seven-day
session. Rotating a refresh token does not extend that deadline. Before the
deadline, the client can obtain a new access token without re-entering the password:

```http
POST /api/auth/refresh
Content-Type: application/json

{"refresh_token": "<refresh token returned by login or the latest refresh>"}
```

Both login and refresh return:

```json
{
  "access_token": "<signed JWT>",
  "refresh_token": "<opaque random token>",
  "refresh_expires_at": "<original session expiration in UTC>",
  "token_type": "bearer"
}
```

The refresh token has 384 random bits and is not a JWT. PostgreSQL stores only
its SHA-256 digest. Consumed hashes remain until session expiration so replay
can be detected. Sessions and rotation state survive server restarts.

Refresh rotation and logout lock the same session row, preventing concurrent
requests from creating multiple valid replacements. Reusing a consumed refresh
token returns 401 and revokes the entire associated session, including any
replacement token and access tokens. Other independent logins are unaffected.
Unknown, expired and revoked refresh tokens also return 401. An inactive user
cannot refresh; that session is revoked and the request returns 403.

Clients must serialize refresh requests and replace their saved refresh token
after each successful response. Do not automatically retry a refresh with the
old token: duplicate requests or a lost response can trigger reuse detection
and require login again. If an access token expires, use refresh; if the session
has expired or been revoked, log in again. Logout still needs a valid access
token, so refresh first if necessary, then logout with the returned access token.

Token pairs are returned as JSON for the existing Bearer API. Protect them as
credentials: use HTTPS in deployment and keep them out of URLs and logs. Browser
storage/cookie integration is a separate frontend decision. Login and refresh
responses include `Cache-Control: no-store` and `Pragma: no-cache`.

Apply `python -m alembic upgrade head` before running the new code. After a session
expires, its `auth_sessions` row may be deleted; its refresh-token history cascades.
Do not delete consumed hashes while their session is active, as they are needed
for reuse detection. Expired `revoked_tokens` rows may also be deleted.

Roadmap prerequisites: **BE-09** (access/refresh tokens, rotation and revocation),
**BE-08** (models/migrations), **BE-13** (transactional row locks), and **BE-19**
(expiration, replay, logout, and concurrent-request tests).

Reference: [OAuth security guidance on refresh-token rotation and replay](https://datatracker.ietf.org/doc/html/rfc9700#section-4.14.2).

### Reading the authentication code

1. `routers/auth.py` checks login credentials, then calls `create_login_tokens`.
2. `core/refresh_tokens.py` creates the seven-day session. Its shared
   `create_token_pair` function generates a refresh token, stages its hash in the
   database and builds the response. Login and refresh commit their own changes;
   this helper does not commit.
3. `core/security.py` signs access JWTs and caps their expiration at the session
   deadline. `core/dependencies.py` validates access tokens, revocations, session
   ownership/expiration and the user's active status for protected requests.
4. Refresh locks the session, checks the supplied token, marks it used, prepares
   a replacement pair and commits. Reusing an old token still revokes the session.
5. Logout locks and revokes that session and records access-token revocation in
   the same transaction. Other independent login sessions remain valid.

Refresh history, row locks and legacy access-token revocation are retained because
removing them would change replay detection, concurrent-request behavior or
compatibility. Models, API schemas and migration history are unchanged by this
simplification.

## Customer ticket endpoints

All three endpoints require `Authorization: Bearer <access_token>` and an active
customer account. Agents and admins receive 403 on these customer endpoints;
their support workflows will have separate endpoints later.

- `POST /api/tickets` returns 201 and a `TicketResponse`. Send only `subject`,
  `body`, and `category_id`:

  ```json
  {
    "subject": "Payment failed",
    "body": "My payment did not go through. Please help.",
    "category_id": "00000000-0000-0000-0000-000000000001"
  }
  ```

  Replace the example UUID with an existing active category ID. Its team receives
  the ticket; there is no AI routing or default team. Teams and active categories
  must already exist in the database; this step does not add management or seed
  endpoints. Missing, unknown, inactive or null categories return 422.
  The server sets customer identity, `open` status and `medium` priority. The
  ticket starts unassigned. PostgreSQL generates its unique readable number.
  Existing AI fields keep their model defaults; no AI processing runs.
- `GET /api/tickets?limit=20&offset=0` returns a JSON array of this customer's
  tickets, newest first, with UUID descending as a timestamp tie-breaker.
  `limit` defaults to 20 and must be 1–100; `offset` defaults to 0 and cannot be
  negative. Empty pages return `[]`. This response does not include a total count.
- `GET /api/tickets/{ticket_id}` returns the customer's own ticket. Both missing
  tickets and tickets owned by someone else return the same 404 response.
  Malformed UUIDs return 422.

Clients cannot submit identity, team, status, priority, assignment, number or AI
fields. Unknown input fields return 422. Ticket details contain the existing
ticket fields only; messages and audit history are not included in these routes.
No database migration is required.

`GET /api/categories` is also available to authenticated customers. It returns
active categories as an array of `{ "id": "...", "name": "..." }`, sorted by
name then ID, for the frontend ticket dropdown. Inactive categories and internal
team/description fields are excluded. An empty category list returns `[]`.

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
- `TicketCreate` accepts subject, body and a required category ID.
  The backend supplies customer identity, initial status/priority, routing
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

The ticket routes enforce customer role and record ownership. Schema boundaries
alone do not enforce authorization. No admin, message, knowledge-base or feedback
routes are exposed yet; their team and internal-note visibility rules remain for
those future endpoints.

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
and health checks. Ticket tests cover creation, routing, ownership isolation,
customer permissions, input validation, ordering and pagination. SQLite tests
emulate ticket-number assignment; the optional PostgreSQL check exercises the
real sequence. To run that check, set `TICKETPILOT_TICKET_TEST_URL` to a
`postgresql+asyncpg://...` test connection and run:

```text
python -m pytest tests/test_tickets.py -q
```

The PostgreSQL check creates and removes a random `ticket_test_...` schema. Its
database account needs permission to create schemas; application tables are not
modified. To verify your real local PostgreSQL connection, configure
its credentials and call `/health` against the running backend.

Migration tests also generate offline SQL. To run the PostgreSQL integration
tests, including concurrent refresh/logout checks, set
`TICKETPILOT_MIGRATION_TEST_URL` to a local PostgreSQL connection URL
whose account can create databases. The tests create and drop their own randomly
named databases; they never reset the database named in that URL. They verify
upgrade, downgrade, re-upgrade, vector dimensions, model alignment and preservation
of pre-existing logout records.
Refresh tests verify one winner under simultaneous rotation, persistent reuse
revocation across independent engines, logout/refresh races, and cascading
session/token deletion when an account is removed.
