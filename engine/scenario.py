"""Synthetic but realistic scenario: one Bengaluru security agency, three client sites, one day.

Everything here is invented for the demo. Names are common Indian first names; no real people.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field, asdict
from pathlib import Path

SHIFT_HOURS = {"D": (8, 20), "N": (20, 32)}  # N ends 08:00 next day


@dataclass
class Site:
    id: str
    name: str
    area: str


@dataclass
class Slot:
    id: str
    site: str
    shift: str            # "D" or "N"
    post: str
    needs_female: bool = False
    needs_fire: bool = False
    needs_armed: bool = False


@dataclass
class Guard:
    id: str
    name: str
    female: bool
    fire: bool
    armed: bool
    home_area: str
    home_site: str
    hours_week: int          # hours already worked this week before today
    last_shift: str | None   # what they worked yesterday: "D", "N" or None
    lang: str                # language for the call: kn, hi, ta, or, te
    phone: str


@dataclass
class Scenario:
    agency: str
    date: str
    weekday: str
    sites: list[Site]
    slots: list[Slot]
    guards: list[Guard]
    km: dict[str, dict[str, float]]          # home_area -> site -> km
    rules: dict = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=1, ensure_ascii=False)

    @staticmethod
    def from_json(s: str) -> "Scenario":
        d = json.loads(s)
        return Scenario(
            agency=d["agency"], date=d["date"], weekday=d["weekday"],
            sites=[Site(**x) for x in d["sites"]],
            slots=[Slot(**x) for x in d["slots"]],
            guards=[Guard(**x) for x in d["guards"]],
            km=d["km"], rules=d.get("rules", {}),
        )

    @staticmethod
    def load(path: str | Path) -> "Scenario":
        return Scenario.from_json(Path(path).read_text(encoding="utf-8"))


# Karnataka-style rule pack used by the demo. Values are configurable per state.
DEFAULT_RULES = {
    "state": "Karnataka",
    "weekly_cap_hours": 60,        # 48 regular + overtime with consent, agency policy cap
    "regular_week_hours": 48,      # OSH Code 2020: 48 h/week; overtime beyond at double wages
    "shift_hours": 12,
    "min_rest_hours": 12,
    "wage_month_inr": 20000,       # assumption: Bengaluru guard gross monthly wage
    "work_days_month": 26,
    "regular_day_hours": 8,
    "sla_penalty_inr": 3000,       # assumption: client penalty per uncovered 12 h post
    "travel_inr_per_km": 6,        # reimbursed bus/auto fare per km one way
    "max_travel_km": 35,
    "change_cost_inr": 150,        # soft cost of disturbing a planned assignment
}


def hourly_wage(rules: dict) -> float:
    return rules["wage_month_inr"] / rules["work_days_month"] / rules["regular_day_hours"]


def build(seed: int = 11) -> Scenario:
    rnd = random.Random(seed)
    sites = [
        Site("TP", "Whitefield Tech Park", "Whitefield"),
        Site("MALL", "Koramangala Mall", "Koramangala"),
        Site("WH", "Hoskote Warehouse", "Hoskote"),
    ]
    slots = [
        Slot("TP-D-GATE", "TP", "D", "Gate 1"),
        Slot("TP-D-LOBBY", "TP", "D", "Lobby"),
        Slot("TP-D-CTRL", "TP", "D", "Fire control room", needs_fire=True),
        Slot("TP-D-PARK", "TP", "D", "Basement parking"),
        Slot("TP-N-GATE", "TP", "N", "Gate 1"),
        Slot("TP-N-PATROL", "TP", "N", "Night patrol"),
        Slot("TP-N-CTRL", "TP", "N", "Fire control room", needs_fire=True),
        Slot("MALL-D-FRISK1", "MALL", "D", "Women's frisking 1", needs_female=True),
        Slot("MALL-D-FRISK2", "MALL", "D", "Women's frisking 2", needs_female=True),
        Slot("MALL-D-ENTRY1", "MALL", "D", "Main entry"),
        Slot("MALL-D-ENTRY2", "MALL", "D", "Service entry"),
        Slot("MALL-D-CCTV", "MALL", "D", "CCTV desk"),
        Slot("MALL-N-ENTRY", "MALL", "N", "Main entry"),
        Slot("MALL-N-PATROL", "MALL", "N", "Night patrol"),
        Slot("WH-D-DOCK", "WH", "D", "Loading dock"),
        Slot("WH-D-GATE", "WH", "D", "Truck gate"),
        Slot("WH-N-YARD", "WH", "N", "Yard (armed)", needs_armed=True),
        Slot("WH-N-GATE", "WH", "N", "Truck gate"),
    ]
    areas = {
        "Whitefield": {"TP": 3, "MALL": 19, "WH": 17},
        "Marathahalli": {"TP": 8, "MALL": 12, "WH": 22},
        "KR Puram": {"TP": 9, "MALL": 17, "WH": 13},
        "Koramangala": {"TP": 19, "MALL": 2, "WH": 31},
        "HSR Layout": {"TP": 20, "MALL": 5, "WH": 33},
        "Hoskote": {"TP": 17, "MALL": 32, "WH": 4},
        "Mahadevapura": {"TP": 6, "MALL": 15, "WH": 16},
    }
    people = [
        # name, female, lang, area
        ("Ramesh", False, "kn", "Whitefield"), ("Sunita", True, "hi", "Koramangala"),
        ("Imran", False, "hi", "Marathahalli"), ("Deepa", True, "kn", "Hoskote"),
        ("Kiran", False, "kn", "Mahadevapura"), ("Manjunath", False, "kn", "KR Puram"),
        ("Ravi", False, "ta", "Whitefield"), ("Lakshmi", True, "ta", "HSR Layout"),
        ("Arjun", False, "hi", "Marathahalli"), ("Salma", True, "hi", "Koramangala"),
        ("Gopal", False, "kn", "Hoskote"), ("Meena", True, "ta", "HSR Layout"),
        ("Prakash", False, "kn", "Hoskote"), ("Anita", True, "or", "Mahadevapura"),
        ("Vinod", False, "hi", "KR Puram"), ("Kavya", True, "kn", "Koramangala"),
        ("Suresh", False, "te", "Whitefield"), ("Farah", True, "hi", "HSR Layout"),
        ("Naveen", False, "kn", "Marathahalli"), ("Pooja", True, "hi", "Whitefield"),
        ("Mahesh", False, "kn", "Hoskote"), ("Rekha", True, "kn", "KR Puram"),
        ("Dinesh", False, "kn", "Mahadevapura"), ("Asha", True, "te", "Koramangala"),
        ("Bhaskar", False, "te", "KR Puram"), ("Shivu", False, "kn", "Hoskote"),
    ]
    guards = []
    for i, (n, f, lang, area) in enumerate(people):
        near = min(areas[area], key=areas[area].get)
        guards.append(Guard(
            id=f"G{i+1:02d}", name=n, female=f,
            fire=rnd.random() < 0.35, armed=(not f) and rnd.random() < 0.3,
            home_area=area, home_site=near,
            hours_week=rnd.choice([24, 36, 36, 36, 48, 48]),
            last_shift=rnd.choice(["D", "D", "N", None]),
            lang=lang, phone=f"+91 9{rnd.randint(100000000, 999999999)}",
        ))
    # make the demo story deterministic: these facts drive the 6 AM scenario
    fix = {
        "Ramesh": dict(fire=True, last_shift="D", hours_week=36),
        "Sunita": dict(last_shift="D", hours_week=36),
        "Farah": dict(last_shift=None, hours_week=48),
        "Deepa": dict(last_shift=None, hours_week=36),
        "Kavya": dict(last_shift="D", hours_week=36),
        "Kiran": dict(fire=True, last_shift=None, hours_week=24),
        "Prakash": dict(last_shift=None, hours_week=24),
        "Salma": dict(last_shift="N", hours_week=36),
        "Lakshmi": dict(last_shift="N", hours_week=48),
        "Meena": dict(last_shift="N", hours_week=36),
        "Asha": dict(last_shift="N", hours_week=48),
        "Pooja": dict(last_shift="D", hours_week=48),
        "Anita": dict(last_shift="N", hours_week=36),
        "Rekha": dict(last_shift="N", hours_week=36),
    }
    for g in guards:
        for k, v in fix.get(g.name, {}).items():
            setattr(g, k, v)
    return Scenario(
        agency="Nandi Security Services (fictional)", date="2026-12-03", weekday="Thursday",
        sites=sites, slots=slots, guards=guards, km=areas, rules=dict(DEFAULT_RULES),
    )


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "data" / "scenario_bengaluru.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(build().to_json(), encoding="utf-8")
    print("wrote", out)

