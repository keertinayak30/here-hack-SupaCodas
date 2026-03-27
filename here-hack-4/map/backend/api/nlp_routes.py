# pyre-ignore-all-errors
# ============================================================================
# API Routes — NLP Search (Groq-powered semantic POI matching)
# ============================================================================
import json
import logging
import re
from typing import Any, Dict, List

import httpx
from fastapi import APIRouter
from pydantic import BaseModel, Field

from backend.app_state import get_state
from backend.config import settings

router = APIRouter(prefix="/api", tags=["nlp"])
log = logging.getLogger("nlp_routes")


class NLPSearchRequest(BaseModel):
    query: str = Field(min_length=2)
    limit: int = Field(default=10, ge=1, le=50)
    use_full: bool = False


def _compact_record(r: Dict[str, Any], idx: int) -> Dict[str, Any]:
    return {
        "idx": idx,
        "name": r.get("detected_name") or r.get("name") or "",
        "category": r.get("category") or "",
        "address": r.get("address") or "",
        "status": r.get("status") or "uncertain",
        "source_layer": r.get("source_layer") or "",
        "latitude": r.get("latitude"),
        "longitude": r.get("longitude"),
    }


def _extract_json(content: str) -> Dict[str, Any]:
    content = content.strip()
    if "```" in content:
        parts = content.split("```")
        content = parts[1] if len(parts) > 1 else content
        if content.startswith("json"):
            content = content[4:]
        content = content.strip()
    start = content.find("{")
    end = content.rfind("}")
    if start != -1 and end != -1 and end > start:
        content = content[start:end + 1]
    try:
        return json.loads(content)
    except Exception:
        return {}


async def _groq_rank(query: str, places: List[Dict[str, Any]], limit: int) -> Dict[str, Any]:
    if not settings.groq_api_key:
        return {"ok": False, "error": "GROQ_API_KEY not set"}

    prompt = (
        "You are a geospatial POI matcher. "
        "Given a user query and POI candidates, return ONLY JSON:\n"
        "{\n"
        '  "interpretation": "short intent understanding",\n'
        '  "match_indexes": [list of idx values best matching the query, ranked],\n'
        '  "reason": "short rationale"\n'
        "}\n"
        "Rules:\n"
        "- Use only provided idx values.\n"
        "- Prioritize semantic meaning (e.g., 'veg restaurant' => vegetarian/vegan/plant-based restaurants).\n"
        "- For 'near <place>' queries, use name/address proximity hints from candidates.\n"
        f"- Return at most {limit} indexes.\n"
    )

    payload = {
        "model": settings.groq_model,
        "messages": [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": json.dumps(
                    {"query": query, "candidates": places},
                    ensure_ascii=False,
                ),
            },
        ],
        "temperature": 0.1,
        "max_tokens": 800,
    }
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
        parsed = _extract_json(content)
        idxs = parsed.get("match_indexes") or []
        if not isinstance(idxs, list):
            idxs = []
        idxs = [int(i) for i in idxs if isinstance(i, (int, float, str)) and str(i).isdigit()]
        return {
            "ok": True,
            "interpretation": parsed.get("interpretation", ""),
            "reason": parsed.get("reason", ""),
            "indexes": idxs[:limit],
        }
    except Exception as e:
        log.warning(f"Groq NLP failed, fallback to lexical: {e}")
        return {"ok": False, "error": str(e)}


def _fallback_rank(query: str, places: List[Dict[str, Any]], limit: int) -> Dict[str, Any]:
    q = query.lower().strip()
    q_tokens = [t for t in re.split(r"[^a-z0-9]+", q) if t]

    veg_alias = {"veg", "vegan", "vegetarian", "plant", "plantbased", "plant-based"}
    wants_veg = any(t in veg_alias for t in q_tokens)

    scored = []
    for p in places:
        text = f"{p.get('name','')} {p.get('category','')} {p.get('address','')} {p.get('source_layer','')}".lower()
        score = 0
        for t in q_tokens:
            if t in text:
                score += 2
        if "restaurant" in q and "restaurant" in text:
            score += 3
        if "hotel" in q and "hotel" in text:
            score += 3
        if wants_veg and ("veg" in text or "vegan" in text or "vegetarian" in text):
            score += 4
        if score > 0:
            scored.append((score, p["idx"]))

    scored.sort(key=lambda x: -x[0])
    return {
        "ok": True,
        "interpretation": "Keyword-based fallback ranking",
        "reason": "Groq unavailable or no structured result",
        "indexes": [idx for _, idx in scored[:limit]],
    }


@router.post("/nlp/search")
async def nlp_search(req: NLPSearchRequest):
    state = get_state()
    records = state.get("all_records") if req.use_full else state.get("records", [])
    records = records or []
    compact = [_compact_record(r, i) for i, r in enumerate(records)]

    if not compact:
        return {
            "success": True,
            "query": req.query,
            "interpretation": "No POIs available yet",
            "reason": "Run pipeline first",
            "matches": [],
            "used_model": "none",
        }

    llm = await _groq_rank(req.query, compact, req.limit)
    ranking = llm if llm.get("ok") else _fallback_rank(req.query, compact, req.limit)

    indexes = ranking.get("indexes", [])
    matches = []
    for i in indexes:
        if 0 <= i < len(records):
            matches.append(records[i])

    return {
        "success": True,
        "query": req.query,
        "interpretation": ranking.get("interpretation", ""),
        "reason": ranking.get("reason", ""),
        "matches": matches,
        "used_model": "groq" if llm.get("ok") else "fallback",
        "candidate_count": len(records),
    }
