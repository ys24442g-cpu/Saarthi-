import os
import random
import sqlite3
from flask import Flask, jsonify, request, send_from_directory
from ai_engine import match_driver, predict_trip

app = Flask(__name__)

BASE_DIR = os.path.dirname(__file__)
FRONTEND_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "frontend"))
DB_PATH = os.path.join(BASE_DIR, "saarthi.db")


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
                password_hash TEXT NOT NULL DEFAULT ''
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
                eta TEXT NOT NULL,
                fare TEXT NOT NULL,
                payment TEXT DEFAULT 'Cash',
                status TEXT DEFAULT 'Captain Assigned',
                ai_reason TEXT NOT NULL
            )
        """)
        for col_sql in [
            "ALTER TABLE rides ADD COLUMN user_email TEXT DEFAULT ''",
            "ALTER TABLE rides ADD COLUMN payment TEXT DEFAULT 'Cash'",
            "ALTER TABLE rides ADD COLUMN status TEXT DEFAULT 'Captain Assigned'",
        ]:
            try:
                conn.execute(col_sql)
            except sqlite3.OperationalError:
                pass


@app.route("/")
def serve_ui():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/api/signup", methods=["POST"])
def signup():
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    contact = data.get("contact", "").strip().lower()

    if not name or not contact:
        return jsonify({"error": "Please enter your name and phone/email."}), 400

    try:
        with get_db() as conn:
            conn.execute(
                "INSERT INTO users (name, contact, password_hash) VALUES (?, ?, ?)",
                (name, contact, ""),
            )
    except sqlite3.IntegrityError:
        return jsonify({"error": "An account with this phone or email already exists."}), 400

    return jsonify({"name": name, "contact": contact}), 201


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

    return jsonify({"name": user["name"], "contact": user["contact"]})


@app.route("/api/book-ride", methods=["POST"])
def book_ride():
    data = request.get_json() or {}
    user_contact = data.get("user_contact", "").strip().lower()
    pickup = data.get("pickup", "").strip()
    dropoff = data.get("dropoff", "").strip()
    mode = data.get("mode", "Bike")
    preference = data.get("preference", "fastest")
    payment = data.get("payment", "Cash")
    promo = data.get("promo", "")
    distance_km = float(data.get("distance_km", 3.0))

    if not pickup or not dropoff:
        return jsonify({"error": "Please select both pickup and drop-off locations."}), 400

    driver, eta, driver_reason = match_driver(mode, preference)
    trip = predict_trip(mode, distance_km, promo)
    fare_str = f"₹{trip['fare']}"
    reason = f"{trip['demand_label']} • ~{trip['trip_mins']} min trip • {driver_reason}"
    otp = str(random.randint(1000, 9999))

    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO rides (user_email, pickup, dropoff, mode, driver, eta, fare, payment, status, ai_reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_contact, pickup, dropoff, mode, driver["name"], eta, fare_str, payment, "Captain Assigned", reason),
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
        "discount": trip["discount"],
        "payment": payment,
        "status": "Captain Assigned",
        "otp": otp,
        "ai_reason": reason,
    }), 201


@app.route("/api/rides", methods=["GET"])
def get_rides():
    contact = request.args.get("contact", "").strip().lower()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id AS ride_id, pickup, dropoff, mode, driver, eta, fare, payment, status, ai_reason FROM rides WHERE user_email = ? ORDER BY id ASC",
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