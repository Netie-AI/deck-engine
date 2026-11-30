import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
EXAMPLES = ROOT / "examples"


def load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.fixture
def policy():
    """Restore the image policy after tests that build the API app (it locks the policy down)."""
    from deck_engine.util import IMAGE_POLICY
    saved = dict(IMAGE_POLICY)
    yield IMAGE_POLICY
    IMAGE_POLICY.clear()
    IMAGE_POLICY.update(saved)
