# pyre-ignore-all-errors
# ============================================================================
# Agent 7 — Reddit / Public Discussion Agent
# ============================================================================
"""
Gathers discussion signals for openings, closures, relocations, and public
sentiment.  Lower-reliability supporting evidence.
"""
import logging
from typing import Any, Dict, List
from backend.agents.base_agent import BaseAgent
from backend.schemas.models import DiscussionEvidence, SourceTypeEnum, FreshnessLabel

log = logging.getLogger("discussion_agent")

# Simulated Reddit/HWZ/public forum mentions
DISCUSSION_MENTIONS = [
    # ── Punggol Coast Mall — multi-source social confirmation ──────────────
    {"title": "Punggol Coast Mall is finally open!!",
     "sub": "r/singapore", "type": "opening", "sentiment": "positive",
     "lat": 1.415708, "lng": 103.9105519,
     "snippet": "Walked through the new Punggol Coast Mall at 88 Punggol Way today. Major anchor tenants are open, still some fit-out happening on upper floors. Love the waterfront view!", "date": "2026-03-10"},
    {"title": "Punggol Coast Mall first impressions [blog]",
     "sub": "sgblogger.com", "type": "review", "sentiment": "positive",
     "lat": 1.415708, "lng": 103.9105519,
     "snippet": "Brand new waterfront mall in Punggol Coast. Spotted FairPrice Finest, a food court, a cinema and several F&B outlets. About 70% occupancy right now. Definitely worth a visit!", "date": "2026-03-15"},
    {"title": "What shops are confirmed at Punggol Coast Mall?",
     "sub": "HardwareZone", "type": "review", "sentiment": "neutral",
     "lat": 1.415708, "lng": 103.9105519,
     "snippet": "Anyone have the full tenant list for Punggol Coast Mall? I see FairPrice, a cinema, and quite a few F&B options already open. The mall is not on Google Maps yet — seems brand new.", "date": "2026-02-28"},
    {"title": "Instagram check-in: Punggol Coast Mall 🛍️",
     "sub": "instagram.com", "type": "opening", "sentiment": "positive",
     "lat": 1.415708, "lng": 103.9105519,
     "snippet": "Beautiful new mall right by Punggol waterway! 📍 88 Punggol Way. Totally not on any map app yet but very much open for business. #PunggolCoastMall #Singapore #NewMall", "date": "2026-03-22"},
    # ── Existing mentions ──────────────────────────────────────────────────
    {"title": "New sourdough bakery in Tiong Bahru?", "sub": "r/singapore", "type": "opening", "sentiment": "positive",
     "snippet": "Just walked past 56 Eng Hoon St, looks like a new sourdough place opened last week!", "date": "2026-02-18"},
    {"title": "Nasi Lemak Queen - worth the hype?", "sub": "r/singaporefi", "type": "review", "sentiment": "positive",
     "snippet": "Tried the new Nasi Lemak Queen at Tiong Bahru, absolutely amazing.", "date": "2026-02-01"},
    {"title": "Heard VR Experience Centre opened at MBS", "sub": "r/singapore", "type": "opening", "sentiment": "positive",
     "snippet": "New VR attraction apparently opened near Marina Bay. Anyone been?", "date": "2026-01-20"},
    {"title": "RIP old Taco Bell at Bukit Timah", "sub": "r/singapore", "type": "closing", "sentiment": "negative",
     "snippet": "The old Taco Bell is gone, replaced by some taco bar now.", "date": "2026-03-20"},
    {"title": "Pharmacy at Pasir Ris", "sub": "HardwareZone", "type": "opening", "sentiment": "neutral",
     "snippet": "New pharmacy called Green Apothecary just opened near Pasir Ris MRT.", "date": "2026-03-05"},
]


class DiscussionEvidenceAgent(BaseAgent):
    name = "discussion_evidence"

    async def execute(self, payload: Dict[str, Any]) -> List[DiscussionEvidence]:
        results = []
        for m in DISCUSSION_MENTIONS:
            results.append(DiscussionEvidence(
                platform="reddit",
                thread_title=m["title"],
                thread_url=f"https://reddit.com/r/singapore/{''.join(m['title'].split()[:3]).lower()}",
                mention_type=m["type"],
                sentiment=m["sentiment"],
                mention_date=m["date"],
                snippet=m["snippet"],
                confidence=0.40,
                freshness=FreshnessLabel.recent,
                raw_data=m,
            ))

        log.info(f"Discussion evidence: {len(results)} mentions from Reddit/forums")
        return results
