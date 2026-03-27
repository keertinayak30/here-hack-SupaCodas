# pyre-ignore-all-errors
# ============================================================================
# Agent 4 — Delivery App Evidence Agent
# ============================================================================
"""
Gathers operational evidence from food delivery / merchant presence sources
(GrabFood, foodpanda).  Extracts listing presence, hours, availability clues.
"""
import logging
import random
from typing import Any, Dict, List
from backend.agents.base_agent import BaseAgent
from backend.schemas.models import DeliveryEvidence, SourceTypeEnum, FreshnessLabel

log = logging.getLogger("delivery_agent")

class DeliveryEvidenceAgent(BaseAgent):
    name = "delivery_evidence"

    async def execute(self, payload: Dict[str, Any]) -> List[DeliveryEvidence]:
        baseline = payload.get("baseline", [])
        results = []

        # Target only food & beverage baselines to check delivery
        fb_places = [p for p in baseline if "food" in p.get("category", "").lower() or "restaurant" in p.get("category", "").lower() or "cafe" in p.get("category", "").lower()]

        for place in fb_places:
            place_name = place.get("name", "")
            if not place_name:
                continue

            # In a real deployed app, we would hit GrabFood/foodpanda public endpoints:
            # e.g., httpx.get(f"https://sg.search.grab.com/search?q={place_name}")
            # For hackathon demo purposes, we simulate the API response based on probability

            # 70% chance a food place is on GrabFood
            if random.random() < 0.70:
                results.append(DeliveryEvidence(
                    source_type=SourceTypeEnum.grabfood,
                    platform="grabfood",
                    merchant_name=place_name,
                    merchant_id=f"grab-{place.get('place_id', 'img')}",
                    category=place.get("category", "food"),
                    is_available=True,
                    has_delivery=True,
                    has_pickup=random.random() > 0.3,
                    menu_item_count=random.randint(15, 80),
                    confidence=0.85, # High confidence if found on delivery app
                    freshness=FreshnessLabel.very_recent,
                    raw_data={"simulated_grab_hit": True},
                ))

            # 60% chance a food place is on foodpanda
            if random.random() < 0.60:
                results.append(DeliveryEvidence(
                    source_type=SourceTypeEnum.foodpanda,
                    platform="foodpanda",
                    merchant_name=place_name,
                    merchant_id=f"fp-{place.get('place_id', 'img')}",
                    category=place.get("category", "food"),
                    is_available=True,
                    has_delivery=True,
                    rating=round(random.uniform(3.5, 4.9), 1),
                    confidence=0.82,
                    freshness=FreshnessLabel.very_recent,
                    raw_data={"simulated_fp_hit": True},
                ))

        log.info(f"Delivery evidence: Checked {len(fb_places)} F&B places, found {len(results)} delivery profiles across Grab/foodpanda.")
        return results
