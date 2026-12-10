"""Bilingual (FR/EN) canonical ontology for auto insurance claims."""

from __future__ import annotations

import re
import unicodedata
from enum import Enum


class EventType(str, Enum):
    COLLISION = "collision"
    MECHANICAL_FAILURE = "mechanical_failure"
    THEFT = "theft"
    GLASS = "glass"
    WEATHER = "weather"
    UNKNOWN = "unknown"


class VehicleZone(str, Enum):
    FRONT_LEFT = "front_left"
    FRONT_RIGHT = "front_right"
    FRONT_BUMPER = "front_bumper"
    REAR = "rear"
    WINDSHIELD = "windshield"
    ENGINE = "engine"
    MULTI_ZONE = "multi_zone"
    UNKNOWN = "unknown"


class CoverageKey(str, Enum):
    COLLISION_DAMAGE = "collision_damage"
    THIRD_PARTY_LIABILITY = "third_party_liability"
    THEFT = "theft"
    GLASS = "glass"
    WEATHER = "weather"


class DamageSeverity(str, Enum):
    NONE = "none"
    MINOR = "minor"
    MODERATE = "moderate"
    SEVERE = "severe"
    UNKNOWN = "unknown"


def normalize_text(text: str) -> str:
    """Lowercase and strip accents for deterministic FR/EN matching."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped.lower()).strip()


_EVENT_PATTERNS: list[tuple[EventType, tuple[str, ...]]] = [
    (
        EventType.MECHANICAL_FAILURE,
        ("mechanical_failure", "mechanical failure", "engine failure", "panne moteur", "panne mecanique", "usure"),
    ),
    (
        EventType.GLASS,
        ("glass", "bris de glace", "windshield", "pare-brise", "vitre"),
    ),
    (
        EventType.THEFT,
        ("theft", "vol", "stolen", "cambriolage"),
    ),
    (
        EventType.WEATHER,
        ("hail", "flood", "grele", "inondation", "tempete", "weather"),
    ),
    (
        EventType.COLLISION,
        ("collision", "choc", "impact", "stationnement", "parking", "accrochage", "accident"),
    ),
]


def infer_event_type(declared_type: str | None, description: str | None = None) -> EventType:
    """Resolve canonical EventType from declared type or free-text FR/EN description."""
    for candidate in (declared_type, description):
        if not candidate:
            continue
        norm = normalize_text(candidate)
        for event_type, keywords in _EVENT_PATTERNS:
            if any(kw in norm for kw in keywords):
                return event_type
    return EventType.UNKNOWN


_ZONE_PATTERNS: list[tuple[VehicleZone, tuple[str, ...]]] = [
    (
        VehicleZone.FRONT_RIGHT,
        ("avant droit", "lateral droit", "right side", "right-side", "front right", "right door", "portiere avant droite"),
    ),
    (
        VehicleZone.FRONT_LEFT,
        (
            "portiere avant gauche",
            "aile avant gauche",
            "choc lateral gauche",
            "lateral gauche",
            "left-door",
            "left-side",
            "left side",
            "front left",
            "lateral impact",
            "dommage lateral",
        ),
    ),
    (
        VehicleZone.FRONT_BUMPER,
        ("pare-chocs avant", "vue avant", "front-bumper", "front bumper", "front impact", "avant"),
    ),
    (
        VehicleZone.REAR,
        ("arriere", "rear-view", "rear view", "pare-chocs arriere", "rear bumper", "rear impact"),
    ),
    (
        VehicleZone.WINDSHIELD,
        ("pare-brise", "windshield", "vitre"),
    ),
    (
        VehicleZone.ENGINE,
        ("moteur", "engine", "transmission", "boite de vitesses"),
    ),
]


def extract_zones(text: str | None) -> list[VehicleZone]:
    """Extract all matching canonical vehicle zones from FR/EN text."""
    if not text:
        return []
    norm = normalize_text(text)
    found: list[VehicleZone] = []
    for zone, keywords in _ZONE_PATTERNS:
        if any(kw in norm for kw in keywords) and zone not in found:
            found.append(zone)
    return found


def primary_zone(text: str | None) -> VehicleZone:
    """Return the most specific primary zone found in text, or UNKNOWN."""
    zones = extract_zones(text)
    return zones[0] if zones else VehicleZone.UNKNOWN


_COVERAGE_MAP: dict[str, CoverageKey] = {
    "collision_damage": CoverageKey.COLLISION_DAMAGE,
    "dommages collision": CoverageKey.COLLISION_DAMAGE,
    "dommages tous accidents": CoverageKey.COLLISION_DAMAGE,
    "collision": CoverageKey.COLLISION_DAMAGE,
    "third_party_liability": CoverageKey.THIRD_PARTY_LIABILITY,
    "responsabilite civile": CoverageKey.THIRD_PARTY_LIABILITY,
    "rc": CoverageKey.THIRD_PARTY_LIABILITY,
    "theft": CoverageKey.THEFT,
    "vol": CoverageKey.THEFT,
    "glass": CoverageKey.GLASS,
    "bris de glace": CoverageKey.GLASS,
    "weather": CoverageKey.WEATHER,
    "catastrophes naturelles": CoverageKey.WEATHER,
}


def normalize_coverages(raw: str | list[str] | None) -> list[CoverageKey]:
    """Normalize a FR string or EN list of coverages into canonical CoverageKeys."""
    if not raw:
        return []
    items = [raw] if isinstance(raw, str) else list(raw)
    result: list[CoverageKey] = []
    for item in items:
        norm = normalize_text(item)
        mapped = _COVERAGE_MAP.get(norm)
        if mapped and mapped not in result:
            result.append(mapped)
    return result


EVENT_TO_REQUIRED_COVERAGE: dict[EventType, CoverageKey | None] = {
    EventType.COLLISION: CoverageKey.COLLISION_DAMAGE,
    EventType.THEFT: CoverageKey.THEFT,
    EventType.GLASS: CoverageKey.GLASS,
    EventType.WEATHER: CoverageKey.WEATHER,
    EventType.MECHANICAL_FAILURE: None,
    EventType.UNKNOWN: None,
}


def infer_declared_severity(description: str | None, amount_eur: float | None) -> DamageSeverity:
    """Infer implied severity from claimant text and estimated amount."""
    norm = normalize_text(description or "")
    if any(w in norm for w in ("major", "severe", "grave", "total", "epave", "important")):
        return DamageSeverity.SEVERE
    if any(w in norm for w in ("low speed", "leger", "minor", "rayure", "parking", "stationnement")):
        if amount_eur is not None and amount_eur >= 6000:
            return DamageSeverity.SEVERE
        return DamageSeverity.MODERATE if (amount_eur or 0) >= 1200 else DamageSeverity.MINOR
    if amount_eur is not None:
        if amount_eur >= 6000:
            return DamageSeverity.SEVERE
        if amount_eur >= 1200:
            return DamageSeverity.MODERATE
        if amount_eur > 0:
            return DamageSeverity.MINOR
    return DamageSeverity.UNKNOWN
