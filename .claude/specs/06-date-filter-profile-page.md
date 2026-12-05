# Spec: Date Filter for Profile Page

## Overview
Step 6 adds a date range filter to the profile page so users can narrow the
transaction list, summary stats, and category breakdown to a specific period.
The filter form submits via GET with `from_date` and `to_date` query parameters,
making filtered views bookmarkable and shareable. When no filter is applied the
page behaves exactly as it does today — showing all-time data. This is the first
interactive data-exploration feature in Spendly and sets the pattern for
filtering used in later steps.

## Depends on
- Step 1: Database setup (`get_db()`, `users` and `expenses` tables)
- Step 2: Registration (users exist in the database)
- Step 3: Login / Logout (`session["user_id"]` is set on login)
- Step 4: Profile page static UI (template structure already in place)
- Step 5: Backend connection (profile route already queries live data)

## Routes
No new routes. The existing `GET /profile` route is modified to accept optional
query parameters:
- `from_date` — ISO date string `YYYY-MM-DD`, lower bound (inclusive)
- `to_date`   — ISO date string `YYYY-MM-DD`, upper bound (inclusive)

Both parameters are optional. If neither is supplied, all expenses are shown
(existing behaviour preserved).

## Database changes
No database changes.

## Templates
- **Modify:** `templates/profile.html`
  - Add a filter form above the transaction list with two `<input type="date">`
    fields (`from_date`, `to_date`) and a "Filter" submit button.
  - Add a "Clear" link that navigates to `/profile` with no query params.
  - Pre-fill both date inputs with the current filter values so the user can see
    what range is active.
  - Show an inline notice (e.g. "Showing results from DD Mon YYYY to DD Mon
    YYYY") when a filter is active.
  - All four data sections (user info, summary stats, transaction list, category
    breakdown) already exist — only the data they receive changes.

## Files to change
- `app.py` — `profile()` view reads `from_date` / `to_date` from
  `request.args`, validates them, and passes them as extra WHERE conditions to
  every expense query (stats, transactions, category breakdown).

- `templates/profile.html` — add the filter form and active-filter notice as
  described above.

## Files to create
No new files.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` only via `get_db()`
- Parameterised queries only — never string-format values into SQL
- Passwords hashed with werkzeug (unchanged, included for completeness)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Filter parameters must be validated with `datetime.strptime` before being
  used in queries; malformed dates are silently ignored (treated as absent)
- If `from_date` is later than `to_date`, treat both as absent and show
  all-time data (do not raise an error)
- The filter must apply consistently to all three data sections: summary stats,
  transaction list, and category breakdown — they must always be in sync
- When no expenses match the filter range, show zeros and empty lists (no
  errors or exceptions)
- The "Clear" link must be a plain `<a>` tag — not a form or button

## Definition of done
- [ ] Visiting `/profile` with no query params shows the same all-time data as
  before this step (totals, transaction count, category breakdown unchanged)
- [ ] Submitting the filter form with a valid `from_date` and `to_date` reloads
  the page with those params in the URL
- [ ] After filtering, summary stats, transaction list, and category breakdown
  all reflect only expenses within the selected date range
- [ ] The date inputs are pre-filled with the active filter values after the
  form is submitted
- [ ] An active-filter notice is visible when a filter is applied and hidden
  when no filter is active
- [ ] Clicking "Clear" returns to `/profile` with no query params and restores
  all-time data
- [ ] A date range that matches no expenses displays ₹0.00 total, 0
  transactions, and an empty category breakdown — no server error
- [ ] A malformed date in the URL (e.g. `?from_date=not-a-date`) is silently
  ignored and the page loads showing all-time data
- [ ] `from_date` later than `to_date` is silently ignored and all-time data is
  shown
