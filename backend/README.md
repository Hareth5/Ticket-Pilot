# TicketPilot backend

For a fresh installation, follow the current [root setup guide](../README.md).
The older endpoint notes below include historical workflow descriptions;
customer-selected categories have been replaced by background AI classification.
The migration history now runs through `0006_pending_ticket_team`.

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

## Ticket endpoints and team access

All ticket endpoints require `Authorization: Bearer <access_token>` and an active
account. Creation remains customer-only. The shared GET routes support customers
and agents; admins receive 403 pending a separate permission decision.

| Caller | GET list/detail scope | POST creation |
| --- | --- | --- |
| Customer | Own tickets | Allowed |
| Agent with a team | All current-team tickets, including unassigned and teammate-assigned tickets | 403 |
| Agent without a team | 403 with an explanation to contact an administrator | 403 |
| Admin | 403 | 403 |

Team/role/active status are loaded on every request, including requests using an
existing token. Missing and out-of-scope ticket IDs share the same 404 response.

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
  For agents it returns their team's queue: urgent, high, medium, low, then
  oldest creation time first and UUID ascending to break ties. All statuses are
  included unless filtered. Optional `status` and `priority` accept one enum value
  each and combine with AND, within the caller's authorised scope. Invalid values
  return 422. Example: `/api/tickets?status=open&priority=urgent&limit=20&offset=0`.
  The same optional filters can narrow a customer's own tickets without changing
  the existing default customer ordering.
  `limit` defaults to 20 and must be 1–100; `offset` defaults to 0 and cannot be
  negative. Empty pages return `[]`. This response does not include a total count.
- `GET /api/tickets/{ticket_id}` returns the customer's own ticket or an agent's
  team ticket. Missing tickets and tickets outside that scope return the same 404 response.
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
  `AdminUserCreate` requires a non-null team UUID for the agent role. The future
  admin creation endpoint must also check that the team exists. There is no admin
  creation route or database constraint change in this step; legacy teamless
  agents are denied ticket reads with 403.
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

The ticket routes enforce customer ownership and agent team membership. Schema boundaries
alone do not enforce authorization. Conversation routes enforce the same owner/team
scope and filter internal notes on the server. Admin, knowledge-base and feedback
routes remain future work.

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
customer permissions, input validation, ordering and pagination. Agent checks cover
same-team list/detail access, cross-team 404, teamless 403, teammate assignments,
priority/age/tie ordering, filters, pagination, current team/role changes, inactive
accounts and logout. Schema tests cover mandatory team IDs for agent creation. SQLite tests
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


Roadmap topics for agent access: BE-10 (authorization and visibility), BE-12
(filtering/sorting/pagination), BE-19 (permission and query tests), FE-10/FE-11
(state/effect cleanup), FE-15 (lists and filters), and FE-16 (401/403 behavior).
The queue uses manual refresh. Ticket details now include a conversation UI.
Assignment, workflow mutations, category/assignee filters, polling and AI remain future work.


## Ticket conversations

Both routes require active customer or agent credentials. Customers access only
owned tickets; agents access any current-team ticket regardless of assignee.
Admins and teamless agents receive 403; missing and out-of-scope tickets share
404. Existing tokens use the user's current database role/team/active state.

- `GET /api/tickets/{ticket_id}/messages?limit=20&offset=0`: JSON array, newest
  creation time first, UUID descending for ties. Limit defaults to 20 (1-100),
  offset defaults to 0 (non-negative); invalid pagination returns 422.
  Internal notes are excluded for customers BEFORE limit/offset. Reading remains
  available on resolved/closed tickets. Empty pages return `[]`, without counts.
- `POST /api/tickets/{ticket_id}/messages`: customer body `{"body":"Reply"}`;
  agent body `{"body":"Reply or note","is_internal_note":false}`. Agents may
  set the flag true for an internal note. Customers cannot supply the flag even
  as false. Whitespace-only/empty bodies, identity fields and unexpected fields
  return 422. Author identity always comes from authentication.
- POST returns 201 with `id`, `ticket_id`, `author_id`, `author_name`,
  `author_role`, `body`, `is_internal_note`, `created_at`. GET items have the same
  fields. Display names/roles reflect current user profiles; no author emails,
  passwords or hashes are exposed.
- Sending is allowed only in open/in_progress/waiting_on_customer. Resolved or
  closed returns 409 for both public replies and internal notes, without writes.
- In one transaction, lock/check the scoped ticket, insert the message and set
  ticket.updated_at in UTC. Its existing column is timestamp without time zone:
  compute UTC first, then remove tzinfo before passing the value to asyncpg.
  This preserves UTC wall time without a schema migration or local-time conversion. No status changes or audit events are produced by
  this stage. In particular, customer replies do not yet resume a waiting ticket;
  automatic transitions are explicitly deferred to the workflow implementation.
- The original ticket body stays separate and ticket detail still has no embedded
  messages. There are no message edit/delete endpoints or automatic polling.

`tests/test_ticket_messages.py` covers public exchanges, private-note filtering,
server-owned author identity, invalid input, status restrictions, cross-owner/team
access, current team/role checks, pagination/ties and transactional rollback.
Roadmap topics: BE-10/BE-11/BE-12/BE-13/BE-19 and FE-11/FE-13/FE-15/FE-16.


The opt-in PostgreSQL ticket integration test also posts customer/agent replies
and an internal note, checks persisted updated_at against the UTC clock, and
checks that customers cannot read the note. It runs in a temporary ticket_test_...
schema and removes that schema afterward; it does not modify application tickets.


## Assign to me

`POST /api/tickets/{ticket_id}/assign-to-me`, no request body, returns 200 with
TicketResponse. Only an active team agent can claim an open, unassigned ticket
from their current team. Customer/admin/teamless access is 403, missing/out-of-team
IDs are 404, and non-open or already-assigned tickets are 409. Repeating a claim
also returns 409. The actor/assignee always comes from auth.

The transaction locks the ticket, assigns the agent, changes open to in_progress,
updates naive-UTC updated_at, and inserts assigned/status_changed audit events.
If event persistence fails, all writes roll back. Concurrent PostgreSQL claims
are tested for one winner and exactly two events. No reassign, general status
mutation or audit-read endpoint is added.

`tests/test_ticket_assignment.py` covers eligibility, access, repeated claims,
existing assignments and rollback. The existing opt-in PostgreSQL test now also
runs simultaneous claims from two agents in its temporary isolated schema.


## Admin agent accounts

GET /api/admin/stats provides ticket counts by status and category, plus
average first public agent reply and creation-to-closure duration for closed
tickets. Tickets without a first agent reply do not enter the response average.

Knowledge-base articles use GET/POST /api/kb/articles and PUT/DELETE
/api/kb/articles/{id}. Customers read published articles. Agents and admins
read drafts too. Only admins create, edit, publish and delete articles.
Articles require an existing category. Changes to title, content or category
clear old chunks so stale source text cannot be used. Embedding ingestion
belongs to the AI stage.

Admins manage categories through GET and POST /api/admin/categories and PATCH
/api/admin/categories/{category_id}. Creation requires a team with an active
agent. The category keeps that team after creation. Admins can edit its name,
description and active status. Inactive categories disappear from the customer
ticket form, while existing tickets retain their category.

GET /api/admin/users lists agent accounts across teams, including inactive
accounts, newest first. It returns UserResponse records without credentials.

Active admins can use POST /api/admin/users with full_name, email, password and a
required existing team_id. The server creates an active agent; role/is_active and
other unexpected fields return 422. Name/email lengths and password constraints
match registration. Unknown team IDs return 422; duplicate normalized emails
return 409. Hashing uses Argon2id in a worker thread. A failed unique-constraint
race is rolled back and reported as 409. Success returns 201 UserResponse without
password/hash and does not alter the caller's admin login.

GET /api/admin/teams returns team id/name options sorted by name and UUID.
The optional `eligible_for_categories=true` filter lists only teams with an
active agent. Agent assignment continues to use the full list.

POST /api/admin/teams creates a team with a name and no agents. PATCH
/api/admin/teams/{team_id} can rename it. DELETE /api/admin/teams/{team_id}
returns 409 if any accounts, categories or tickets are linked to the team.

PATCH /api/admin/users/{agent_id} accepts partial changes to full_name, email,
team_id and is_active. An active agent cannot be moved or disabled if this
would leave their team without an active agent. A move or deactivation
redistributes non-closed tickets within their existing team, one at a time,
to the active agent with the fewest non-closed tickets. The oldest account
wins ties. Resolved tickets are included because customers can reopen them.
The account change, assignments and admin-actor audit entries commit together.
Ticket statuses and teams are preserved. Account deletion is unavailable.

These routes require the user's current active admin role. Unauthenticated
calls return 401 and customer/agent calls return 403.
The new AgentCreate input schema is deliberately narrower than the prepared
AdminUserCreate schema: callers cannot select a privileged role.

Files: app/routers/admin.py, schemas/user.py, main.py and tests/test_admin.py.
Tests cover required fields, role escalation, hash/response boundaries, invalid
teams, duplicate handling, current-role enforcement and separate agent login/queue.
The opt-in PostgreSQL test creates a second agent through this admin route before
checking concurrent ticket claims in its disposable schema.


## Initial ticket status workflow and history

PATCH /api/tickets/{id} accepts only {"status":"waiting_on_customer"} or
{"status":"resolved"} from the current-team assigned agent on an in_progress
 ticket. Wrong assignee/unassigned/customer/admin access returns 403; missing or
out-of-team tickets return 404; unsupported/no-op transitions return 409. Invalid
or extra input returns the existing string-detail 422. Success returns TicketResponse.
A row lock protects the atomic ticket/status_changed writes. updated_at and, on
resolution, resolved_at use UTC without tzinfo for existing PostgreSQL columns.

Customer replies to waiting_on_customer now resume in_progress and produce an
audit event atomically with the message. Agent replies/internal notes do not.
This is the approved replacement for the earlier staged no-transition behavior.
There are no reopen/close, priority/category edit or reassignment controls yet.

GET /api/tickets/{id}/events is current-team-agent only (403 for customer/admin,
404 missing/out-of-team). It returns a plain array of TicketEventResponse plus
actor_name, newest-first by created_at/id; limit 1-100 (default 20), offset >= 0.
System actors remain null. No message text or private author credentials appear.
History has no write/update/delete route. Tests verify the full wait/reply/resume/
resolve path on PostgreSQL, permission boundaries, invalid transitions, pagination
and rollback of ticket/message writes when an audit insert fails.


## Customer-confirmed closure (stage one)

The shared PATCH /api/tickets/{id} also accepts {"status":"closed"} from the
active owner customer of a resolved ticket. It returns 200 TicketResponse.
Missing/unowned IDs share 404; forbidden customer status targets return 403,
non-resolved/repeated closure 409. Agent/admin closure is not permitted.
Status, UTC updated_at and customer-actor status_changed audit event commit
atomically under a row lock. resolved_at, assignment and routing stay unchanged.
Closed is final: no messages/notes, claims or reopen transition. There is no close
endpoint, compound reply PATCH or schema migration. Existing automatic claim/reply
transitions remain intact. Reopening is the next, separately agreed stage.

Tests in test_ticket_closure.py cover ownership/status/role/input boundaries,
finality, resolution timestamp preservation and rollback on failed event writes.
The PostgreSQL integration races two closure requests and checks one 200, one
409 and a single closure event in the disposable schema.


## Customer reopening (stage two)

Owner customers may PATCH /api/tickets/{id} with {"status":"in_progress"} on a
resolved ticket. The retained assignee must exist, be active, have role agent,
and belong to the ticket's team; otherwise 409. No reassignment/rerouting occurs.
The locked transaction clears resolved_at, updates naive-UTC activity time and
records customer-actor status_changed atomically. Missing/unowned tickets return
404, non-resolved/repeated reopening 409. Agent/admin reopening is not allowed.
Closed stays final. No new message is created; replies can be sent after success.

Tests cover UTC timestamps, retained assignment/team, restored replies, resolving
again, inactive/missing/wrong-role/wrong-team assignees, permissions, rollback and
PostgreSQL concurrent reopening. Older closure-only customer PATCH rules are
superseded by this additional approved transition.
