import os
import sys

# Make project root importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..'))

from agent.tools.vision.mapillary_fetcher import fetch_mapillary_images
from agent.tools.vision.satellite_fetcher import fetch_satellite
from agent.tools.vision.yolo_cropper import crop_storefront
from agent.tools.vision.gradcam_analyzer import run_gradcam
from agent.tools.vision.ocr_module import extract_signage_text
from agent.tools.vision.gemini_vision_analyzer import analyze_with_vision

# Vision score is a useful directional signal but should not dominate freshness scoring.
# Street imagery can be years old and is geographically imprecise.
# All final_confidence values from Gemini are already capped at ~0.05–0.08.
_VISION_SCORE_WEIGHT = 0.05  # contribution in any downstream weighted average

_STATUS_SCORES = {
    "ACTIVE": 90,
    "CLOSED_TEMPORARY": 35,
    "CLOSED_PERMANENT": 10,
    "UNDER_CONSTRUCTION": 40,
    "VACANT_LOT": 15,
    "DIFFERENT_BUSINESS": 50,
    "UNCLEAR": 50,
}

_NULL_VISION = {
    "vision_score": -1,
    "mapillary_result": {},
    "satellite_result": {},
    "yolo_result": {},
    "gradcam_result": {},
    "ocr_result": {},
    "gemini_result": {},
    "storefront_status": "UNCLEAR",
    "final_confidence": 0.0,
    "recency_weight": 0.0,
    "age_label": "No image available",
    "image_path": None,
    "image_url": None,
    "gradcam_overlay_b64": None,
    "gradcam_pure_b64": None,
    "satellite_image_path": None,
    "vision_available": False,
    "vision_error": None,
}


def run_vision_pipeline(poi: dict) -> dict:
    """
    Orchestrates all vision tools for a single POI.

    poi keys: osm_id, name, lat, lon, category
    Returns vision_result dict. Never raises — all errors are captured.

    NOTE: vision_score (0-100) is a directional signal only.
    final_confidence is capped very low (≤0.08) — do not over-weight this in scoring.
    """
    result = dict(_NULL_VISION)

    osm_id = str(poi.get("osm_id", "unknown"))
    name = poi.get("name", "")
    lat = float(poi.get("lat", 0))
    lon = float(poi.get("lon", 0))
    category = poi.get("category", "")

    try:
        # ── Step 1: Mapillary image ───────────────────────────────────────
        mapillary_result = fetch_mapillary_images(lat, lon, osm_id=osm_id)
        result["mapillary_result"] = mapillary_result
        result["image_path"] = mapillary_result.get("image_path")
        result["image_url"] = mapillary_result.get("image_url")
        result["recency_weight"] = mapillary_result.get("recency_weight", 0.15)
        result["age_label"] = mapillary_result.get("age_label", "Unknown")

        # ── Step 2: Satellite imagery (always run, independent of Mapillary) ──
        satellite_result = {}
        try:
            satellite_result = fetch_satellite(lat, lon, osm_id=osm_id)
        except Exception as e:
            print(f"[vision_pipeline] Satellite fetch error (non-fatal): {e}")
            satellite_result = {
                "satellite_score": 50,
                "construction_signal": False,
                "error": str(e),
            }
        result["satellite_result"] = satellite_result
        result["satellite_image_path"] = satellite_result.get("satellite_image_path")

        if not mapillary_result.get("found"):
            result["vision_available"] = False
            result["vision_score"] = -1
            result["vision_error"] = "No Mapillary image found near POI"
            return result

        image_path = mapillary_result["image_path"]
        recency_weight = mapillary_result["recency_weight"]
        captured_at = mapillary_result.get("captured_at", "unknown")
        age_label = mapillary_result.get("age_label", "")

        # ── Step 3: YOLO crop ─────────────────────────────────────────────
        yolo_result = {}
        crop_path = None
        try:
            yolo_result = crop_storefront(image_path, osm_id=osm_id)
            crop_path = yolo_result.get("crop_path")
        except Exception as e:
            print(f"[vision_pipeline] YOLO error (non-fatal): {e}")
            yolo_result = {"crop_method": "failed", "error": str(e)}
        result["yolo_result"] = yolo_result

        analysis_path = crop_path if crop_path and os.path.exists(crop_path) else image_path

        # ── Step 4a: GradCAM ──────────────────────────────────────────────
        gradcam_result = {}
        try:
            gradcam_result = run_gradcam(analysis_path, osm_id=osm_id)
        except Exception as e:
            print(f"[vision_pipeline] GradCAM error (non-fatal): {e}")
            gradcam_result = {"gradcam_overlay_b64": None, "attention_reliable": False, "error": str(e)}
        result["gradcam_result"] = gradcam_result
        result["gradcam_overlay_b64"] = gradcam_result.get("gradcam_overlay_b64")
        result["gradcam_pure_b64"] = gradcam_result.get("gradcam_pure_b64")

        # ── Step 4b: OCR ──────────────────────────────────────────────────
        ocr_result = {}
        try:
            ocr_result = extract_signage_text(analysis_path, osm_name=name)
        except Exception as e:
            print(f"[vision_pipeline] OCR error (non-fatal): {e}")
            ocr_result = {"closure_signal_strength": 0.0, "raw_texts": [], "error": str(e)}
        result["ocr_result"] = ocr_result

        # ── Step 4c: Gemini vision ────────────────────────────────────────
        gemini_result = {}
        try:
            gemini_result = analyze_with_vision(
                image_path=analysis_path,
                osm_name=name,
                osm_category=category,
                captured_at=captured_at,
                age_label=age_label,
                satellite_result=satellite_result,
                recency_weight=recency_weight,
            )
        except Exception as e:
            print(f"[vision_pipeline] Gemini error (non-fatal): {e}")
            gemini_result = {
                "storefront_status": "UNCLEAR",
                "confidence": 0.03,
                "final_confidence": 0.03,
                "error": str(e),
            }
        result["gemini_result"] = gemini_result

        # ── Step 5: Vision score ──────────────────────────────────────────
        storefront_status = gemini_result.get("storefront_status", "UNCLEAR")
        base_score = _STATUS_SCORES.get(storefront_status, 50)

        # Apply recency weight — old images get heavily discounted
        weighted_score = base_score * recency_weight

        # OCR closure penalty
        if ocr_result.get("closure_signal_strength", 0) > 0.7:
            weighted_score *= 0.5

        # Satellite construction penalty
        if satellite_result.get("construction_signal", False):
            weighted_score *= 0.4

        vision_score = max(0, min(100, int(weighted_score)))

        result["vision_score"] = vision_score
        result["storefront_status"] = storefront_status
        result["final_confidence"] = gemini_result.get("final_confidence", 0.03)
        result["vision_available"] = True
        result["vision_error"] = None

        return result

    except Exception as e:
        print(f"[vision_pipeline] run_vision_pipeline critical error: {e}")
        result["vision_error"] = str(e)
        result["vision_available"] = False
        return result


if __name__ == "__main__":
    test_pois = [
        {
            "osm_id": "orchard_test_001",
            "name": "Orchard Road Restaurant",
            "lat": 1.3040,
            "lon": 103.8318,
            "category": "restaurant",
        },
        {
            "osm_id": "punggol_test_001",
            "name": "Punggol Shop",
            "lat": 1.4050,
            "lon": 103.9020,
            "category": "shop",
        },
    ]

    for poi in test_pois:
        print(f"\n{'='*60}")
        print(f"POI: {poi['name']}")
        print(f"{'='*60}")
        r = run_vision_pipeline(poi)
        print(f"  vision_available   : {r['vision_available']}")
        print(f"  vision_score       : {r['vision_score']}")
        print(f"  storefront_status  : {r['storefront_status']}")
        print(f"  final_confidence   : {r['final_confidence']}  ← intentionally very low")
        print(f"  age_label          : {r['age_label']}")
        print(f"  recency_weight     : {r['recency_weight']}")
        print(f"  satellite_signal   : {r['satellite_result'].get('construction_signal')}")
        print(f"  ocr_texts          : {r['ocr_result'].get('raw_texts', [])[:3]}")
        print(f"  gradcam_reliable   : {r['gradcam_result'].get('attention_reliable')}")
        print(f"  vision_error       : {r['vision_error']}")
