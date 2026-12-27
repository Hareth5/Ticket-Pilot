# TicketPilot frontend

A small React and TypeScript authentication, customer ticket and agent queue interface for the
FastAPI backend. It uses React state, regular CSS and browser `fetch`, with no
additional application libraries.

## Run locally

1. Start PostgreSQL and run the backend from `backend/`:

   ```powershell
   python -m uvicorn app.main:app --reload
   ```

2. From `frontend/`, install dependencies if needed and start Vite:

   ```powershell
   npm install
   npm run dev
   ```

3. Open `http://localhost:5173`. Choose **Create an account** to register, or sign
   in with an existing account. Successful registration returns to login with
   the email prefilled. It does not automatically log in, matching the backend.

The API defaults to `http://localhost:8000`. To change it, copy `.env.example`
to `.env.local`, update `VITE_API_URL`, and restart Vite. This is a public URL,
not a place for secrets. The frontend origin must be allowed by the backend's
existing `CORS_ORIGINS` setting. Use port 5173 with the default backend settings.

## Follow the code

- `src/App.tsx`: current user, pending action, errors, and login/profile switching.
- `src/pages/LoginPage.tsx`: controlled email/password fields and form submission.
- `src/pages/RegisterPage.tsx`: name/email/password fields, password confirmation,
  and basic client validation. Registration sends only full_name/email/password
  as JSON; duplicate emails and backend errors appear on the form.
- `src/pages/HomePage.tsx`: signed-in profile, profile reload, and sign out.
- `src/features/auth/types.ts`: types matching the backend's responses.
- `src/features/auth/api.ts`: login, profile, refresh and logout HTTP calls.
- `src/features/auth/index.ts`: the feature's public exports.
- `src/styles/`: global and page CSS.

## Customer tickets

Customers land on **My Tickets** after login. Use **New ticket** to enter a
subject, description and active category. Successful creation opens its details;
the list is reloaded when you return. Click any ticket to load its details from
the server. Lists show 20 records per page and request one extra record to decide
whether to enable **Next**. There is no total count.

**My account** keeps profile refresh and sign out available. Admins land on the Agents screen and can switch to My account.
Screens switch through React state, matching the existing login UI; refreshing
the browser returns to My Tickets rather than retaining a detail/form view.

- `src/features/tickets/api.ts` and `types.ts`: ticket/category API calls and types.
- `src/features/tickets/components/TicketsWorkspace.tsx`: ticket view and page state.
- `src/pages/MyTicketsPage.tsx`: list, empty state, retry and pagination.
- `src/pages/CreateTicketPage.tsx`: category loading, controlled fields and submission.
- `src/pages/TicketDetailsPage.tsx`: details, unavailable state and retry.

Ticket calls reuse `authenticatedRequest` from the auth feature, including one
refresh/retry on 401 and shared refresh requests within a tab. Retried POSTs
retain their method, JSON body and headers. A failed refresh returns to login;
403 permission errors remain on the ticket screen without clearing credentials.

The backend now exposes `GET /api/categories` for authenticated customers, returning
only active category IDs and names for the dropdown. Teams/categories must exist
in the database. If there are no active categories, the form explains this and
disables submission. Backend validation failures retain the form's values.

Login sends URL-encoded `username` (the email) and `password` fields, then calls
`/api/auth/me` using the access token. Protected requests that return 401 try one
refresh and retry once with the replacement access token. Concurrent failures within one tab
share the same refresh request because replaying a consumed refresh token would
revoke the backend session. A 403 or network error does not initiate refresh.

A failed refresh ends the local session and asks for login again. A network error
during refresh is not automatically retried: the server might already have consumed
the token. Sign out uses `/api/auth/logout`; its 204 response has no JSON body.
A network/server failure during logout stays visible so the user can try again.

Token pairs are stored in **localStorage** under `ticketpilot.tokens`. Reloading
or reopening the app restores the user through `/me`, refreshing access if needed.
The backend's original seven-day session deadline still applies. Logout and failed
refresh remove the saved credentials. Invalid stored JSON is discarded safely.
Tabs share the saved tokens but do not automatically synchronize their UI or
coordinate refresh requests. Simultaneous refreshes in different tabs can reuse
the same refresh token and cause the backend to revoke the session.

localStorage is readable by JavaScript: XSS can steal these tokens. No passwords
are stored, and no backend secrets belong in browser storage. Persistence does
not make a token valid; the backend remains authoritative for access checks.

## Checks

```powershell
npm run build
npm run lint
```

## Reserved folders

`components/ui`, `components/layout`, `features/auth/components`,
`features/auth/hooks`, `routes`, `hooks`, `services`, `store`, `utils`, `types`,
and `constants` remain available for future features. No router, global store,
or general-purpose framework layer is introduced for this one-screen flow.


## Agent team queue

Agents land on **Team Queue** using the existing sidebar and account navigation.
The backend scopes the shared ticket GET endpoints to the agent's current team.
The queue includes unassigned and teammate-assigned tickets in all statuses,
ordered by urgent/high/medium/low and then oldest first. Status and priority
filters combine with AND and reset pagination to page one. Lists display 20
records, fetching one extra to detect the next page. **Refresh** reloads the
current filtered page; **Try again** retries failed requests. Loading, empty,
filtered-empty and readable error states are provided. Older responses are
ignored after changing pages/filters or leaving the screen.

Open a row to read the original ticket details; **Back** restores the queue's
filters/page. **Team queue** in the sidebar resets the workspace to its initial
list. **My account** offers profile reload and logout. A teamless agent sees the
server's 403 explanation and can still use the account screen. Queue/detail 403
responses do not clear credentials; unrecoverable 401 responses return to login.

- `src/pages/AgentQueuePage.tsx`: queue, filters, loading/retry, refresh and paging.
- `src/features/tickets/components/AgentWorkspace.tsx`: queue/detail navigation.
- `getTeamTickets` in the ticket API module: query construction and shared auth.

No agent creation UI, general status-update controls, automatic polling,
category/assignee filters or AI processing are included in this step.


## Conversations and internal notes

Customer and agent ticket details now show the original description separately
from the conversation. The conversation uses its own GET messages request and
loading/error/retry states, and offers a manual Refresh button. No polling runs.

The newest page is loaded first (20 visible messages plus one lookahead).
Messages within each page display oldest to newest; Newer messages/Older messages
navigate pages. The server filters hidden notes before paging for customers.
Each entry shows the author name/role and time. Multiline content is preserved
and React escapes customer/agent text. Internal notes have a distinct label/style.

Customers have a public reply form. Agents can choose Public reply or Internal
note. The form blocks blank input and duplicate in-flight submissions, disables
inputs during sending, preserves the draft/type on failures, and clears the draft
only after a successful POST. Success reloads the newest conversation page and
refreshes ticket metadata separately. A metadata refresh error has a separate
retry and does not discard a successfully sent reply. Drafts are local component
state and are not persisted after leaving the ticket.

Resolved/closed tickets keep readable conversations but disable replies/notes.
If the server rejects a send with 409 because the ticket status changed, metadata
is refreshed and the unsent draft retained. A customer reply resumes a waiting ticket to in_progress; agent replies/notes
do not change status. Other automatic transitions remain deferred. 403 errors remain visible without clearing tokens;
unrecoverable 401 errors return to login through the existing auth handling.

Implementation: `features/tickets/components/TicketConversation.tsx`, shared
message types/API helpers, `TicketDetailsPage.tsx` and `AgentWorkspace.tsx`.


## Agent ticket claims

The agent queue and details show Assign to me only on open, unassigned tickets.
A shared AssignTicketButton uses the authenticated POST helper, blocks repeated
in-flight clicks and displays readable errors without clearing sessions on 403/409.
Success refreshes the current queue page or updates the detail from TicketResponse,
with a success notice. A competing agent's claim produces 409; use the existing
refresh/navigation controls to reload stale data. No takeover or reassignment UI.

Files: features/tickets/components/AssignTicketButton.tsx, the ticket API exports,
AgentQueuePage.tsx, TicketDetailsPage.tsx and App.css. Claiming moves open to
in_progress; sending a message still does not automatically change status.


## Admin Agents screen

The admin Dashboard shows ticket counts by status/category and average
first-response and closure durations across closed tickets.

Admins can manage articles from Knowledge base. The screen supports drafting,
editing, publishing and confirmed deletion. Each article belongs to a
category. Agents can read drafts through the API and customers can read
published articles through the API.

The admin Categories screen lists categories and lets admins create or edit
their name, description and active status. Creation offers teams with an active
agent. The chosen team appears as read-only during editing.

Admin login/session restoration now opens Agents, with the existing sidebar and
My account controls. The account list shows each agent's name, email, team and
active status. To create an account, enter full name, email and password, then
choose an existing team. The new account appears in the list after creation.
The API sets role=agent and is_active=true. API helpers reuse the current admin
bearer/refresh session and never store or use the new agent's credentials to sign in.

Use Edit to change an agent's name, email, team, or active status. When changing
teams or disabling an account, the form explains that the server will reassign
non-closed tickets within their existing team and keep at least one active
agent in the departing team. Validation errors leave the edit form open.

Team loading/error/retry/empty states disable creation until teams are available.

The admin-only Teams screen lists existing teams and supports creation,
renaming and confirmed deletion. Teams with linked accounts, categories or
tickets cannot be deleted. A newly created team appears in the Agents team
selector and becomes eligible for category assignment once it has an active agent.
Required fields and password limits are checked before submission. Pending controls
block repeated clicks; failures preserve the draft. Success clears the form and
shows the created agent's name/email, without displaying their password. Unrecoverable
401 returns to login; 403 remains visible without discarding valid credentials.
The new agent can subsequently use the normal Login and Team Queue interface.

Files: src/pages/AgentsPage.tsx, src/features/admin/api.ts and src/App.tsx.
The existing React state navigation and visual styles are retained.

### Admin verification status (2026-12-27)

The last-active-agent guard, linked-team deletion guard, article deletion, and
Dashboard metrics for a closed ticket passed against an isolated PostgreSQL
schema through the API. The full backend suite passed (208 tests, 151 subtests;
4 skipped), and the frontend build and lint passed. These four follow-up cases
were not rechecked in the browser because the browser automation connection was
unavailable. Confirmation dialogs and populated Dashboard rendering still need
browser acceptance.


## Status controls and Audit History

Agent details now show Waiting on customer and Resolve ticket only when the
current agent is the assignee and the ticket is in_progress. Pending controls
prevent duplicate status requests. Success updates detail/status/resolution time
and reloads the newest history page. 403/409 errors stay visible and refresh stale
metadata. Resolving disables the existing conversation form through ticket state.

Team agents can read Audit History independently of conversation loading, using
20-row pages, newest-first, Refresh history, retry and empty/error states. The
history refresh also refreshes ticket metadata, so a customer reply can reveal the
resumed in_progress controls. Each entry shows type, status old/new values where
applicable, actor display name (or System) and time. No customer history controls.

Implementation: features/tickets/components/TicketWorkflow.tsx, TicketDetailsPage,
AgentWorkspace and App agent identity prop, shared ticket API/types. No new
libraries, URL routing, polling, reopening/closure or broader admin permissions.


## Customer closure

Resolved customer details show Close ticket, then an explicit confirmation with
Confirm close/Cancel. The request uses the shared status PATCH helper. Controls
prevent repeated in-flight submissions; success updates detail state and displays
Ticket closed. 403/409 errors remain visible and refresh stale metadata. The
existing conversation remains readable but replies/notes are disabled on closed
tickets. The later reopening stage adds Reopen ticket on resolved details; no separate close endpoint is used.

Files: features/tickets/components/CloseTicketButton.tsx (new), shared ticket
api.ts status type, and TicketDetailsPage.tsx. Existing claim/reply behavior stays.


## Customer reopening

Resolved customer details now offer Reopen ticket alongside Close ticket. Reopen
requires confirmation and uses the existing status PATCH helper. Pending controls
prevent repeat submissions; errors remain visible and 403/409 refresh stale detail.
Success displays a notice, clears the resolved timestamp and enables normal replies
while retaining the same agent/team. Closed tickets show neither action.

Files: features/tickets/components/ReopenTicketButton.tsx (new), shared api.ts and
TicketDetailsPage.tsx. No new endpoints, libraries, routing or automatic polling.
