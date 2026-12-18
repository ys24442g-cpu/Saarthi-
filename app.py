import os
import random
import sqlite3
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory
from ai_engine import match_driver, predict_trip

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "saarthi.db")

if os.path.exists(os.path.join(BASE_DIR, "index.html")):
    FRONTEND_DIR = BASE_DIR
elif os.path.exists(os.path.join(BASE_DIR, "frontend", "index.html")):
    FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
else:
    FRONTEND_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "frontend"))


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                contact TEXT UNIQUE NOT NULL,
                role TEXT NOT NULL DEFAULT 'commuter',
                gender TEXT NOT NULL DEFAULT 'male',
                emergency_contact TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL DEFAULT '',
                wallet INTEGER NOT NULL DEFAULT 500
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS drivers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contact TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                mode TEXT NOT NULL,
                vehicle TEXT NOT NULL,
                gender TEXT NOT NULL DEFAULT 'male',
                lat REAL NOT NULL DEFAULT 22.7196,
                lng REAL NOT NULL DEFAULT 75.8577,
                rating REAL NOT NULL DEFAULT 4.8,
                safety INTEGER NOT NULL DEFAULT 96,
                quiet INTEGER NOT NULL DEFAULT 1,
                is_online INTEGER NOT NULL DEFAULT 1
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS rides (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT DEFAULT '',
                pickup TEXT NOT NULL,
                dropoff TEXT NOT NULL,
                mode TEXT NOT NULL,
                driver TEXT NOT NULL,
                driver_gender TEXT DEFAULT 'male',
                vehicle TEXT DEFAULT '',
                eta TEXT NOT NULL,
                fare TEXT NOT NULL,
                fare_num INTEGER NOT NULL DEFAULT 0,
                payment TEXT DEFAULT 'Saarthi Wallet',
                auto_pay INTEGER NOT NULL DEFAULT 1,
                scheduled_for TEXT DEFAULT '',
                status TEXT DEFAULT 'Captain Assigned',
                otp TEXT DEFAULT '',
                ai_reason TEXT NOT NULL
            )
        """)

        migrations = [
            "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'commuter'",
            "ALTER TABLE users ADD COLUMN gender TEXT NOT NULL DEFAULT 'male'",
            "ALTER TABLE users ADD COLUMN emergency_contact TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE users ADD COLUMN wallet INTEGER NOT NULL DEFAULT 500",
            "ALTER TABLE drivers ADD COLUMN gender TEXT NOT NULL DEFAULT 'male'",
            "ALTER TABLE rides ADD COLUMN driver_gender TEXT DEFAULT 'male'",
            "ALTER TABLE rides ADD COLUMN vehicle TEXT DEFAULT ''",
            "ALTER TABLE rides ADD COLUMN fare_num INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE rides ADD COLUMN auto_pay INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE rides ADD COLUMN scheduled_for TEXT DEFAULT ''",
            "ALTER TABLE rides ADD COLUMN otp TEXT DEFAULT ''",
        ]
        for sql in migrations:
            try:
                conn.execute(sql)
            except sqlite3.OperationalError:
                pass

        # Seed both male & female captains so AI 70% female matching works immediately
        seed_drivers = [
            ("rohan@saarthi", "Rohan", "Saarthi Moto", "MP09 AB 4421", "male", 22.7245, 75.8640, 4.8, 96, 1, 1),
            ("priya@saarthi", "Priya", "Saarthi Moto", "MP09 FM 2041", "female", 22.7215, 75.8610, 4.9, 99, 1, 1),
            ("suresh@saarthi", "Suresh", "Saarthi Auto", "MP09 R 7732", "male", 22.7120, 75.8510, 4.9, 98, 1, 1),
            ("ananya@saarthi", "Ananya", "Saarthi Auto", "MP09 FM 3318", "female", 22.7155, 75.8550, 4.9, 99, 1, 1),
            ("aarav@saarthi", "Aarav", "Saarthi Prime Cab", "MP09 TA 9081", "male", 22.7310, 75.8720, 4.9, 99, 1, 1),
            ("meera@saarthi", "Meera", "Saarthi Prime Cab", "MP09 FM 8820", "female", 22.7280, 75.8685, 4.9, 99, 1, 1),
            ("deepak@saarthi", "Deepak", "Saarthi Parcel", "MP09 P 2214", "male", 22.7180, 75.8430, 4.7, 95, 1, 1),
            ("kavya@saarthi", "Kavya", "Saarthi Parcel", "MP09 FM 1190", "female", 22.7195, 75.8460, 4.8, 97, 1, 1),
        ]
        conn.executemany(
            """INSERT OR IGNORE INTO drivers
               (contact, name, mode, vehicle, gender, lat, lng, rating, safety, quiet, is_online)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            seed_drivers,
        )


def dispatch_due_scheduled_rides():
    """Auto-dispatches scheduled rides whose time has arrived."""
    now = datetime.now()
    dispatched = []
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM rides WHERE status = 'Scheduled' AND scheduled_for != ''"
        ).fetchall()
        for r in rows:
            try:
                due_time = datetime.fromisoformat(r["scheduled_for"])
            except ValueError:
                continue
            if now >= due_time:
                conn.execute("UPDATE rides SET status = 'Captain Assigned' WHERE id = ?", (r["id"],))
                dispatched.append(r["id"])
    return dispatched


@app.route("/")
def serve_ui():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/api/signup", methods=["POST"])
def signup():
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    contact = data.get("contact", "").strip().lower()
    role = data.get("role", "commuter")
    gender = data.get("gender", "male").strip().lower()
    emergency_contact = data.get("emergency_contact", "").strip()
    mode = data.get("mode", "Saarthi Moto")
    vehicle = data.get("vehicle", "MP09 XX 1001").strip() or "MP09 XX 1001"

    if not name or not contact:
        return jsonify({"error": "Please enter your name and phone/email."}), 400

    if gender not in ("male", "female"):
        gender = "male"

    try:
        with get_db() as conn:
            conn.execute(
                "INSERT INTO users (name, contact, role, gender, emergency_contact, password_hash, wallet) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, contact, role, gender, emergency_contact, "", 500),
            )
            if role == "saarthi":
                lat = 22.7196 + random.uniform(-0.015, 0.015)
                lng = 75.8577 + random.uniform(-0.015, 0.015)
                conn.execute(
                    "INSERT INTO drivers (contact, name, mode, vehicle, gender, lat, lng, is_online) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                    (contact, name, mode, vehicle, gender, lat, lng),
                )
    except sqlite3.IntegrityError:
        return jsonify({"error": "An account with this phone or email already exists."}), 400

    return jsonify({
        "name": name,
        "contact": contact,
        "role": role,
        "gender": gender,
        "emergency_contact": emergency_contact,
        "wallet": 500,
    }), 201


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json() or {}
    contact = data.get("contact", "").strip().lower()
    if not contact:
        return jsonify({"error": "Please enter your phone number or email."}), 400

    with get_db() as conn:
        user = conn.execute("SELECT * FROM users WHERE contact = ?", (contact,)).fetchone()
    if not user:
        return jsonify({"error": "Account not found. Please Create Account first."}), 404

    return jsonify({
        "name": user["name"],
        "contact": user["contact"],
        "role": user["role"],
        "gender": user["gender"],
        "emergency_contact": user["emergency_contact"],
        "wallet": user["wallet"],
    })


@app.route("/api/user/emergency-contact", methods=["POST"])
def update_emergency_contact():
    data = request.get_json() or {}
    contact = data.get("contact", "").strip().lower()
    emergency_contact = data.get("emergency_contact", "").strip()

    if not emergency_contact:
        return jsonify({"error": "Please enter an emergency phone number."}), 400

    with get_db() as conn:
        conn.execute(
            "UPDATE users SET emergency_contact = ? WHERE contact = ?",
            (emergency_contact, contact),
        )
    return jsonify({"emergency_contact": emergency_contact, "message": "Emergency contact saved."})


@app.route("/api/sos", methods=["POST"])
def trigger_sos():
    data = request.get_json() or {}
    contact = data.get("contact", "").strip().lower()
    location = data.get("location", "Indore, MP").strip()

    with get_db() as conn:
        user = conn.execute("SELECT name, emergency_contact FROM users WHERE contact = ?", (contact,)).fetchone()

    saved_number = user["emergency_contact"] if user else ""
    if not saved_number:
        return jsonify({"error": "No emergency contact saved yet. Add one in your Profile tab."}), 400

    return jsonify({
        "sent_to": saved_number,
        "location": location,
        "message": f"SOS Alert sent to {saved_number} with live location: {location}",
    })


@app.route("/api/drivers/online", methods=["GET"])
def online_drivers():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT name, mode, vehicle, gender, lat, lng, rating, safety FROM drivers WHERE is_online = 1"
        ).fetchall()
    return jsonify({"drivers": [dict(r) for r in rows]})


@app.route("/api/driver/status", methods=["POST"])
def set_driver_status():
    data = request.get_json() or {}
    contact = data.get("contact", "").strip().lower()
    is_online = 1 if data.get("is_online", True) else 0
    with get_db() as conn:
        conn.execute("UPDATE drivers SET is_online = ? WHERE contact = ?", (is_online, contact))
        driver = conn.execute("SELECT * FROM drivers WHERE contact = ?", (contact,)).fetchone()
    return jsonify({"driver": dict(driver) if driver else None})


@app.route("/api/driver/requests", methods=["GET"])
def driver_requests():
    dispatch_due_scheduled_rides()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id AS ride_id, pickup, dropoff, mode, fare, payment, status, otp, scheduled_for FROM rides WHERE status IN ('Scheduled', 'Searching', 'Captain Assigned') ORDER BY id DESC LIMIT 10"
        ).fetchall()
    return jsonify({"requests": [dict(r) for r in rows]})


@app.route("/api/driver/accept/<int:ride_id>", methods=["POST"])
def driver_accept(ride_id):
    data = request.get_json() or {}
    contact = data.get("contact", "").strip().lower()
    with get_db() as conn:
        driver = conn.execute("SELECT * FROM drivers WHERE contact = ?", (contact,)).fetchone()
        if driver:
            conn.execute(
                "UPDATE rides SET driver = ?, driver_gender = ?, vehicle = ?, status = 'Captain Assigned' WHERE id = ?",
                (driver["name"], driver["gender"], driver["vehicle"], ride_id),
            )
    return jsonify({"ride_id": ride_id, "status": "Captain Assigned"})


@app.route("/api/wallet/add", methods=["POST"])
def add_wallet():
    data = request.get_json() or {}
    contact = data.get("contact", "").strip().lower()
    amount = int(data.get("amount", 0))
    if amount <= 0:
        return jsonify({"error": "Invalid amount."}), 400
    with get_db() as conn:
        conn.execute("UPDATE users SET wallet = wallet + ? WHERE contact = ?", (amount, contact))
        user = conn.execute("SELECT wallet FROM users WHERE contact = ?", (contact,)).fetchone()
    return jsonify({"wallet": user["wallet"] if user else 0})


@app.route("/api/book-ride", methods=["POST"])
def book_ride():
    data = request.get_json() or {}
    user_contact = data.get("user_contact", "").strip().lower()
    pickup = data.get("pickup", "").strip()
    dropoff = data.get("dropoff", "").strip()
    mode = data.get("mode", "Saarthi Moto")
    preference = data.get("preference", "fastest")
    payment = data.get("payment", "Saarthi Wallet")
    promo = data.get("promo", "")
    distance_km = float(data.get("distance_km", 3.0))
    scheduled_for = data.get("scheduled_for", "").strip()

    if not pickup or not dropoff:
        return jsonify({"error": "Please select both pickup and drop-off locations."}), 400

    with get_db() as conn:
        user_row = conn.execute("SELECT gender, wallet FROM users WHERE contact = ?", (user_contact,)).fetchone()
        commuter_gender = data.get("gender") or (user_row["gender"] if user_row else "male")
        online = [dict(r) for r in conn.execute("SELECT * FROM drivers WHERE is_online = 1").fetchall()]

    for d in online:
        d["distance_km"] = round(random.uniform(0.4, 1.8), 1)

    driver, eta, driver_reason = match_driver(online, mode, preference, commuter_gender)
    trip = predict_trip(mode, distance_km, promo)
    fare_num = trip["fare"]
    fare_str = f"₹{fare_num}"
    auto_pay = 1 if payment == "Saarthi Wallet" else 0
    status = "Scheduled" if scheduled_for else "Captain Assigned"
    reason = f"{trip['demand_label']} demand • ~{trip['trip_mins']} min trip • {driver_reason}"
    otp = str(random.randint(1000, 9999))

    # NOTE: With Auto-Pay, wallet is NOT deducted here—it is deducted when commuter confirms Complete Ride!
    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO rides
               (user_email, pickup, dropoff, mode, driver, driver_gender, vehicle, eta, fare, fare_num, payment, auto_pay, scheduled_for, status, otp, ai_reason)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_contact, pickup, dropoff, mode, driver["name"], driver.get("gender", "male"),
             driver["vehicle"], eta, fare_str, fare_num, payment, auto_pay, scheduled_for, status, otp, reason),
        )
        ride_id = cur.lastrowid

    return jsonify({
        "ride_id": ride_id,
        "pickup": pickup,
        "dropoff": dropoff,
        "mode": mode,
        "driver": driver["name"],
        "driver_gender": driver.get("gender", "male"),
        "vehicle": driver["vehicle"],
        "eta": eta,
        "fare": fare_str,
        "fare_num": fare_num,
        "payment": payment,
        "auto_pay": bool(auto_pay),
        "scheduled_for": scheduled_for,
        "status": status,
        "otp": otp,
        "ai_reason": reason,
        "wallet": user_row["wallet"] if user_row else None,
    }), 201


@app.route("/api/rides/<int:ride_id>/complete-autopay", methods=["POST"])
def complete_ride_autopay(ride_id):
    """Deducts fare from Saarthi Wallet only after commuter taps Yes to confirm ride completion."""
    data = request.get_json() or {}
    confirmed = data.get("confirmed", False)

    if not confirmed:
        return jsonify({"error": "Auto-pay cancelled by commuter."}), 400

    with get_db() as conn:
        ride = conn.execute("SELECT * FROM rides WHERE id = ?", (ride_id,)).fetchone()
        if not ride:
            return jsonify({"error": "Ride not found."}), 404
        if ride["status"] == "Completed":
            user = conn.execute("SELECT wallet FROM users WHERE contact = ?", (ride["user_email"],)).fetchone()
            return jsonify({"message": "Ride already completed.", "wallet": user["wallet"] if user else 0, "deducted": 0})

        deducted = 0
        new_wallet = None
        if ride["auto_pay"] == 1 and ride["user_email"]:
            user = conn.execute("SELECT wallet FROM users WHERE contact = ?", (ride["user_email"],)).fetchone()
            if not user or user["wallet"] < ride["fare_num"]:
                return jsonify({"error": "Insufficient Saarthi Wallet balance. Please top up first."}), 400
            deducted = ride["fare_num"]
            new_wallet = user["wallet"] - deducted
            conn.execute("UPDATE users SET wallet = ? WHERE contact = ?", (new_wallet, ride["user_email"]))

        conn.execute("UPDATE rides SET status = 'Completed' WHERE id = ?", (ride_id,))

    return jsonify({
        "ride_id": ride_id,
        "status": "Completed",
        "deducted": deducted,
        "wallet": new_wallet,
        "message": f"Ride completed! ₹{deducted} auto-deducted from Saarthi Wallet." if deducted else "Ride completed!",
    })


@app.route("/api/rides/dispatch-scheduled", methods=["POST"])
def trigger_scheduled_dispatch():
    dispatched = dispatch_due_scheduled_rides()
    return jsonify({"dispatched_ride_ids": dispatched, "count": len(dispatched)})


@app.route("/api/rides", methods=["GET"])
def get_rides():
    dispatch_due_scheduled_rides()
    contact = request.args.get("contact", "").strip().lower()
    with get_db() as conn:
        rows = conn.execute(
            """SELECT id AS ride_id, pickup, dropoff, mode, driver, driver_gender, vehicle,
                      eta, fare, fare_num, payment, auto_pay, scheduled_for, status, otp, ai_reason
               FROM rides WHERE user_email = ? ORDER BY id ASC""",
            (contact,),
        ).fetchall()
    return jsonify({"rides": [dict(row) for row in rows]})


@app.route("/api/rides/<int:ride_id>/status", methods=["PATCH"])
def update_status(ride_id):
    data = request.get_json() or {}
    status = data.get("status", "Completed")
    with get_db() as conn:
        conn.execute("UPDATE rides SET status = ? WHERE id = ?", (status, ride_id))
    return jsonify({"ride_id": ride_id, "status": status})


@app.route("/api/rides/<int:ride_id>", methods=["DELETE"])
def cancel_ride(ride_id):
    with get_db() as conn:
        conn.execute("DELETE FROM rides WHERE id = ?", (ride_id,))
    return jsonify({"message": f"Ride #{ride_id} cancelled."})


init_db()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
