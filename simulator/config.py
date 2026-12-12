"""Static world data for the UPI simulator: cities, merchant categories, calendar effects."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# (name, lat, lon, population weight)
CITIES: list[tuple[str, float, float, float]] = [
    ("Mumbai", 19.076, 72.878, 0.13),
    ("Delhi", 28.614, 77.209, 0.13),
    ("Bengaluru", 12.972, 77.595, 0.11),
    ("Hyderabad", 17.385, 78.487, 0.09),
    ("Chennai", 13.083, 80.271, 0.08),
    ("Kolkata", 22.573, 88.364, 0.08),
    ("Pune", 18.520, 73.857, 0.06),
    ("Ahmedabad", 23.023, 72.571, 0.06),
    ("Jaipur", 26.912, 75.787, 0.04),
    ("Lucknow", 26.847, 80.946, 0.04),
    ("Visakhapatnam", 17.687, 83.218, 0.03),
    ("Vijayawada", 16.506, 80.648, 0.03),
    ("Kochi", 9.931, 76.267, 0.03),
    ("Indore", 22.720, 75.858, 0.03),
    ("Patna", 25.594, 85.138, 0.03),
    ("Jamtara", 23.963, 86.802, 0.01),  # known cyber-fraud hotspot, used by fraud scenarios
    ("Bhopal", 23.260, 77.413, 0.02),
]
FRAUD_HOTSPOT_CITIES = ["Jamtara", "Patna", "Delhi", "Kolkata"]

# (category, share of merchant txns, lognormal mean of amount in rupees, sigma)
MERCHANT_CATEGORIES: list[tuple[str, float, float, float]] = [
    ("grocery", 0.28, 350, 0.8),
    ("food_delivery", 0.15, 300, 0.6),
    ("fuel", 0.09, 900, 0.5),
    ("pharmacy", 0.06, 400, 0.8),
    ("electronics", 0.04, 6000, 1.0),
    ("fashion", 0.07, 1500, 0.9),
    ("utilities", 0.08, 1200, 0.7),
    ("travel", 0.05, 3500, 1.0),
    ("telecom_recharge", 0.10, 300, 0.4),
    ("education", 0.03, 5000, 1.0),
    ("street_vendor", 0.05, 80, 0.6),
]

# Approximate festival dates (spending spikes). Multiplier applied to transaction rate.
FESTIVALS: dict[date, float] = {
    date(2026, 9, 14): 1.4,   # Ganesh Chaturthi
    date(2026, 10, 20): 1.5,  # Dussehra
    date(2026, 11, 7): 1.6,   # Dhanteras
    date(2026, 11, 8): 1.8,   # Diwali
    date(2026, 12, 25): 1.3,  # Christmas
    date(2027, 1, 14): 1.3,   # Makar Sankranti / Pongal
}

BANK_HANDLES = ["okaxis", "okhdfcbank", "oksbi", "okicici", "ybl", "paytm", "ibl", "axl"]


@dataclass
class SimConfig:
    n_users: int = 50_000
    days: int = 56                      # 8 weeks: train weeks 1-6, validate 7, test 8
    start: date = date(2026, 9, 1)
    seed: int = 42
    mean_daily_txns_per_user: float = 1.4
    # Fraud incidents per day per 50k users, by scenario. Tuned for ~0.2% fraud txn rate.
    scenario_rates: dict[str, float] = field(default_factory=lambda: {
        "upi_pin_testing": 2.0,
        "account_takeover": 2.0,
        "sim_swap_takeover": 1.0,
        "impossible_travel": 3.0,
        "collect_request_scam": 2.0,
        "fake_qr_merchant": 0.2,
        "mule_ring_layering": 1.0,
        "synthetic_identity": 0.4,
        "refund_abuse": 1.5,
        "velocity_burst": 1.5,
        "dormant_account_revival": 1.0,
        "cash_out_fan_out": 0.8,
    })
    # Concept drift (feature 5): from this day on, fraud behaviour shifts gradually.
    drift_start_day: int | None = None
    drift_full_after_days: int = 14
    drift_rate: float | None = None     # fraction of full drift gained per day; overrides drift_full_after_days
    # Camouflage (T40): 0 = fraud looks like fraud; 1 = fraud mimics victims and spreads its hops out.
    camouflage: float = 0.0

    @property
    def merchants(self) -> int:
        return max(50, self.n_users // 12)

    @property
    def mules(self) -> int:
        return max(30, self.n_users // 50)

    def scale(self) -> float:
        return self.n_users / 50_000

    def drift(self, day_idx: int) -> float:
        """0.0 = original fraud behaviour, 1.0 = fully drifted."""
        if self.drift_start_day is None or day_idx < self.drift_start_day:
            return 0.0
        rate = self.drift_rate if self.drift_rate is not None else 1.0 / self.drift_full_after_days
        return min(1.0, (day_idx - self.drift_start_day + 1) * rate)
