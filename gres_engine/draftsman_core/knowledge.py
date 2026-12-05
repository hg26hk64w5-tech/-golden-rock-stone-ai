"""Approved Golden Rock rules only. Project-specific values must not be added here."""

GLOBAL_RULES = {
    "external_waterproofing": {
        "type": "cementitious",
        "coats": 2,
        "coat_thickness_mm": 2,
        "examples": ["MasterSeal 550", "Sika approved equivalent"],
        "authority": "GOLDEN_ROCK_RULE",
    },
    "default_external_stone_thickness_mm": 20,
    "default_max_panel_height_mm": 700,
    "global_fixed_panel_width": None,
    "default_joint": None,
    "corner_options": ["45_DEGREE_MITRE", "5MM_THEN_45_BIRDS_MOUTH"],
    "substructure_material": "DEEP_HOT_DIP_GALVANIZED_STEEL",
    "secondary_frame_assumed": False,
}

REFERENCE_PACKS = {
    "L117": {
        "scope": "REFERENCE_ONLY",
        "controlling_outside_project": False,
        "warning": "Never promote L117 dimensions, joints or thickness into another project.",
    }
}
