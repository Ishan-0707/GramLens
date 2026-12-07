"""Authoritative 10-domain Phase 4 infrastructure taxonomy seed definitions.

Covers Education, Healthcare, Drinking Water, Sanitation & Waste Management,
Electricity & Energy, Roads & Transport, Markets & Commerce, Banking & Financial Services,
Agriculture & Rural Economy, and Other Public Infrastructure with structured schemas
and category-specific capacity metric definitions.
"""

from typing import Any

TAXONOMY_SEED: list[dict[str, Any]] = [
    {
        "code": "education",
        "name": "Education",
        "description": (
            "Public, aided, and community schools, early childhood centres, "
            "and vocational institutions."
        ),
        "icon_key": "graduation-cap",
        "display_order": 1,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "udise_code": {"type": "string", "maxLength": 32},
                "management_type": {
                    "type": "string",
                    "enum": ["government", "aided", "private", "community", "unknown"],
                },
                "medium_of_instruction": {"type": "string", "maxLength": 64},
                "has_drinking_water": {"type": "boolean"},
                "has_functional_toilets": {"type": "boolean"},
                "has_electricity": {"type": "boolean"},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "enrolment_capacity",
                "label": "Enrolment Capacity",
                "unit": "students",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "current_enrolment",
                "label": "Current Enrolment",
                "unit": "students",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "classrooms",
                "label": "Usable Classrooms",
                "unit": "rooms",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "teachers",
                "label": "Posted Teachers",
                "unit": "staff",
                "value_type": "integer",
                "min": 0,
            },
        ],
        "types": [
            ("primary_school", "Primary School"),
            ("upper_primary_school", "Upper-Primary School"),
            ("secondary_school", "Secondary School"),
            ("higher_secondary_school", "Higher-Secondary School"),
            ("college", "College"),
            ("anganwadi_centre", "Anganwadi Centre"),
            ("vocational_training_centre", "Vocational Training Centre"),
            ("other_education", "Other Educational Facility"),
        ],
    },
    {
        "code": "healthcare",
        "name": "Healthcare",
        "description": (
            "Primary, secondary, preventive, diagnostic, and veterinary "
            "healthcare facilities."
        ),
        "icon_key": "heart-pulse",
        "display_order": 2,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "abdm_hfr_id": {"type": "string", "maxLength": 64},
                "emergency_24x7": {"type": "boolean"},
                "has_maternity_unit": {"type": "boolean"},
                "has_cold_chain": {"type": "boolean"},
                "ambulance_stationed": {"type": "boolean"},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "beds",
                "label": "Inpatient / Observation Beds",
                "unit": "beds",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "doctors",
                "label": "Posted Doctors / Medical Officers",
                "unit": "staff",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "healthcare_workers",
                "label": "Nurses / ANMs / Health Workers",
                "unit": "staff",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "daily_patient_capacity",
                "label": "Daily Outpatient Capacity",
                "unit": "patients/day",
                "value_type": "integer",
                "min": 0,
            },
        ],
        "types": [
            ("sub_centre", "Sub-Centre / Health & Wellness Centre"),
            ("primary_health_centre", "Primary Health Centre (PHC)"),
            ("community_health_centre", "Community Health Centre (CHC)"),
            ("hospital", "Hospital"),
            ("clinic", "Clinic"),
            ("dispensary", "Dispensary"),
            ("diagnostic_centre", "Diagnostic Centre"),
            ("veterinary_facility", "Veterinary Facility"),
            ("other_healthcare", "Other Healthcare Facility"),
        ],
    },
    {
        "code": "drinking_water",
        "name": "Drinking Water",
        "description": (
            "Piped water networks, treatment plants, overhead storage tanks, "
            "wells, and hand pumps."
        ),
        "icon_key": "droplets",
        "display_order": 3,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "jjm_scheme_id": {"type": "string", "maxLength": 64},
                "water_source_type": {
                    "type": "string",
                    "enum": [
                        "groundwater",
                        "surface_water",
                        "piped_grid",
                        "rainwater",
                        "mixed",
                        "unknown",
                    ],
                },
                "water_quality_tested": {"type": "boolean"},
                "seasonal_drying_risk": {"type": "boolean"},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "litres_per_day",
                "label": "Daily Supply Volume",
                "unit": "litres/day",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "storage_capacity_litres",
                "label": "Storage Tank Capacity",
                "unit": "litres",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "households_served",
                "label": "Connected / Served Households",
                "unit": "households",
                "value_type": "integer",
                "min": 0,
            },
        ],
        "types": [
            ("public_water_supply", "Public Water Supply Facility"),
            ("water_treatment_plant", "Water Treatment Plant"),
            ("water_storage_tank", "Water Storage Tank / OHT"),
            ("tube_well", "Tube Well"),
            ("borewell", "Borewell"),
            ("public_well", "Public Well"),
            ("hand_pump", "Hand Pump"),
            ("other_drinking_water", "Other Drinking-Water Infrastructure"),
        ],
    },
    {
        "code": "sanitation",
        "name": "Sanitation and Waste Management",
        "description": (
            "Public/community toilets, drainage networks, solid and liquid "
            "waste infrastructure."
        ),
        "icon_key": "recycle",
        "display_order": 4,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "separate_gender_blocks": {"type": "boolean"},
                "accessible_divyang_unit": {"type": "boolean"},
                "water_connection_available": {"type": "boolean"},
                "sludge_disposal_method": {"type": "string", "maxLength": 120},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "usable_units",
                "label": "Usable Units / Seats",
                "unit": "units",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "waste_capacity_kg_day",
                "label": "Processing / Collection Capacity",
                "unit": "kg/day",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "drain_length_m",
                "label": "Drainage Coverage Length",
                "unit": "meters",
                "value_type": "number",
                "min": 0,
            },
        ],
        "types": [
            ("public_toilet", "Public Toilet"),
            ("community_sanitation_facility", "Community Sanitation Facility"),
            ("sewage_treatment_facility", "Sewage / Greywater Treatment Facility"),
            ("drainage_infrastructure", "Drainage Infrastructure"),
            ("solid_waste_collection_point", "Solid Waste Collection Point"),
            ("waste_processing_facility", "Waste Processing / Segregation Facility"),
            ("other_sanitation", "Other Sanitation Infrastructure"),
        ],
    },
    {
        "code": "electricity",
        "name": "Electricity and Energy",
        "description": (
            "Power substations, distribution transformers, public lighting, "
            "and decentralized solar assets."
        ),
        "icon_key": "zap",
        "display_order": 5,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "feeder_code": {"type": "string", "maxLength": 64},
                "energy_source": {
                    "type": "string",
                    "enum": ["grid", "solar", "hybrid", "diesel_backup", "unknown"],
                },
                "three_phase_available": {"type": "boolean"},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "rated_capacity_kva",
                "label": "Rated Transformer / Plant Capacity",
                "unit": "kVA",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "solar_capacity_kw",
                "label": "Solar Generation Capacity",
                "unit": "kW",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "average_supply_hours",
                "label": "Reported Daily Supply",
                "unit": "hours/day",
                "value_type": "number",
                "min": 0,
            },
        ],
        "types": [
            ("electricity_distribution", "Electricity Distribution Infrastructure"),
            ("power_substation", "Power Substation"),
            ("public_lighting", "Public Lighting Infrastructure"),
            ("solar_installation", "Solar Installation / Microgrid"),
            ("other_energy", "Other Energy Infrastructure"),
        ],
    },
    {
        "code": "roads_transport",
        "name": "Roads and Transport",
        "description": (
            "Rural connecting roads, internal streets, bridges, culverts, "
            "bus stops, and terminals."
        ),
        "icon_key": "route",
        "display_order": 6,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "pmgsy_road_code": {"type": "string", "maxLength": 64},
                "surface_type": {
                    "type": "string",
                    "enum": [
                        "pucca_bitumen",
                        "concrete_cc",
                        "gravel_wbm",
                        "earthen_kuchha",
                        "mixed",
                        "unknown",
                    ],
                },
                "all_weather_passable": {"type": "boolean"},
                "monsoon_vulnerable": {"type": "boolean"},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "length_km",
                "label": "Segment Length",
                "unit": "km",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "width_m",
                "label": "Carriageway Width",
                "unit": "meters",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "surface_classification",
                "label": "Surface Classification",
                "unit": "category",
                "value_type": "string",
            },
        ],
        "types": [
            ("village_road", "Village Road"),
            ("internal_road", "Internal Road"),
            ("connecting_road", "Connecting / Link Road"),
            ("bridge", "Bridge"),
            ("culvert", "Culvert"),
            ("public_transport_stop", "Public Transport Stop"),
            ("bus_terminal", "Bus Terminal"),
            ("other_transport", "Other Transport Infrastructure"),
        ],
    },
    {
        "code": "markets",
        "name": "Markets and Commerce",
        "description": (
            "Rural haats, regulated market yards, local shops, warehouses, "
            "and storage units."
        ),
        "icon_key": "store",
        "display_order": 7,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "enam_integrated": {"type": "boolean"},
                "covered_sheds_available": {"type": "boolean"},
                "cold_room_available": {"type": "boolean"},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "stalls",
                "label": "Vendor Stalls / Bays",
                "unit": "stalls",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "storage_capacity_mt",
                "label": "Storage Capacity",
                "unit": "metric tonnes",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "operating_days",
                "label": "Operating Schedule",
                "unit": "days/week",
                "value_type": "string",
            },
        ],
        "types": [
            ("rural_market", "Rural Market / Haat"),
            ("market_yard", "Market Yard / Mandi"),
            ("commercial_centre", "Shops and Commercial Centre"),
            ("commercial_warehouse", "Warehouse"),
            ("storage_facility", "Storage Facility"),
            ("other_commercial", "Other Commercial Infrastructure"),
        ],
    },
    {
        "code": "banking",
        "name": "Banking and Financial Services",
        "description": (
            "Bank branches, ATMs, banking correspondents, cooperative societies, "
            "and financial post offices."
        ),
        "icon_key": "landmark",
        "display_order": 8,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "ifsc_or_branch_code": {"type": "string", "maxLength": 32},
                "internet_connectivity": {"type": "boolean"},
                "dbt_aadhaar_enabled": {"type": "boolean"},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "service_counters",
                "label": "Service Counters / Terminals",
                "unit": "counters",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "operating_hours",
                "label": "Operating Hours",
                "unit": "hours",
                "value_type": "string",
            },
        ],
        "types": [
            ("bank_branch", "Bank Branch"),
            ("atm", "ATM"),
            ("banking_correspondent", "Banking Correspondent (BC Point)"),
            ("cooperative_banking", "Cooperative Banking Facility"),
            ("post_office_financial", "Post Office Offering Financial Services"),
            ("other_financial", "Other Financial-Service Facility"),
        ],
    },
    {
        "code": "agriculture",
        "name": "Agriculture and Rural Economy",
        "description": (
            "Agri-input, fertilizer, seed, equipment, irrigation, cold storage, "
            "processing, and livestock centres."
        ),
        "icon_key": "tractor",
        "display_order": 9,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "pacs_affiliated": {"type": "boolean"},
                "soil_testing_available": {"type": "boolean"},
                "command_crop_focus": {"type": "string", "maxLength": 120},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "storage_capacity_mt",
                "label": "Storage / Cold Capacity",
                "unit": "metric tonnes",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "processing_capacity_kg_hr",
                "label": "Processing Throughput",
                "unit": "kg/hour",
                "value_type": "number",
                "min": 0,
            },
            {
                "key": "command_area_ha",
                "label": "Irrigated / Service Area",
                "unit": "hectares",
                "value_type": "number",
                "min": 0,
            },
        ],
        "types": [
            ("agri_input_centre", "Agricultural Input Centre"),
            ("fertilizer_centre", "Fertilizer Distribution Centre"),
            ("seed_centre", "Seed Centre"),
            ("agri_equipment_centre", "Agricultural Equipment Centre / CHC"),
            ("irrigation_facility", "Irrigation Facility"),
            ("cold_storage", "Cold Storage"),
            ("agri_warehouse", "Warehouse / Godown"),
            ("agri_processing_facility", "Agricultural Processing Facility"),
            ("livestock_service_centre", "Veterinary & Livestock Service Centre"),
            ("other_agriculture", "Other Agricultural Facility"),
        ],
    },
    {
        "code": "other_public",
        "name": "Other Public Infrastructure",
        "description": (
            "Panchayat Bhavans, Common Service Centres (CSCs), PDS shops, "
            "telecom towers, and community halls."
        ),
        "icon_key": "building-2",
        "display_order": 10,
        "attribute_schema": {
            "type": "object",
            "additionalProperties": True,
            "properties": {
                "scheme_reference": {"type": "string", "maxLength": 120},
                "internet_available": {"type": "boolean"},
            },
        },
        "capacity_metrics_schema": [
            {
                "key": "seating_or_service_capacity",
                "label": "Facility Seating / Daily Service Capacity",
                "unit": "persons",
                "value_type": "integer",
                "min": 0,
            },
        ],
        "types": [
            ("panchayat_bhavan", "Panchayat Bhavan"),
            ("common_service_centre", "Common Service Centre (CSC)"),
            ("pds_fair_price_shop", "PDS Fair Price Shop"),
            ("telecom_tower", "Telecom / BharatNet Node"),
            ("community_hall", "Community Hall / Cyclone Shelter"),
            ("other_public_facility", "Other Public Facility"),
        ],
    },
]
