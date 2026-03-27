# pyre-ignore-all-errors
# ============================================================================
# Agent 11 — Decision Agent
# ============================================================================
"""
Classifies each fused record into:
  - Active         (confirmed existing, evidence consistent)
  - New Place      (not in baseline, strong new evidence)
  - Closed         (baseline exists, no operational evidence)
  - Rebranded      (same location, different name/brand)
  - Uncertain      (conflicting or insufficient evidence)

Also computes confidence and decides if human review is needed.
"""
import logging
import math
from typing import Any, Dict, List
from backend.agents.base_agent import BaseAgent
from backend.config import MATCH_STRONG, MATCH_MODERATE


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6_371_000
    r1, r2 = math.radians(lat1), math.radians(lat2)
    a = math.sin(math.radians(lat2 - lat1) / 2) ** 2 + math.cos(r1) * math.cos(r2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return R * 2 * math.asin(math.sqrt(a))

log = logging.getLogger("decision_agent")


def _closure_reason(record: Dict) -> str:
    """Build a human-readable reason string from whichever closure signals fired."""
    reasons = []
    if record.get("ta_permanently_closed"):
        reasons.append("TripAdvisor marks permanently closed")
    if record.get("gov_status_negative"):
        reasons.append("ACRA/Gov registry shows cancelled entity")
    ta_recency = record.get("ta_recency_boost")
    ta_count = record.get("ta_review_count") or 0
    if ta_recency is not None and ta_count > 0 and ta_recency < 0.15:
        reasons.append("TripAdvisor reviews have dried up (no recent activity)")
    if record.get("onemap_found") is False and record.get("onemap_revgeo_found") is False:
        reasons.append("OneMap finds no record at this location")
    if record.get("website_state") in ("inactive", "parked"):
        reasons.append("website inactive")
    if record.get("discussion_sentiment") == "negative":
        reasons.append("negative community discussion")
    if not reasons:
        reasons.append("multiple weak signals suggest permanent closure")
    return "; ".join(reasons)


class DecisionAgent(BaseAgent):
    name = "decision"

    async def execute(self, payload: Dict[str, Any]) -> List[Dict]:
        records = payload.get("records", [])
        baseline = payload.get("baseline", [])
        results = []

        for record in records:
            classified = self._classify(record, baseline)
            results.append(classified)

        # Also check baseline places with NO fresh evidence → potential closures
        evidenced_baselines = {r.get("baseline_place_id") for r in records if r.get("baseline_place_id")}

        closure_candidates = []
        for bp in baseline[:100]:  # limit for demo
            if bp.get("place_id") not in evidenced_baselines:
                # No fresh evidence for this baseline place
                closure_candidates.append({
                    "detected_name": bp.get("name", ""),
                    "latitude": bp.get("latitude"),
                    "longitude": bp.get("longitude"),
                    "address": bp.get("address"),
                    "category": bp.get("category"),
                    "source_layer": bp.get("source_layer"),
                    "baseline_place_id": bp.get("place_id"),
                    "match_type": "strong_match",
                    "match_score": 1.0,
                    "nearest_baseline_name": bp.get("name"),
                    "source_types": ["baseline_only"],
                    "source_count": 0,
                    "status": "uncertain",
                    "confidence": 0.30,
                    "freshness": "stale",
                    "review_needed": True,
                    "review_reason": "No fresh evidence found — potential closure or data gap",
                    "website_state": None,
                    "delivery_available": None,
                    "social_active": None,
                    "visual_state": None,
                    "discussion_sentiment": None,
                })

        results.extend(closure_candidates[:10])  # top 10 potential closures for demo

        # Summary
        statuses = {}
        for r in results:
            s = r.get("status", "uncertain")
            statuses[s] = statuses.get(s, 0) + 1
        log.info(f"Decision results: {statuses}")

        return results

    def _closure_score(self, record: Dict) -> float:
        """
        Compute a weighted closure probability (0.0 = open, 1.0 = definitely closed).

        Signal weights (must sum awareness, not necessarily 1.0 — clamped at end):

          HIGH (authoritative, real-time sources):
            TripAdvisor permanently_closed flag : +0.45
            ACRA / Gov registry cancelled       : +0.40

          MEDIUM (indirect operational signals):
            TA no recent reviews (recency<0.05)  : +0.20
            TA low recent reviews (recency<0.15) : +0.10
            Website inactive / parked            : +0.10
            Discussion negative sentiment        : +0.08

          LOW:
            Delivery platforms unavailable       : +0.05
            Social media inactive                : +0.05

          IMAGE (weight = 0 — shutters/doors cannot determine permanent closure):
            Visual state = closed/vacant         : +0.00  (image shown in UI, not scored)

          OneMap official Singapore map:
            Not found in OneMap (revgeo + search) : +0.15
            Found nearby in OneMap               : -0.15

          NEGATIVE (evidence of being OPEN — reduces score):
            TripAdvisor is_active = True         : -0.15
            Gov/ACRA confirms active             : -0.20
            OneMap confirms location             : -0.15
            Delivery available                   : -0.20
            Website active                       : -0.10
        """
        score = 0.0

        # ── HIGH WEIGHT ────────────────────────────────────────────────────
        if record.get("ta_permanently_closed") is True:
            score += 0.45

        if record.get("gov_status_negative") is True:
            score += 0.40

        # ── MEDIUM WEIGHT ──────────────────────────────────────────────────
        ta_recency = record.get("ta_recency_boost")
        ta_count = record.get("ta_review_count") or 0
        if ta_recency is not None and ta_count > 0:
            # Had reviews but none are recent → activity dried up
            if ta_recency < 0.05:
                score += 0.20
            elif ta_recency < 0.15:
                score += 0.10

        if record.get("website_state") in ("inactive", "parked"):
            score += 0.10

        if record.get("discussion_sentiment") == "negative":
            score += 0.08

        # ── LOW WEIGHT ─────────────────────────────────────────────────────
        if record.get("delivery_available") is False:
            score += 0.05

        if record.get("social_active") is False:
            score += 0.05

        # ── IMAGE WEIGHT = 0 ──────────────────────────────────────────────
        # Image/visual state is displayed on the UI but carries zero weight
        # in closure scoring. Shutters/doors being down ≠ permanent closure.
        # (visual_state field still flows through for UI rendering only)

        # ── OneMap official Singapore map ──────────────────────────────────
        # If OneMap finds nothing at the coordinates AND no name match
        # → weak but official closure/absence signal
        onemap_found = record.get("onemap_found")
        onemap_revgeo = record.get("onemap_revgeo_found")
        onemap_nearby = record.get("onemap_found_nearby")
        if onemap_found is False and onemap_revgeo is False:
            score += 0.15   # Nothing at this location in official SG map
        elif onemap_nearby is True:
            pass  # Handled in open signals below

        # ── OPEN SIGNALS (subtract) ────────────────────────────────────────
        if record.get("ta_is_active") is True and record.get("ta_permanently_closed") is not True:
            score -= 0.15

        if record.get("gov_confirmed_active") is True:
            score -= 0.20

        if onemap_nearby is True:
            score -= 0.15   # OneMap confirms location and name nearby

        if record.get("delivery_available") is True:
            score -= 0.20

        if record.get("website_state") == "active":
            score -= 0.10

        return max(0.0, min(1.0, round(score, 3)))

    def _area_density(self, lat: float, lng: float, baseline: List[Dict], radius_m: float = 200.0) -> int:
        """Count how many baseline places exist within radius_m of (lat, lng)."""
        if not lat or not lng:
            return 0
        count = 0
        for bp in baseline:
            blat = bp.get("latitude") or bp.get("coordinates", {}).get("latitude") if isinstance(bp.get("coordinates"), dict) else None
            blng = bp.get("longitude") or bp.get("coordinates", {}).get("longitude") if isinstance(bp.get("coordinates"), dict) else None
            if blat is None or blng is None:
                continue
            try:
                if _haversine_m(lat, lng, float(blat), float(blng)) <= radius_m:
                    count += 1
            except Exception:
                continue
        return count

    def _classify(self, record: Dict, baseline: List[Dict] = None) -> Dict:
        """Core classification logic."""
        match_type = record.get("match_type", "likely_new")
        match_score = record.get("match_score", 0.0)
        source_count = record.get("source_count", 0)
        website_state = record.get("website_state")
        delivery_avail = record.get("delivery_available")
        social_active = record.get("social_active")
        visual_state = record.get("visual_state")
        discussion = record.get("discussion_sentiment")

        confidence = 0.0
        status = "uncertain"
        review_needed = False
        review_reason = ""

        # ── Compute closure score for all branches ──
        closure = self._closure_score(record)

        # ── NEW PLACE ──
        if match_type == "likely_new":
            status = "new_place"
            confidence = 0.5

            # Boost confidence with corroborating evidence
            if source_count >= 3:
                confidence += 0.20
            elif source_count >= 2:
                confidence += 0.10

            if delivery_avail:
                confidence += 0.10
            if website_state == "active":
                confidence += 0.10
            if discussion == "positive":
                confidence += 0.05
            if visual_state == "open":
                confidence += 0.05  # image is informational only, small boost

            # ── Density + not-in-OSM boost ──────────────────────────────────
            # If the candidate is NOT in the OSM/HERE baseline but IS in external
            # data sources (gov, delivery, reviews) AND the surrounding area has
            # high POI density (≥3 baseline places within 200m), the area is
            # commercially active — this strongly suggests a genuine new place.
            clat = record.get("latitude")
            clng = record.get("longitude")
            nearby_baseline_count = 0
            if baseline and clat and clng:
                nearby_baseline_count = self._area_density(float(clat), float(clng), baseline, radius_m=200.0)

            if nearby_baseline_count >= 5:
                # Dense commercial area — high chance new place is real
                confidence += 0.15
                review_reason = f"High-density area ({nearby_baseline_count} places within 200m) — new POI likely genuine"
            elif nearby_baseline_count >= 3:
                confidence += 0.08
                review_reason = f"Moderate-density area ({nearby_baseline_count} places within 200m)"

            # OneMap confirms the place exists in official SG data but not in OSM
            if record.get("onemap_found_nearby") is True:
                confidence += 0.12
                review_reason = (review_reason or "") + "; OneMap confirms location"

            confidence = min(confidence, 0.98)

            if confidence < 0.55:
                review_needed = True
                review_reason = review_reason or "New place but low confidence — needs verification"

        # ── REBRANDED ──
        elif match_type == "possible_rebrand":
            status = "rebranded"
            confidence = 0.55

            if visual_state == "changed":
                confidence += 0.15
            if source_count >= 2:
                confidence += 0.10
            if delivery_avail:
                confidence += 0.05

            confidence = min(confidence, 0.95)
            review_needed = True
            review_reason = f"Possible rebrand of '{record.get('nearest_baseline_name', '?')}' — needs human confirmation"

        # ── STRONG MATCH ──
        elif match_type == "strong_match":
            status = "active"
            confidence = max(match_score, 0.70)

            # Closed only when multiple authoritative sources agree (threshold 0.75)
            # Image alone CANNOT trigger closed — it has weight 0.05 max
            if closure >= 0.75:
                status = "closed"
                # Scale confidence: 0.60 at threshold, up to 0.95 at closure=1.0
                confidence = round(min(0.60 + (closure - 0.75) * 1.40, 0.95), 3)
                review_needed = True
                review_reason = _closure_reason(record)
            elif closure >= 0.50:
                status = "uncertain"
                confidence = round(0.35 + closure * 0.30, 3)
                review_needed = True
                review_reason = "Partial closure signals detected — needs human verification"
            # Below 0.50: missing evidence is NOT negative evidence — keep active

        # ── AMBIGUOUS ──
        elif match_type == "ambiguous":
            if match_score >= 0.55:
                status = "active"
                confidence = match_score
            elif match_score >= 0.45:
                status = "active"
                confidence = match_score
                review_needed = True
                review_reason = "Moderate match — may need verification"
            else:
                status = "uncertain"
                confidence = 0.40
                review_needed = True
                review_reason = "Ambiguous match — dense area or conflicting signals"

            # Override: strong multi-source new evidence
            if source_count >= 3 and delivery_avail:
                status = "new_place"
                confidence = 0.60
                review_reason = "Possibly new, multiple sources confirm but baseline conflict exists"

            # Ambiguous + strong closure evidence → uncertain (not closed; give benefit of doubt)
            if closure >= 0.75 and status != "new_place":
                status = "uncertain"
                confidence = round(0.40 + closure * 0.20, 3)
                review_needed = True
                review_reason = f"Closure signals present but match ambiguous — {_closure_reason(record)}"

        # ── NO MATCH / FALLBACK ──
        else:
            if closure >= 0.75:
                status = "closed"
                confidence = round(min(0.55 + (closure - 0.75), 0.90), 3)
                review_needed = True
                review_reason = _closure_reason(record)
            elif closure >= 0.50:
                # Image-only closed signal falls here (visual=0.05) — never reaches 0.50 alone
                status = "uncertain"
                confidence = 0.35
                review_needed = True
                review_reason = "Partial closure signals — insufficient for confident closed classification"
            elif source_count == 0:
                status = "uncertain"
                confidence = 0.30
                review_needed = True
                review_reason = "No fresh evidence found"

        from backend.explainability.explanation_generator import generate_explanation

        record["status"] = status
        record["confidence"] = round(confidence, 3)
        record["review_needed"] = review_needed
        record["review_reason"] = review_reason
        
        # Attach XAI explanation automatically
        try:
            record["xai_explanation"] = generate_explanation(record)
        except Exception as e:
            log.warning(f"Failed to generate XAI for {record.get('detected_name')}: {e}")
            record["xai_explanation"] = None

        return record
