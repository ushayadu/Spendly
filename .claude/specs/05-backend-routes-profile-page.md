# Spec: Backend Routes for Profile Page

## Overview
This step wires up the backend for the profile page by adding a `POST /profile` route that lets logged-in users update their display name, email address, and optionally change their password. The existing `GET /profile` already queries the database, so this step completes the profile feature by making user data editable. No new templates are needed — the existing `profile.html` gains a form that posts back to this route.

## Depends on
- Step 1: Database setup (`users` table must exist)
- Step 2: Registration (user accounts must be creatable)
- Step 3: Login + Logout (session must be set; routes must be protected)
- Step 4: Profile page UI (`profile.html` must exist and extend `base.html`)

## Routes
- `GET /profile` — render the profile page with live DB data — logged-in only (already implemented; no changes needed)
- `POST /profile` — update name, email, and/or password for the logged-in user — logged-in only

## Database changes
No new tables or columns required. The existing `users` table has all necessary columns:
- `name` — updated on profile save
- `email` — updated on profile save (must remain UNIQUE)
- `password_hash` — updated only when user provides a new password

## Templates
- **Modify:** `templates/profile.html` — add an edit profile form with fields for name, email, current password (for verification), new password, and confirm new password; form posts to `POST /profile`; display flash/inline error and success messages

## Files to change
- `app.py` — add `POST /profile` route (`profile_post`) that:
  - Redirects unauthenticated users to `/login`
  - Reads `name`, `email`, `current_password`, `new_password`, `confirm_password` from `request.form`
  - Validates: name and email are non-empty; if new password provided, `current_password` is correct and `new_password == confirm_password`
  - Updates `name` and `email` in `users` table using a parameterised query
  - If new password provided, updates `password_hash` using `generate_password_hash`
  - On email conflict (`sqlite3.IntegrityError`), re-renders `profile.html` with an error message
  - On success, updates `session["user_name"]` and redirects to `GET /profile` with a success message
- `templates/profile.html` — add the edit profile form (see Templates above)

## Files to create
No new files.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — use raw `sqlite3` via `get_db()`
- Parameterised queries only — never string-format SQL
- Passwords hashed with `werkzeug.security.generate_password_hash` / `check_password_hash`
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Authentication guard on `POST /profile`: check `session.get("user_id")`; if absent, `redirect(url_for("login"))`
- Current password must be verified with `check_password_hash` before any update is applied
- Password change is optional — if `new_password` field is blank, skip the password update entirely
- Re-render `profile.html` (with full context) on validation errors rather than redirecting
- On success, redirect with a query param `?updated=1` and display a success banner in the template

## Definition of done
- [ ] Submitting the edit form with a new name updates the name shown on the profile page
- [ ] Submitting the edit form with a new email updates the email shown on the profile page
- [ ] Submitting with an email already taken by another account shows an inline error and does not update
- [ ] Submitting a password change with wrong current password shows an inline error and does not update
- [ ] Submitting a password change with mismatched new/confirm passwords shows an inline error
- [ ] A valid password change allows the user to log in with the new password after logging out
- [ ] Leaving new password fields blank updates only name/email without touching the password
- [ ] After a successful update, the page shows a success message
- [ ] After a successful update, `session["user_name"]` reflects the new name in the navbar
- [ ] Visiting `POST /profile` without a session redirects to `/login`
