"""Pure deterministic Phase 8 cost estimation engine with strict non-fabrication guards."""

from typing import Any

COST_COMPONENTS = ("construction", "expansion", "rehabilitation", "equipment", "operational")

DEFAULT_COMPONENT_RATIOS_BY_INTERVENTION: dict[str, dict[str, float]] = {
    "new_construction": {
        "construction": 0.70,
        "expansion": 0.0,
        "rehabilitation": 0.0,
        "equipment": 0.20,
        "operational": 0.10,
    },
    "facility_expansion": {
        "construction": 0.15,
        "expansion": 0.60,
        "rehabilitation": 0.0,
        "equipment": 0.15,
        "operational": 0.10,
    },
    "facility_rehabilitation": {
        "construction": 0.0,
        "expansion": 0.0,
        "rehabilitation": 0.70,
        "equipment": 0.20,
        "operational": 0.10,
    },
    "operational_restoration": {
        "construction": 0.0,
        "expansion": 0.0,
        "rehabilitation": 0.25,
        "equipment": 0.25,
        "operational": 0.50,
    },
    "capacity_enhancement": {
        "construction": 0.0,
        "expansion": 0.15,
        "rehabilitation": 0.10,
        "equipment": 0.55,
        "operational": 0.20,
    },
    "coverage_improvement": {
        "construction": 0.10,
        "expansion": 0.20,
        "rehabilitation": 0.0,
        "equipment": 0.35,
        "operational": 0.35,
    },
    "accessibility_improvement": {
        "construction": 0.55,
        "expansion": 0.0,
        "rehabilitation": 0.25,
        "equipment": 0.10,
        "operational": 0.10,
    },
    "other_intervention": {
        "construction": 0.0,
        "expansion": 0.0,
        "rehabilitation": 0.0,
        "equipment": 0.20,
        "operational": 0.80,
    },
}


def _lookup_cost_norm(
    facility_category_code: str,
    intervention_category: str,
    base_norms: dict[str, Any],
    override_norms: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Resolve explicit unit cost norm from override or methodology catalog."""
    sources = [override_norms or {}, base_norms or {}]
    composite_key = f"{facility_category_code}:{intervention_category}"
    for src in sources:
        if isinstance(src.get(composite_key), dict):
            return dict(src[composite_key])
        cat_block = src.get(facility_category_code)
        if isinstance(cat_block, dict):
            if isinstance(cat_block.get(intervention_category), dict):
                return dict(cat_block[intervention_category])
            if "unit_cost_inr" in cat_block:
                return dict(cat_block)
    return None


def estimate_intervention_cost(
    *,
    facility_category_code: str,
    intervention_category: str,
    target_capacity_delta: float | None,
    expected_beneficiaries: int | None,
    methodology_cost_norms: dict[str, Any],
    override_cost_norms: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Estimate indicative INR cost strictly when verified/configured norms & quantities exist.

    Never fabricates unit prices: returns cost_status='insufficient_data' and total=None
    whenever unit cost norms, provenance metadata, or required scaling quantities are missing.
    """
    empty_components = {comp: None for comp in COST_COMPONENTS}

    if intervention_category == "other_intervention":
        return {
            "cost_status": "insufficient_data",
            "indicative_cost_inr": None,
            "cost_breakdown": {
                "status": "insufficient_data",
                "components": empty_components,
                "missing_cost_inputs": [
                    "No capital intervention required or awaiting field verification survey"
                ],
                "unit_basis": None,
                "unit_cost_inr": None,
                "quantity": None,
                "source": None,
                "reference_date": None,
                "epistemic_classification": "insufficient_data",
                "assumptions": [
                    "Survey/audit-only or no-intervention row; no procurement cost applied."
                ],
                "disclaimer": "Indicative planning estimate only — not a sanctioned DPR.",
            },
        }

    norm = _lookup_cost_norm(
        facility_category_code,
        intervention_category,
        methodology_cost_norms,
        override_cost_norms,
    )
    if norm is None:
        return {
            "cost_status": "insufficient_data",
            "indicative_cost_inr": None,
            "cost_breakdown": {
                "status": "insufficient_data",
                "components": empty_components,
                "missing_cost_inputs": [
                    f"verified_unit_cost_norm_for_{facility_category_code}_{intervention_category}"
                ],
                "unit_basis": None,
                "unit_cost_inr": None,
                "quantity": None,
                "source": None,
                "reference_date": None,
                "epistemic_classification": "insufficient_data",
                "assumptions": [
                    "No verified SOR/PWD or user-configured unit cost norm found; "
                    "GramLens refuses to invent synthetic cost figures."
                ],
                "disclaimer": "Indicative planning estimate only — not a sanctioned DPR.",
            },
        }

    unit_cost = norm.get("unit_cost_inr")
    unit_basis = str(norm.get("unit_basis") or "lump_sum_facility").strip()
    source = str(norm.get("source") or "").strip()
    reference_date = str(norm.get("reference_date") or "").strip()

    missing_inputs: list[str] = []
    if not isinstance(unit_cost, (int, float)) or float(unit_cost) <= 0:
        missing_inputs.append("positive_unit_cost_inr")
    if not source:
        missing_inputs.append("cost_norm_source_provenance")

    quantity: float | None = None
    if unit_basis == "lump_sum_facility":
        quantity = 1.0
    elif unit_basis == "per_capacity_unit":
        if target_capacity_delta is None or float(target_capacity_delta) <= 0:
            missing_inputs.append("target_capacity_delta_quantity")
        else:
            quantity = float(target_capacity_delta)
    elif unit_basis == "per_beneficiary":
        if expected_beneficiaries is None or int(expected_beneficiaries) <= 0:
            missing_inputs.append("expected_beneficiaries_quantity")
        else:
            quantity = float(expected_beneficiaries)
    else:
        missing_inputs.append(f"supported_unit_basis:{unit_basis}")

    if missing_inputs or quantity is None:
        return {
            "cost_status": "insufficient_data",
            "indicative_cost_inr": None,
            "cost_breakdown": {
                "status": "insufficient_data",
                "components": empty_components,
                "missing_cost_inputs": missing_inputs,
                "unit_basis": unit_basis,
                "unit_cost_inr": float(unit_cost) if isinstance(unit_cost, (int, float)) else None,
                "quantity": quantity,
                "source": source or None,
                "reference_date": reference_date or None,
                "epistemic_classification": "insufficient_data",
                "assumptions": [
                    "Incomplete cost norm specification or missing scaling denominator."
                ],
                "disclaimer": "Indicative planning estimate only — not a sanctioned DPR.",
            },
        }

    total_cost = round(float(unit_cost) * quantity, 2)
    raw_ratios = norm.get("component_ratios") or DEFAULT_COMPONENT_RATIOS_BY_INTERVENTION.get(
        intervention_category,
        DEFAULT_COMPONENT_RATIOS_BY_INTERVENTION["other_intervention"],
    )
    ratio_sum = sum(float(raw_ratios.get(c, 0.0) or 0.0) for c in COST_COMPONENTS)
    if ratio_sum <= 0:
        raw_ratios = DEFAULT_COMPONENT_RATIOS_BY_INTERVENTION["other_intervention"]
        ratio_sum = 1.0

    components: dict[str, float] = {}
    for comp in COST_COMPONENTS:
        share = float(raw_ratios.get(comp, 0.0) or 0.0) / ratio_sum
        components[comp] = round(total_cost * share, 2)

    cost_status = str(norm.get("epistemic_classification") or "user_configured")
    if cost_status not in ("estimated", "user_configured"):
        cost_status = "user_configured"

    return {
        "cost_status": cost_status,
        "indicative_cost_inr": total_cost,
        "cost_breakdown": {
            "status": cost_status,
            "components": components,
            "missing_cost_inputs": [],
            "unit_basis": unit_basis,
            "unit_label": norm.get("unit_label") or unit_basis,
            "unit_cost_inr": float(unit_cost),
            "quantity": round(quantity, 2),
            "source": source,
            "reference_date": reference_date or "unspecified",
            "epistemic_classification": cost_status,
        "assumptions": list(norm.get("assumptions") or [])
        + [
            "Component split derived from "
            + (
                "configured ratios."
                if norm.get("component_ratios")
                else "GramLens standard intervention allocation."
            ),
        ],
            "disclaimer": "Indicative planning estimate only — subject to field engineering DPR.",
        },
    }
