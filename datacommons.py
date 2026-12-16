from __future__ import annotations

from dataclasses import dataclass

from . import config


@dataclass
class DCInfo:
    exists: bool
    name: str = ""


class DataCommonsClient:
    """Uses the same internal endpoint as the original app. It is undocumented and may change;
    errors are raised (LookupFailed) so they show as 'lookup failed', never as 'not a node'."""

    def __init__(self, http):
        self.http = http

    def fetch(self, qids) -> dict[str, DCInfo]:
        ids = sorted({q for q in qids if q})
        out: dict[str, DCInfo] = {}
        for i in range(0, len(ids), 50):
            batch = ids[i:i + 50]
            data = self.http.post_json(config.DC_NODE_API, {"dcids": [f"wikidataId/{q}" for q in batch], "prop": "name"},
                                       ttl=config.TTL_DC, timeout=25)
            for q in batch:
                vals = data.get(f"wikidataId/{q}")
                if isinstance(vals, dict):                 # newer shape: {"out": [...]} 
                    vals = vals.get("out") or vals.get("values")
                if isinstance(vals, list) and vals:
                    first = vals[0]
                    out[q] = DCInfo(True, first.get("value", "") if isinstance(first, dict) else str(first))
                else:
                    out[q] = DCInfo(False)
        return out
