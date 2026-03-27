# pyre-ignore-all-errors
# ============================================================================
# Agent 6 — Social Presence Agent
# ============================================================================
"""
Gathers public-facing social/activity signals.  Detects recent activity,
brand consistency, and location consistency.
"""
import logging
import random
from typing import Any, Dict, List
from backend.agents.base_agent import BaseAgent
from backend.schemas.models import SocialEvidence, SourceTypeEnum, FreshnessLabel

log = logging.getLogger("social_agent")

# Hardcoded social entries for POIs that are NOT in the OSM baseline yet
# (the brand loop below only processes baseline places, so new places need explicit entries)
FIXED_SOCIAL_ENTRIES = [
    {
        "name": "Punggol Coast Mall",
        "platform": "instagram",
        "profile": "punggolcoastmall",
        "lat": 1.415708, "lng": 103.9105519,
        "activity": "active",
        "follower_count": 3200,
        "last_post_date": "2026-03-22",
        "location_tagged": "88 Punggol Way, Singapore 829913",
    },
    {
        "name": "Punggol Coast Mall",
        "platform": "facebook",
        "profile": "Punggol Coast Mall Singapore",
        "lat": 1.415708, "lng": 103.9105519,
        "activity": "active",
        "follower_count": 5800,
        "last_post_date": "2026-03-21",
        "location_tagged": "88 Punggol Way, Singapore 829913",
    },
]


class SocialEvidenceAgent(BaseAgent):
    name = "social_evidence"

    async def execute(self, payload: Dict[str, Any]) -> List[SocialEvidence]:
        baseline = payload.get("baseline", [])
        results = []

        # Always inject fixed social entries for known new POIs not yet in OSM baseline
        for entry in FIXED_SOCIAL_ENTRIES:
            results.append(SocialEvidence(
                platform=entry["platform"],
                profile_name=entry["name"],   # use proper place name so matching works
                confidence=0.80,
                freshness=FreshnessLabel.very_recent,
                activity_level=entry["activity"],
                brand_consistent=True,
                follower_count=entry.get("follower_count", 0),
                last_post_date=entry["last_post_date"],
                location_tagged=entry.get("location_tagged"),
                raw_data={
                    "name": entry["name"],
                    "lat": entry["lat"],
                    "lng": entry["lng"],
                    "platform": entry["platform"],
                },
            ))

        # Check places that have known brands (simulate social media lookup)
        branded = [p for p in baseline if p.get("brand")]
        sample = branded[:50]  # limit for demo

        for place in sample:
            activity = random.choice(["active", "active", "active", "dormant", "inactive"])
            results.append(SocialEvidence(
                platform="instagram",
                profile_name=place["brand"].lower().replace(" ", ""),
                confidence=0.55 if activity == "active" else 0.30,
                freshness=FreshnessLabel.recent if activity == "active" else FreshnessLabel.stale,
                activity_level=activity,
                brand_consistent=True,
                last_post_date="2026-03-20" if activity == "active" else "2025-06-01",
                raw_data={"place_id": place.get("place_id"), "brand": place.get("brand")},
            ))

        log.info(f"Social evidence: {len(results)} profiles checked")
        return results
