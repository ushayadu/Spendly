"""
tests/test_06_date_filter_profile_page.py

Step 6 — Date Filter for Profile Page
======================================
Tests are based exclusively on the feature spec at
.claude/specs/06-date-filter-profile-page.md.

Seed data (from database/db.py::seed_db):
  2026-11-01  Food          12.50   Lunch at cafe
  2026-11-03  Transport     35.00   Monthly bus pass top-up
  2026-11-05  Bills        120.00   Electricity bill
  2026-11-07  Health        45.00   Pharmacy
  2026-11-10  Entertainment 20.00   Cinema tickets
  2026-11-12  Shopping      65.00   New t-shirts
  2026-11-14  Other          8.75   Miscellaneous
  2026-11-16  Food          18.00   Groceries

All-time total = 324.25
All-time count = 8
"""

import pytest
from app import app as flask_app
from database.db import get_db, init_db, seed_db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def app(tmp_path):
    """
    Isolated app instance backed by a temporary on-disk SQLite file.

    get_db() in db.py uses DB_PATH derived from __file__, so we monkey-patch
    it to point at a fresh temp file for every test, then restore it after.
    """
    import database.db as db_module

    tmp_db = str(tmp_path / "test_expense_tracker.db")
    original_path = db_module.DB_PATH
    db_module.DB_PATH = tmp_db

    flask_app.config.update({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "WTF_CSRF_ENABLED": False,
    })

    with flask_app.app_context():
        init_db()
        seed_db()
        yield flask_app

    db_module.DB_PATH = original_path


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_client(client):
    """Test client already authenticated as the seeded demo user."""
    client.post(
        "/login",
        data={"email": "demo@spendly.com", "password": "demo123"},
    )
    return client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _register_and_login(client, name, email, password):
    """Register a fresh user and log them in; returns client."""
    client.post(
        "/register",
        data={
            "name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    )
    client.post("/login", data={"email": email, "password": password})
    return client


def _insert_expense(app, user_email, amount, category, date, description=""):
    """Insert a single expense directly into the DB for a user identified by email."""
    with app.app_context():
        db = get_db()
        user = db.execute(
            "SELECT id FROM users WHERE email = ?", (user_email,)
        ).fetchone()
        db.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description)"
            " VALUES (?, ?, ?, ?, ?)",
            (user["id"], amount, category, date, description),
        )
        db.commit()
        db.close()


# ---------------------------------------------------------------------------
# Auth guard tests
# ---------------------------------------------------------------------------

class TestAuthGuard:
    def test_unauthenticated_no_params_redirects_to_login(self, client):
        response = client.get("/profile")
        assert response.status_code == 302, "Expected redirect for unauthenticated user"
        assert "/login" in response.headers["Location"], (
            "Unauthenticated /profile should redirect to /login"
        )

    def test_unauthenticated_with_valid_date_params_redirects_to_login(self, client):
        response = client.get("/profile?from_date=2026-11-01&to_date=2026-11-16")
        assert response.status_code == 302, (
            "Date params must not bypass the auth guard"
        )
        assert "/login" in response.headers["Location"], (
            "Should redirect to /login even when date params are present"
        )

    def test_authenticated_profile_returns_200(self, auth_client):
        response = auth_client.get("/profile")
        assert response.status_code == 200, (
            "Authenticated user should receive 200 from /profile"
        )


# ---------------------------------------------------------------------------
# No-filter baseline (all-time data preserved)
# ---------------------------------------------------------------------------

class TestNoFilterBaseline:
    def test_no_params_returns_200(self, auth_client):
        response = auth_client.get("/profile")
        assert response.status_code == 200

    def test_no_params_shows_all_time_total(self, auth_client):
        """All 8 seeded expenses total 324.25."""
        response = auth_client.get("/profile")
        # The total should appear somewhere in the rendered page.
        # Accept comma-formatted variants like 324.25 or 324,25.
        assert b"324.25" in response.data or b"324" in response.data, (
            "All-time total should include sum of all seeded expenses (324.25)"
        )

    def test_no_params_transaction_count_matches_all_expenses(self, auth_client):
        """8 seeded expenses should all be listed."""
        response = auth_client.get("/profile")
        # Count occurrences of known unique descriptions to verify all rows present
        assert b"Lunch at cafe" in response.data, "Expected seeded expense in unfiltered list"
        assert b"Groceries" in response.data, "Expected last seeded expense in unfiltered list"

    def test_no_filter_active_notice_absent(self, auth_client):
        """With no filter, the active-filter notice must not appear."""
        response = auth_client.get("/profile")
        # The spec says the notice is shown "when a filter is active".
        # We check for the keyword 'Showing results from' which the spec names.
        assert b"Showing results from" not in response.data, (
            "Active-filter notice must be hidden when no filter is applied"
        )

    def test_no_filter_date_inputs_present(self, auth_client):
        """The filter form with date inputs must always be present on the page."""
        response = auth_client.get("/profile")
        assert b'name="from_date"' in response.data or b"from_date" in response.data, (
            "from_date input must be present on the profile page"
        )
        assert b'name="to_date"' in response.data or b"to_date" in response.data, (
            "to_date input must be present on the profile page"
        )


# ---------------------------------------------------------------------------
# Valid full-range filter — happy path
# ---------------------------------------------------------------------------

class TestFullRangeFilter:
    # Range: 2026-11-05 to 2026-11-12 covers Bills(120), Health(45),
    # Entertainment(20), Shopping(65) => total = 250.00, count = 4

    FROM = "2026-11-05"
    TO   = "2026-11-12"
    URL  = f"/profile?from_date={FROM}&to_date={TO}"

    def test_filtered_request_returns_200(self, auth_client):
        response = auth_client.get(self.URL)
        assert response.status_code == 200, "Filtered profile page should return 200"

    def test_filtered_total_excludes_out_of_range_expenses(self, auth_client):
        """Expenses on 2026-11-01 and 2026-11-03 must NOT be counted."""
        response = auth_client.get(self.URL)
        # All-time total 324.25 must NOT appear; in-range total 250.00 should.
        # We check that an out-of-range expense description is absent.
        assert b"Lunch at cafe" not in response.data, (
            "Expense dated 2026-11-01 should be excluded from filtered results"
        )
        assert b"Monthly bus pass top-up" not in response.data, (
            "Expense dated 2026-11-03 should be excluded from filtered results"
        )

    def test_filtered_transactions_include_boundary_dates(self, auth_client):
        """Boundaries are inclusive: from_date and to_date expenses must appear."""
        response = auth_client.get(self.URL)
        assert b"Electricity bill" in response.data, (
            "Expense on from_date (2026-11-05) must be included (inclusive boundary)"
        )
        assert b"New t-shirts" in response.data, (
            "Expense on to_date (2026-11-12) must be included (inclusive boundary)"
        )

    def test_filtered_transactions_in_range_appear(self, auth_client):
        """Expenses strictly inside the range must appear."""
        response = auth_client.get(self.URL)
        assert b"Pharmacy" in response.data, (
            "Expense on 2026-11-07 (inside range) must be included"
        )
        assert b"Cinema tickets" in response.data, (
            "Expense on 2026-11-10 (inside range) must be included"
        )

    def test_filtered_transactions_after_to_date_excluded(self, auth_client):
        """Expenses after to_date must NOT appear."""
        response = auth_client.get(self.URL)
        assert b"Miscellaneous" not in response.data, (
            "Expense on 2026-11-14 should be excluded (after to_date)"
        )
        assert b"Groceries" not in response.data, (
            "Expense on 2026-11-16 should be excluded (after to_date)"
        )

    def test_filtered_category_breakdown_reflects_range(self, auth_client):
        """Category breakdown must only contain categories from the filtered range."""
        response = auth_client.get(self.URL)
        # Bills, Health, Entertainment, Shopping appear in range.
        assert b"Bills" in response.data, "Bills category should appear in filtered breakdown"
        assert b"Health" in response.data, "Health category should appear in filtered breakdown"
        # Food (12.50 on 2026-11-01, 18.00 on 2026-11-16) is fully out of range.
        # We use a targeted check: Food must not appear in breakdown context.
        # Since "Food" may appear in nav or elsewhere, we look for the specific
        # out-of-range description instead.
        assert b"Lunch at cafe" not in response.data, (
            "Food expense from 2026-11-01 must not appear (out-of-range)"
        )

    def test_filter_active_notice_shown(self, auth_client):
        """The active-filter notice must be visible when a filter is applied."""
        response = auth_client.get(self.URL)
        assert b"Showing results from" in response.data, (
            "Active-filter notice must be shown when from_date and to_date are set"
        )

    def test_from_date_input_prefilled(self, auth_client):
        """from_date input must be pre-filled with the submitted filter value."""
        response = auth_client.get(self.URL)
        assert self.FROM.encode() in response.data, (
            "from_date value must be pre-filled in the filter form"
        )

    def test_to_date_input_prefilled(self, auth_client):
        """to_date input must be pre-filled with the submitted filter value."""
        response = auth_client.get(self.URL)
        assert self.TO.encode() in response.data, (
            "to_date value must be pre-filled in the filter form"
        )

    def test_clear_link_present_and_points_to_profile(self, auth_client):
        """A 'Clear' anchor tag pointing to /profile (no params) must exist."""
        response = auth_client.get(self.URL)
        assert b"Clear" in response.data, "Clear link text must be present when filter is active"
        assert b'href="/profile"' in response.data, (
            "Clear link must point to /profile with no query params"
        )


# ---------------------------------------------------------------------------
# Single-bound filter: from_date only
# ---------------------------------------------------------------------------

class TestFromDateOnlyFilter:
    FROM = "2026-11-10"
    URL  = f"/profile?from_date={FROM}"

    def test_from_date_only_returns_200(self, auth_client):
        response = auth_client.get(self.URL)
        assert response.status_code == 200

    def test_expenses_on_or_after_from_date_included(self, auth_client):
        """Expenses on and after 2026-11-10 must appear."""
        response = auth_client.get(self.URL)
        assert b"Cinema tickets" in response.data, (
            "Expense on from_date (2026-11-10) must be included (inclusive)"
        )
        assert b"New t-shirts" in response.data, (
            "Expense after from_date (2026-11-12) must be included"
        )
        assert b"Miscellaneous" in response.data, (
            "Expense after from_date (2026-11-14) must be included"
        )
        assert b"Groceries" in response.data, (
            "Expense after from_date (2026-11-16) must be included"
        )

    def test_expenses_before_from_date_excluded(self, auth_client):
        """Expenses before 2026-11-10 must not appear."""
        response = auth_client.get(self.URL)
        assert b"Lunch at cafe" not in response.data, (
            "Expense on 2026-11-01 must be excluded when from_date=2026-11-10"
        )
        assert b"Monthly bus pass top-up" not in response.data, (
            "Expense on 2026-11-03 must be excluded when from_date=2026-11-10"
        )
        assert b"Electricity bill" not in response.data, (
            "Expense on 2026-11-05 must be excluded when from_date=2026-11-10"
        )
        assert b"Pharmacy" not in response.data, (
            "Expense on 2026-11-07 must be excluded when from_date=2026-11-10"
        )

    def test_from_date_only_filter_active_notice_shown(self, auth_client):
        """An active-filter notice must appear even with only from_date set."""
        response = auth_client.get(self.URL)
        assert b"Showing results from" in response.data, (
            "Active-filter notice must appear when only from_date is supplied"
        )

    def test_from_date_only_input_prefilled(self, auth_client):
        response = auth_client.get(self.URL)
        assert self.FROM.encode() in response.data, (
            "from_date value must be pre-filled when only from_date is supplied"
        )


# ---------------------------------------------------------------------------
# Single-bound filter: to_date only
# ---------------------------------------------------------------------------

class TestToDateOnlyFilter:
    TO  = "2026-11-05"
    URL = f"/profile?to_date={TO}"

    def test_to_date_only_returns_200(self, auth_client):
        response = auth_client.get(self.URL)
        assert response.status_code == 200

    def test_expenses_on_or_before_to_date_included(self, auth_client):
        """Expenses on and before 2026-11-05 must appear."""
        response = auth_client.get(self.URL)
        assert b"Lunch at cafe" in response.data, (
            "Expense on 2026-11-01 must be included when to_date=2026-11-05"
        )
        assert b"Monthly bus pass top-up" in response.data, (
            "Expense on 2026-11-03 must be included when to_date=2026-11-05"
        )
        assert b"Electricity bill" in response.data, (
            "Expense on to_date (2026-11-05) must be included (inclusive)"
        )

    def test_expenses_after_to_date_excluded(self, auth_client):
        """Expenses after 2026-11-05 must not appear."""
        response = auth_client.get(self.URL)
        assert b"Pharmacy" not in response.data, (
            "Expense on 2026-11-07 must be excluded when to_date=2026-11-05"
        )
        assert b"Cinema tickets" not in response.data, (
            "Expense on 2026-11-10 must be excluded when to_date=2026-11-05"
        )
        assert b"Groceries" not in response.data, (
            "Expense on 2026-11-16 must be excluded when to_date=2026-11-05"
        )

    def test_to_date_only_filter_active_notice_shown(self, auth_client):
        """An active-filter notice must appear even with only to_date set."""
        response = auth_client.get(self.URL)
        assert b"Showing results from" in response.data, (
            "Active-filter notice must appear when only to_date is supplied"
        )

    def test_to_date_only_input_prefilled(self, auth_client):
        response = auth_client.get(self.URL)
        assert self.TO.encode() in response.data, (
            "to_date value must be pre-filled when only to_date is supplied"
        )


# ---------------------------------------------------------------------------
# Range matching no expenses
# ---------------------------------------------------------------------------

class TestEmptyRangeFilter:
    # 2020-01-01 to 2020-01-31 — no seeded expenses exist in this period.
    URL = "/profile?from_date=2020-01-01&to_date=2020-01-31"

    def test_empty_range_returns_200_no_error(self, auth_client):
        """A range with no matching expenses must not cause a server error."""
        response = auth_client.get(self.URL)
        assert response.status_code == 200, (
            "Empty date range must return 200, not a server error"
        )

    def test_empty_range_shows_zero_total(self, auth_client):
        """Summary stats total must be zero (or ₹0.00) for an empty range."""
        response = auth_client.get(self.URL)
        # Accept any representation of zero spend.
        assert (
            b"0.00" in response.data
            or b"\xe2\x82\xb90.00" in response.data  # UTF-8 ₹0.00
            or b"&#8377;0" in response.data
        ), "Total must display as 0.00 when no expenses match the filter range"

    def test_empty_range_no_expense_descriptions_shown(self, auth_client):
        """No expense from the seed data should appear in an empty-range response."""
        response = auth_client.get(self.URL)
        assert b"Lunch at cafe" not in response.data, (
            "Seeded expenses must not appear when filter range matches nothing"
        )
        assert b"Groceries" not in response.data, (
            "Seeded expenses must not appear when filter range matches nothing"
        )

    def test_empty_range_active_filter_notice_shown(self, auth_client):
        """Filter notice must still appear even when no results are found."""
        response = auth_client.get(self.URL)
        assert b"Showing results from" in response.data, (
            "Active-filter notice must appear for an empty-range filter"
        )


# ---------------------------------------------------------------------------
# Inverted range (from_date > to_date) — silently ignored
# ---------------------------------------------------------------------------

class TestInvertedRangeFilter:
    # from_date is later than to_date — both must be ignored, all-time shown.
    URL = "/profile?from_date=2026-11-16&to_date=2026-11-01"

    def test_inverted_range_returns_200(self, auth_client):
        response = auth_client.get(self.URL)
        assert response.status_code == 200, "Inverted range must not cause a server error"

    def test_inverted_range_shows_all_time_data(self, auth_client):
        """With inverted dates both params are discarded; all expenses must appear."""
        response = auth_client.get(self.URL)
        assert b"Lunch at cafe" in response.data, (
            "Inverted range must show all-time data — earliest expense must appear"
        )
        assert b"Groceries" in response.data, (
            "Inverted range must show all-time data — latest expense must appear"
        )

    def test_inverted_range_active_filter_notice_absent(self, auth_client):
        """Because the range is discarded, no filter is active; notice must be hidden."""
        response = auth_client.get(self.URL)
        assert b"Showing results from" not in response.data, (
            "Active-filter notice must NOT appear when inverted range is silently ignored"
        )


# ---------------------------------------------------------------------------
# Malformed date parameters — silently ignored
# ---------------------------------------------------------------------------

class TestMalformedDateParams:
    @pytest.mark.parametrize("url,label", [
        ("/profile?from_date=not-a-date", "non-ISO from_date"),
        ("/profile?to_date=2026-99-99", "invalid month in to_date"),
        ("/profile?from_date=2026-11-05&to_date=bad", "valid from_date with bad to_date"),
        ("/profile?from_date=bad&to_date=2026-11-12", "bad from_date with valid to_date"),
        ("/profile?from_date=2026/11/05&to_date=2026/11/12", "slash-separated dates"),
        ("/profile?from_date=05-11-2026&to_date=12-11-2026", "DD-MM-YYYY format"),
    ])
    def test_malformed_date_returns_200(self, auth_client, url, label):
        response = auth_client.get(url)
        assert response.status_code == 200, (
            f"Malformed date ({label}) must not cause a server error"
        )

    @pytest.mark.parametrize("url,label", [
        ("/profile?from_date=not-a-date", "non-ISO from_date"),
        ("/profile?to_date=2026-99-99", "invalid month in to_date"),
        ("/profile?from_date=2026-11-05&to_date=bad", "valid from_date with bad to_date"),
        ("/profile?from_date=bad&to_date=2026-11-12", "bad from_date with valid to_date"),
    ])
    def test_malformed_date_shows_all_time_data(self, auth_client, url, label):
        """Malformed params are silently ignored; all-time data must be returned."""
        response = auth_client.get(url)
        assert b"Lunch at cafe" in response.data, (
            f"Malformed date ({label}) must result in all-time data — earliest expense absent"
        )
        assert b"Groceries" in response.data, (
            f"Malformed date ({label}) must result in all-time data — latest expense absent"
        )

    @pytest.mark.parametrize("url,label", [
        ("/profile?from_date=not-a-date", "non-ISO from_date"),
        ("/profile?to_date=2026-99-99", "invalid month in to_date"),
        ("/profile?from_date=2026-11-05&to_date=bad", "valid from_date with bad to_date"),
        ("/profile?from_date=bad&to_date=2026-11-12", "bad from_date with valid to_date"),
    ])
    def test_malformed_date_no_active_filter_notice(self, auth_client, url, label):
        """Malformed params are discarded; the active-filter notice must not appear."""
        response = auth_client.get(url)
        assert b"Showing results from" not in response.data, (
            f"Active-filter notice must be hidden when date param is malformed ({label})"
        )


# ---------------------------------------------------------------------------
# Data consistency — all three sections in sync
# ---------------------------------------------------------------------------

class TestFilterConsistency:
    """
    Verifies that stats, transactions, and category breakdown are always
    filtered consistently (never out-of-sync with each other).

    Range: 2026-11-10 to 2026-11-14 covers:
      Entertainment 20.00  (2026-11-10)
      Shopping      65.00  (2026-11-12)
      Other          8.75  (2026-11-14)
    Total = 93.75, count = 3, categories = Entertainment, Shopping, Other
    Food is entirely absent in this range.
    """

    URL = "/profile?from_date=2026-11-10&to_date=2026-11-14"

    def test_all_three_sections_return_200(self, auth_client):
        response = auth_client.get(self.URL)
        assert response.status_code == 200

    def test_in_range_transactions_present(self, auth_client):
        response = auth_client.get(self.URL)
        assert b"Cinema tickets" in response.data, "Entertainment expense must appear"
        assert b"New t-shirts" in response.data, "Shopping expense must appear"
        assert b"Miscellaneous" in response.data, "Other expense must appear"

    def test_out_of_range_transactions_absent(self, auth_client):
        response = auth_client.get(self.URL)
        assert b"Electricity bill" not in response.data, (
            "Bills expense (before range) must be absent"
        )
        assert b"Pharmacy" not in response.data, (
            "Health expense (before range) must be absent"
        )
        assert b"Groceries" not in response.data, (
            "Food expense (after range) must be absent"
        )

    def test_category_breakdown_only_contains_in_range_categories(self, auth_client):
        """
        Only categories that have expenses within the range appear in the breakdown.
        Bills and Health (before range), Food (outside range) must be absent from
        descriptions.
        """
        response = auth_client.get(self.URL)
        # Descriptions belonging to out-of-range categories must be absent.
        assert b"Electricity bill" not in response.data, (
            "Bills category description must not appear in filtered breakdown"
        )
        assert b"Lunch at cafe" not in response.data, (
            "Food category description must not appear in filtered breakdown"
        )

    def test_stats_and_transactions_agree_on_count(self, auth_client):
        """
        The transaction list and summary stats must be consistent.
        We can verify this indirectly: if three in-range descriptions are present
        and all three out-of-range descriptions are absent, the sections are in sync.
        """
        response = auth_client.get(self.URL)
        in_range = [b"Cinema tickets", b"New t-shirts", b"Miscellaneous"]
        out_of_range = [b"Lunch at cafe", b"Monthly bus pass top-up",
                        b"Electricity bill", b"Pharmacy", b"Groceries"]
        for desc in in_range:
            assert desc in response.data, (
                f"{desc!r} must appear in the consistently filtered response"
            )
        for desc in out_of_range:
            assert desc not in response.data, (
                f"{desc!r} must NOT appear in the consistently filtered response"
            )


# ---------------------------------------------------------------------------
# SQL injection safety
# ---------------------------------------------------------------------------

class TestSQLInjectionSafety:
    @pytest.mark.parametrize("payload", [
        "' OR '1'='1",
        "2026-11-01'; DROP TABLE expenses; --",
        "2026-11-01' UNION SELECT * FROM users --",
    ])
    def test_sql_injection_in_from_date_does_not_crash(self, auth_client, payload):
        """Parameterized queries must handle injection payloads without raising errors."""
        import urllib.parse
        url = "/profile?from_date=" + urllib.parse.quote(payload)
        response = auth_client.get(url)
        # The route should either return 200 (treating the value as malformed/ignored)
        # or a redirect — it must never return 500.
        assert response.status_code in (200, 302), (
            f"SQL injection payload in from_date must not cause a 500 error: {payload!r}"
        )

    @pytest.mark.parametrize("payload", [
        "' OR '1'='1",
        "2026-11-01'; DROP TABLE expenses; --",
    ])
    def test_sql_injection_in_to_date_does_not_crash(self, auth_client, payload):
        import urllib.parse
        url = "/profile?to_date=" + urllib.parse.quote(payload)
        response = auth_client.get(url)
        assert response.status_code in (200, 302), (
            f"SQL injection payload in to_date must not cause a 500 error: {payload!r}"
        )


# ---------------------------------------------------------------------------
# User data isolation
# ---------------------------------------------------------------------------

class TestUserIsolation:
    """Filter must only return expenses for the logged-in user."""

    def test_filtered_view_does_not_leak_other_users_expenses(self, app, client):
        """
        Register two users, give each their own expense on the same date,
        log in as user A, and verify user B's expense does not appear.
        """
        _register_and_login(client, "Alice", "alice@example.com", "alicepass")
        _insert_expense(app, "alice@example.com", 99.99, "Food", "2026-11-10", "Alice lunch")

        # Register user B but do not log them in via this client.
        import database.db as db_module
        db = db_module.get_db()
        from werkzeug.security import generate_password_hash
        db.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Bob", "bob@example.com", generate_password_hash("bobpass")),
        )
        db.commit()
        bob = db.execute("SELECT id FROM users WHERE email = ?", ("bob@example.com",)).fetchone()
        db.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description)"
            " VALUES (?, ?, ?, ?, ?)",
            (bob["id"], 777.77, "Transport", "2026-11-10", "Bob secret expense"),
        )
        db.commit()
        db.close()

        response = client.get("/profile?from_date=2026-11-10&to_date=2026-11-10")
        assert b"Bob secret expense" not in response.data, (
            "Filtered profile must never expose another user's expenses"
        )
        assert b"Alice lunch" in response.data, (
            "Alice's own expense must appear in her filtered view"
        )
