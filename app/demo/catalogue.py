from __future__ import annotations

FIELD_DEFS: dict[str, tuple[str, str, str, bool, str]] = {
    "course_code": ("41007", "Catalogue code", "short-text", True,
                    "Unique short identifier used in the course catalogue"),
    "name": ("41019", "Title", "display-name", True, ""),
    "coordinators": ("41023", "Responsible staff", "short-text", True,
                     "Who answers for the course as a whole"),
    "lecturers": ("41058", "Teaching staff", "short-text", False, ""),
    "course_credits": ("41064", "Study credits", "numeric", False, ""),
    "teaching_block": ("41091", "Teaching block", "option-list", False, ""),
    "course_goals": ("41102", "Goals and their ILO ties", "goal-link", False, ""),
    "section_header": ("41117", "Assessment part", "section", True, ""),
    "workload_description": (
        "41140", "Study-time notes", "long-text", True,
        "Contact time plus self-study hours, adding up to the credits"),
    "session_overview": (
        "41153", "Weekly outline", "long-text", False,
        "Topics and readings by session; leave out dates and rooms"),
    "examination_form": ("41178", "Examination form", "option-list", False, ""),
    "assessment_purpose": ("41189", "Purpose of assessment", "option-list", False, ""),
    "assessment_implementation": (
        "41206", "Individual or group", "option-list", True,
        "Whether students work alone or together"),
    "assessment_weight_percent": ("41231", "Share of final mark (%)", "numeric",
                                  False, ""),
    "mandatory_for_final_grade": ("41247", "Required for the result", "option-list",
                                  False, ""),
    "minimum_grade": ("41262", "Pass threshold", "option-list", False, ""),
    "resit_opportunity": ("41285", "Second attempt offered", "option-list", False, ""),
    "goals_covered": ("41310", "Goals covered", "goal-link", False, ""),
}

V_EXAM = "Sit-down exam"
V_TASK = "Practical task"
V_TALK = "Oral presentation"
V_NONE = "Does not apply"
