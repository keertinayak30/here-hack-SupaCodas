# pyre-ignore-all-errors
# ============================================================================
# Agent 1 — Master Orchestrator
# ============================================================================
"""
Coordinates all other agents.  Decides which agents to trigger, manages
execution flow, aggregates outputs, and feeds results to fusion/decision.
"""
import asyncio
import logging
import time
from typing import Any, Dict, List
from backend.agents.base_agent import BaseAgent
from backend.schemas.models import AgentResult

log = logging.getLogger("orchestrator")


class OrchestratorAgent(BaseAgent):
    name = "orchestrator"

    def __init__(self):
        # Agent registry — populated at startup by the pipeline
        self._agents: Dict[str, BaseAgent] = {}
        self._results: List[AgentResult] = []
        self._event_log: List[Dict] = []

    def register(self, agent: BaseAgent):
        self._agents[agent.name] = agent

    def _emit(self, stage: str, status: str, msg: str, data: Any = None):
        evt = {"stage": stage, "status": status, "message": msg,
               "elapsed": 0.0, "data": data}
        self._event_log.append(evt)
        log.info(f"[{stage}] {status}: {msg}")
        return evt

    async def execute(self, payload: Dict[str, Any]) -> Any:
        """Full pipeline orchestration."""
        baseline_places = payload.get("baseline", [])
        target_place_ids = payload.get("target_place_ids")  # None = all
        mode = payload.get("mode", "full")  # full | incremental | review_only

        events = []
        t0 = time.time()

        # ── Phase 1: Baseline context ──
        events.append(self._emit("baseline", "running",
                                 f"Baseline loaded: {len(baseline_places)} places"))

        # ── Phase 2: Parallel evidence gathering ──
        evidence_agents = [
            "gov_data", "website_extractor", "delivery_evidence", "listing_evidence",
            "social_evidence", "discussion_evidence", "visual_verification",
            "tripadvisor_evidence",
        ]
        events.append(self._emit("extraction", "running",
                                 f"Dispatching {len(evidence_agents)} evidence agents in parallel"))

        gather_tasks = []
        for agent_name in evidence_agents:
            agent = self._agents.get(agent_name)
            if agent:
                task_id = f"{agent_name}_{int(time.time())}"
                gather_tasks.append(
                    agent.run(task_id, {
                        "baseline": baseline_places,
                        "target_place_ids": target_place_ids,
                    })
                )

        agent_results = await asyncio.gather(*gather_tasks, return_exceptions=True)

        all_evidence = []
        for r in agent_results:
            if isinstance(r, AgentResult) and r.success and r.data:
                all_evidence.extend(r.data if isinstance(r.data, list) else [r.data])
                events.append(self._emit("extraction", "progress",
                                         f"[{r.agent_name}] → {len(r.data) if isinstance(r.data, list) else 1} evidence items"))
            elif isinstance(r, AgentResult):
                events.append(self._emit("extraction", "warning",
                                         f"[{r.agent_name}] failed: {r.error}"))

        events.append(self._emit("extraction", "complete",
                                 f"Total evidence collected: {len(all_evidence)}"))

        # ── Phase 3: Matching ──
        events.append(self._emit("matching", "running", "Running matching agent"))
        matcher = self._agents.get("matching")
        if matcher:
            match_result = await matcher.run("match_run", {
                "baseline": baseline_places,
                "evidence": all_evidence,
            })
            match_data = match_result.data if match_result.success else []
            events.append(self._emit("matching", "complete",
                                     f"Matched {len(match_data)} candidate groups"))
        else:
            match_data = []

        # ── Phase 4: Fusion ──
        events.append(self._emit("fusion", "running", "Running fusion agent"))
        fuser = self._agents.get("fusion")
        if fuser:
            fusion_result = await fuser.run("fusion_run", {
                "matches": match_data,
                "evidence": all_evidence,
                "baseline": baseline_places,
            })
            fused = fusion_result.data if fusion_result.success else []
            events.append(self._emit("fusion", "complete",
                                     f"Fused {len(fused)} intelligence records"))
        else:
            fused = []

        # ── Phase 5: Decision ──
        events.append(self._emit("decision", "running", "Running decision agent"))
        decider = self._agents.get("decision")
        if decider:
            decision_result = await decider.run("decision_run", {
                "records": fused,
                "baseline": baseline_places,
            })
            decided = decision_result.data if decision_result.success else []
            events.append(self._emit("decision", "complete",
                                     f"Classified {len(decided)} records"))
        else:
            decided = []

        # ── Phase 6: Review queue ──
        events.append(self._emit("review", "running",
                                 "Generating review queue for uncertain cases"))
        reviewer = self._agents.get("review")
        if reviewer:
            review_result = await reviewer.run("review_run", {"records": decided})
            queue = review_result.data if review_result.success else []
            events.append(self._emit("review", "complete",
                                     f"Queued {len(queue)} items for human review"))
        else:
            queue = []

        total_elapsed = time.time() - t0
        events.append(self._emit("done", "complete",
                                 f"Pipeline complete in {total_elapsed:.2f}s"))

        # Summaries
        statuses = {}
        for r in decided:
            s = r.get("status", "uncertain") if isinstance(r, dict) else getattr(r, "status", "uncertain")
            statuses[s] = statuses.get(s, 0) + 1

        return {
            "events": events,
            "records": decided,
            "review_queue": queue,
            "summary": statuses,
            "total_evidence": len(all_evidence),
            "elapsed_s": round(total_elapsed, 2),
        }
