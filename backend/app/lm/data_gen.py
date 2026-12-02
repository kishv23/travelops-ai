"""Synthetic instruction corpus generator for TravelOps-LM.

The corpus is generated from a travel-operations grammar so that every example has a
verifiable structured target. Four task heads are produced:

* ``understand``  natural-language query -> intent / workflow / entities JSON
* ``triage``      disruption event description -> severity / action / priority JSON
* ``policy``      grounded policy Q&A: facts are given in the prompt, the answer must cite them
* ``tool_call``   operator instruction -> tool-call JSON for the agent runtime

Examples are deterministic given a seed, which makes evaluation reproducible.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from typing import Any

AIRPORTS: dict[str, tuple[str, list[str]]] = {
    "BOM": ("Mumbai", ["mumbai", "bombay", "bom"]),
    "DEL": ("Delhi", ["delhi", "new delhi", "del"]),
    "BLR": ("Bengaluru", ["bangalore", "bengaluru", "blr"]),
    "HYD": ("Hyderabad", ["hyderabad", "hyd"]),
    "MAA": ("Chennai", ["chennai", "madras", "maa"]),
    "CCU": ("Kolkata", ["kolkata", "calcutta", "ccu"]),
    "DXB": ("Dubai", ["dubai", "dxb"]),
    "AUH": ("Abu Dhabi", ["abu dhabi", "auh"]),
    "DOH": ("Doha", ["doha", "doh"]),
    "LHR": ("London", ["london", "heathrow", "lhr"]),
    "CDG": ("Paris", ["paris", "cdg"]),
    "FRA": ("Frankfurt", ["frankfurt", "fra"]),
    "SIN": ("Singapore", ["singapore", "sin"]),
    "BKK": ("Bangkok", ["bangkok", "bkk"]),
    "KUL": ("Kuala Lumpur", ["kuala lumpur", "kul"]),
    "JFK": ("New York", ["new york", "nyc", "jfk"]),
    "SFO": ("San Francisco", ["san francisco", "sfo"]),
    "SYD": ("Sydney", ["sydney", "syd"]),
    "HKG": ("Hong Kong", ["hong kong", "hkg"]),
    "NRT": ("Tokyo", ["tokyo", "narita", "nrt"]),
}

AIRLINES: dict[str, tuple[str, list[str]]] = {
    "EK": ("Emirates", ["emirates", "ek"]),
    "AI": ("Air India", ["air india", "ai"]),
    "6E": ("IndiGo", ["indigo", "6e"]),
    "QR": ("Qatar Airways", ["qatar airways", "qatar", "qr"]),
    "BA": ("British Airways", ["british airways", "ba"]),
    "SQ": ("Singapore Airlines", ["singapore airlines", "sq"]),
    "LH": ("Lufthansa", ["lufthansa", "lh"]),
    "EY": ("Etihad", ["etihad", "ey"]),
    "UK": ("Vistara", ["vistara", "uk"]),
    "CX": ("Cathay Pacific", ["cathay", "cathay pacific", "cx"]),
}

POLICY_TYPES = {
    "CANCELLATION": ["cancellation", "cancel", "cancelling", "refund"],
    "BAGGAGE": ["baggage", "luggage", "bag allowance", "checked bags"],
    "CHANGE": ["date change", "rebooking fee", "change fee", "reschedule"],
    "NO_SHOW": ["no show", "no-show", "missed flight penalty"],
    "SEAT": ["seat selection", "seat fee", "extra legroom"],
}

CABINS = ["economy", "premium economy", "business", "first"]
DATE_PHRASES = [
    "tomorrow",
    "next week",
    "next monday",
    "this friday",
    "on 12 november",
    "on the 3rd of december",
    "in two weeks",
    "next month",
    "on 2026-11-20",
    "this weekend",
]
DATE_NORMAL = {
    "tomorrow": "+1d",
    "next week": "+7d",
    "next monday": "next_monday",
    "this friday": "this_friday",
    "on 12 november": "11-12",
    "on the 3rd of december": "12-03",
    "in two weeks": "+14d",
    "next month": "+30d",
    "on 2026-11-20": "2026-11-20",
    "this weekend": "this_weekend",
}

SEARCH_TEMPLATES = [
    "find flights from {o} to {d} {date}",
    "search {o} to {d} {date} {cabin}",
    "i need to fly {o} to {d} {date}",
    "show me {al} flights {o} to {d} {date}",
    "what are the cheapest options from {o} to {d} {date}?",
    "book me something from {o} to {d} {date}, {cabin} please",
    "flights {o} -> {d} {date}",
    "can you look up {d} flights departing {o} {date}",
    "need a nonstop from {o} to {d} {date}",
    "any {al} availability {o} to {d} {date} in {cabin}?",
    "get me to {d} from {o} {date}",
    "cheapest {cabin} fare {o} {d} {date}",
    "{o} to {d}, {date}, {pax} passengers",
    "looking for a flight to {d} leaving {o} {date} for {pax} people",
    "find {cabin} class flights from {o} to {d} {date}",
    "i need to get from {o} to {d} {date}",
    "please find me a {cabin} seat {o} to {d} {date}",
    "what flights go from {o} to {d} {date}?",
    "show {al} options between {o} and {d} {date}",
    "we have {pax} travellers going {o} to {d} {date}, {cabin}",
]
HOTEL_TEMPLATES = [
    "find hotels in {d} {date}",
    "i need a hotel near {d} airport {date}",
    "book a {stars} star hotel in {d} for {nights} nights",
    "hotels in {d} with breakfast {date}",
    "where can i stay in {d} {date}?",
    "recommend accommodation in {d} for {nights} nights",
    "any resort in {d} {date} under budget",
    "find me luxury hotels in {d} for {nights} nights",
    "find a hotel in {d} {date}",
    "search hotels near {d} for {nights} nights",
    "show me {stars} star stays in {d} {date}",
    "i need a room in {d} {date}",
]
POLICY_TEMPLATES = [
    "what is the {pt} policy for {al}?",
    "how much is the {al} {pt} fee",
    "{al} {pt} rules",
    "explain {pt} for flight {fl}",
    "can i get a refund on {al} if i {pt}",
    "what does {al} charge for {pt}",
    "tell me the {pt} terms on booking {bk}",
    "is {pt} allowed on {al} {cabin}?",
    "what is the {pt} penalty for {al}?",
    "what is the {al} {pt} allowance in {cabin}?",
    "what are the {pt} charges on {al}",
    "{al}: {pt} policy please",
    "does {al} refund if i {pt}?",
    "explain the {pt} conditions of {al} {cabin} fares",
]
DISRUPTION_TEMPLATES = [
    "my flight {fl} got cancelled, rebook me",
    "{fl} is delayed {mins} minutes, what are my options",
    "i missed my connection on {fl} at {d}",
    "rebook booking {bk} onto the next available flight",
    "{al} cancelled {fl} from {o}, help",
    "flight {fl} delayed, need rebooking to {d}",
    "reschedule {bk} because of the strike at {d}",
    "{fl} diverted, i need to get to {d} tonight",
]
STATUS_TEMPLATES = [
    "status of {fl}",
    "is {fl} on time?",
    "where is booking {bk}",
    "check pnr {bk}",
    "what's the status of my booking {bk}",
    "is {al} {fl} delayed today",
]
SMALLTALK = [
    "hello",
    "hi there",
    "thanks a lot",
    "thank you, that's all",
    "good morning",
    "ok great",
    "who are you?",
    "what can you do",
]

TRIAGE_EVENTS = ["DELAY", "CANCELLATION", "DIVERSION", "GATE_CHANGE", "CREW_SHORTAGE", "WEATHER"]

TOOLS = {
    "search_flights": "search flight offers",
    "search_hotels": "search hotel inventory",
    "get_booking": "look up a booking by reference",
    "propose_rebooking": "propose a rebooking for a disrupted booking",
    "notify_traveler": "send a traveler notification",
    "run_evaluation": "run an evaluation suite",
    "retrain_ranker": "retrain the flight ranking model",
    "rebuild_index": "rebuild the RAG vector index",
    "sync_graph": "synchronise the knowledge graph",
}


@dataclass
class Example:
    task: str
    prompt: str
    target: str
    meta: dict[str, Any]

    def to_record(self) -> dict[str, Any]:
        return {"task": self.task, "prompt": self.prompt, "target": self.target, "meta": self.meta}


class CorpusGenerator:
    """Deterministic synthetic corpus generator."""

    def __init__(self, seed: int = 7):
        self.rng = random.Random(seed)

    # ---------------------------------------------------------------- helpers
    def _airport(self) -> tuple[str, str]:
        code = self.rng.choice(list(AIRPORTS))
        return code, self.rng.choice(AIRPORTS[code][1])

    def _airline(self) -> tuple[str, str]:
        code = self.rng.choice(list(AIRLINES))
        return code, self.rng.choice(AIRLINES[code][1])

    def _flight(self, al: str | None = None) -> str:
        al = al or self.rng.choice(list(AIRLINES))
        return f"{al}{self.rng.randint(100, 999)}"

    def _booking(self) -> str:
        return f"BK-{self.rng.choice(['TRV', 'OPS', 'AMD'])}-{self.rng.randint(1000, 9999)}"

    def _casing(self, s: str) -> str:
        r = self.rng.random()
        if r < 0.15:
            return s.upper()
        if r < 0.45:
            return s.capitalize()
        return s

    # ----------------------------------------------------------- understand
    def understand(self) -> Example:
        kind = self.rng.choices(
            ["SEARCH", "HOTEL", "POLICY", "DISRUPTION_REBOOKING", "STATUS", "SMALLTALK"],
            weights=[32, 14, 20, 20, 9, 5],
        )[0]
        ents: dict[str, Any] = {}
        if kind == "SEARCH":
            (o, ot), (d, dt) = self._airport(), self._airport()
            while d == o:
                d, dt = self._airport()
            al, alt = self._airline()
            date = self.rng.choice(DATE_PHRASES)
            cabin = self.rng.choice(CABINS)
            pax = self.rng.randint(1, 4)
            tmpl = self.rng.choice(SEARCH_TEMPLATES)
            text = tmpl.format(o=ot, d=dt, date=date, al=alt, cabin=cabin, pax=pax)
            ents = {"origin": o, "destination": d, "date": DATE_NORMAL[date]}
            if "{al}" in tmpl:
                ents["airline"] = al
            if "{cabin}" in tmpl:
                ents["cabin"] = cabin.upper().replace(" ", "_")
            if "{pax}" in tmpl:
                ents["passengers"] = pax
            intent = "flight_search"
        elif kind == "HOTEL":
            d, dt = self._airport()
            date = self.rng.choice(DATE_PHRASES)
            stars = self.rng.randint(3, 5)
            nights = self.rng.randint(1, 7)
            tmpl = self.rng.choice(HOTEL_TEMPLATES)
            text = tmpl.format(d=dt, date=date, stars=stars, nights=nights)
            ents = {"destination": d}
            if "{date}" in tmpl:
                ents["date"] = DATE_NORMAL[date]
            if "{stars}" in tmpl:
                ents["stars"] = stars
            if "{nights}" in tmpl:
                ents["nights"] = nights
            intent = "hotel_search"
        elif kind == "POLICY":
            al, alt = self._airline()
            pt = self.rng.choice(list(POLICY_TYPES))
            ptw = self.rng.choice(POLICY_TYPES[pt])
            fl = self._flight(al)
            bk = self._booking()
            cabin = self.rng.choice(CABINS)
            tmpl = self.rng.choice(POLICY_TEMPLATES)
            text = tmpl.format(al=alt, pt=ptw, fl=fl, bk=bk, cabin=cabin)
            ents = {"policy_type": pt}
            if "{al}" in tmpl:
                ents["airline"] = al
            if "{fl}" in tmpl:
                ents["flight"] = fl
                ents["airline"] = al
            if "{bk}" in tmpl:
                ents["booking_ref"] = bk
            intent = "policy_qa"
        elif kind == "DISRUPTION_REBOOKING":
            al, alt = self._airline()
            fl = self._flight(al)
            (o, ot), (d, dt) = self._airport(), self._airport()
            bk = self._booking()
            mins = self.rng.choice([45, 90, 120, 180, 240])
            tmpl = self.rng.choice(DISRUPTION_TEMPLATES)
            text = tmpl.format(fl=fl, mins=mins, d=dt, bk=bk, al=alt, o=ot)
            ents = {}
            if "{fl}" in tmpl:
                ents["flight"] = fl
                ents["airline"] = al
            if "{bk}" in tmpl:
                ents["booking_ref"] = bk
            if "{d}" in tmpl:
                ents["destination"] = d
            if "{o}" in tmpl:
                ents["origin"] = o
            if "{mins}" in tmpl:
                ents["delay_minutes"] = mins
            intent = "disruption_rebooking"
        elif kind == "STATUS":
            al, alt = self._airline()
            fl = self._flight(al)
            bk = self._booking()
            tmpl = self.rng.choice(STATUS_TEMPLATES)
            text = tmpl.format(fl=fl, bk=bk, al=alt)
            ents = {}
            if "{fl}" in tmpl:
                ents["flight"] = fl
                ents["airline"] = al
            if "{bk}" in tmpl:
                ents["booking_ref"] = bk
            intent = "status_check"
        else:
            text = self.rng.choice(SMALLTALK)
            intent = "smalltalk"
            kind = "CHAT"
        text = self._casing(text)
        target = {"intent": intent, "workflow": kind, "entities": ents}
        return Example("understand", text, json.dumps(target, separators=(",", ":")), target)

    # --------------------------------------------------------------- triage
    def triage(self) -> Example:
        ev = self.rng.choice(TRIAGE_EVENTS)
        al, _ = self._airline()
        fl = self._flight(al)
        (o, _), (d, _) = self._airport(), self._airport()
        pax = self.rng.randint(0, 220)
        mins = 0
        if ev == "DELAY":
            mins = self.rng.choice([20, 35, 50, 75, 95, 130, 180, 260])
        hours_to_dep = self.rng.choice([1, 2, 4, 8, 16, 36])
        connections = self.rng.randint(0, 40)
        desc = (
            f"event={ev} flight={fl} route={o}-{d} delay_minutes={mins} "
            f"affected_passengers={pax} hours_to_departure={hours_to_dep} missed_connections={connections}"
        )
        # Deterministic triage policy the model must learn
        if ev == "CANCELLATION" or (ev == "DELAY" and mins >= 180) or ev == "DIVERSION":
            severity, action = "CRITICAL", "REBOOK"
        elif ev == "DELAY" and mins >= 90 or connections >= 10 or ev == "CREW_SHORTAGE":
            severity, action = "HIGH", "REBOOK" if connections > 0 else "NOTIFY"
        elif ev == "WEATHER" or (ev == "DELAY" and mins >= 45):
            severity, action = "MEDIUM", "NOTIFY"
        else:
            severity, action = "LOW", "MONITOR"
        if action == "REBOOK" and hours_to_dep <= 2:
            priority = "P0"
        elif severity in ("CRITICAL", "HIGH"):
            priority = "P1"
        elif severity == "MEDIUM":
            priority = "P2"
        else:
            priority = "P3"
        target = {
            "severity": severity,
            "action": action,
            "priority": priority,
            "needs_human_approval": action == "REBOOK",
        }
        return Example("triage", desc, json.dumps(target, separators=(",", ":")), target)

    # --------------------------------------------------------------- policy
    def policy(self) -> Example:
        al, alt = self._airline()
        name = AIRLINES[al][0]
        pt = self.rng.choice(list(POLICY_TYPES))
        cur = self.rng.choice(["INR", "AED", "USD", "GBP"])
        amount = self.rng.choice([0, 1500, 2500, 3000, 4500, 200, 350, 75, 120, 6000])
        window = self.rng.choice([24, 48, 72])
        kg = self.rng.choice([15, 20, 23, 25, 30, 35])
        facts = []
        if pt == "CANCELLATION":
            facts.append(f"{name} cancellation fee: {cur} {amount} if cancelled more than {window}h before departure")
            facts.append(f"{name} cancellation within {window}h of departure: non-refundable except taxes")
            q = self.rng.choice(
                [
                    f"what is the cancellation fee on {alt}?",
                    f"how much does {alt} charge if i cancel {window + 10} hours before departure",
                    f"can i cancel my {alt} ticket and get money back?",
                ]
            )
            ans = (
                f"{name} charges {cur} {amount} for cancellations made more than {window} hours before departure [1]. "
                f"Within {window} hours the fare is non-refundable and only taxes are returned [2]."
            )
        elif pt == "BAGGAGE":
            facts.append(f"{name} checked baggage allowance economy: {kg} kg")
            facts.append(f"{name} excess baggage: {cur} {amount} per additional kg")
            q = self.rng.choice(
                [
                    f"baggage allowance on {alt} economy?",
                    f"how many kilos can i check in with {alt}",
                    f"what does {alt} charge for extra baggage",
                ]
            )
            ans = (
                f"{name} allows {kg} kg of checked baggage in economy [1]. "
                f"Excess baggage is charged at {cur} {amount} per additional kg [2]."
            )
        elif pt == "CHANGE":
            facts.append(f"{name} date change fee: {cur} {amount} plus fare difference")
            facts.append(f"{name} changes permitted up to {window}h before departure")
            q = self.rng.choice(
                [
                    f"what is the {alt} date change fee",
                    f"can i reschedule my {alt} flight, how much",
                    f"change fee {alt}?",
                ]
            )
            ans = (
                f"{name} charges a date change fee of {cur} {amount} plus any fare difference [1]. "
                f"Changes are permitted up to {window} hours before departure [2]."
            )
        elif pt == "NO_SHOW":
            facts.append(f"{name} no-show: ticket forfeited, taxes refundable on request")
            facts.append(f"{name} no-show rebooking fee: {cur} {amount}")
            q = self.rng.choice(
                [f"what happens if i no-show on {alt}", f"{alt} no show penalty?"]
            )
            ans = (
                f"If you no-show on {name} the ticket value is forfeited, though taxes are refundable on request [1]. "
                f"Rebooking after a no-show costs {cur} {amount} [2]."
            )
        else:
            facts.append(f"{name} standard seat selection: {cur} {amount}")
            facts.append(f"{name} extra legroom seats: {cur} {amount * 2}")
            q = self.rng.choice(
                [f"seat selection fee on {alt}?", f"how much for extra legroom on {alt}"]
            )
            ans = (
                f"{name} charges {cur} {amount} for standard seat selection [1] "
                f"and {cur} {amount * 2} for extra legroom seats [2]."
            )
        # Add a distractor fact from another airline to test grounding
        al2, _ = self._airline()
        while al2 == al:
            al2, _ = self._airline()
        facts.append(f"{AIRLINES[al2][0]} cancellation fee: {cur} {amount + 500}")
        ctx = "\n".join(f"[{i + 1}] {f}" for i, f in enumerate(facts))
        prompt = f"FACTS:\n{ctx}\nQUESTION: {self._casing(q)}"
        return Example("policy", prompt, ans, {"airline": al, "policy_type": pt, "facts": facts})

    # ------------------------------------------------------------ tool_call
    def tool_call(self) -> Example:
        tool = self.rng.choice(list(TOOLS))
        (o, ot), (d, dt) = self._airport(), self._airport()
        al, alt = self._airline()
        fl, bk = self._flight(al), self._booking()
        date = self.rng.choice(DATE_PHRASES)
        if tool == "search_flights":
            text = self.rng.choice(
                [
                    f"run a search {ot} to {dt} {date}",
                    f"query the provider for {ot}-{dt} flights {date}",
                    f"use the flight tool: {ot} to {dt} {date}",
                ]
            )
            args = {"origin": o, "destination": d, "date": DATE_NORMAL[date]}
        elif tool == "search_hotels":
            text = self.rng.choice([f"pull hotel inventory for {dt}", f"hotel options in {dt} {date}"])
            args = {"city": d}
        elif tool == "get_booking":
            text = self.rng.choice([f"open booking {bk}", f"fetch pnr {bk}", f"load {bk}"])
            args = {"booking_reference": bk}
        elif tool == "propose_rebooking":
            text = self.rng.choice(
                [f"propose rebooking for {bk} on {fl}", f"generate rebooking options for {bk}"]
            )
            args = {"booking_reference": bk}
            if fl in text:
                args["flight"] = fl
        elif tool == "notify_traveler":
            text = self.rng.choice(
                [f"notify the traveler on {bk} about the delay", f"send an update to {bk}"]
            )
            args = {"booking_reference": bk, "channel": "email"}
        elif tool == "run_evaluation":
            suite = self.rng.choice(["rag", "ranking", "agent", "lm", "all"])
            text = self.rng.choice([f"run the {suite} evals", f"evaluate {suite}", f"benchmark {suite}"])
            args = {"suite": suite}
        elif tool == "retrain_ranker":
            text = self.rng.choice(["retrain the ranking model", "refit the flight ranker", "train ranker"])
            args = {}
        elif tool == "rebuild_index":
            text = self.rng.choice(["rebuild the vector index", "re-index the policy documents", "refresh rag index"])
            args = {}
        else:
            text = self.rng.choice(["sync the knowledge graph", "refresh neo4j", "resync graph"])
            args = {}
        target = {"tool": tool, "args": args}
        return Example("tool_call", self._casing(text), json.dumps(target, separators=(",", ":")), target)

    # -------------------------------------------------------------- driver
    def generate(self, n: int, mix: dict[str, float] | None = None) -> list[Example]:
        mix = mix or {"understand": 0.45, "triage": 0.2, "policy": 0.15, "tool_call": 0.2}
        tasks, weights = zip(*mix.items(), strict=True)
        out: list[Example] = []
        seen: set[str] = set()
        attempts = 0
        while len(out) < n and attempts < n * 20:
            attempts += 1
            task = self.rng.choices(tasks, weights=weights)[0]
            ex = getattr(self, task)()
            key = f"{task}|{ex.prompt}"
            if key in seen:
                continue
            seen.add(key)
            out.append(ex)
        return out


def format_prompt(task: str, prompt: str) -> str:
    return f"<|task:{task}|>\n{prompt}\n<|assistant|>\n"


def format_example(ex: Example | dict[str, Any]) -> str:
    rec = ex.to_record() if isinstance(ex, Example) else ex
    return format_prompt(rec["task"], rec["prompt"]) + rec["target"] + "<|end|>"


def write_corpus(train_path: str, eval_path: str, n_train: int = 24000, n_eval: int = 1500, seed: int = 7) -> dict[str, int]:
    gen = CorpusGenerator(seed)
    train = gen.generate(n_train)
    eval_gen = CorpusGenerator(seed + 1000)
    evals = eval_gen.generate(n_eval)
    train_prompts = {e.prompt for e in train}
    evals = [e for e in evals if e.prompt not in train_prompts]
    with open(train_path, "w") as f:
        for e in train:
            f.write(json.dumps(e.to_record()) + "\n")
    with open(eval_path, "w") as f:
        for e in evals:
            f.write(json.dumps(e.to_record()) + "\n")
    return {"train": len(train), "eval": len(evals)}


if __name__ == "__main__":
    import sys

    out_dir = sys.argv[1] if len(sys.argv) > 1 else "data/lm"
    import os

    os.makedirs(out_dir, exist_ok=True)
    stats = write_corpus(f"{out_dir}/train.jsonl", f"{out_dir}/eval.jsonl")
    print(stats)
