"""Central, bounded execution policies. Optional overrides do not require secret edits."""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class BoardPolicy:
    model_timeout: float = 60.0
    transport_retries: int = 1
    retry_backoff: float = 0.5
    run_timeout: float = 1200.0
    max_steps: int = 100


def policy() -> BoardPolicy:
    return BoardPolicy(
        model_timeout=max(1.0, min(180.0, float(os.getenv('FINDOC_BOARD_MODEL_TIMEOUT', '60')))),
        transport_retries=max(0, min(1, int(os.getenv('FINDOC_BOARD_TRANSPORT_RETRIES', '1')))),
        retry_backoff=max(0.0, min(5.0, float(os.getenv('FINDOC_BOARD_RETRY_BACKOFF', '0.5')))),
        run_timeout=max(30.0, min(1200.0, float(os.getenv('FINDOC_BOARD_RUN_TIMEOUT', '1200')))),
    )
