"""Deterministic, cost-aware development planning without paid solvers."""

from __future__ import annotations

import math
from collections.abc import Iterable
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

MAX_PARETO_STATES = 100_000
MAX_BUDGET_INR = 100_000_000_000


def _rupees_to_paise(value: float, *, rounding: str) -> int:
    rounded = Decimal(str(value)).quantize(Decimal("0.01"), rounding=rounding)
    return int(rounded * 100)


def _limited_result(
    *,
    items: list[dict[str, object]],
    missing_cost: list[dict[str, object]],
    budget_inr: float,
) -> dict[str, object]:
    return {
        "status": "optimization_complexity_limit",
        "selected": [],
        "excluded": [
            {
                "recommendation_id": item.get("recommendation_id"),
                "reason": "The exact Pareto frontier exceeded the safe computation limit.",
            }
            for item in items
        ],
        "missing_cost_inputs": missing_cost,
        "budget_inr": budget_inr,
        "total_cost_inr": None,
        "deduplicated_beneficiary_count": None,
        "method": "Exact mutually-exclusive 0/1 knapsack with Pareto-frontier pruning",
        "limitations": [
            "The exact optimizer stopped without returning a partial or misleading plan.",
            "Reduce the number of costed alternatives or split the planning run.",
        ],
    }


def optimize_development_portfolio(
    *,
    interventions: Iterable[dict[str, object]],
    budget_inr: float | None,
) -> dict[str, object]:
    if budget_inr is not None and (not math.isfinite(float(budget_inr)) or float(budget_inr) < 0):
        raise ValueError("budget_inr must be a finite, non-negative number")

    items = [dict(item) for item in interventions]
    costed: list[dict[str, object]] = []
    missing_cost: list[dict[str, object]] = []

    if not items:
        return {
            "status": "no_recommendations",
            "selected": [],
            "excluded": [],
            "missing_cost_inputs": [],
            "budget_inr": budget_inr,
            "total_cost_inr": 0.0 if budget_inr is not None else None,
            "deduplicated_beneficiary_count": 0,
            "method": "Exact mutually-exclusive 0/1 knapsack with Pareto-frontier pruning",
            "limitations": ["The selected recommendation run contains no interventions."],
        }

    for item in items:
        cost_status = str(item.get("cost_status") or "insufficient_data")
        cost = item.get("indicative_cost_inr")
        cost_source = str(item.get("cost_source") or "").strip()
        if (
            cost_status in {"estimated", "user_configured"}
            and isinstance(cost, (int, float))
            and math.isfinite(float(cost))
            and float(cost) >= 0
            and cost_source
        ):
            costed.append(
                {
                    **item,
                    "_cost": float(cost),
                    "_cost_status": cost_status,
                    "_cost_source": cost_source,
                }
            )
        else:
            missing_cost.append(
                {
                    "recommendation_id": item.get("recommendation_id"),
                    "intervention_title": item.get("intervention_title"),
                    "village_id": item.get("village_id"),
                    "facility_category_code": item.get("facility_category_code"),
                    "cost_status": cost_status,
                    "cost_source": cost_source or None,
                    "missing_inputs": [
                        "configured unit cost norm with an accepted epistemic status",
                        "quantifiable unit basis",
                        "source provenance",
                    ],
                    "reason": "The intervention cost is unknown or lacks accepted provenance.",
                }
            )

    if budget_inr is None:
        return {
            "status": "budget_required",
            "selected": [],
            "excluded": [
                {
                    "recommendation_id": item.get("recommendation_id"),
                    "reason": "No budget was supplied for optimization.",
                }
                for item in items
            ],
            "missing_cost_inputs": missing_cost,
            "budget_inr": None,
            "total_cost_inr": None,
            "deduplicated_beneficiary_count": None,
            "method": "Exact mutually-exclusive 0/1 knapsack with Pareto-frontier pruning",
            "limitations": ["Enter a budget ceiling to calculate a cost-constrained portfolio."],
        }

    if not costed:
        return {
            "status": "insufficient_cost_data",
            "selected": [],
            "excluded": [
                {
                    "recommendation_id": item.get("recommendation_id"),
                    "reason": "Cost evidence is incomplete or does not carry accepted provenance.",
                }
                for item in items
            ],
            "missing_cost_inputs": missing_cost,
            "budget_inr": float(budget_inr),
            "total_cost_inr": None,
            "deduplicated_beneficiary_count": None,
            "method": "Exact mutually-exclusive 0/1 knapsack with Pareto-frontier pruning",
            "limitations": [
                "No intervention can be selected until configured costs with source provenance "
                "exist.",
                "Beneficiary estimates remain modeled and are not guaranteed.",
            ],
        }

    if not math.isfinite(float(budget_inr)) or float(budget_inr) > MAX_BUDGET_INR:
        return {
            "status": "budget_limit_exceeded",
            "selected": [],
            "excluded": [
                {
                    "recommendation_id": item.get("recommendation_id"),
                    "reason": "Budget exceeds the supported safe calculation range.",
                }
                for item in items
            ],
            "missing_cost_inputs": missing_cost,
            "budget_inr": float(budget_inr),
            "total_cost_inr": None,
            "deduplicated_beneficiary_count": None,
            "method": "Exact mutually-exclusive 0/1 knapsack with Pareto-frontier pruning",
            "limitations": ["Current in-process planning is capped at INR 1,000 crore."],
        }

    budget_paise = max(0, _rupees_to_paise(float(budget_inr), rounding=ROUND_FLOOR))
    groups: dict[str, list[tuple[int, dict[str, object]]]] = {}
    for index, item in enumerate(costed):
        group = str(item.get("mutual_exclusion_group_key") or item.get("recommendation_id"))
        groups.setdefault(group, []).append((index, item))

    # Each group is one decision: choose no alternative or exactly one candidate.
    states: dict[int, tuple[float, int]] = {0: (0.0, 0)}
    for alternatives in groups.values():
        next_states = states.copy()
        for index, item in alternatives:
            cost_paise = max(0, _rupees_to_paise(float(item["_cost"]), rounding=ROUND_CEILING))
            if cost_paise > budget_paise:
                continue
            priority = float(item.get("priority_score") or 0.0)
            beneficiaries = item.get("expected_beneficiaries")
            value = priority * 100.0
            if isinstance(beneficiaries, (int, float)) and math.isfinite(float(beneficiaries)):
                value += float(beneficiaries) * 0.01
            for used, (previous_value, previous_mask) in states.items():
                new_cost = used + cost_paise
                if new_cost > budget_paise:
                    continue
                candidate_value = previous_value + value
                existing = next_states.get(new_cost)
                if existing is None or candidate_value > existing[0]:
                    next_states[new_cost] = (
                        candidate_value,
                        previous_mask | (1 << index),
                    )
                    if len(next_states) > MAX_PARETO_STATES * 2:
                        return _limited_result(
                            items=items,
                            missing_cost=missing_cost,
                            budget_inr=float(budget_inr),
                        )

        best_value = float("-inf")
        states = {}
        for cost in sorted(next_states):
            value, selection = next_states[cost]
            if value > best_value:
                states[cost] = (value, selection)
                best_value = value
        if len(states) > MAX_PARETO_STATES:
            return _limited_result(
                items=items,
                missing_cost=missing_cost,
                budget_inr=float(budget_inr),
            )

    _, (_, best_mask) = max(states.items(), key=lambda state: (state[1][0], -state[0]))
    selected = [item for index, item in enumerate(costed) if best_mask & (1 << index)]
    selected_cost = sum(float(item["_cost"]) for item in selected)
    selected_ids = {str(item.get("recommendation_id")) for item in selected}
    selected_groups = {
        str(item.get("mutual_exclusion_group_key") or item.get("recommendation_id"))
        for item in selected
    }
    excluded = [
        {
            "recommendation_id": item.get("recommendation_id"),
            "reason": (
                "Mutually exclusive alternative to a selected intervention."
                if str(item.get("mutual_exclusion_group_key") or item.get("recommendation_id"))
                in selected_groups
                else "Not selected within the user-defined budget."
            ),
        }
        for item in costed
        if str(item.get("recommendation_id")) not in selected_ids
    ]
    excluded.extend(
        {
            "recommendation_id": item.get("recommendation_id"),
            "reason": "Cost evidence is incomplete or does not carry accepted provenance.",
        }
        for item in missing_cost
    )

    beneficiary_ids = {str(item.get("village_id")) for item in selected if item.get("village_id")}

    return {
        "status": (
            "partially_calculated"
            if missing_cost or any(item["_cost_status"] == "estimated" for item in costed)
            else "calculated"
        ),
        "selected": [
            {
                "recommendation_id": item.get("recommendation_id"),
                "intervention_title": item.get("intervention_title"),
                "village_id": item.get("village_id"),
                "facility_category_code": item.get("facility_category_code"),
                "cost_inr": item["_cost"],
                "cost_status": item["_cost_status"],
                "cost_source": item["_cost_source"],
                "priority_score": item.get("priority_score"),
                "expected_beneficiaries": item.get("expected_beneficiaries"),
            }
            for item in selected
        ],
        "excluded": excluded,
        "missing_cost_inputs": missing_cost,
        "budget_inr": float(budget_inr),
        "total_cost_inr": selected_cost,
        "remaining_budget_inr": max(0.0, float(budget_inr) - selected_cost),
        "deduplicated_beneficiary_count": len(beneficiary_ids),
        "beneficiary_estimate_status": (
            "deduplicated_village_count" if beneficiary_ids else "insufficient_data"
        ),
        "method": "Exact mutually-exclusive 0/1 knapsack with Pareto-frontier pruning",
        "limitations": [
            "Configured costs may be user estimates, not official tender or sanctioned DPR values.",
            "Beneficiary totals are modeled and not guaranteed.",
            "Dependencies beyond mutual-exclusion groups are not yet encoded.",
        ],
    }


def optimize_constrained_portfolio(
    *,
    interventions: Iterable[dict[str, object]],
    budget_inr: float | None,
    sector_min_inr: dict[str, float] | None = None,
    sector_max_inr: dict[str, float] | None = None,
    max_village_budget_share_pct: float | None = None,
) -> dict[str, object]:
    """Choose a deterministic feasible portfolio under explicit allocation constraints."""
    if budget_inr is not None and (not math.isfinite(float(budget_inr)) or float(budget_inr) < 0):
        raise ValueError("budget_inr must be a finite, non-negative number")

    minimums = sector_min_inr or {}
    maximums = sector_max_inr or {}
    if any(not key.strip() for key in (*minimums.keys(), *maximums.keys())):
        raise ValueError("sector constraint keys must be non-empty category codes")
    for label, constraints in (("minimum", minimums), ("maximum", maximums)):
        if any(
            not math.isfinite(float(value)) or float(value) < 0 for value in constraints.values()
        ):
            raise ValueError(f"sector {label} allocations must be finite and non-negative")
    for sector, minimum in minimums.items():
        maximum = maximums.get(sector)
        if maximum is not None and float(minimum) > float(maximum):
            raise ValueError(f"minimum allocation exceeds maximum for sector {sector}")
    if max_village_budget_share_pct is not None and (
        not math.isfinite(float(max_village_budget_share_pct))
        or not 0 < float(max_village_budget_share_pct) <= 100
    ):
        raise ValueError("max_village_budget_share_pct must be greater than 0 and at most 100")

    items = [dict(item) for item in interventions]
    costed: list[dict[str, object]] = []
    missing_cost: list[dict[str, object]] = []

    if not items:
        return {
            "status": "no_recommendations",
            "selected": [],
            "excluded": [],
            "missing_cost_inputs": [],
            "budget_inr": budget_inr,
            "total_cost_inr": 0.0 if budget_inr is not None else None,
            "deduplicated_beneficiary_count": 0,
            "method": "Deterministic constrained priority-to-cost selection",
            "limitations": ["The selected recommendation run contains no interventions."],
        }

    for item in items:
        cost_status = str(item.get("cost_status") or "insufficient_data")
        cost = item.get("indicative_cost_inr")
        cost_source = str(item.get("cost_source") or "").strip()
        if (
            cost_status in {"estimated", "user_configured"}
            and isinstance(cost, (int, float))
            and math.isfinite(float(cost))
            and float(cost) >= 0
            and cost_source
        ):
            costed.append({**item, "_cost": float(cost), "_cost_status": cost_status})
        else:
            missing_cost.append(
                {
                    "recommendation_id": item.get("recommendation_id"),
                    "intervention_title": item.get("intervention_title"),
                    "village_id": item.get("village_id"),
                    "facility_category_code": item.get("facility_category_code"),
                    "cost_status": cost_status,
                    "cost_source": cost_source or None,
                    "missing_inputs": [
                        "configured unit cost norm with an accepted epistemic status",
                        "quantifiable unit basis",
                        "source provenance",
                    ],
                    "reason": "The intervention cost is unknown or lacks accepted provenance.",
                }
            )

    if budget_inr is None:
        return {
            "status": "budget_required",
            "selected": [],
            "excluded": [
                {
                    "recommendation_id": item.get("recommendation_id"),
                    "reason": "No budget was supplied for optimization.",
                }
                for item in items
            ],
            "missing_cost_inputs": missing_cost,
            "budget_inr": None,
            "total_cost_inr": None,
            "deduplicated_beneficiary_count": None,
            "method": "Deterministic constrained priority-to-cost selection",
            "limitations": ["Enter a budget ceiling to calculate a cost-constrained portfolio."],
        }

    budget = float(budget_inr)
    if budget > MAX_BUDGET_INR:
        return {
            "status": "budget_limit_exceeded",
            "selected": [],
            "excluded": [
                {
                    "recommendation_id": item.get("recommendation_id"),
                    "reason": "Budget exceeds the supported safe calculation range.",
                }
                for item in items
            ],
            "missing_cost_inputs": missing_cost,
            "budget_inr": budget,
            "total_cost_inr": None,
            "deduplicated_beneficiary_count": None,
            "method": "Deterministic constrained priority-to-cost selection",
            "limitations": ["Current in-process planning is capped at INR 1,000 crore."],
        }

    if sum(float(value) for value in minimums.values()) > budget:
        return {
            "status": "infeasible_constraints",
            "selected": [],
            "excluded": [
                {
                    "recommendation_id": item.get("recommendation_id"),
                    "reason": "Combined sector minimums exceed the total budget ceiling.",
                }
                for item in items
            ],
            "missing_cost_inputs": missing_cost,
            "budget_inr": budget,
            "total_cost_inr": None,
            "deduplicated_beneficiary_count": None,
            "sector_allocations_inr": {},
            "method": "Deterministic constrained priority-to-cost selection",
            "limitations": [
                "Combined sector minimums exceed the supplied total budget ceiling."
            ],
        }

    if not costed and not any(float(value) > 0 for value in minimums.values()):
        return {
            "status": "insufficient_cost_data",
            "selected": [],
            "excluded": [
                {
                    "recommendation_id": item.get("recommendation_id"),
                    "reason": "Cost evidence is incomplete or does not carry accepted provenance.",
                }
                for item in items
            ],
            "missing_cost_inputs": missing_cost,
            "budget_inr": budget,
            "total_cost_inr": None,
            "deduplicated_beneficiary_count": None,
            "sector_allocations_inr": {},
            "method": "Deterministic constrained priority-to-cost selection",
            "limitations": [
                "No intervention can be selected until configured costs with source provenance "
                "exist.",
                "Beneficiary estimates remain modeled and are not guaranteed.",
            ],
        }
    budget_paise = _rupees_to_paise(budget, rounding=ROUND_FLOOR)
    village_cap = (
        _rupees_to_paise(
            budget * float(max_village_budget_share_pct) / 100,
            rounding=ROUND_FLOOR,
        )
        if max_village_budget_share_pct is not None
        else budget_paise
    )
    sector_spend: dict[str, int] = {}
    village_spend: dict[str, int] = {}
    chosen: list[dict[str, object]] = []
    used_groups: set[str] = set()
    used_ids: set[str] = set()

    def item_cost(item: dict[str, object]) -> int:
        return max(0, _rupees_to_paise(float(item["_cost"]), rounding=ROUND_CEILING))

    def group_key(item: dict[str, object]) -> str:
        return str(item.get("mutual_exclusion_group_key") or item.get("recommendation_id"))

    def sector_key(item: dict[str, object]) -> str:
        return str(item.get("facility_category_code") or "unknown")

    def can_add(item: dict[str, object], *, enforce_minimums: bool = True) -> bool:
        identifier = str(item.get("recommendation_id"))
        group = group_key(item)
        sector = sector_key(item)
        village = str(item.get("village_id") or "")
        cost = item_cost(item)
        if identifier in used_ids or group in used_groups:
            return False
        if sum(item_cost(existing) for existing in chosen) + cost > budget_paise:
            return False
        sector_cap = maximums.get(sector)
        if sector_cap is not None and sector_spend.get(sector, 0) + cost > _rupees_to_paise(
            float(sector_cap), rounding=ROUND_FLOOR
        ):
            return False
        if village and village_spend.get(village, 0) + cost > village_cap:
            return False
        if max_village_budget_share_pct is not None and not village:
            return False
        if enforce_minimums:
            for other_sector, target in minimums.items():
                if other_sector != sector and sector_spend.get(other_sector, 0) < _rupees_to_paise(
                    float(target), rounding=ROUND_CEILING
                ):
                    return False
        return True

    def add(item: dict[str, object]) -> None:
        chosen.append(item)
        identifier = str(item.get("recommendation_id"))
        used_ids.add(identifier)
        used_groups.add(group_key(item))
        sector = sector_key(item)
        village = str(item.get("village_id") or "")
        cost = item_cost(item)
        sector_spend[sector] = sector_spend.get(sector, 0) + cost
        if village:
            village_spend[village] = village_spend.get(village, 0) + cost

    def value_per_cost(item: dict[str, object]) -> tuple[float, float, int, str]:
        priority = float(item.get("priority_score") or 0.0)
        beneficiaries = item.get("expected_beneficiaries")
        value = priority * 100.0
        if isinstance(beneficiaries, (int, float)) and math.isfinite(float(beneficiaries)):
            value += float(beneficiaries) * 0.01
        cost = item_cost(item)
        ratio = value / cost if cost else float("inf")
        return (-ratio, -priority, cost, str(item.get("recommendation_id") or ""))

    ordered = sorted(costed, key=value_per_cost)
    for sector, target in sorted(minimums.items()):
        target_paise = _rupees_to_paise(float(target), rounding=ROUND_CEILING)
        while sector_spend.get(sector, 0) < target_paise:
            candidate = next(
                (
                    item
                    for item in ordered
                    if sector_key(item) == sector and can_add(item, enforce_minimums=False)
                ),
                None,
            )
            if candidate is None:
                return {
                    "status": "infeasible_constraints",
                    "selected": [],
                    "excluded": [
                        {
                            "recommendation_id": item.get("recommendation_id"),
                            "reason": (
                                "No feasible costed portfolio satisfies the allocation constraints."
                            ),
                        }
                        for item in items
                    ],
                    "missing_cost_inputs": missing_cost,
                    "budget_inr": budget,
                    "total_cost_inr": None,
                    "deduplicated_beneficiary_count": None,
                    "sector_allocations_inr": {
                        key: value / 100 for key, value in sector_spend.items()
                    },
                    "method": "Deterministic constrained priority-to-cost selection",
                    "limitations": [
                        (
                            f"Sector minimum for {sector} could not be met with the "
                            "supplied costed alternatives and caps."
                        )
                    ],
                }
            add(candidate)

    for item in ordered:
        if can_add(item):
            add(item)

    selected_ids = {str(item.get("recommendation_id")) for item in chosen}
    selected_groups = {group_key(item) for item in chosen}
    beneficiaries = {str(item.get("village_id")) for item in chosen if item.get("village_id")}
    total_cost = sum(float(item["_cost"]) for item in chosen)
    excluded = [
        {
            "recommendation_id": item.get("recommendation_id"),
            "reason": (
                "Mutually exclusive alternative to a selected intervention."
                if group_key(item) in selected_groups
                else "Excluded by the budget or explicit sector/equity constraints."
            ),
        }
        for item in costed
        if str(item.get("recommendation_id")) not in selected_ids
    ]
    excluded.extend(
        {
            "recommendation_id": item.get("recommendation_id"),
            "reason": "Cost evidence is incomplete or does not carry accepted provenance.",
        }
        for item in missing_cost
    )
    return {
        "status": (
            "partially_calculated"
            if missing_cost or any(item["_cost_status"] == "estimated" for item in chosen)
            else "calculated"
        ),
        "selected": [
            {key: value for key, value in item.items() if not key.startswith("_")}
            | {
                "cost_inr": float(item["_cost"]),
                "cost_status": item["_cost_status"],
            }
            for item in chosen
        ],
        "excluded": excluded,
        "missing_cost_inputs": missing_cost,
        "budget_inr": budget,
        "total_cost_inr": total_cost,
        "remaining_budget_inr": max(0.0, budget - total_cost),
        "deduplicated_beneficiary_count": len(beneficiaries),
        "beneficiary_estimate_status": (
            "deduplicated_village_count" if beneficiaries else "insufficient_data"
        ),
        "sector_allocations_inr": {key: value / 100 for key, value in sector_spend.items()},
        "village_budget_cap_inr": village_cap / 100,
        "method": "Deterministic constrained priority-to-cost selection",
        "limitations": [
            (
                "When allocation constraints are supplied, a deterministic greedy heuristic "
                "is used; it does not claim a globally optimal constrained solution."
            ),
            (
                "Village concentration caps are a geographic-spread control, not a "
                "vulnerability classification."
            ),
            "Configured costs may be user estimates, not official tender or sanctioned DPR values.",
            "Beneficiary totals are modeled and deduplicated by village.",
        ],
    }


def schedule_portfolio(
    *,
    selected: list[dict[str, object]],
    annual_budgets: dict[int, float],
    duration_inputs: dict[str, dict[str, object]],
    dependencies: list[dict[str, str]],
) -> dict[str, object]:
    """Schedule selected work using only planner-supplied duration/dependency inputs."""
    selected_by_id = {str(item.get("recommendation_id")): item for item in selected}
    unknown_duration_ids = set(duration_inputs) - set(selected_by_id)
    if unknown_duration_ids:
        raise ValueError("duration inputs must reference selected recommendations")

    dependency_map: dict[str, set[str]] = {identifier: set() for identifier in selected_by_id}
    for edge in dependencies:
        item_id = edge["recommendation_id"]
        depends_on_id = edge["depends_on_recommendation_id"]
        if item_id not in selected_by_id or depends_on_id not in selected_by_id:
            raise ValueError("dependencies must reference selected recommendations")
        if item_id == depends_on_id:
            raise ValueError("an intervention cannot depend on itself")
        dependency_map[item_id].add(depends_on_id)

    order: list[str] = []
    remaining = set(selected_by_id)
    while remaining:
        ready = sorted(
            (
                identifier
                for identifier in remaining
                if not (dependency_map[identifier] & remaining)
            ),
            key=lambda idx: (-float(selected_by_id[idx].get("priority_score") or 0.0), idx),
        )
        if not ready:
            raise ValueError("intervention dependencies contain a cycle")
        chosen_id = ready[0]
        order.append(chosen_id)
        remaining.remove(chosen_id)

    if not annual_budgets:
        return {
            "status": "not_scheduled",
            "scheduled": [],
            "unscheduled": [],
            "conflicts": [],
            "yearly_allocations": [],
            "total_scheduled_cost_inr": 0.0,
            "total_expected_beneficiaries": 0,
            "limitations": ["No annual budget envelope was supplied."],
        }
    if any(year < 2000 or year > 2200 for year in annual_budgets):
        raise ValueError("annual budget years must be between 2000 and 2200")
    if any(
        not math.isfinite(float(value)) or float(value) < 0 for value in annual_budgets.values()
    ):
        raise ValueError("annual budgets must be finite and non-negative")

    initial_paise = {
        int(year): _rupees_to_paise(float(value), rounding=ROUND_FLOOR)
        for year, value in annual_budgets.items()
    }
    balances = dict(initial_paise)
    start_year_by_id: dict[str, int] = {}
    scheduled: list[dict[str, object]] = []
    unscheduled: list[dict[str, object]] = []
    conflicts: list[dict[str, object]] = []
    for identifier in order:
        item = selected_by_id[identifier]
        duration = duration_inputs.get(identifier)
        months = duration.get("months") if duration else None
        source = str(duration.get("source") or "").strip() if duration else ""
        if not isinstance(months, int) or months <= 0 or not source:
            reason = "A positive duration and source are required; no duration is inferred."
            unscheduled.append({"recommendation_id": identifier, "reason": reason})
            conflicts.append(
                {
                    "conflict_type": "missing_duration",
                    "recommendation_id": identifier,
                    "related_recommendation_ids": [],
                    "message": reason,
                }
            )
            continue
        failed_parents = sorted(
            parent for parent in dependency_map[identifier] if parent not in start_year_by_id
        )
        if failed_parents:
            reason = "A dependency is not schedulable."
            unscheduled.append({"recommendation_id": identifier, "reason": reason})
            conflicts.append(
                {
                    "conflict_type": "unresolvable_dependency",
                    "recommendation_id": identifier,
                    "related_recommendation_ids": failed_parents,
                    "message": reason,
                }
            )
            continue

        earliest = min(balances)
        if dependency_map[identifier]:
            earliest = max(
                start_year_by_id[parent] + math.ceil(int(duration_inputs[parent]["months"]) / 12)
                for parent in dependency_map[identifier]
            )
        cost = item.get("cost_inr")
        cost_status = str(item.get("cost_status") or "")
        cost_source = str(item.get("cost_source") or "").strip()
        if (
            not isinstance(cost, (int, float))
            or not math.isfinite(float(cost))
            or float(cost) < 0
            or cost_status not in {"estimated", "user_configured"}
            or not cost_source
        ):
            reason = (
                "A source-backed known cost with accepted status is required for "
                "annual budget scheduling."
            )
            unscheduled.append({"recommendation_id": identifier, "reason": reason})
            conflicts.append(
                {
                    "conflict_type": "missing_cost_provenance",
                    "recommendation_id": identifier,
                    "related_recommendation_ids": [],
                    "message": reason,
                }
            )
            continue
        year = next(
            (
                candidate_year
                for candidate_year in sorted(balances)
                if candidate_year >= earliest
                and balances[candidate_year]
                >= _rupees_to_paise(float(cost), rounding=ROUND_CEILING)
            ),
            None,
        )
        if year is None:
            reason = "No supplied fiscal year has sufficient unallocated budget."
            unscheduled.append({"recommendation_id": identifier, "reason": reason})
            conflicts.append(
                {
                    "conflict_type": "insufficient_annual_budget",
                    "recommendation_id": identifier,
                    "related_recommendation_ids": sorted(dependency_map[identifier]),
                    "message": (
                        f"{reason} (Earliest eligible year: {earliest}; "
                        f"required INR {float(cost):,.0f})."
                    ),
                }
            )
            continue
        start_month = 1
        end_total_month = year * 12 + (start_month - 1) + months - 1
        end_year = end_total_month // 12
        end_month = (end_total_month % 12) + 1
        balances[year] -= _rupees_to_paise(float(cost), rounding=ROUND_CEILING)
        start_year_by_id[identifier] = year
        scheduled.append(
            {
                **item,
                "start_year": year,
                "start_month": start_month,
                "end_year": end_year,
                "end_month": end_month,
                "start_period": f"FY{year}-M{start_month:02d}",
                "end_period": f"FY{end_year}-M{end_month:02d}",
                "duration_months": months,
                "duration_source": source,
                "depends_on_recommendation_ids": sorted(dependency_map[identifier]),
                "budgeted_cost_in_start_year_inr": float(cost),
                "cost_status": cost_status,
                "cost_source": cost_source,
            }
        )

    yearly_allocations: list[dict[str, object]] = []
    for yr in sorted(initial_paise):
        yr_items = [entry for entry in scheduled if entry["start_year"] == yr]
        yr_villages = {
            str(entry.get("village_id")) for entry in yr_items if entry.get("village_id")
        }
        yr_beneficiaries = sum(
            int(entry.get("expected_beneficiaries") or 0)
            for entry in yr_items
            if isinstance(entry.get("expected_beneficiaries"), int)
        )
        yearly_allocations.append(
            {
                "year": yr,
                "budget_inr": initial_paise[yr] / 100,
                "allocated_inr": (initial_paise[yr] - balances[yr]) / 100,
                "remaining_inr": balances[yr] / 100,
                "project_count": len(yr_items),
                "beneficiary_villages_count": len(yr_villages),
                "expected_beneficiaries_sum": yr_beneficiaries,
            }
        )

    sched_villages = {
        str(entry.get("village_id")) for entry in scheduled if entry.get("village_id")
    }
    return {
        "status": "scheduled" if not unscheduled else "partially_scheduled",
        "scheduled": scheduled,
        "unscheduled": unscheduled,
        "conflicts": conflicts,
        "yearly_allocations": yearly_allocations,
        "annual_remaining_budget_inr": {year: value / 100 for year, value in balances.items()},
        "total_scheduled_cost_inr": sum(
            float(entry["budgeted_cost_in_start_year_inr"]) for entry in scheduled
        ),
        "total_expected_beneficiaries": len(sched_villages),
        "limitations": [
            "Durations and dependencies are planner-supplied assumptions with recorded sources.",
            (
                "Each intervention's full cost is charged to its start year; cost phasing "
                "within duration is not modeled."
            ),
            (
                "Dependencies are conservatively scheduled in a later fiscal year after "
                "their predecessor completes."
            ),
        ],
    }


def preview_roadmap_schedule(
    *,
    selected: list[dict[str, object]],
    annual_budgets: dict[int, float],
    duration_inputs: dict[str, dict[str, object]],
    dependencies: list[dict[str, str]],
) -> dict[str, object]:
    """Non-raising roadmap preview returning explicit dependency/cycle conflicts cleanly."""
    try:
        return schedule_portfolio(
            selected=selected,
            annual_budgets=annual_budgets,
            duration_inputs=duration_inputs,
            dependencies=dependencies,
        )
    except ValueError as exc:
        msg = str(exc)
        conflict_type = (
            "dependency_cycle"
            if "cycle" in msg
            else ("self_dependency" if "itself" in msg else "invalid_schedule_input")
        )
        return {
            "status": "infeasible_schedule",
            "scheduled": [],
            "unscheduled": [
                {"recommendation_id": str(item.get("recommendation_id")), "reason": msg}
                for item in selected
            ],
            "conflicts": [
                {
                    "conflict_type": conflict_type,
                    "recommendation_id": None,
                    "related_recommendation_ids": [],
                    "message": msg,
                }
            ],
            "yearly_allocations": [
                {
                    "year": yr,
                    "budget_inr": float(val),
                    "allocated_inr": 0.0,
                    "remaining_inr": float(val),
                    "project_count": 0,
                    "beneficiary_villages_count": 0,
                    "expected_beneficiaries_sum": 0,
                }
                for yr, val in sorted(annual_budgets.items())
            ],
            "annual_remaining_budget_inr": {
                int(year): float(value) for year, value in annual_budgets.items()
            },
            "total_scheduled_cost_inr": 0.0,
            "total_expected_beneficiaries": 0,
            "limitations": [msg],
        }
