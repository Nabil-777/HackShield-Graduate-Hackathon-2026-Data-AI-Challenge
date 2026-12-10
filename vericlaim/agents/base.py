"""Common contract for Boundary-1 modal agents: isolated, timed, and safe to run in parallel.

Each modal agent is registered as an ``AgentSpec`` whose ``run`` callable returns
``(evidences, error_states)``. ``run_modal_agents`` executes them (in parallel by default),
turns any crash into an explicit ``extraction_failed`` state instead of failing the whole
claim, and returns results and trace steps in the fixed registration order so outputs stay
deterministic regardless of thread scheduling.

Set ``VERICLAIM_PARALLEL=0`` to force sequential execution (useful for debugging).
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from vericlaim.schemas import ErrorState, EvidenceItem, TraceStep

AgentOutput = tuple[list[EvidenceItem], list[ErrorState]]


@dataclass(frozen=True)
class AgentSpec:
    name: str
    run: Callable[[], AgentOutput]


@dataclass
class AgentRun:
    name: str
    evidences: list[EvidenceItem] = field(default_factory=list)
    errors: list[ErrorState] = field(default_factory=list)
    step: TraceStep | None = None


def safe_run(spec: AgentSpec) -> AgentRun:
    """Run one agent; a crash becomes ``extraction_failed`` with status ``error``, never an exception."""
    t0 = time.perf_counter()
    try:
        evidences, errors = spec.run()
        status = "degraded" if errors else "ok"
        notes: list[str] = []
    except Exception as exc:  # noqa: BLE001 - isolation boundary: one agent must not sink the claim
        evidences, errors = [], [ErrorState.EXTRACTION_FAILED]
        status = "error"
        notes = [f"agent_crashed={type(exc).__name__}: {str(exc)[:200]}"]
    step = TraceStep(
        step_name=spec.name,
        duration_ms=round((time.perf_counter() - t0) * 1000, 3),
        status=status,
        error_states=list(errors),
        produced_evidence_ids=[e.evidence_id for e in evidences],
        notes=notes,
    )
    return AgentRun(name=spec.name, evidences=list(evidences), errors=list(errors), step=step)


def parallel_enabled() -> bool:
    return os.getenv("VERICLAIM_PARALLEL", "1").strip().lower() not in {"0", "false", "no", "off"}


def run_modal_agents(specs: list[AgentSpec], *, parallel: bool | None = None) -> list[AgentRun]:
    """Run all agents and return their results in the same order as ``specs``."""
    use_parallel = parallel_enabled() if parallel is None else parallel
    if not use_parallel or len(specs) <= 1:
        return [safe_run(s) for s in specs]
    with ThreadPoolExecutor(max_workers=len(specs), thread_name_prefix="vericlaim-agent") as pool:
        return list(pool.map(safe_run, specs))
