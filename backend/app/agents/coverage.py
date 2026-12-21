"""Match reviewed grants to individual release combinations."""

import re
from datetime import date
from typing import Any

from app.schemas.contracts import FlagType

ALIASES = {
    "in": "india",
    "us": "united states",
    "usa": "united states",
    "uk": "united kingdom",
    "ca": "canada",
}


def region(value: str) -> str:
    key = value.strip().casefold()
    return ALIASES.get(key, key)


def assess(
    grant: dict[str, Any],
    release: date,
    territory: str,
    channel: str,
    commercial: bool,
    modified: bool,
) -> tuple[FlagType, str] | None:
    """Return the reason this grant cannot establish coverage on its own."""
    start, end = grant.get("start_date"), grant.get("end_date")
    if start and end and start > end:
        return "ambiguous", "The licence dates are inconsistent."
    if end and date.fromisoformat(end) < release:
        return "expired", f"Licence expired on {end}."
    if start and date.fromisoformat(start) > release:
        return "media_not_permitted", f"Licence takes effect on {start}, after release."
    regions = {region(t) for t in re.split(r"[,;|]", grant.get("territory") or "") if t.strip()}
    media = {m.strip().casefold() for m in grant.get("permitted_media") or [] if m.strip()}
    if re.search(r"\b(except|excluding|excluded)\b", grant.get("territory") or "", re.I):
        return "territory_mismatch", "Review territorial exceptions."
    if regions and not regions.intersection({region(territory), "worldwide", "global"}):
        return "territory_mismatch", "Territory is outside the listed grant."
    if media and not media.intersection({channel.casefold(), "all media", "all platforms"}):
        return "media_not_permitted", "Channel is outside the listed grant."
    if commercial and grant.get("commercial_rights") is False:
        return "usage_restriction", "Commercial use is prohibited."
    if modified and grant.get("modification_rights") is False:
        return "usage_restriction", "Modification is prohibited."
    missing = [key for key in ("owner", "text_span") if not (grant.get(key) or "").strip()]
    if not regions:
        missing.append("territory")
    if not media:
        missing.append("permitted media")
    if not (start and end) and (grant.get("duration") or "").strip().casefold() not in {
        "perpetual",
        "in perpetuity",
    }:
        missing.append("licence period")
    if commercial and grant.get("commercial_rights") is None:
        missing.append("commercial permission")
    if modified and grant.get("modification_rights") is None:
        missing.append("modification permission")
    if missing:
        return "insufficient_evidence", "Confirm " + ", ".join(missing) + "."
    if (grant.get("exclusivity") or "").strip().casefold() == "exclusive":
        return "exclusivity_conflict", "Review exclusivity against other grants."
    for key in ("restrictions", "attribution", "renewal_termination"):
        if (grant.get(key) or "").strip().casefold() not in {"", "none", "n/a"}:
            return "ambiguous", f"Review {key.replace('_', ' ')} before release."
    return None
