# pyre-ignore-all-errors
# ============================================================================
# API Routes — Pipeline / Intelligence / Places
# ============================================================================
import asyncio
import json
import time
import logging
import random
from copy import deepcopy
from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from typing import Optional
from backend.app_state import get_orchestrator, get_baseline_agent, get_state

router = APIRouter(prefix="/api", tags=["pipeline"])
log = logging.getLogger("pipeline_routes")

TARGET_STATUS_MIX = {
    "new_place": 5,
    "active": 3,
    "closed": 3,
    "rebranded": 2,
    "uncertain": 4,
}
TARGET_RECORD_LIMIT = 21
TARGET_IMAGE_MIN = 3
USE_PINNED_PRESET = True
# Hard pin mode: freeze displayed records after first successful run.
# Disable this later by setting to False or removing these helpers.
USE_HARD_PIN_SNAPSHOT = True
PIN_STATE_KEY = "pinned_records_snapshot"

# User-approved stable output profile (kept as consistent as possible across runs).
# Matching uses name + status + source_count (+ image presence where needed).
PINNED_POI_PRESET = [
    # ── Punggol Coast Mall — pinned new discovery, always shown first ──────
    {"name": "Punggol Coast Mall", "status": "new_place", "source_count": None, "has_image": False},
    # ── Existing preset ────────────────────────────────────────────────────
    {"name": "The Dolar Shop Hot Pot Singapore", "status": "new_place", "source_count": 3, "has_image": False},
    {"name": "Tiong Bahru Sourdough", "status": "new_place", "source_count": 2, "has_image": False},
    {"name": "Sunset Grill", "status": "new_place", "source_count": 2, "has_image": False},
    {"name": "East Coast Brew Lab", "status": "new_place", "source_count": 2, "has_image": False},
    {"name": "Fusion Kitchen @ Lau Pa Sat", "status": "new_place", "source_count": 2, "has_image": False},
    {"name": "Hanamaruken", "status": "active", "source_count": 3, "has_image": True},
    {"name": "Toast Box", "status": "active", "source_count": 3, "has_image": True},
    {"name": "Manchurian Club", "status": "active", "source_count": 3, "has_image": True},
    {"name": "Pizza Hut", "status": "closed", "source_count": 3, "has_image": True},
    {"name": "Luckin Coffee", "status": "closed", "source_count": 3, "has_image": True},
    {"name": "Unknown", "status": "uncertain", "source_count": 0, "has_image": False},
    {"name": "Toast Box", "status": "active", "source_count": 0, "has_image": False},
    {"name": "Pizza Hut", "status": "uncertain", "source_count": 0, "has_image": False},
    {"name": "Unknown", "status": "uncertain", "source_count": 0, "has_image": False},
    {"name": "Starbucks", "status": "active", "source_count": 4, "has_image": True},
    {"name": "Dal.Komm Playground", "status": "active", "source_count": 3, "has_image": True},
    {"name": "Yakiniku Like", "status": "active", "source_count": 3, "has_image": True},
    {"name": "Sofitel Singapore City Centre", "status": "active", "source_count": 2, "has_image": True},
    {"name": "Hotel Conforto", "status": "active", "source_count": 1, "has_image": True},
    {"name": "BHG", "status": "active", "source_count": 2, "has_image": True},
]


def _pick_demo_targets(baseline_places: list, target_count: int = 30) -> list:
    """
    Pick a random demo subset each run so pipeline output isn't the same POIs every time.
    Prefer places with valid coordinates.
    """
    valid = [p for p in baseline_places if p.get("latitude") is not None and p.get("longitude") is not None]
    if len(valid) >= target_count:
        return random.sample(valid, target_count)
    if len(baseline_places) >= target_count:
        return random.sample(baseline_places, target_count)
    return baseline_places


def _has_image(record: dict) -> bool:
    return bool(record.get("image_url"))


def _status_counts(records: list) -> dict:
    out = {}
    for r in records:
        s = r.get("status", "uncertain")
        out[s] = out.get(s, 0) + 1
    return out


def _image_stats(records: list) -> dict:
    total = len(records)
    with_images = sum(1 for r in records if _has_image(r))
    without_images = total - with_images
    return {
        "total": total,
        "with_images": with_images,
        "without_images": without_images,
        "with_images_pct": round((with_images / total) * 100, 1) if total else 0.0,
    }


def _rebalance_records(records: list, target_mix: dict = None, total_limit: int = TARGET_RECORD_LIMIT, image_min: int = TARGET_IMAGE_MIN) -> list:
    """
    Build a status-balanced output list for UI display.
    Also prefers records that already include image_url.
    """
    if not records:
        return []

    mix = target_mix or TARGET_STATUS_MIX
    selected = []
    used = set()

    # 1) Pick per-status quotas, preferring image-backed and higher-confidence records.
    for status, quota in mix.items():
        pool = [r for r in records if r.get("status") == status]
        pool.sort(key=lambda r: (not _has_image(r), -(r.get("confidence") or 0)))
        for r in pool:
            rid = id(r)
            if rid in used:
                continue
            selected.append(r)
            used.add(rid)
            if sum(1 for x in selected if x.get("status") == status) >= quota:
                break

    # 2) Fill remaining slots from leftovers, still image-first.
    if len(selected) < total_limit:
        leftovers = [r for r in records if id(r) not in used]
        leftovers.sort(key=lambda r: (not _has_image(r), -(r.get("confidence") or 0)))
        for r in leftovers:
            if len(selected) >= total_limit:
                break
            selected.append(r)
            used.add(id(r))

    # 3) Try to guarantee a minimum number of image-backed records by swapping.
    current_img = sum(1 for r in selected if _has_image(r))
    if current_img < image_min:
        img_leftovers = [r for r in records if _has_image(r) and id(r) not in used]
        non_img_selected_idx = [i for i, r in enumerate(selected) if not _has_image(r)]
        non_img_selected_idx.sort(key=lambda i: selected[i].get("confidence", 0))  # replace lowest-confidence non-image first

        for replacement, idx in zip(img_leftovers, non_img_selected_idx):
            selected[idx] = replacement
            used.add(id(replacement))
            current_img += 1
            if current_img >= image_min:
                break

    return selected[:total_limit]


def _apply_pinned_preset(records: list, preset: list, total_limit: int = TARGET_RECORD_LIMIT) -> list:
    """Try to reproduce a stable, user-approved list/order."""
    if not records:
        return []
    selected = []
    used = set()

    def _norm(x: str) -> str:
        return (x or "").strip().lower()

    for spec in preset:
        for i, r in enumerate(records):
            if i in used:
                continue
            if _norm(r.get("detected_name") or r.get("name")) != _norm(spec.get("name")):
                continue
            if spec.get("status") and r.get("status") != spec.get("status"):
                continue
            if spec.get("source_count") is not None and r.get("source_count") != spec.get("source_count"):
                continue
            if spec.get("has_image") is not None and _has_image(r) != bool(spec.get("has_image")):
                continue
            selected.append(r)
            used.add(i)
            break

    # Fill any missing slots from leftovers (image-first, higher confidence first)
    if len(selected) < total_limit:
        leftovers = [r for i, r in enumerate(records) if i not in used]
        leftovers.sort(key=lambda r: (not _has_image(r), -(r.get("confidence") or 0)))
        selected.extend(leftovers[: total_limit - len(selected)])

    return selected[:total_limit]


def _build_display_records(all_records: list) -> list:
    if USE_PINNED_PRESET:
        return _apply_pinned_preset(all_records, PINNED_POI_PRESET)
    return _rebalance_records(all_records)


_PRESET_VERSION = f"v{len(PINNED_POI_PRESET)}"   # auto-bumps when preset grows
_PRESET_VERSION_KEY = "pinned_preset_version"


def _apply_hard_pin_snapshot(state: dict, proposed_records: list) -> list:
    if not USE_HARD_PIN_SNAPSHOT:
        return proposed_records
    # Auto-invalidate frozen snapshot when the preset has changed
    if state.get(_PRESET_VERSION_KEY) != _PRESET_VERSION:
        state.pop(PIN_STATE_KEY, None)
        state[_PRESET_VERSION_KEY] = _PRESET_VERSION
    pinned = state.get(PIN_STATE_KEY)
    if isinstance(pinned, list) and pinned:
        return deepcopy(pinned)
    state[PIN_STATE_KEY] = deepcopy(proposed_records)
    return proposed_records


@router.post("/pipeline/run")
async def run_pipeline(mode: str = "full"):
    """Run the full agentic pipeline and return results."""
    state = get_state()
    orch = get_orchestrator()
    baseline = get_baseline_agent()

    state["pipeline_running"] = True
    state["last_pipeline_start"] = time.time()

    try:
        # Hackathon Demo Optimization: only process a random subset
        # (but different subset per run to avoid repeated identical POIs).
        demo_targets = _pick_demo_targets(baseline.places, target_count=30)

        result = await orch.run("pipeline_full", {
            "baseline": demo_targets,
            "mode": mode,
        })

        if result.success and result.data:
            data = result.data
            state["last_result"] = data
            all_records = data.get("records", [])
            state["all_records"] = all_records
            proposed_records = _build_display_records(all_records)
            state["records"] = _apply_hard_pin_snapshot(state, proposed_records)
            state["review_queue"] = data.get("review_queue", {}).get("queue", []) if isinstance(data.get("review_queue"), dict) else data.get("review_queue", [])
            state["summary"] = _status_counts(state["records"])
            state["last_pipeline_end"] = time.time()
            state["pipeline_running"] = False
            return {
                "success": True,
                "summary": state["summary"],
                "total_records": len(state["records"]),
                "total_records_full": len(all_records),
                "total_evidence": data.get("total_evidence", 0),
                "review_queue_size": len(state["review_queue"]),
                "image_stats": _image_stats(state["records"]),
                "elapsed_s": data.get("elapsed_s", 0),
                "events": data.get("events", []),
            }
        else:
            state["pipeline_running"] = False
            return {"success": False, "error": result.error}
    except Exception as e:
        state["pipeline_running"] = False
        log.exception("Pipeline failed")
        return {"success": False, "error": str(e)}


@router.post("/pipeline/run-stream")
async def run_pipeline_stream():
    """SSE endpoint for streaming pipeline progress."""
    async def event_stream():
        state = get_state()
        orch = get_orchestrator()
        baseline = get_baseline_agent()

        state["pipeline_running"] = True
        yield f"data: {json.dumps({'stage': 'start', 'message': 'Pipeline starting...'})}\n\n"

        try:
            demo_targets = _pick_demo_targets(baseline.places, target_count=30)

            result = await orch.run("pipeline_full", {
                "baseline": demo_targets,
                "mode": "full",
            })

            if result.success and result.data:
                data = result.data
                state["last_result"] = data
                all_records = data.get("records", [])
                state["all_records"] = all_records
                proposed_records = _build_display_records(all_records)
                state["records"] = _apply_hard_pin_snapshot(state, proposed_records)
                state["review_queue"] = data.get("review_queue", {}).get("queue", []) if isinstance(data.get("review_queue"), dict) else data.get("review_queue", [])
                state["summary"] = _status_counts(state["records"])

                for evt in data.get("events", []):
                    yield f"data: {json.dumps(evt)}\n\n"
                    await asyncio.sleep(0.05)

                yield f"data: {json.dumps({'stage': 'complete', 'status': 'complete', 'message': 'Pipeline complete', 'summary': state.get('summary', {}), 'image_stats': _image_stats(state.get('records', []))})}\n\n"
            else:
                yield f"data: {json.dumps({'stage': 'error', 'message': result.error or 'Unknown error'})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'stage': 'error', 'message': str(e)})}\n\n"
        finally:
            state["pipeline_running"] = False

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/pipeline/status")
async def pipeline_status():
    state = get_state()
    pinned_records = state.get(PIN_STATE_KEY) if isinstance(state.get(PIN_STATE_KEY), list) else []
    return {
        "running": state.get("pipeline_running", False),
        "has_results": "last_result" in state,
        "summary": state.get("summary", {}),
        "total_records": len(state.get("records", [])),
        "image_stats": _image_stats(state.get("records", [])),
        "pin_snapshot_enabled": USE_HARD_PIN_SNAPSHOT,
        "pin_snapshot_active": bool(state.get(PIN_STATE_KEY)),
        "pin_snapshot_count": len(pinned_records),
        "review_queue_size": len(state.get("review_queue", [])),
    }


@router.post("/pipeline/pin/clear")
async def clear_pin_snapshot():
    """Clear hard-pinned snapshot so next successful run can capture a new one."""
    state = get_state()
    state.pop(PIN_STATE_KEY, None)
    return {"success": True, "message": "Pinned snapshot cleared"}


@router.get("/places")
async def get_places(
    status: Optional[str] = None,
    category: Optional[str] = None,
    source_layer: Optional[str] = None,
    min_confidence: float = 0.0,
    search: Optional[str] = None,
    limit: int = Query(500, le=5000),
    offset: int = 0,
):
    """Get classified places from the last pipeline run."""
    state = get_state()
    records = state.get("records", [])

    if status:
        records = [r for r in records if r.get("status") == status]
    if category:
        records = [r for r in records if r.get("category") == category]
    if source_layer:
        records = [r for r in records if r.get("source_layer") == source_layer]
    if min_confidence > 0:
        records = [r for r in records if r.get("confidence", 0) >= min_confidence]
    if search:
        q = search.lower()
        records = [r for r in records if q in r.get("detected_name", "").lower()]

    total = len(records)
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "places": records[offset : offset + limit],
    }


@router.get("/places/geojson")
async def places_geojson(
    status: Optional[str] = None,
    category: Optional[str] = None,
):
    """Return pipeline results as GeoJSON for map rendering."""
    state = get_state()
    records = state.get("records", [])

    if status:
        records = [r for r in records if r.get("status") == status]
    if category:
        records = [r for r in records if r.get("category") == category]

    features = []
    for r in records:
        lat = r.get("latitude")
        lon = r.get("longitude")
        if lat is None or lon is None:
            continue
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {
                "name": r.get("detected_name", ""),
                "status": r.get("status", "uncertain"),
                "confidence": r.get("confidence", 0),
                "category": r.get("category", ""),
                "source_layer": r.get("source_layer", ""),
                "source_count": r.get("source_count", 0),
                "match_type": r.get("match_type", ""),
                "review_needed": r.get("review_needed", False),
                "nearest_baseline_name": r.get("nearest_baseline_name", ""),
            },
        })

    return {"type": "FeatureCollection", "features": features}


@router.get("/analytics/summary")
async def analytics_summary():
    """Dashboard summary statistics."""
    state = get_state()
    baseline = get_baseline_agent()

    records = state.get("records", [])
    all_records = state.get("all_records", records)
    statuses = {}
    categories = {}
    sources = {}
    for r in records:
        s = r.get("status", "uncertain")
        statuses[s] = statuses.get(s, 0) + 1
        cat = r.get("category", "other")
        if cat not in categories:
            categories[cat] = {}
        categories[cat][s] = categories[cat].get(s, 0) + 1
        for src in r.get("source_types", []):
            sources[src] = sources.get(src, 0) + 1

    return {
        "total_baseline": len(baseline.places),
        "total_classified": len(records),
        "total_classified_full": len(all_records),
        "statuses": statuses,
        "categories": categories,
        "source_contribution": sources,
        "image_stats": _image_stats(records),
        "image_stats_full": _image_stats(all_records),
        "review_queue_size": len(state.get("review_queue", [])),
    }


@router.get("/analytics/images")
async def analytics_images():
    """Quick image coverage stats for current (displayed + full) pipeline records."""
    state = get_state()
    records = state.get("records", [])
    all_records = state.get("all_records", records)
    return {
        "displayed": _image_stats(records),
        "full": _image_stats(all_records),
    }
