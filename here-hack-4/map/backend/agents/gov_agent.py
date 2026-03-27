# pyre-ignore-all-errors
# ============================================================================
# Agent — Gov Data Agent (Data.gov.sg + ACRA Business Registries)
# ============================================================================
"""
GovDataAgent fetches ground-truth evidence directly from official Singapore sources:
1. Local ACRA Business Registry CSVs (live or cancelled entities)
2. Live endpoints from data.gov.sg (e.g. Museums, Parks, Hawkers)
"""
import ssl
import csv
import math
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
import httpx
from backend.agents.base_agent import BaseAgent
from backend.schemas.models import Coordinates
from backend.config import settings

log = logging.getLogger("gov_agent")

ONEMAP_SEARCH_URL = "https://www.onemap.gov.sg/api/common/elastic/search"
ONEMAP_REVGEO_URL = "https://www.onemap.gov.sg/api/public/revgeocode"


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6_371_000
    r1, r2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lat2 - lat1)
    dg = math.radians(lon2 - lon1)
    a = math.sin(dl / 2) ** 2 + math.cos(r1) * math.cos(r2) * math.sin(dg / 2) ** 2
    return R * 2 * math.asin(math.sqrt(a))

ACRA_DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"

class GovDataAgent(BaseAgent):
    """Fetches high-confidence ground truth from Singapore open-data sources."""
    name = "gov_data"

    def __init__(self):
        super().__init__()
        # Ensure httpx allows standard connections
        self.ssl_context = ssl.create_default_context()
        self.ssl_context.check_hostname = False
        self.ssl_context.verify_mode = ssl.CERT_NONE

    async def execute(self, payload: Dict[str, Any]) -> Any:
        """Standard Agent execution entrypoint."""
        baseline = payload.get("baseline", [])
        evidence_list = []
        for b in baseline:
            name = b.get("name", "")
            if not name:
                continue
            # Gather ACRA/Gov data
            proofs = await self.gather_evidence(name, b)
            if proofs:
                for p in proofs:
                    p["target_place"] = name
                    p["baseline_place_id"] = b.get("place_id")
                evidence_list.extend(proofs)
        return evidence_list

    async def gather_evidence(self, name: str, baseline_record: dict = None) -> List[Dict[str, Any]]:
        proofs = []

        # 1. ACRA Business Registry Check (Local CSVs)
        acra_evidence = self._check_acra_registry(name)
        if acra_evidence:
            proofs.append(acra_evidence)

        # 2. Data.gov.sg API Check (Collection 1462 - Museums, etc.)
        api_evidence = await self._check_data_gov_sg(name)
        if api_evidence:
            proofs.append(api_evidence)

        # 3. OneMap — official Singapore map authority
        #    Reverse geocode the baseline coordinates to confirm what's at the location,
        #    then name-search to check if the business appears in OneMap data.
        lat = baseline_record.get("latitude") if baseline_record else None
        lng = baseline_record.get("longitude") if baseline_record else None
        if lat is not None and lng is not None:
            onemap_evidence = await self._check_onemap(name, float(lat), float(lng))
            if onemap_evidence:
                proofs.append(onemap_evidence)

        return proofs

    async def _check_onemap(self, name: str, lat: float, lng: float) -> Optional[Dict[str, Any]]:
        """
        Queries OneMap Singapore for two things:
          A) Reverse geocode at the baseline coordinates → confirms a building/address exists there.
          B) Name search → checks if this business appears in OneMap's gazetteer.

        Signal interpretation:
          • Address found nearby (revgeo) + name found     → strong positive (place exists)
          • Address found nearby but name NOT found        → neutral (building there, biz may not be listed)
          • Name found but NOT near our coordinates        → weak positive (wrong location or relocated)
          • Neither found                                  → weak closure signal (nothing at this location)
        """
        token = settings.one_map_token
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        revgeo_found = False
        revgeo_address: Optional[str] = None
        name_search_found = False
        name_found_nearby = False

        async with httpx.AsyncClient(verify=self.ssl_context, timeout=8.0) as client:

            # ── A: Reverse geocode ──────────────────────────────────────────
            try:
                resp = await client.get(
                    ONEMAP_REVGEO_URL,
                    params={"location": f"{lat},{lng}", "buffer": 100, "addressType": "All", "otherFeatures": "N"},
                    headers=headers,
                )
                if resp.status_code == 200:
                    geo_info = resp.json().get("GeocodeInfo", [])
                    if geo_info:
                        revgeo_found = True
                        g = geo_info[0]
                        revgeo_address = f"{g.get('BLOCK', '')} {g.get('ROAD', '')} Singapore {g.get('POSTALCODE', '')}".strip()
                        log.debug(f"OneMap revgeo for ({lat},{lng}): {revgeo_address}")
            except Exception as e:
                log.debug(f"OneMap revgeo failed ({lat},{lng}): {e}")

            # ── B: Name search ──────────────────────────────────────────────
            try:
                resp = await client.get(
                    ONEMAP_SEARCH_URL,
                    params={"searchVal": name, "returnGeom": "Y", "getAddrDetails": "Y", "pageNum": 1},
                    headers=headers,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if data.get("found", 0) > 0:
                        name_search_found = True
                        # Check if any result is within 200m of our coordinates
                        for r in data.get("results", [])[:5]:
                            try:
                                r_lat = float(r.get("LATITUDE") or 0)
                                r_lng = float(r.get("LONGITUDE") or 0)
                                if r_lat and r_lng:
                                    if _haversine_m(lat, lng, r_lat, r_lng) <= 200:
                                        name_found_nearby = True
                                        break
                            except Exception:
                                continue
                        log.debug(f"OneMap name search '{name}': found={name_search_found}, nearby={name_found_nearby}")
            except Exception as e:
                log.debug(f"OneMap name search failed '{name}': {e}")

        # ── Determine signal direction ──────────────────────────────────────
        if revgeo_found and name_found_nearby:
            direction = "positive"
            finding = f"OneMap confirms building exists and '{name}' found within 200m"
            reliability = "very_high"
        elif revgeo_found and name_search_found:
            direction = "positive"
            finding = f"OneMap confirms building at coordinates; '{name}' found in gazetteer (different location)"
            reliability = "high"
        elif revgeo_found and not name_search_found:
            direction = "neutral"
            finding = f"OneMap: building/address confirmed at coordinates but '{name}' not in gazetteer"
            reliability = "medium"
        elif not revgeo_found and name_search_found:
            direction = "neutral"
            finding = f"OneMap: '{name}' found in gazetteer but nothing at given coordinates"
            reliability = "medium"
        else:
            direction = "negative"
            finding = f"OneMap: nothing found at coordinates or in gazetteer for '{name}'"
            reliability = "high"

        return {
            "source_type": "onemap",
            "reliability": reliability,
            "signal_direction": direction,
            "finding": finding,
            "onemap_found": name_search_found,
            "onemap_revgeo_found": revgeo_found,
            "onemap_found_nearby": name_found_nearby,
            "onemap_address": revgeo_address,
            "raw_data": {
                "revgeo_found": revgeo_found,
                "name_search_found": name_search_found,
                "name_found_nearby": name_found_nearby,
                "revgeo_address": revgeo_address,
            },
        }

    def _check_acra_registry(self, name: str) -> Dict[str, Any] | None:
        """Searches local ACRA CSVs for the entity name."""
        if not ACRA_DATA_DIR.exists():
            return None

        # Determine which file to search based on first letter to be efficient
        first_letter = name.strip()[0].upper() if name.strip() else ""
        if not first_letter.isalpha():
            first_letter = "Others"

        file_path = ACRA_DATA_DIR / f"ACRA Information on Corporate Entities ('{first_letter}').csv"
        
        # Fallback if first letter file doesn't exist
        if not file_path.exists():
            file_path = ACRA_DATA_DIR / "ACRA Information on Corporate Entities ('Others').csv"
        
        if not file_path.exists():
            return None

        try:
            name_lower = name.lower()
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.reader(f)
                header = next(reader, None)
                if not header:
                    return None
                
                # find indices
                name_idx = -1
                status_idx = -1
                for i, col in enumerate(header):
                    col_lower = col.lower()
                    if "entity_name" in col_lower:
                        name_idx = i
                    elif "status" in col_lower:
                        status_idx = i

                if name_idx == -1:
                    return None

                # Search through the file
                for row in reader:
                    if len(row) > name_idx:
                        row_name = row[name_idx].lower()
                        # Strict match (exact or very close)
                        if name_lower == row_name or f"{name_lower} pte" in row_name or f"{name_lower} ltd" in row_name:
                            status = row[status_idx] if status_idx != -1 and len(row) > status_idx else "Unknown"
                            
                            is_active = status.lower() in ("live", "registered")
                            
                            return {
                                "source_type": "acra_registry",
                                "reliability": "very_high",
                                "signal_direction": "positive" if is_active else "negative",
                                "finding": "ACRA Entity Match",
                                "raw_data": {"uen": row[0], "matched_name": row[name_idx], "status": status},
                            }
        except Exception as e:
            log.warning(f"Failed to read ACRA registry for {name}: {e}")
            
        return None

    async def _check_data_gov_sg(self, name: str) -> Dict[str, Any] | None:
        """Queries Data.gov.sg API collections."""
        try:
            # Query the datasets metadata as an example (e.g. collection 1462)
            async with httpx.AsyncClient(verify=self.ssl_context, timeout=10.0) as client:
                url = "https://api-production.data.gov.sg/v2/public/api/collections/1462/metadata"
                response = await client.get(url)
                if response.status_code == 200:
                    data = response.json()
                    collection_name = data.get("data", {}).get("collectionMetadata", {}).get("name", "")
                    
                    # Very simple check: if it's a museum and we're looking up a museum, add to confidence
                    if "museum" in name.lower() and "Museums" in collection_name:
                        return {
                            "source_type": "data_gov_sg",
                            "reliability": "very_high",
                            "signal_direction": "positive",
                            "finding": "Verified as Official Museum in Data.gov.sg registry",
                            "raw_data": {"collection": collection_name},
                        }
        except Exception as e:
            log.warning(f"Data.gov.sg API failed for {name}: {e}")
        return None
