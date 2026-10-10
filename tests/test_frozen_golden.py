"""The retrieval golden set is frozen (ADR-012): any edit needs a new version and an ADR."""

import hashlib
from pathlib import Path

GOLDEN = Path(__file__).resolve().parents[1] / "eval" / "rag" / "golden-v1.yaml"
FROZEN_SHA256 = "f89d833de574880242fb20701f5fb1ce09f2abf64fedb8165966c9c91b64638a"


def test_the_golden_set_is_unchanged_since_it_was_frozen():
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == FROZEN_SHA256
