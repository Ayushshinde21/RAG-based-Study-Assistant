# Display Name Editing

All signed-in account roles can edit their own Display name from **Settings → Account & privacy**. This includes Student, Faculty, legacy Farmer, and Administrator accounts.

The update uses `PATCH /api/auth/profile`, requires the existing session cookie and CSRF token, and derives the account ID from the authenticated session. The request cannot select another account. Names are trimmed and must contain 1–100 characters. Email address, role, password, and account status are not changed.

The updated user object is returned to the browser so the profile chip refreshes immediately. Existing sessions also read the current name from the user record on their next authenticated request. No database migration is needed because `users.display_name` already exists.
