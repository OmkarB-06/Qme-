"""Level rules and helpers (pure functions, no database access)."""

LEVEL_STATUSES = ("draft", "published", "unpublished")
DIFFICULTIES = ("Easy", "Medium", "Hard", "Mixed")
MAX_LEVEL_NUMBER = 500

TIER_NAMES = ["Foundations", "Building Speed", "Advanced Reasoning", "Expert Practice", "Placement-Ready"]
TIER_BLURBS = [
    "Quant, logical and coding basics",
    "Faster pace and trickier logic",
    "Multi-step reasoning and DSA basics",
    "Expert-level mixed practice",
    "Placement-grade difficulty",
]


def default_rules(number):
    """Specification: levels 1-10 -> 15 questions / 15 min; level 11 onward -> 30 questions / 30 min."""
    if number <= 10:
        return {"question_count": 15, "time_limit_minutes": 15}
    return {"question_count": 30, "time_limit_minutes": 30}


def default_difficulty(number):
    if number <= 3:
        return "Easy"
    if number <= 10:
        return "Medium"
    return "Hard"


def tier_index(number):
    return min(4, max(0, (number - 1) // 20))


def default_name(number):
    return TIER_NAMES[tier_index(number)]


def default_description(number):
    rules = default_rules(number)
    return "%s. %d questions in %d minutes." % (TIER_BLURBS[tier_index(number)], rules["question_count"], rules["time_limit_minutes"])


def grade_for(percent):
    if percent >= 90:
        return "A+"
    if percent >= 75:
        return "A"
    if percent >= 60:
        return "B"
    if percent >= 40:
        return "C"
    return "F"


def public_level(level, extra=None):
    out = {k: level.get(k) for k in ("number", "name", "description", "difficulty", "question_count",
                                     "time_limit_minutes", "passing_percent", "status", "available")}
    out.update(extra or {})
    return out
