import os
import random
import sqlite3
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory

from ai_engine import match_driver, predict_trip

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Auto-detect frontend directory so it works in BOTH:
# 1) saarthi/backend/app.py + saarthi/frontend/index.html
# 2) Saarthi--main/app.py + Saarthi--main/index.html (flat GitHub folder)
if os.path.isfile(os.path.join(BASE_DIR, "index.html")):
    FRONTEND_DIR = BASE_DIR
elif os.path.isfile(os.path.join(BASE_DIR, "frontend", "index.html")):
    FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
else:
    FRONTEND_DIR = os.path.join(os.path.dirname(BASE_DIR), "frontend")

DB_PATH = os.path.join(BASE_DIR, "saarthi.db")

app = Flask(__name__, static_folder=FRONTEND_DIR)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_column(cur, table, column, definition):
    cur.execute(f"PRAGMA table_info({table})")
    cols = [row[1] for row in cur.fetchall()]
    if column not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            contact TEXT UNIQUE NOT NULL,
            role TEXT DEFAULT 'commuter',
            gender TEXT DEFAULT 'male',
            emergency_contact TEXT DEFAULT '',
            password_hash TEXT DEFAULT '',
            wallet INTEGER DEFAULT 500
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS drivers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contact TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            mode TEXT NOT NULL,
            vehicle TEXT NOT NULL,
            gender TEXT DEFAULT 'male',
            lat REAL NOT NULL,
            lng REAL NOT NULL,
            rating REAL DEFAULT 4.8,
            safety INTEGER DEFAULT 96,
            quiet INTEGER DEFAULT 1,
            is_online INTEGER DEFAULT 1
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS rides (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_email TEXT NOT NULL,
            pickup TEXT NOT NULL,
            dropoff TEXT NOT NULL,
            mode TEXT NOT NULL,
            driver TEXT,
            driver_gender TEXT DEFAULT 'male',
            vehicle TEXT,
            eta TEXT,
            fare TEXT,
            fare_num INTEGER DEFAULT 0,
            payment TEXT DEFAULT 'Saarthi Wallet',
            auto_pay INTEGER DEFAULT 1,
            scheduled_for TEXT DEFAULT '',
            status TEXT DEFAULT 'Captain Assigned',
            otp TEXT,
            ai_reason TEXT DEFAULT ''
        )
        """
    )

    # Safe migrations for older saarthi.db files
    _ensure_column(cur, "users", "role", "TEXT DEFAULT 'commuter'")
    _ensure_column(cur, "users", "gender", "TEXT DEFAULT 'male'")
    _ensure_column(cur, "users", "emergency_contact", "TEXT DEFAULT ''")
    _ensure_column(cur, "users", "password_hash", "TEXT DEFAULT ''")
    _ensure_column(cur, "users", "wallet", "INTEGER DEFAULT 500")

    _ensure_column(cur, "drivers", "gender", "TEXT DEFAULT 'male'")
    _ensure_column(cur, "drivers", "is_online", "INTEGER DEFAULT 1")

    _ensure_column(cur, "rides", "driver_gender", "TEXT DEFAULT 'male'")
    _ensure_column(cur, "rides", "fare_num", "INTEGER DEFAULT 0")
    _ensure_column(cur, "rides", "auto_pay", "INTEGER DEFAULT 1")
    _ensure_column(cur, "rides", "scheduled_for", "TEXT DEFAULT ''")
    _ensure_column(cur, "rides", "ai_reason", "TEXT DEFAULT ''")

    # Seed 8 online captains in Indore (4 male + 4 female across all modes)
    seed_drivers = [
        ("rohan@saarthi", "Rohan", "Saarthi Moto", "MP09 AB 4421", "male", 22.7196, 75.8577, 4.8, 96, 1, 1),
        ("priya@saarthi", "Priya", "Saarthi Moto", "MP09 FM 2041", "female", 22.7244, 75.8640, 4.9, 99, 1, 1),
        ("suresh@saarthi", "Suresh", "Saarthi Auto", "MP09 R 7732", "male", 22.7150, 75.8512, 4.9, 98, 1, 1),
        ("ananya@saarthi", "Ananya", "Saarthi Auto", "MP09 FM 3318", "female", 22.7280, 75.8720, 4.9, 99, 1, 1),
        ("aarav@saarthi", "Aarav", "Saarthi Prime Cab", "MP09 TA 9081", "male", 22.7310, 75.8605, 4.9, 99, 1, 1),
        ("meera@saarthi", "Meera", "Saarthi Prime Cab", "MP09 FM 8820", "female", 22.7120, 75.8690, 4.9, 99, 1, 1),
        ("deepak@saarthi", "Deepak", "Saarthi Parcel", "MP09 P 2214", "male", 22.7215, 75.8450, 4.7, 95, 0, 1),
        ("kavya@saarthi", "Kavya", "Saarthi Parcel", "MP09 FM 1190", "female", 22.7350, 75.8550, 4.8, 97, 1, 1),
    ]
    for d in seed_drivers:
        cur.execute(
            """
            INSERT OR IGNORE INTO drivers
            (contact, name, mode, vehicle, gender, lat, lng, rating, safety, quiet, is_online)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            d,
        )

    conn.commit()
    conn.close()


def dispatch_due_scheduled_rides(conn=None):
    """Auto-assign any scheduled ride whose scheduled_for time has arrived."""
    close_after = False
    if conn is None:
        conn = get_db()
        close_after = True

    cur = conn.cursor()
    cur.execute("SELECT * FROM rides WHERE status = 'Scheduled' AND scheduled_for != ''")
    scheduled = cur.fetchall()
    now = datetime.now()
    dispatched_ids = []

    if scheduled:
        cur.execute("SELECT * FROM drivers WHERE is_online = 1")
        drivers = [dict(r) for r in cur.fetchall()]

        for ride in scheduled:
            try:
                due_dt = datetime.fromisoformat(ride["scheduled_for"].replace("Z", ""))
            except ValueError:
                continue

            if due_dt <= now:
                cur.execute("SELECT gender FROM users WHERE contact = ?", (ride["user_email"],))
                u = cur.fetchone()
                commuter_gender = u["gender"] if u else "male"
                chosen, reason = match_driver(drivers, ride["mode"], "fastest", commuter_gender)
                if chosen:
                    cur.execute(
                        """
                        UPDATE rides
                        SET driver = ?, driver_gender = ?, vehicle = ?, status = 'Captain Assigned',
                            ai_reason = ?
                        WHERE id = ?
                        """,
                        (
                            chosen["name"],
                            chosen.get("gender", "male"),
                            chosen["vehicle"],
                            f"Scheduled Auto-Dispatch • {reason}",
                            ride["id"],
                        ),
                    )
                    dispatched_ids.append(ride["id"])

    conn.commit()
    if close_after:
        conn.close()
    return dispatched_ids


@app.route("/")
def serve_index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/api/signup", methods=["POST"])
def signup():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    contact = (data.get("contact") or "").strip()
    role = (data.get("role") or "commuter").strip().lower()
    gender = (data.get("gender") or "male").strip().lower()
    emergency_contact = (data.get("emergency_contact") or "").strip()
    mode = (data.get("mode") or "Saarthi Moto").strip()
    vehicle = (data.get("vehicle") or "MP09 XX 1234").strip()

    if not name or not contact:
        return jsonify({"error": "Name and phone/email are required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE contact = ?", (contact,))
    existing = cur.fetchone()
    if existing:
        conn.close()
        return jsonify({"error": "Account already exists. Please sign in."}), 409

    cur.execute(
        """
        INSERT INTO users (name, contact, role, gender, emergency_contact, wallet)
        VALUES (?, ?, ?, ?, ?, 500)
        """,
        (name, contact, role, gender, emergency_contact),
    )

    if role == "driver":
        cur.execute(
            """
            INSERT OR IGNORE INTO drivers
            (contact, name, mode, vehicle, gender, lat, lng, rating, safety, quiet, is_online)
            VALUES (?, ?, ?, ?, ?, 22.7196, 75.8577, 4.9, 98, 1, 1)
            """,
            (contact, name, mode, vehicle, gender),
        )

    conn.commit()
    cur.execute("SELECT * FROM users WHERE contact = ?", (contact,))
    user = dict(cur.fetchone())
    conn.close()
    return jsonify({"message": "Account created", "user": user}), 201


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(force=True)
    contact = (data.get("contact") or "").strip()
    role = (data.get("role") or "").strip().lower()
    gender = (data.get("gender") or "").strip().lower()

    if not contact:
        return jsonify({"error": "Phone number or email is required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE contact = ?", (contact,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Account not found. Please sign up first."}), 404

    if role in ("commuter", "driver") or gender in ("male", "female"):
        new_role = role if role in ("commuter", "driver") else row["role"]
        new_gender = gender if gender in ("male", "female") else row["gender"]
        cur.execute(
            "UPDATE users SET role = ?, gender = ? WHERE contact = ?",
            (new_role, new_gender, contact),
        )
        conn.commit()
        cur.execute("SELECT * FROM users WHERE contact = ?", (contact,))
        row = cur.fetchone()

    user = dict(row)
    conn.close()
    return jsonify({"message": "Logged in", "user": user})


@app.route("/api/user/emergency-contact", methods=["POST"])
def save_emergency_contact():
    data = request.get_json(force=True)
    contact = (data.get("contact") or "").strip()
    emergency_contact = (data.get("emergency_contact") or "").strip()
    if not contact:
        return jsonify({"error": "User contact is required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE users SET emergency_contact = ? WHERE contact = ?",
        (emergency_contact, contact),
    )
    conn.commit()
    cur.execute("SELECT * FROM users WHERE contact = ?", (contact,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"message": "Emergency contact saved", "user": dict(row)})


@app.route("/api/sos", methods=["POST"])
def trigger_sos():
    data = request.get_json(force=True)
    contact = (data.get("contact") or "").strip()
    lat = data.get("lat", 22.7196)
    lng = data.get("lng", 75.8577)
    ride_id = data.get("ride_id")

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT name, emergency_contact FROM users WHERE contact = ?", (contact,))
    user = cur.fetchone()
    conn.close()

    if not user or not (user["emergency_contact"] or "").strip():
        return jsonify({"error": "No emergency contact saved. Add one in Profile."}), 400

    maps_link = f"https://www.google.com/maps?q={lat},{lng}"
    alert_msg = (
        f"SOS from {user['name']} (Ride #{ride_id or 'N/A'})! "
        f"Live location: {maps_link}"
    )
    return jsonify(
        {
            "status": "SOS Sent",
            "shared_to": user["emergency_contact"],
            "maps_link": maps_link,
            "message": alert_msg,
        }
    )


@app.route("/api/drivers/online", methods=["GET"])
def get_online_drivers():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM drivers WHERE is_online = 1")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"drivers": rows})


@app.route("/api/driver/status", methods=["POST"])
def set_driver_status():
    data = request.get_json(force=True)
    contact = (data.get("contact") or "").strip()
    is_online = 1 if data.get("is_online", True) else 0
    lat = data.get("lat")
    lng = data.get("lng")

    conn = get_db()
    cur = conn.cursor()
    if lat is not None and lng is not None:
        cur.execute(
            "UPDATE drivers SET is_online = ?, lat = ?, lng = ? WHERE contact = ?",
            (is_online, float(lat), float(lng), contact),
        )
    else:
        cur.execute(
            "UPDATE drivers SET is_online = ? WHERE contact = ?",
            (is_online, contact),
        )
    conn.commit()
    conn.close()
    return jsonify({"message": "Driver status updated", "is_online": bool(is_online)})


@app.route("/api/driver/requests", methods=["GET"])
def get_driver_requests():
    conn = get_db()
    dispatch_due_scheduled_rides(conn)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT * FROM rides
        WHERE status IN ('Captain Assigned', 'Scheduled', 'Searching')
        ORDER BY id DESC LIMIT 20
        """
    )
    rides = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"requests": rides})


@app.route("/api/driver/accept/<int:ride_id>", methods=["POST"])
def driver_accept_ride(ride_id):
    data = request.get_json(force=True) or {}
    driver_name = data.get("driver_name", "Saarthi Captain")
    driver_gender = data.get("driver_gender", "male")
    vehicle = data.get("vehicle", "MP09 XX 1234")

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE rides
        SET driver = ?, driver_gender = ?, vehicle = ?, status = 'In Progress'
        WHERE id = ?
        """,
        (driver_name, driver_gender, vehicle, ride_id),
    )
    conn.commit()
    cur.execute("SELECT * FROM rides WHERE id = ?", (ride_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "Ride not found"}), 404
    return jsonify({"message": "Ride accepted", "ride": dict(row)})


@app.route("/api/wallet/add", methods=["POST"])
def add_wallet():
    data = request.get_json(force=True)
    contact = (data.get("contact") or "").strip()
    amount = int(data.get("amount") or 0)
    if not contact or amount <= 0:
        return jsonify({"error": "Valid contact and positive amount required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE users SET wallet = wallet + ? WHERE contact = ?", (amount, contact))
    conn.commit()
    cur.execute("SELECT wallet FROM users WHERE contact = ?", (contact,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"message": f"₹{amount} added", "wallet": row["wallet"]})


@app.route("/api/book-ride", methods=["POST"])
def book_ride():
    data = request.get_json(force=True)
    user_email = (data.get("user_email") or "").strip()
    pickup = (data.get("pickup") or "Indore").strip()
    dropoff = (data.get("dropoff") or "").strip()
    mode = (data.get("mode") or "Saarthi Moto").strip()
    distance_km = float(data.get("distance_km") or 3.0)
    preference = (data.get("preference") or "fastest").strip()
    payment = (data.get("payment") or "Saarthi Wallet").strip()
    promo_code = (data.get("promo_code") or "").strip()
    commuter_gender = (data.get("commuter_gender") or "").strip().lower()
    scheduled_for = (data.get("scheduled_for") or "").strip()

    if not user_email or not dropoff:
        return jsonify({"error": "User and dropoff location are required"}), 400

    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT * FROM users WHERE contact = ?", (user_email,))
    user = cur.fetchone()
    if user and not commuter_gender:
        commuter_gender = (user["gender"] or "male").lower()
    if not commuter_gender:
        commuter_gender = "male"

    trip = predict_trip(mode, distance_km, promo_code)
    fare_num = trip["fare_num"]
    fare_text = trip["fare_text"]
    eta_text = f"{trip['eta_min']} min"
    auto_pay = 1 if payment == "Saarthi Wallet" else 0

    # Check if scheduled for the future (do NOT deduct wallet at booking time!)
    is_future_schedule = False
    if scheduled_for:
        try:
            sched_dt = datetime.fromisoformat(scheduled_for.replace("Z", ""))
            if sched_dt > datetime.now():
                is_future_schedule = True
        except ValueError:
            is_future_schedule = False

    otp = str(random.randint(1000, 9999))

    if is_future_schedule:
        status = "Scheduled"
        driver_name = "Auto-assigning at pickup time"
        driver_gender = ""
        vehicle = mode
        ai_reason = f"Scheduled for {scheduled_for.replace('T', ' ')}"
    else:
        cur.execute("SELECT * FROM drivers WHERE is_online = 1")
        drivers = [dict(r) for r in cur.fetchall()]
        chosen, ai_reason = match_driver(drivers, mode, preference, commuter_gender)
        if not chosen:
            conn.close()
            return jsonify({"error": "No online captains available"}), 503
        status = "Captain Assigned"
        driver_name = chosen["name"]
        driver_gender = chosen.get("gender", "male")
        vehicle = chosen["vehicle"]

    cur.execute(
        """
        INSERT INTO rides
        (user_email, pickup, dropoff, mode, driver, driver_gender, vehicle, eta,
         fare, fare_num, payment, auto_pay, scheduled_for, status, otp, ai_reason)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_email,
            pickup,
            dropoff,
            mode,
            driver_name,
            driver_gender,
            vehicle,
            eta_text,
            fare_text,
            fare_num,
            payment,
            auto_pay,
            scheduled_for if is_future_schedule else "",
            status,
            otp,
            ai_reason,
        ),
    )
    ride_id = cur.lastrowid
    conn.commit()
    cur.execute("SELECT * FROM rides WHERE id = ?", (ride_id,))
    ride = dict(cur.fetchone())
    wallet_balance = user["wallet"] if user else 500
    conn.close()

    return jsonify(
        {
            "ride": ride,
            "wallet": wallet_balance,
            "trip_estimate": trip,
        }
    ), 201


@app.route("/api/rides/<int:ride_id>/complete-autopay", methods=["POST"])
def complete_ride_autopay(ride_id):
    data = request.get_json(force=True) or {}
    user_email = (data.get("user_email") or "").strip()

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM rides WHERE id = ?", (ride_id,))
    ride = cur.fetchone()
    if not ride:
        conn.close()
        return jsonify({"error": "Ride not found"}), 404

    if ride["status"] == "Completed":
        conn.close()
        return jsonify({"error": "Ride already completed"}), 400

    email = user_email or ride["user_email"]
    cur.execute("SELECT wallet FROM users WHERE contact = ?", (email,))
    user = cur.fetchone()
    if not user:
        conn.close()
        return jsonify({"error": "User not found"}), 404

    wallet = int(user["wallet"])
    fare_num = int(ride["fare_num"] or 0)
    deducted = 0

    if ride["auto_pay"] and ride["payment"] == "Saarthi Wallet":
        if wallet < fare_num:
            conn.close()
            return jsonify({"error": f"Insufficient wallet balance (₹{wallet}). Need ₹{fare_num}."}), 400
        wallet -= fare_num
        deducted = fare_num
        cur.execute("UPDATE users SET wallet = ? WHERE contact = ?", (wallet, email))

    cur.execute("UPDATE rides SET status = 'Completed' WHERE id = ?", (ride_id,))
    conn.commit()
    cur.execute("SELECT * FROM rides WHERE id = ?", (ride_id,))
    updated_ride = dict(cur.fetchone())
    conn.close()

    return jsonify(
        {
            "message": "Ride completed",
            "deducted": deducted,
            "wallet": wallet,
            "ride": updated_ride,
        }
    )


@app.route("/api/rides/dispatch-scheduled", methods=["POST"])
def manual_dispatch_scheduled():
    ids = dispatch_due_scheduled_rides()
    return jsonify({"dispatched_ride_ids": ids, "count": len(ids)})


@app.route("/api/rides", methods=["GET"])
def list_rides():
    user_email = (request.args.get("user_email") or "").strip()
    conn = get_db()
    dispatch_due_scheduled_rides(conn)
    cur = conn.cursor()
    if user_email:
        cur.execute(
            "SELECT * FROM rides WHERE user_email = ? ORDER BY id DESC",
            (user_email,),
        )
    else:
        cur.execute("SELECT * FROM rides ORDER BY id DESC")
    rides = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"rides": rides})


@app.route("/api/rides/<int:ride_id>/status", methods=["PATCH"])
def update_ride_status(ride_id):
    data = request.get_json(force=True)
    status = (data.get("status") or "").strip()
    if not status:
        return jsonify({"error": "Status required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE rides SET status = ? WHERE id = ?", (status, ride_id))
    conn.commit()
    cur.execute("SELECT * FROM rides WHERE id = ?", (ride_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "Ride not found"}), 404
    return jsonify({"ride": dict(row)})


@app.route("/api/rides/<int:ride_id>", methods=["DELETE"])
def delete_ride(ride_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM rides WHERE id = ?", (ride_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "Ride deleted"})


if __name__ == "__main__":
    init_db()
    print(f"Serving frontend from: {FRONTEND_DIR}")
    app.run(debug=True, host="127.0.0.1", port=5000)
