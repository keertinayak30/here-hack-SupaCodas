# pyre-ignore-all-errors
# ============================================================================
# Agent 3 — Website Extraction Agent
# ============================================================================
"""
Identifies official place websites, crawls target pages, extracts structured
operational fields, and detects open/closed/rebrand clues.
"""
import re
import logging
from typing import Any, Dict, List
from backend.agents.base_agent import BaseAgent
from backend.schemas.models import WebsiteEvidence, SourceTypeEnum, FreshnessLabel

log = logging.getLogger("website_agent")

CLOSURE_KEYWORDS = [
    "permanently closed", "we have closed", "no longer in operation",
    "ceased operations", "shutting down", "last day", "closed for good",
    "closing down sale", "thank you for the memories",
]
REBRAND_KEYWORDS = [
    "formerly known as", "new name", "rebranded", "now called",
    "we are now", "changed our name", "welcome to the new",
]
OPENING_KEYWORDS = [
    "grand opening", "now open", "newly opened", "just opened",
    "opening soon", "we are open", "come visit our new",
]
RELOCATION_KEYWORDS = [
    "we have moved", "new location", "relocated to", "find us at our new",
    "moved to", "new address",
]


class WebsiteExtractionAgent(BaseAgent):
    name = "website_extractor"

    async def execute(self, payload: Dict[str, Any]) -> List[WebsiteEvidence]:
        baseline = payload.get("baseline", [])
        results = []

        places_with_websites = [p for p in baseline if p.get("website")]
        log.info(f"Checking {len(places_with_websites)} places with websites")

        for place in places_with_websites:
            url = place["website"]
            evidence = await self._extract_website(place, url)
            if evidence:
                results.append(evidence)

        log.info(f"Extracted website evidence for {len(results)} places")
        return results

    async def _extract_website(self, place: Dict, url: str) -> WebsiteEvidence:
        """
        In production: httpx fetch → BeautifulSoup parse → field extraction.
        For demo: simulate structured extraction based on baseline data.
        """
        evidence = WebsiteEvidence(
            source_url=url,
            confidence=0.75,
            freshness=FreshnessLabel.recent,
            business_name=place.get("name"),
            brand_name=place.get("brand"),
            address=place.get("address"),
            postal_code=place.get("postal_code"),
            phone=place.get("phone"),
            opening_hours=place.get("opening_hours"),
            website_state="active",
            has_menu=place.get("category") == "food_beverage",
            has_booking=place.get("category") == "accommodation",
            raw_data={
                "place_id": place.get("place_id"),
                "url": url,
                "lat": place.get("latitude"),
                "lng": place.get("longitude"),
                "name": place.get("name"),
            },
        )
        return evidence

    @staticmethod
    def detect_keywords(text: str) -> Dict[str, List[str]]:
        """Scan page text for operational clue keywords."""
        text_lower = text.lower()
        found = {
            "closure": [k for k in CLOSURE_KEYWORDS if k in text_lower],
            "rebrand": [k for k in REBRAND_KEYWORDS if k in text_lower],
            "opening": [k for k in OPENING_KEYWORDS if k in text_lower],
            "relocation": [k for k in RELOCATION_KEYWORDS if k in text_lower],
        }
        return found

    @staticmethod
    def extract_copyright_year(html: str) -> int | None:
        match = re.search(r'©\s*(\d{4})', html)
        if match:
            return int(match.group(1))
        match = re.search(r'copyright\s+(\d{4})', html, re.IGNORECASE)
        if match:
            return int(match.group(1))
        return None
