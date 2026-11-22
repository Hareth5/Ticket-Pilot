# TicketPilot frontend

A small React and TypeScript authentication interface for the existing FastAPI backend.
It uses React state, regular CSS and browser `fetch`. No additional application
libraries or backend changes are required.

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
