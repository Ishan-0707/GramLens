"""Traceable beneficiary and overlap estimation helpers."""

from __future__ import annotations

from typing import Any


def deduplicate_village_beneficiaries(
    village_population_served: dict[str, int | None],
) -> dict[str, Any]:
    """Deduplicate modeled village beneficiaries across intervention categories."""
    nonempty = {
        str(village_id): int(population)
        for village_id, population in village_population_served.items()
        if population is not None and int(population) > 0
    }
    return {
        "deduplicated_population_served": sum(nonempty.values()),
        "villages_served": len(nonempty),
        "population_by_village": nonempty,
        "method": (
            "Village-level union: a village population is counted once even if multiple "
            "interventions or categories model service to the same village."
        ),
        "limitation": (
            "This is a conservative coverage estimate, not a guaranteed beneficiary count."
        ),
    }
