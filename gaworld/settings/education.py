"""Defaults for the optional school system."""

from gaworld.education.catalog import default_programs


def education_settings():
    return {
        "education": {
            "enabled": False,
            "terms": [["03-01", "06-30"], ["09-01", "01-31"]],
            "programs": default_programs(),
            "students": {},
            "aid_budget_cents": 0,
            "aid_source": "firms",
        }
    }
