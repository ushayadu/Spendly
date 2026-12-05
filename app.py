import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, session, redirect, url_for, make_response
from werkzeug.security import generate_password_hash, check_password_hash
from database.db import get_db, init_db, seed_db

app = Flask(__name__)
app.secret_key = "dev-secret-key"  # TODO: replace with env var in production


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

def _parse_date_filter(args):
    """Parse and validate from_date/to_date query params.

    Returns (from_date, to_date, date_clause, date_params) where
    date_clause is a SQL fragment safe to append after 'WHERE user_id = ?'
    and date_params is the matching bound-parameter tuple.
    All are empty/None when params are absent or invalid.
    """
    from_date = None
    to_date = None
    try:
        raw_from = args.get("from_date", "").strip()
        raw_to   = args.get("to_date", "").strip()
        if raw_from:
            from_date = datetime.strptime(raw_from, "%Y-%m-%d").strftime("%Y-%m-%d")
        if raw_to:
            to_date = datetime.strptime(raw_to, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        from_date = None
        to_date = None

    if from_date and to_date and from_date > to_date:
        from_date = None
        to_date = None

    date_clause = ""
    date_params: tuple = ()
    if from_date and to_date:
        date_clause = " AND date >= ? AND date <= ?"
        date_params = (from_date, to_date)
    elif from_date:
        date_clause = " AND date >= ?"
        date_params = (from_date,)
    elif to_date:
        date_clause = " AND date <= ?"
        date_params = (to_date,)

    return from_date, to_date, date_clause, date_params


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    user_id = session["user_id"]
    db = get_db()

    # Use the most recent month the user has expenses (avoids empty "this month" for demo data)
    recent_row = db.execute(
        "SELECT strftime('%Y-%m', date) AS month FROM expenses"
        " WHERE user_id = ? ORDER BY date DESC LIMIT 1",
        (user_id,)
    ).fetchone()

    if recent_row:
        month = recent_row["month"]

        stats_row = db.execute(
            "SELECT SUM(amount) AS total, COUNT(*) AS count FROM expenses"
            " WHERE user_id = ? AND strftime('%Y-%m', date) = ?",
            (user_id, month)
        ).fetchone()

        prev_row = db.execute(
            "SELECT SUM(amount) AS total FROM expenses"
            " WHERE user_id = ? AND strftime('%Y-%m', date) = strftime('%Y-%m', date(? || '-01', '-1 month'))",
            (user_id, month)
        ).fetchone()

        this_total = stats_row["total"] or 0.0
        last_total = prev_row["total"] or 0.0
        pct_change = round((this_total - last_total) / last_total * 100) if last_total > 0 else None

        top_cat = db.execute(
            "SELECT category FROM expenses WHERE user_id = ? AND strftime('%Y-%m', date) = ?"
            " GROUP BY category ORDER BY SUM(amount) DESC LIMIT 1",
            (user_id, month)
        ).fetchone()

        cat_rows = db.execute(
            "SELECT category, SUM(amount) AS amount FROM expenses"
            " WHERE user_id = ? AND strftime('%Y-%m', date) = ?"
            " GROUP BY category ORDER BY amount DESC LIMIT 3",
            (user_id, month)
        ).fetchall()
        max_amount = cat_rows[0]["amount"] if cat_rows else 1
        overview_cats = [
            {"name": r["category"], "pct": round(r["amount"] / max_amount * 100)}
            for r in cat_rows
        ]

        overview = {
            "total": this_total,
            "count": stats_row["count"],
            "top_category": top_cat["category"] if top_cat else "—",
            "pct_change": pct_change,
        }
    else:
        overview = {"total": 0.0, "count": 0, "top_category": "—", "pct_change": None}
        overview_cats = []

    db.close()

    response = make_response(render_template("landing.html", overview=overview, overview_cats=overview_cats))
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/register")
def register():
    return render_template("register.html")


@app.route("/register", methods=["POST"])
def register_post():
    name     = request.form.get("name", "").strip()
    email    = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    confirm  = request.form.get("confirm_password", "")

    if not name or not email or not password or not confirm:
        return render_template("register.html", error="All fields are required.")

    if password != confirm:
        return render_template("register.html", error="Passwords do not match.")

    try:
        db = get_db()
        db.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, generate_password_hash(password)),
        )
        db.commit()
        user = db.execute(
            "SELECT id FROM users WHERE email = ?", (email,)
        ).fetchone()
        session["user_id"]   = user["id"]
        session["user_name"] = name
        db.close()
    except sqlite3.IntegrityError:
        return render_template("register.html", error="An account with that email already exists.")

    return redirect(url_for("login", email=email))


@app.route("/login")
def login():
    email = request.args.get("email", "")
    return render_template("login.html", email=email)


@app.route("/login", methods=["POST"])
def login_post():
    email    = request.form.get("email", "").strip()
    password = request.form.get("password", "")

    if not email or not password:
        return render_template("login.html", error="All fields are required.")

    db   = get_db()
    user = db.execute(
        "SELECT id, name, password_hash FROM users WHERE email = ?", (email,)
    ).fetchone()
    db.close()

    if user is None or not check_password_hash(user["password_hash"], password):
        return render_template("login.html", error="Invalid email or password.")

    session["user_id"]   = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("landing"))


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    user_id = session["user_id"]

    from_date, to_date, date_clause, date_params = _parse_date_filter(request.args)

    # Human-readable versions for the filter notice
    from_date_display = datetime.strptime(from_date, "%Y-%m-%d").strftime("%d %b %Y") if from_date else None
    to_date_display   = datetime.strptime(to_date,   "%Y-%m-%d").strftime("%d %b %Y") if to_date   else None

    db = get_db()

    # User info
    row = db.execute(
        "SELECT name, email, created_at FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    member_since = datetime.strptime(row["created_at"], "%Y-%m-%d %H:%M:%S").strftime("%B %Y")
    user = {
        "name": row["name"],
        "email": row["email"],
        "member_since": member_since,
    }

    # Stats
    stats_row = db.execute(
        "SELECT SUM(amount) AS total, COUNT(*) AS count FROM expenses"
        " WHERE user_id = ?" + date_clause,
        (user_id,) + date_params,
    ).fetchone()
    top_cat_row = db.execute(
        "SELECT category FROM expenses WHERE user_id = ?" + date_clause +
        " GROUP BY category ORDER BY SUM(amount) DESC LIMIT 1",
        (user_id,) + date_params,
    ).fetchone()
    total_spent = stats_row["total"] or 0.0
    stats = {
        "total_spent": total_spent,
        "transaction_count": stats_row["count"],
        "top_category": top_cat_row["category"] if top_cat_row else "—",
    }

    # Transactions
    txn_rows = db.execute(
        "SELECT date, description, category, amount FROM expenses"
        " WHERE user_id = ?" + date_clause + " ORDER BY date DESC",
        (user_id,) + date_params,
    ).fetchall()
    transactions = [dict(r) for r in txn_rows]

    # Category breakdown
    cat_rows = db.execute(
        "SELECT category AS name, SUM(amount) AS amount FROM expenses"
        " WHERE user_id = ?" + date_clause +
        " GROUP BY category ORDER BY amount DESC",
        (user_id,) + date_params,
    ).fetchall()
    divisor = total_spent or 1
    categories = [
        {"name": r["name"], "amount": r["amount"], "pct": round(r["amount"] / divisor * 100)}
        for r in cat_rows
    ]

    db.close()

    return render_template("profile.html",
        user=user,
        stats=stats,
        transactions=transactions,
        categories=categories,
        from_date=from_date,
        to_date=to_date,
        from_date_display=from_date_display,
        to_date_display=to_date_display,
        filter_active=bool(from_date or to_date),
    )


@app.route("/profile", methods=["POST"])
def profile_post():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    user_id = session["user_id"]
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")

    def rerender(error):
        db = get_db()
        row = db.execute(
            "SELECT name, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        member_since = datetime.strptime(row["created_at"], "%Y-%m-%d %H:%M:%S").strftime("%B %Y")
        user = {"name": row["name"], "email": row["email"], "member_since": member_since}

        stats_row = db.execute(
            "SELECT SUM(amount) AS total, COUNT(*) AS count FROM expenses WHERE user_id = ?",
            (user_id,)
        ).fetchone()
        top_cat_row = db.execute(
            "SELECT category FROM expenses WHERE user_id = ?"
            " GROUP BY category ORDER BY SUM(amount) DESC LIMIT 1",
            (user_id,)
        ).fetchone()
        total_spent = stats_row["total"] or 0.0
        stats = {
            "total_spent": total_spent,
            "transaction_count": stats_row["count"],
            "top_category": top_cat_row["category"] if top_cat_row else "—",
        }
        txn_rows = db.execute(
            "SELECT date, description, category, amount FROM expenses"
            " WHERE user_id = ? ORDER BY date DESC",
            (user_id,)
        ).fetchall()
        transactions = [dict(r) for r in txn_rows]
        cat_rows = db.execute(
            "SELECT category AS name, SUM(amount) AS amount FROM expenses"
            " WHERE user_id = ? GROUP BY category ORDER BY amount DESC",
            (user_id,)
        ).fetchall()
        divisor = total_spent or 1
        categories = [
            {"name": r["name"], "amount": r["amount"], "pct": round(r["amount"] / divisor * 100)}
            for r in cat_rows
        ]
        db.close()
        fd, td, _, _ = _parse_date_filter(request.args)
        return render_template("profile.html",
            user=user, stats=stats, transactions=transactions,
            categories=categories, error=error,
            from_date=fd, to_date=td,
            from_date_display=datetime.strptime(fd, "%Y-%m-%d").strftime("%d %b %Y") if fd else None,
            to_date_display=datetime.strptime(td, "%Y-%m-%d").strftime("%d %b %Y") if td else None,
            filter_active=bool(fd or td),
        )

    if not name or not email:
        return rerender("Name and email are required.")

    db = get_db()
    user_row = db.execute(
        "SELECT password_hash FROM users WHERE id = ?", (user_id,)
    ).fetchone()

    if not check_password_hash(user_row["password_hash"], current_password):
        db.close()
        return rerender("Current password is incorrect.")

    if new_password and new_password != confirm_password:
        db.close()
        return rerender("New passwords do not match.")

    try:
        db.execute(
            "UPDATE users SET name = ?, email = ? WHERE id = ?",
            (name, email, user_id)
        )
        if new_password:
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (generate_password_hash(new_password), user_id)
            )
        db.commit()
    except sqlite3.IntegrityError:
        db.close()
        return rerender("That email is already in use.")

    db.close()
    session["user_name"] = name
    return redirect(url_for("profile") + "?updated=1")


@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


with app.app_context():
    init_db()
    seed_db()


if __name__ == "__main__":
    app.run(debug=True, port=5001)
