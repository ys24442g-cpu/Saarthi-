import random
from datetime import datetime

RATES = {
    "Saarthi Moto": {"base": 20, "per_km": 8, "speed_kmh": 28},
    "Saarthi Auto": {"base": 30, "per_km": 14, "speed_kmh": 22},
    "Saarthi Prime Cab": {"base": 50, "per_km": 22, "speed_kmh": 25},
    "Saarthi Parcel": {"base": 25, "per_km": 10, "speed_kmh": 26},
}


def predict_trip(mode: str, distance_km: float, promo_code: str = "") -> dict:
    """Estimate fare, surge pricing, promo discount, and ETA."""
    rate = RATES.get(mode, RATES["Saarthi Moto"])
    distance_km = max(0.5, float(distance_km or 2.0))

    hour = datetime.now().hour
    is_peak = (8 <= hour <= 11) or (17 <= hour <= 21)
    surge = 1.2 if is_peak else 1.0
    peak_label = "Peak Hour (1.2x)" if is_peak else "Normal Demand"

    raw_fare = (rate["base"] + distance_km * rate["per_km"]) * surge

    promo = (promo_code or "").strip().upper()
    discount = 0.0
    promo_applied = ""
    if promo == "SAARTHI50":
        discount = min(50.0, round(raw_fare * 0.40, 2))
        promo_applied = "SAARTHI50"
    elif promo == "SAARTHI20":
        discount = round(raw_fare * 0.20, 2)
        promo_applied = "SAARTHI20"

    final_fare = max(15, round(raw_fare - discount))

    effective_speed = rate["speed_kmh"] * (0.8 if is_peak else 1.0)
    eta_min = max(3, round((distance_km / effective_speed) * 60 + 2))

    return {
        "fare_num": final_fare,
        "fare_text": f"₹{final_fare}",
        "discount": round(discount),
        "eta_min": eta_min,
        "surge": surge,
        "peak_label": peak_label,
        "promo_applied": promo_applied,
    }


def match_driver(
    drivers_list: list,
    mode: str,
    preference: str = "fastest",
    commuter_gender: str = "male",
):
    """
    Match the best online captain.
    For female commuters, AI suggests a female captain with 70% probability
    whenever both female and male captains are available.
    """
    online = [d for d in drivers_list if d.get("is_online", 1)]
    mode_pool = [d for d in online if d.get("mode") == mode] or online

    if not mode_pool:
        return None, "No captains currently online"

    commuter_g = (commuter_gender or "male").strip().lower()
    gender_note = ""
    pool = mode_pool

    if commuter_g == "female":
        female_pool = [d for d in mode_pool if (d.get("gender") or "").lower() == "female"]
        male_pool = [d for d in mode_pool if (d.get("gender") or "").lower() != "female"]
        if female_pool and male_pool:
            if random.random() < 0.70:
                pool = female_pool
                gender_note = "AI Women-Safety Priority (70% Female Rider Match)"
            else:
                pool = male_pool
                gender_note = "AI Standard Availability Match (30% Pool)"
        elif female_pool:
            pool = female_pool
            gender_note = "AI Women-Safety Match (Female Rider)"

    pref = (preference or "fastest").strip().lower()

    def score(d):
        rating = float(d.get("rating", 4.8))
        safety = float(d.get("safety", 96))
        quiet = 1.0 if d.get("quiet", 1) else 0.0
        # Slight jitter for natural variety when multiple candidates exist
        jitter = random.uniform(0, 0.25)
        if pref == "safety":
            return safety * 1.2 + rating * 10 + jitter
        elif pref == "quiet":
            return quiet * 40 + rating * 8 + safety * 0.5 + jitter
        else:
            return rating * 12 + safety * 0.4 + random.uniform(0, 3.0)

    best = max(pool, key=score)

    pref_labels = {
        "fastest": "Fastest nearby pickup",
        "safety": f"Top safety score ({best.get('safety', 96)}%)",
        "quiet": "Quiet & smooth ride preferred",
    }
    base_reason = pref_labels.get(pref, "Best available match")
    ai_reason = f"{gender_note} • {base_reason}" if gender_note else base_reason
    return best, ai_reason
