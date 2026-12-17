
"""EcoTrack - Smart Waste Management and Recycling Platform"""

import os
import json
import sqlite3
import secrets
from pathlib import Path
from datetime import datetime, date
from functools import wraps
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, abort, jsonify
)
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

app = Flask(__name__, instance_relative_config=True)

app.config.update(
    SECRET_KEY=os.environ.get(
        "SECRET_KEY", "dev-only-change-this-secret"
    ),
    DATABASE=os.environ.get(
        "DATABASE_PATH",
        str(Path(app.instance_path) / "ecotrack.db")
    ),
    UPLOAD_FOLDER=str(BASE_DIR / "static" / "uploads"),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    ALLOWED_EXTENSIONS={"png", "jpg", "jpeg", "webp"},
)

Path(app.instance_path).mkdir(parents=True, exist_ok=True)
Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

csrf = CSRFProtect(app)

CATEGORIES = [
    "Plastic", "Paper", "Organic",
    "Electronic", "Medical", "Other"
]

STATUSES = ["Pending", "In Progress", "Resolved"]

COLLECTION_STATUSES = [
    "Requested", "Assigned", "Collected", "Cancelled"
]


# =========================================================
# DATABASE
# =========================================================

def get_db():
    db = sqlite3.connect(app.config["DATABASE"])
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    schema_path = BASE_DIR / "schema.sql"

    if not schema_path.exists():
        raise FileNotFoundError(
            "schema.sql not found. Keep schema.sql "
            "in the same folder as app.py."
        )

    with get_db() as db:
        db.executescript(
            schema_path.read_text(encoding="utf-8")
        )

        for category in CATEGORIES:
            db.execute(
                "INSERT OR IGNORE INTO waste_categories(name) VALUES (?)",
                (category,)
            )


# =========================================================
# AUTHENTICATION
# =========================================================

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(
                url_for("login", next=request.path)
            )

        return fn(*args, **kwargs)

    return wrapped


def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if session.get("role") != "admin":
            abort(403)

        return fn(*args, **kwargs)

    return wrapped


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in app.config["ALLOWED_EXTENSIONS"]
    )


@app.context_processor
def inject_globals():
    return {
        "current_user": session,
        "categories": CATEGORIES,
        "current_year": datetime.now().year
    }


@app.errorhandler(413)
def too_large(error):
    flash(
        "Image is too large. Maximum size is 5 MB.",
        "danger"
    )
    return redirect(
        request.referrer or url_for("report_waste")
    )


# =========================================================
# HOME PAGE
# =========================================================

@app.route("/")
def home():

    with get_db() as db:

        stats = {
            "reports": db.execute(
                "SELECT COUNT(*) FROM waste_complaints"
            ).fetchone()[0],

            "resolved": db.execute(
                "SELECT COUNT(*) FROM waste_complaints "
                "WHERE status='Resolved'"
            ).fetchone()[0],

            "collections": db.execute(
                "SELECT COUNT(*) FROM collection_requests"
            ).fetchone()[0],

            "users": db.execute(
                "SELECT COUNT(*) FROM users WHERE role='user'"
            ).fetchone()[0]
        }

    return render_template("home.html", stats=stats)


# =========================================================
# USER REGISTRATION
# =========================================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()

        if not name or len(name) > 100 or not email or len(password) < 8:

            flash(
                "Enter your name and email. Password must contain at least 8 characters.",
                "danger"
            )

        else:

            try:

                with get_db() as db:

                    db.execute(
                        """INSERT INTO users
                        (name,email,password_hash,phone,role)
                        VALUES(?,?,?,?,?)""",

                        (
                            name,
                            email,
                            generate_password_hash(password),
                            phone,
                            "user"
                        )
                    )

                flash(
                    "Account created successfully. Please log in.",
                    "success"
                )

                return redirect(url_for("login"))

            except sqlite3.IntegrityError:

                flash(
                    "An account with this email already exists.",
                    "danger"
                )

    return render_template("auth.html", mode="register")


# =========================================================
# USER LOGIN
# =========================================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with get_db() as db:

            user = db.execute(
                "SELECT * FROM users WHERE email=?",
                (email,)
            ).fetchone()

        if user and check_password_hash(
            user["password_hash"], password
        ):

            session.clear()

            session.update(
                user_id=user["id"],
                name=user["name"],
                role=user["role"],
                email=user["email"]
            )

            flash(
                f"Welcome back, {user['name']}!",
                "success"
            )

            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))

            destination = request.args.get("next", "")

            if destination.startswith("/") and not destination.startswith("//"):
                return redirect(destination)

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "danger")

    return render_template("auth.html", mode="login")


# =========================================================
# LOGOUT
# =========================================================

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    session.clear()

    flash("You have been logged out.", "info")

    return redirect(url_for("home"))


# =========================================================
# USER PROFILE
# =========================================================

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():

    with get_db() as db:

        if request.method == "POST":

            name = request.form.get("name", "").strip()
            phone = request.form.get("phone", "").strip()

            if not name:

                flash("Name cannot be empty.", "danger")

            else:

                db.execute(
                    "UPDATE users SET name=?, phone=? WHERE id=?",
                    (name, phone, session["user_id"])
                )

                session["name"] = name

                flash(
                    "Profile updated successfully.",
                    "success"
                )

                return redirect(url_for("profile"))

        user = db.execute(
            """SELECT id,name,email,phone,created_at
            FROM users WHERE id=?""",
            (session["user_id"],)
        ).fetchone()

    return render_template("profile.html", user=user)


# =========================================================
# CITIZEN DASHBOARD
# =========================================================

@app.route("/dashboard")
@login_required
def dashboard():

    uid = session["user_id"]

    with get_db() as db:

        complaints = db.execute(
            """SELECT * FROM waste_complaints
            WHERE user_id=?
            ORDER BY created_at DESC LIMIT 8""",
            (uid,)
        ).fetchall()

        requests_list = db.execute(
            """SELECT * FROM collection_requests
            WHERE user_id=?
            ORDER BY created_at DESC LIMIT 8""",
            (uid,)
        ).fetchall()

        stats = {

            "total": db.execute(
                "SELECT COUNT(*) FROM waste_complaints WHERE user_id=?",
                (uid,)
            ).fetchone()[0],

            "pending": db.execute(
                """SELECT COUNT(*) FROM waste_complaints
                WHERE user_id=? AND status='Pending'""",
                (uid,)
            ).fetchone()[0],

            "resolved": db.execute(
                """SELECT COUNT(*) FROM waste_complaints
                WHERE user_id=? AND status='Resolved'""",
                (uid,)
            ).fetchone()[0],

            "collections": db.execute(
                "SELECT COUNT(*) FROM collection_requests WHERE user_id=?",
                (uid,)
            ).fetchone()[0]
        }

    return render_template(
        "dashboard.html",
        complaints=complaints,
        requests_list=requests_list,
        stats=stats
    )


# =========================================================
# REPORT WASTE
# =========================================================

@app.route("/report", methods=["GET", "POST"])
@login_required
def report_waste():

    if request.method == "POST":

        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "")
        location = request.form.get("location", "").strip()

        photo = request.files.get("image")

        if (
            not title
            or not description
            or not location
            or category not in CATEGORIES
        ):

            flash(
                "Complete all required fields.",
                "danger"
            )

        elif (
            len(title) > 150
            or len(description) > 3000
            or len(location) > 250
        ):

            flash("One or more fields are too long.", "danger")

        elif photo and photo.filename and not allowed_file(photo.filename):

            flash(
                "Upload PNG, JPG, JPEG or WEBP image.",
                "danger"
            )

        else:

            filename = None

            if photo and photo.filename:

                filename = (
                    secrets.token_hex(12)
                    + "_"
                    + secure_filename(photo.filename)
                )

                photo.save(
                    os.path.join(
                        app.config["UPLOAD_FOLDER"],
                        filename
                    )
                )

            with get_db() as db:

                db.execute(
                    """INSERT INTO waste_complaints
                    (user_id,title,description,category,location,image_filename)
                    VALUES(?,?,?,?,?,?)""",

                    (
                        session["user_id"],
                        title,
                        description,
                        category,
                        location,
                        filename
                    )
                )

            flash(
                "Waste report submitted successfully.",
                "success"
            )

            return redirect(url_for("dashboard"))

    return render_template("report.html")


# =========================================================
# COLLECTION REQUEST
# =========================================================

@app.route("/collections", methods=["GET", "POST"])
@login_required
def collections():

    if request.method == "POST":

        waste_type = request.form.get("waste_type", "")
        address = request.form.get("address", "").strip()
        preferred_date = request.form.get("preferred_date", "")

        try:
            parsed = date.fromisoformat(preferred_date)
            valid_date = parsed >= date.today()

        except (ValueError, TypeError):
            valid_date = False

        if (
            waste_type not in CATEGORIES
            or not address
            or len(address) > 300
            or not valid_date
        ):

            flash(
                "Enter valid collection details and date.",
                "danger"
            )

        else:

            with get_db() as db:

                db.execute(
                    """INSERT INTO collection_requests
                    (user_id,waste_type,address,preferred_date)
                    VALUES(?,?,?,?)""",

                    (
                        session["user_id"],
                        waste_type,
                        address,
                        preferred_date
                    )
                )

            flash(
                "Collection request submitted.",
                "success"
            )

            return redirect(url_for("dashboard"))

    return render_template(
        "collections.html",
        today=date.today().isoformat()
    )


# =========================================================
# RECYCLING GUIDE
# =========================================================

@app.route("/recycling")
def recycling():
    return render_template("recycling.html")


# =========================================================
# ADMIN DASHBOARD
# =========================================================

@app.route("/admin")
@admin_required
def admin_dashboard():

    with get_db() as db:

        stats = {

            "users": db.execute(
                "SELECT COUNT(*) FROM users WHERE role='user'"
            ).fetchone()[0],

            "complaints": db.execute(
                "SELECT COUNT(*) FROM waste_complaints"
            ).fetchone()[0],

            "pending": db.execute(
                """SELECT COUNT(*) FROM waste_complaints
                WHERE status='Pending'"""
            ).fetchone()[0],

            "resolved": db.execute(
                """SELECT COUNT(*) FROM waste_complaints
                WHERE status='Resolved'"""
            ).fetchone()[0],

            "collections": db.execute(
                "SELECT COUNT(*) FROM collection_requests"
            ).fetchone()[0]
        }

        complaints = db.execute(
            """SELECT c.*,u.name AS reporter
            FROM waste_complaints c
            JOIN users u ON u.id=c.user_id
            ORDER BY c.created_at DESC LIMIT 100"""
        ).fetchall()

        requests_list = db.execute(
            """SELECT r.*,u.name AS requester
            FROM collection_requests r
            JOIN users u ON u.id=r.user_id
            ORDER BY r.created_at DESC LIMIT 100"""
        ).fetchall()

        users = db.execute(
            """SELECT id,name,email,phone,role,created_at
            FROM users ORDER BY created_at DESC"""
        ).fetchall()

        assignments = db.execute(
            """SELECT a.*,r.address,r.waste_type,
            u.name AS assigned_to
            FROM collection_assignments a
            JOIN collection_requests r ON r.id=a.request_id
            JOIN users u ON u.id=a.assigned_to
            ORDER BY a.created_at DESC"""
        ).fetchall()

        category_rows = db.execute(
            """SELECT category,COUNT(*) AS count
            FROM waste_complaints GROUP BY category"""
        ).fetchall()

        status_rows = db.execute(
            """SELECT status,COUNT(*) AS count
            FROM waste_complaints GROUP BY status"""
        ).fetchall()

        map_rows = db.execute(
            """SELECT id,title,category,location,status
            FROM waste_complaints
            ORDER BY created_at DESC"""
        ).fetchall()

    return render_template(
        "admin.html",
        stats=stats,
        complaints=complaints,
        requests_list=requests_list,
        users=users,
        assignments=assignments,

        category_data=[
            [r["category"], r["count"]]
            for r in category_rows
        ],

        status_data=[
            [r["status"], r["count"]]
            for r in status_rows
        ],

        map_data=[dict(r) for r in map_rows]
    )


# =========================================================
# UPDATE COMPLAINT STATUS
# =========================================================

@app.route(
    "/admin/complaints/<int:complaint_id>",
    methods=["POST"]
)
@admin_required
def update_complaint(complaint_id):

    status = request.form.get("status")

    if status not in STATUSES:
        abort(400)

    with get_db() as db:

        cur = db.execute(
            """UPDATE waste_complaints
            SET status=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=?""",
            (status, complaint_id)
        )

        if cur.rowcount == 0:
            abort(404)

    flash("Complaint status updated.", "success")

    return redirect(
        url_for("admin_dashboard") + "#complaints"
    )


# =========================================================
# ASSIGN COLLECTION
# =========================================================

@app.route(
    "/admin/collections/<int:request_id>/assign",
    methods=["POST"]
)
@admin_required
def assign_collection(request_id):

    assignee = request.form.get("assigned_to", type=int)
    notes = request.form.get("notes", "").strip()

    with get_db() as db:

        target = db.execute(
            "SELECT id FROM users WHERE id=? AND role='admin'",
            (assignee,)
        ).fetchone()

        exists = db.execute(
            "SELECT id FROM collection_requests WHERE id=?",
            (request_id,)
        ).fetchone()

        if not target or not exists:

            flash(
                "Choose a valid administrator and collection request.",
                "danger"
            )

        else:

            db.execute(
                """INSERT INTO collection_assignments
                (request_id,assigned_to,notes)
                VALUES(?,?,?)""",
                (request_id, assignee, notes)
            )

            db.execute(
                """UPDATE collection_requests
                SET status='Assigned',
                updated_at=CURRENT_TIMESTAMP
                WHERE id=?""",
                (request_id,)
            )

            flash("Collection task assigned.", "success")

    return redirect(
        url_for("admin_dashboard") + "#collections"
    )


# =========================================================
# UPDATE COLLECTION STATUS
# =========================================================

@app.route(
    "/admin/collections/<int:request_id>/status",
    methods=["POST"]
)
@admin_required
def update_collection_status(request_id):

    status = request.form.get("status")

    if status not in COLLECTION_STATUSES:
        abort(400)

    with get_db() as db:

        cur = db.execute(
            """UPDATE collection_requests
            SET status=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=?""",
            (status, request_id)
        )

        if cur.rowcount == 0:
            abort(404)

    flash("Collection request updated.", "success")

    return redirect(
        url_for("admin_dashboard") + "#collections"
    )


# =========================================================
# MANAGE USER ROLE
# =========================================================

@app.route(
    "/admin/users/<int:user_id>/role",
    methods=["POST"]
)
@admin_required
def update_user_role(user_id):

    role = request.form.get("role")

    if role not in ["user", "admin"] or user_id == session["user_id"]:

        flash("Invalid role change.", "danger")

    else:

        with get_db() as db:

            db.execute(
                "UPDATE users SET role=? WHERE id=?",
                (role, user_id)
            )

        flash("User role updated.", "success")

    return redirect(
        url_for("admin_dashboard") + "#users"
    )


# =========================================================
# COMPLAINT API
# =========================================================

@app.route("/api/complaints")
@admin_required
def complaint_locations():

    with get_db() as db:

        rows = db.execute(
            """SELECT id,title,category,location,status
            FROM waste_complaints"""
        ).fetchall()

    return jsonify([dict(row) for row in rows])


# =========================================================
# OPENSTREETMAP GEOCODING
# =========================================================

def search_location(search_query):

    params = {
        "format": "jsonv2",
        "limit": 1,
        "countrycodes": "in",
        "q": search_query
    }

    url = (
        "https://nominatim.openstreetmap.org/search?"
        + urlencode(params)
    )

    req = Request(
        url,
        headers={
            "User-Agent": "EcoTrackAcademicProject/1.0"
        }
    )

    with urlopen(req, timeout=15) as response:

        results = json.loads(
            response.read().decode("utf-8")
        )

    return results[0] if results else None


@app.route("/api/geocode")
@admin_required
def geocode_location():

    query = request.args.get("q", "").strip()

    if not query or len(query) > 250:

        return jsonify({
            "error": "Invalid location address."
        }), 400

    # First try the complete address.
    search_queries = [query]

    parts = [
        part.strip()
        for part in query.split(",")
        if part.strip()
    ]

    # Example:
    # Mailoor Hanuman Mandir, Bidar, Karnataka, India
    # Fallback:
    # Bidar, Karnataka, India

    if len(parts) >= 2:

        fallback = ", ".join(parts[-3:])

        if fallback.casefold() != query.casefold():
            search_queries.append(fallback)

    last_error = None

    for search_query in search_queries:

        try:

            result = search_location(search_query)

            if result:

                return jsonify({

                    "lat": float(result["lat"]),

                    "lon": float(result["lon"]),

                    "display_name": result.get(
                        "display_name",
                        search_query
                    ),

                    "matched_query": search_query

                })

        except Exception as error:

            app.logger.exception(
                "Geocoding failed for %s",
                search_query
            )

            last_error = str(error)

    message = (
        "Location not found. Check the address and try again."
    )

    if last_error:
        message = (
            "Location lookup is temporarily unavailable. "
            "Check your internet connection."
        )

    return jsonify({"error": message}), 404


# =========================================================
# DATABASE INITIALIZATION COMMAND
# =========================================================

@app.cli.command("init-db")
def init_db_command():

    init_db()

    print("EcoTrack database initialized successfully.")


# =========================================================
# DEMONSTRATION DATA
# =========================================================

@app.cli.command("seed-demo")
def seed_demo():

    init_db()

    with get_db() as db:

        demo_users = [

            (
                "Admin User",
                "admin@ecotrack.local",
                "Admin@12345",
                "9999999999",
                "admin"
            ),

            (
                "Demo Citizen",
                "citizen@ecotrack.local",
                "Citizen@12345",
                "8888888888",
                "user"
            )
        ]

        for name, email, password, phone, role in demo_users:

            db.execute(
                """INSERT OR IGNORE INTO users
                (name,email,password_hash,phone,role)
                VALUES(?,?,?,?,?)""",

                (
                    name,
                    email,
                    generate_password_hash(password),
                    phone,
                    role
                )
            )

        citizen = db.execute(
            "SELECT id FROM users WHERE email=?",
            ("citizen@ecotrack.local",)
        ).fetchone()

        if citizen and db.execute(
            "SELECT COUNT(*) FROM waste_complaints"
        ).fetchone()[0] == 0:

            citizen_id = citizen["id"]

            db.execute(
                """INSERT INTO waste_complaints
                (user_id,title,description,category,location,status)
                VALUES(?,?,?,?,?,?)""",

                (
                    citizen_id,
                    "Overflowing community bin",
                    "Waste is spilling over near the public park.",
                    "Organic",
                    "Cubbon Park, Bengaluru, Karnataka, India",
                    "Pending"
                )
            )

            db.execute(
                """INSERT INTO waste_complaints
                (user_id,title,description,category,location,status)
                VALUES(?,?,?,?,?,?)""",

                (
                    citizen_id,
                    "Plastic litter near bus stop",
                    "Plastic bottles and wrappers need collection.",
                    "Plastic",
                    "Majestic Bus Stand, Bengaluru, Karnataka, India",
                    "Resolved"
                )
            )

        if citizen and db.execute(
            "SELECT COUNT(*) FROM collection_requests"
        ).fetchone()[0] == 0:

            db.execute(
                """INSERT INTO collection_requests
                (user_id,waste_type,address,preferred_date)
                VALUES(?,?,?,?)""",

                (
                    citizen["id"],
                    "Paper",
                    "Demo address, Bengaluru",
                    date.today().isoformat()
                )
            )

    print("Demo data ready.")


# =========================================================
# APPLICATION START
# =========================================================


# Initialize database when the application starts
init_db()

    app.run(
        debug=os.environ.get("FLASK_DEBUG") == "1"
    )
