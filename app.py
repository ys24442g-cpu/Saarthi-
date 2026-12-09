import os
import random
import sqlite3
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
                password_hash TEXT NOT NULL DEFAULT '',
                wallet INTEGER NOT NULL DEFAULT 346
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS drivers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contact TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                mode TEXT NOT NULL,
                vehicle TEXT NOT NULL,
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
                vehicle TEXT DEFAULT '',
                eta TEXT NOT NULL,
                fare TEXT NOT NULL,
                payment TEXT DEFAULT 'Saarthi Wallet',
                status TEXT DEFAULT 'Searching',
                otp TEXT DEFAULT '',
                ai_reason TEXT NOT NULL
            )
        """)
        for col_sql in [
            "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'commuter'",
            "ALTER TABLE users ADD COLUMN wallet INTEGER NOT NULL DEFAULT 346",
            "ALTER TABLE rides ADD COLUMN vehicle TEXT DEFAULT ''",
            "ALTER TABLE rides ADD COLUMN otp TEXT DEFAULT ''",
        ]:
            try:
                conn.execute(col_sql)
            except sqlite3.OperationalError:
                pass

        count = conn.execute("SELECT COUNT(*) FROM drivers").fetchone()[0]
        if count == 0:
            seed_drivers = [
                ("rohan@saarthi", "Rohan", "Saarthi Moto", "MP09 AB 4421", 22.7245, 75.8640, 4.8, 96, 1, 1),
                ("suresh@saarthi", "Suresh", "Saarthi Auto", "MP09 R 7732", 22.7120, 75.8510, 4.9, 98, 1, 1),
                ("aarav@saarthi", "Aarav", "Saarthi Prime Cab", "MP09 TA 9081", 22.7310, 75.8720, 4.9, 99, 1, 1),
                ("deepak@saarthi", "Deepak", "Saarthi Parcel", "MP09 P 2214", 22.7180, 75.8430, 4.7, 95, 1, 1),
            ]
            conn.executemany(
                "INSERT INTO drivers (contact, name, mode, vehicle, lat, lng, rating, safety, quiet, is_online) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                seed_drivers,
            )


@app.route("/")
def serve_ui():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/api/signup", methods=["POST"])
def signup():
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    contact = data.get("contact", "").strip().lower()
    role = data.get("role", "commuter")
    mode = data.get("mode", "Saarthi Moto")
    vehicle = data.get("vehicle", "MP09 XX 1001").strip() or "MP09 XX 1001"

    if not name or not contact:
        return jsonify({"error": "Please enter your name and phone/email."}), 400

    try:
        with get_db() as conn:
            conn.execute(
                "INSERT INTO users (name, contact, role, password_hash, wallet) VALUES (?, ?, ?, ?, ?)",
                (name, contact, role, "", 346),
            )
            if role == "saarthi":
                lat = 22.7196 + random.uniform(-0.015, 0.015)
                lng = 75.8577 + random.uniform(-0.015, 0.015)
                conn.execute(
                    "INSERT INTO drivers (contact, name, mode, vehicle, lat, lng, is_online) VALUES (?, ?, ?, ?, ?, ?, 1)",
                    (contact, name, mode, vehicle, lat, lng),
                )
    except sqlite3.IntegrityError:
        return jsonify({"error": "An account with this phone or email already exists."}), 400

    return jsonify({"name": name, "contact": contact, "role": role, "wallet": 346}), 201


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

    return jsonify({"name": user["name"], "contact": user["contact"], "role": user["role"], "wallet": user["wallet"]})


@app.route("/api/drivers/online", methods=["GET"])
def online_drivers():
    with get_db() as conn:
        rows = conn.execute("SELECT name, mode, vehicle, lat, lng, rating, safety FROM drivers WHERE is_online = 1").fetchall()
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
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id AS ride_id, pickup, dropoff, mode, fare, payment, status, otp FROM rides WHERE status IN ('Searching', 'Captain Assigned') ORDER BY id DESC LIMIT 10"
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
                "UPDATE rides SET driver = ?, vehicle = ?, status = 'Captain Assigned' WHERE id = ?",
                (driver["name"], driver["vehicle"], ride_id),
            )
    return jsonify({"ride_id": ride_id, "status": "Captain Assigned"})


@app.route("/api/wallet/add", methods=["POST"])
def add_wallet():
    data = request.get_json() or {}
    contact = data.get("contact", "").strip().lower()
    amount = int(data.get("amount", 0))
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

    if not pickup or not dropoff:
        return jsonify({"error": "Please select both pickup and drop-off locations."}), 400

    with get_db() as conn:
        online = [dict(r) for r in conn.execute("SELECT * FROM drivers WHERE is_online = 1").fetchall()]

    for d in online:
        d["distance_km"] = round(random.uniform(0.4, 1.8), 1)

    driver, eta, driver_reason = match_driver(online, mode, preference)
    trip = predict_trip(mode, distance_km, promo)
    fare_num = trip["fare"]
    fare_str = f"₹{fare_num}"
    reason = f"{trip['demand_label']} demand • ~{trip['trip_mins']} min trip • {driver_reason}"
    otp = str(random.randint(1000, 9999))

    new_wallet = None
    with get_db() as conn:
        if payment == "Saarthi Wallet" and user_contact:
            row = conn.execute("SELECT wallet FROM users WHERE contact = ?", (user_contact,)).fetchone()
            if row and row["wallet"] < fare_num:
                return jsonify({"error": "Insufficient Saarthi Wallet balance."}), 400
            conn.execute("UPDATE users SET wallet = wallet - ? WHERE contact = ?", (fare_num, user_contact))
            new_wallet = (row["wallet"] - fare_num) if row else 0

        cur = conn.execute(
            "INSERT INTO rides (user_email, pickup, dropoff, mode, driver, vehicle, eta, fare, payment, status, otp, ai_reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_contact, pickup, dropoff, mode, driver["name"], driver["vehicle"], eta, fare_str, payment, "Captain Assigned", otp, reason),
        )
        ride_id = cur.lastrowid

    return jsonify({
        "ride_id": ride_id,
        "pickup": pickup,
        "dropoff": dropoff,
        "mode": mode,
        "driver": driver["name"],
        "vehicle": driver["vehicle"],
        "eta": eta,
        "fare": fare_str,
        "payment": payment,
        "status": "Captain Assigned",
        "otp": otp,
        "ai_reason": reason,
        "wallet": new_wallet,
    }), 201


@app.route("/api/rides", methods=["GET"])
def get_rides():
    contact = request.args.get("contact", "").strip().lower()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id AS ride_id, pickup, dropoff, mode, driver, vehicle, eta, fare, payment, status, otp, ai_reason FROM rides WHERE user_email = ? ORDER BY id ASC",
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
