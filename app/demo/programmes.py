from __future__ import annotations

from .catalogue import V_EXAM, V_TASK

_E, _G, _W, _X = "Individual", "Group", V_EXAM, V_TASK

PROGRAMME = {
    "id": "1000", "name": "Master in Applied Demo Studies", "slug": "ads",
    "abbr": "ADS", "cid": {"2025-2026": "90511", "2026-2027": "90512"},
    "course_id0": 1101, "assess_id0": 1201, "goal_id0": 99001, "ilo_id0": 771,
    "ilos": [
        ("ILO-1", "Analyse demo systems with appropriate frameworks"),
        ("ILO-2", "Design and conduct applied research"),
    ],
    "courses": [
        ("ADS-101", "Foundations of Applied Demo Studies", 1, 1, 6,
         [("Explain the foundational concepts of applied demo studies", [0]),
          ("Compare the main schools of thought in the field", [0])],
         [("Sit-down exam (Foundations)", 60, _E, _W, "Summative", [0, 1]),
          ("Group paper (Foundations)", 40, _G, _X, "Summative", [1])]),
        ("ADS-102", "Research Design and Methods", 1, 1, 6,
         [("Formulate a researchable question", [1]),
          ("Select a fitting research design", [1])],
         [("Research proposal", 30, _E, _X, "Summative", [0, 1]),
          ("Methods exam", 70, _E, _W, "Summative", [0, 1])]),
    ],
    "orphan": ("Legacy goal of a retired course", [0]),
    "wrong_ref": {"ADS-101": "ADS-102"},
    "dangling_ilo": "799",
    "staff0": 0,
}

BACHELOR = {
    "id": "2000", "name": "Bachelor in Demo Sciences", "slug": "bds",
    "abbr": "BDS", "cid": {"2025-2026": "90521", "2026-2027": "90522"},
    "course_id0": 3101, "assess_id0": 2201, "goal_id0": 98001, "ilo_id0": 801,
    "ilos": [
        ("BILO-1", "Describe the core concepts of the demo sciences"),
        ("BILO-2", "Apply basic scholarly skills"),
    ],
    "courses": [
        ("BDS-101", "Introduction to Demo Sciences", 1, 1, 6,
         [("Describe the core vocabulary of the demo sciences", [0]),
          ("Recognise the main subfields", [0])],
         [("Exam (Introduction)", 70, _E, _W, "Summative", [0, 1]),
          ("Quiz series", 30, _E, _X, "Summative", [0])]),
        ("BDS-102", "Academic Skills", 1, 1, 6,
         [("Search and cite scholarly sources", [1]),
          ("Structure a short academic text", [1])],
         [("Source log", 30, _E, _X, "Summative", [0]),
          ("Short essay", 70, _G, _X, "Summative", [0, 1])]),
    ],
    "orphan": ("Legacy goal of a retired module", [0]),
    "wrong_ref": {"BDS-102": "BDS-101"},
    "dangling_ilo": "899",
    "staff0": 200,
}

PROGRAMMES = (PROGRAMME, BACHELOR)

DECISIONS_2026_2027 = {
    "ADS-101": {"coord": ["p071"], "a": {
        0: {"weight": 50, "resit": "No", "min": "Pass at 50%"},
        1: {"weight": 50}}},
    "ADS-102": {"coord": ["p072"], "lect": ["p012", "p082"],
                "goals": {0: "Formulate a researchable question and its scope"},
                "a": {0: {"impl": _G},
                      1: {"min": "Pass at 50%"}}},
}

BDS_DECISIONS_2026_2027 = {
    "BDS-101": {"lect": ["p211", "p241"], "a": {
        0: {"weight": 60, "min": "Pass at 50%"},
        1: {"weight": 40, "resit": "Yes"}}},
    "BDS-102": {"coord": ["p272"],
                "goals": {0: "Search and cite scholarly sources with care"},
                "a": {0: {"weight": 20, "mand": "No", "impl": _G},
                      1: {"weight": 80}}},
}

CAPTURES = [
    (PROGRAMME, "2025-2026", "final", "2026-01-12T10:15:00+00:00",
     "2026-01-12T10:19:05+00:00", {},
     {"uncoupled:ADS-101:1", "sodates:ADS-101",
      "w95:ADS-102", "dupin:ADS-102", "unassessed:ADS-102:1", "wlblank:ADS-102",
      "orphan"}),
    (PROGRAMME, "2026-2027", "final", "2026-10-14T11:00:00+00:00",
     "2026-10-14T11:03:50+00:00", DECISIONS_2026_2027,
     {"sodates:ADS-101", "wrongref:ADS-101",
      "dangling:ADS-102:0", "wmissing:ADS-102", "sounf:ADS-102"}),
    (BACHELOR, "2025-2026", "final", "2026-01-19T10:00:00+00:00",
     "2026-01-19T10:03:21+00:00", {},
     {"w95:BDS-101", "unassessed:BDS-101:1",
      "uncoupled:BDS-102:0", "sodates:BDS-102", "orphan"}),
    (BACHELOR, "2026-2027", "final", "2026-10-07T10:00:00+00:00",
     "2026-10-07T10:03:40+00:00", BDS_DECISIONS_2026_2027,
     {"sodates:BDS-101", "dangling:BDS-101:1", "wlblank:BDS-101",
      "wrongref:BDS-102", "w95:BDS-102"}),
]
