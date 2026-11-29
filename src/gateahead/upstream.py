from __future__ import annotations

import os


def railyatri_proxy() -> str | None:
    """Outbound proxy for RailYatri, which refuses requests from some hosting providers' addresses."""
    return os.getenv("GATEAHEAD_RAILYATRI_PROXY", "").strip() or None
