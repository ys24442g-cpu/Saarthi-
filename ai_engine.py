import random
from datetime import datetime

RATES = {
    "Saarthi Moto": (20, 8, 28),
    "Saarthi Auto": (30, 14, 22),
    "Saarthi Prime Cab": (50, 22, 25),
    "Saarthi Parcel": (25, 10, 26),
}


def predict_trip(mode, distance_km, promo_code=""):
    """AI pricing & ETA layer."""
    hour = datetime.now().hour
    is_peak = (8 <= hour <= 11) or (17 <= hour <= 21)
    demand_multiplier = 1.2 if is_peak else 1.0
    demand_label = "1.2x" if is_peak else "1.0x"

    base, per_km, speed_kmh = RATES.get(mode, (20, 8, 25))
    if is_peak:
        speed_kmh *= 0.8

    fare = round((base + per_km * distance_km) * demand_multiplier)
    code = promo_code.strip().upper()
    if code == "SAARTHI50":
        discount = min(50, round(fare * 0.4))
    elif code == "SAARTHI20":
        discount = round(fare * 0.2)
    else:
        discount = 0

    final_fare = max(15, fare - discount)
    trip_mins = max(3, round((distance_km / speed_kmh) * 60))

    return {
        "fare": final_fare,
        "discount": discount,
        "trip_mins": trip_mins,
        "demand_label": demand_label,
    }


def match_driver(drivers_list, mode, preference="fastest", commuter_gender="male"):
    """
    AI driver-matching engine.
    If the commuter is female, prioritizes female captains with 70% probability.
    """
    candidates = [d for d in drivers_list if d["mode"] == mode] or drivers_list
    if not candidates:
        return (
            {"name": "Saarthi Captain", "vehicle": "MP09 XX 0000", "gender": "female", "rating": 4.8, "safety": 95, "distance_km": 1.0},
            "3 mins",
            "Default match",
        )

    female_drivers = [d for d in candidates if d.get("gender", "male").lower() == "female"]
    male_drivers = [d for d in candidates if d.get("gender", "male").lower() != "female"]

    safety_note = ""
    if commuter_gender.lower() == "female" and female_drivers:
        if male_drivers:
            if random.random() < 0.70:
                pool = female_drivers
                safety_note = "AI Women-Priority Match (70% rule) • "
            else:
                pool = male_drivers
        else:
            pool = female_drivers
            safety_note = "AI Women-Priority Match • "
    else:
        pool = candidates

    def score(d):
        dist = d.get("distance_km", 1.0)
        if preference == "fastest":
            return (10 - dist * 4) + d["rating"]
        if preference == "safety":
            return d["safety"] + (d["rating"] * 5) - dist
        return (15 if d.get("quiet") else 0) + (d["rating"] * 3) - dist

    best = max(pool, key=score)
    dist = best.get("distance_km", 1.0)
    eta = f"{max(2, round(dist * 3))} mins"
    gender_label = "Female" if best.get("gender", "male").lower() == "female" else "Male"
    reason = f"{safety_note}{gender_label} captain • {best['rating']}★ • {best['safety']}% safety • {dist} km away"
    return best, eta, reason
