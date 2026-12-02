"""Operational world seed: a realistic flight schedule + bookings so the Disruption Copilot,
Forge and the command center have live data to work with. Idempotent and deterministic."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.lm.data_gen import AIRLINES, AIRPORTS
from app.models.entities import Airline, Airport, Booking, Flight, Passenger, Supplier, Traveler, User
from app.tenancy.security import hash_password

ROUTES = [
    ("BOM", "DXB", "EK"), ("DXB", "BOM", "EK"), ("DEL", "LHR", "AI"), ("LHR", "DEL", "BA"),
    ("BOM", "SIN", "SQ"), ("SIN", "BOM", "SQ"), ("DEL", "DOH", "QR"), ("DOH", "DEL", "QR"),
    ("BLR", "DXB", "6E"), ("DXB", "BLR", "6E"), ("HYD", "AUH", "EY"), ("AUH", "HYD", "EY"),
    ("MAA", "KUL", "6E"), ("KUL", "MAA", "6E"), ("DEL", "FRA", "LH"), ("FRA", "DEL", "LH"),
    ("BOM", "LHR", "AI"), ("LHR", "BOM", "BA"), ("DEL", "BKK", "UK"), ("BKK", "DEL", "UK"),
    ("CCU", "SIN", "SQ"), ("SIN", "CCU", "SQ"), ("DXB", "JFK", "EK"), ("JFK", "DXB", "EK"),
    ("HKG", "BOM", "CX"), ("BOM", "HKG", "CX"), ("DEL", "SYD", "AI"), ("SYD", "DEL", "AI"),
    ("DOH", "CDG", "QR"), ("CDG", "DOH", "QR"), ("DEL", "NRT", "AI"), ("NRT", "DEL", "AI"),
]
FIRST = ["Aarav", "Diya", "Ishaan", "Meera", "Kabir", "Anaya", "Rohan", "Zara", "Vihaan", "Sara", "Arjun", "Priya", "Omar", "Layla", "Liam", "Emma", "Noah", "Olivia", "Yusuf", "Hana", "Kenji", "Mei", "Lucas", "Chloe"]
LAST = ["Mehta", "Sharma", "Iyer", "Khan", "Patel", "Rao", "Nair", "Singh", "Al Farsi", "Haddad", "Smith", "Brown", "Tanaka", "Chen", "Martin", "Dubois", "Garcia", "Kim", "Okafor", "Novak"]
CORPORATES = ["Tata Consultancy", "Infosys", "Reliance", "HSBC", "Unilever", "Deloitte", "Siemens", "Accenture", "Standard Chartered", "Wipro"]
DURATIONS = {("BOM", "DXB"): 210, ("DEL", "LHR"): 540, ("BOM", "SIN"): 330, ("DEL", "DOH"): 240, ("BLR", "DXB"): 240, ("HYD", "AUH"): 250, ("MAA", "KUL"): 260, ("DEL", "FRA"): 520, ("BOM", "LHR"): 560, ("DEL", "BKK"): 260, ("CCU", "SIN"): 270, ("DXB", "JFK"): 840, ("HKG", "BOM"): 370, ("DEL", "SYD"): 760, ("DOH", "CDG"): 400, ("DEL", "NRT"): 480}


def _duration(o: str, d: str) -> int:
    return DURATIONS.get((o, d)) or DURATIONS.get((d, o)) or 300


async def seed_operations_world(session: AsyncSession, days: int = 4, seed: int = 42) -> dict[str, int]:
    """Create airports/airlines (if missing), a rolling flight schedule and ~300 bookings."""
    rng = random.Random(seed)
    stats = {"airports": 0, "airlines": 0, "flights": 0, "bookings": 0, "passengers": 0}

    existing_ap = {a for (a,) in (await session.execute(select(Airport.id))).all()}
    for code, (city, _) in AIRPORTS.items():
        if code not in existing_ap:
            session.add(Airport(id=code, icao_code=None, name=f"{city} International Airport", city=city, country="—", latitude=0.0, longitude=0.0, timezone="UTC"))
            stats["airports"] += 1
    existing_al = {a for (a,) in (await session.execute(select(Airline.id))).all()}
    for code, (name, _) in AIRLINES.items():
        if code not in existing_al:
            session.add(Airline(id=code, icao_code=None, name=name, country="—", alliance=None, logo_url=None))
            stats["airlines"] += 1
    await session.flush()

    supplier = (await session.execute(select(Supplier).limit(1))).scalar_one_or_none()
    if supplier is None:
        supplier = Supplier(name="Mock GDS", code="MOCK_GDS", supplier_type="GDS", api_endpoint="mock://gds", is_active=True)
        session.add(supplier)
        await session.flush()

    n_bookings = (await session.execute(select(func.count()).select_from(Booking))).scalar() or 0
    if n_bookings >= 100:
        return stats

    # ---- users / travelers
    users: list[User] = []
    for i in range(60):
        fn, ln = rng.choice(FIRST), rng.choice(LAST)
        email = f"{fn.lower()}.{ln.lower().replace(' ', '')}{i}@{rng.choice(CORPORATES).lower().replace(' ', '')}.com"
        u = User(email=email, full_name=f"{fn} {ln}", hashed_password=hash_password("traveler123"), role="TRAVELER", preferences={"company": rng.choice(CORPORATES), "tier": rng.choice(["Gold", "Silver", "Platinum", "Blue"]), "prefers_nonstop": rng.random() < 0.6})
        session.add(u)
        users.append(u)
    await session.flush()
    travelers = []
    for u in users:
        fn, ln = u.full_name.split(" ", 1)
        t = Traveler(user_id=u.id, first_name=fn, last_name=ln, email=u.email, phone=f"+91 9{rng.randint(100000000, 999999999)}", nationality=rng.choice(["IND", "ARE", "GBR", "SGP", "USA"]), frequent_flyer_number=f"FF{rng.randint(10000000, 99999999)}", preferences={"seat": rng.choice(["aisle", "window"]), "meal": rng.choice(["VGML", "AVML", "standard"])})
        session.add(t)
        travelers.append(t)
    await session.flush()

    # ---- flights: rolling schedule from now-6h to now+days
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    flights: list[Flight] = []
    existing_fn = {f for (f,) in (await session.execute(select(Flight.flight_number))).all()}
    for day in range(-1, days):
        for o, d, al in ROUTES:
            for k in range(rng.choice([1, 1, 2])):
                dep = now + timedelta(days=day, hours=rng.randint(0, 23), minutes=rng.choice([0, 15, 30, 45]))
                if dep < now - timedelta(hours=6):
                    continue
                num = f"{al}{rng.randint(100, 999)}"
                tries = 0
                while num in existing_fn and tries < 20:
                    num = f"{al}{rng.randint(100, 999)}"
                    tries += 1
                existing_fn.add(num)
                dur = _duration(o, d)
                f = Flight(flight_number=num, airline_code=al, origin_airport_code=o, destination_airport_code=d, departure_time=dep, arrival_time=dep + timedelta(minutes=dur), duration_minutes=dur, stops=0, aircraft_type=rng.choice(["A320neo", "A350-900", "B777-300ER", "B787-9", "A380-800"]), status="SCHEDULED")
                session.add(f)
                flights.append(f)
    await session.flush()
    stats["flights"] = len(flights)

    # ---- bookings
    for i in range(320):
        f = rng.choice(flights)
        u = rng.choice(users)
        pax_n = rng.choice([1, 1, 1, 2, 2, 3])
        cabin = rng.choices(["ECONOMY", "PREMIUM_ECONOMY", "BUSINESS", "FIRST"], weights=[70, 12, 15, 3])[0]
        base = {"ECONOMY": 18000, "PREMIUM_ECONOMY": 32000, "BUSINESS": 85000, "FIRST": 160000}[cabin]
        amount = round(base * (0.7 + rng.random() * 0.9) * pax_n * (f.duration_minutes / 300), -2)
        ref = f"BK-{rng.choice(['TRV', 'OPS', 'AMD'])}-{1000 + i}"
        b = Booking(
            booking_reference=ref, user_id=u.id, supplier_id=supplier.id, booking_type="FLIGHT", status="CONFIRMED", total_amount=amount, currency="INR",
            supplier_reference=f"AMD{rng.randint(100000, 999999)}", confirmation_required=False, confirmed_at=now - timedelta(days=rng.randint(1, 40)),
            metadata_json={"flight_number": f.flight_number, "flight_id": f.id, "origin": f.origin_airport_code, "destination": f.destination_airport_code, "departure_time": f.departure_time.isoformat(), "cabin_class": cabin, "passengers": pax_n, "has_connection": rng.random() < 0.3, "corporate": u.preferences.get("company"), "tier": u.preferences.get("tier"), "fare_refundable": rng.random() < 0.4},
        )
        session.add(b)
        await session.flush()
        for p in range(pax_n):
            t = travelers[users.index(u)] if p == 0 else rng.choice(travelers)
            session.add(Passenger(booking_id=b.id, traveler_id=t.id, passenger_type="ADULT", seat_number=f"{rng.randint(1, 40)}{rng.choice('ABCDEF')}", ticket_number=f"098{rng.randint(1000000000, 9999999999)}", special_requests=None))
            stats["passengers"] += 1
        stats["bookings"] += 1
    await session.commit()
    return stats
