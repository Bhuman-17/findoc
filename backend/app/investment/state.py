"""Persisted shared state. Default last-value channels suit sequential execution.

No append reducers: nodes return complete task/finding maps. Keep keys compatible
with existing SQL checkpoints. Parallel fan-out would require an explicit redesign.
"""
from typing import TypedDict

class BoardState(TypedDict, total=False):
    run_id: str
    request: dict
    tasks: dict[str,dict]
    current: str
    findings: dict[str,dict]
    corrections: int
    correction_evidence: dict[str,str]
    issues: list[str]
    draft: dict
    critique: dict
    status: str
    qa_interrupted: bool
    error: str
    usage: dict
    started: float
