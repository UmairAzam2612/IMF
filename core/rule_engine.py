"""
core/rule_engine.py
Deterministic abnormality detection engine.

Responsibilities:
  1. Load reference_ranges.json once at import time.
  2. Build a reverse alias lookup so any alias/variant resolves to a canonical name.
  3. Resolve (age, sex_category) → one of the 6 demographics.
  4. For every submitted parameter, flag it as Normal / Abnormal / Critical Alert.
  5. Return only findings that are not Normal (the report only shows abnormals).
"""

import json
import os

# ── Load config once ─────────────────────────────────────────────────────────
_RANGES_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "reference_ranges.json")

with open(_RANGES_PATH, "r", encoding="utf-8") as _f:
    _REFERENCE: dict = json.load(_f)

# ── Build alias → (panel_key, canonical_name) lookup once ────────────────────
# Maps every alias and the canonical name itself (lowercased) to canonical info.
_ALIAS_MAP: dict[str, tuple[str, str]] = {}

for _panel_key, _panel_data in _REFERENCE.items():
    for _canonical, _param_data in _panel_data["parameters"].items():
        _entry = (_panel_key, _canonical)
        _ALIAS_MAP[_canonical.lower()] = _entry
        for _alias in _param_data.get("aliases", []):
            _ALIAS_MAP[_alias.lower()] = _entry


def _resolve_demographic(age: int, sex_category: str) -> str:
    """
    Map (age, sex_category) to one of the 6 demographic keys.

    sex_category must be one of: 'Children', 'Male', 'Female'
    age must be 0–120 (validated by Flask before reaching here).
    """
    if sex_category == "Children":
        return "infant" if age <= 2 else "child"

    if sex_category == "Male":
        return "adult_male" if age <= 65 else "geriatric_male"

    # Female
    return "adult_female" if age <= 65 else "geriatric_female"


def _flag_value(value: float, ranges: dict) -> tuple[str, str]:
    """
    Return (flag, direction) for a single numeric value against a ranges dict.

    flag      : 'Normal' | 'Abnormal' | 'Critical Alert'
    direction : 'High' | 'Low' | '' (empty when Normal)
    """
    low  = ranges["low"]
    high = ranges["high"]
    crit_low  = ranges["critical_low"]
    crit_high = ranges["critical_high"]

    # Critical check first (subset of Abnormal, but shown as its own tier)
    if value < crit_low:
        return "Critical Alert", "Low"
    if value > crit_high:
        return "Critical Alert", "High"

    # Standard abnormal
    if value < low:
        return "Abnormal", "Low"
    if value > high:
        return "Abnormal", "High"

    return "Normal", ""


def run(parameters: dict, age: int, sex_category: str) -> list[dict]:
    """
    Evaluate every submitted parameter against clinical reference ranges.

    Args:
        parameters   : {name_or_alias: numeric_value} — keys may be canonical
                       names or any recognised alias.
        age          : patient age (0–120).
        sex_category : 'Children' | 'Male' | 'Female'

    Returns:
        List of result dicts for NON-Normal findings only, each containing:
          - parameter     : canonical parameter name
          - panel         : panel label (e.g. "Complete Blood Count")
          - value         : submitted numeric value
          - unit          : unit string
          - description   : one-line clinical description
          - low / high    : standard reference bounds for this demographic
          - critical_low / critical_high : critical bounds
          - flag          : 'Abnormal' | 'Critical Alert'
          - direction     : 'High' | 'Low'
    """
    demographic = _resolve_demographic(age, sex_category)
    results = []

    for raw_name, raw_value in parameters.items():
        # Coerce value to float; skip if un-parseable
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            continue

        # Resolve alias → canonical
        lookup_key = str(raw_name).strip().lower()
        entry = _ALIAS_MAP.get(lookup_key)
        if entry is None:
            # Parameter not in our reference database — skip silently
            continue

        panel_key, canonical = entry
        panel_label = _REFERENCE[panel_key]["label"]
        param_data  = _REFERENCE[panel_key]["parameters"][canonical]
        ranges      = param_data["ranges"].get(demographic)

        if ranges is None:
            continue

        flag, direction = _flag_value(value, ranges)

        if flag == "Normal":
            continue

        results.append({
            "parameter":      canonical,
            "panel":          panel_label,
            "value":          value,
            "unit":           param_data["unit"],
            "description":    param_data["description"],
            "low":            ranges["low"],
            "high":           ranges["high"],
            "critical_low":   ranges["critical_low"],
            "critical_high":  ranges["critical_high"],
            "flag":           flag,
            "direction":      direction,
        })

    return results
