"""The decisions. Pure: no network, no disk, no clock, so tests need no fakes.

approve  within both limits (and every non-4K movie)
hold     over a limit, the size cannot be estimated, or a content rule holds it: left waiting, the admin is told once
wait     left waiting and nothing said (4K, or a kind this app does not know)
decline  a content rule declines it (content.py); an admin's own request is held instead
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .content import Verdict

DEFAULT_RUNTIME_MIN = 40  # when Seerr knows no episode length

# Seerr permission bits
ADMIN, MANAGE_REQUESTS = 2, 16
AUTO_APPROVE_BITS = 128 | 256 | 512  # all, movies, TV


@dataclass(frozen=True)
class Decision:
    action: str  # "approve", "hold", "wait" or "decline"
    reason: str


def kind(request: Mapping[str, Any]) -> str:
    return str((request.get("media") or {}).get("mediaType") or request.get("type") or "")


def screen(request: Mapping[str, Any]) -> Decision | None:
    """What can be decided without looking anything up. None means: a TV request, check its size."""
    if kind(request) not in {"movie", "tv"}:
        return Decision("wait", "unknown kind of request")
    if request.get("is4k"):
        return Decision("wait", "4K requests are the admin's to approve")
    if kind(request) == "movie":
        return Decision("approve", "movie")
    return None


def is_admin(user: Mapping[str, Any] | None) -> bool:
    try:
        return bool(int((user or {}).get("permissions") or 0) & ADMIN)
    except (TypeError, ValueError):
        return False


def apply_content(request: Mapping[str, Any], verdict: Verdict | None) -> Decision | None:
    """A content verdict, as a decision. None: no content rule applies, judge the request as usual.
    Decline comes before the 4K rule; a hold on a 4K request stays a silent wait, as every 4K request is."""
    if verdict is None:
        return None
    if verdict.action == "decline" and not is_admin(request.get("requestedBy")):
        return Decision("decline", verdict.reason)
    if request.get("is4k"):
        return Decision("wait", "4K requests are the admin's to approve")
    return Decision("hold", "content check: " + verdict.reason)


def paused(was: bool, free_gb: float, min_free_gb: float, margin_gb: float) -> bool:
    """Pause approvals below `min_free_gb` free; resume only `margin_gb` above it, so it does not flap."""
    if not was and free_gb < min_free_gb:
        return True
    if was and free_gb >= min_free_gb + margin_gb:
        return False
    return was


def mb_per_min(definitions: Sequence[Mapping[str, Any]], quality: str, unlimited: float) -> float | None:
    """Sonarr's preferred MB per minute for one quality, capped by its maximum; `unlimited` when it sets neither.
    None when Sonarr has no quality of that name (a typo must not approve anything)."""
    for d in definitions:
        if str((d.get("quality") or {}).get("name", "")).lower() == quality.lower():
            preferred, top = d.get("preferredSize") or 0, d.get("maxSize") or 0
            if top:
                preferred = min(preferred, top) if preferred else top
            return float(preferred) if preferred else unlimited
    return None


def judge_tv(
    request: Mapping[str, Any], show: Mapping[str, Any], rate: float, max_seasons: int, max_gb: float
) -> Decision:
    """Season count and a rough size: episodes x runtime x MB per minute."""
    episodes = {s["seasonNumber"]: s.get("episodeCount") or 0 for s in show.get("seasons") or []}
    wanted = {s["seasonNumber"] for s in request.get("seasons") or []}
    if not wanted:  # no list means the whole show, without specials
        wanted = {n for n in episodes if n}
    total = sum(episodes.get(n, 0) for n in wanted)
    runtimes = [r for r in show.get("episodeRunTime") or [] if r]
    runtime = sum(runtimes) / len(runtimes) if runtimes else DEFAULT_RUNTIME_MIN
    gb = total * runtime * rate / 1024

    why = []
    if len(wanted) > max_seasons:
        why.append(f"{len(wanted)} seasons (limit {max_seasons})")
    if gb > max_gb:
        why.append(f"about {gb:,.0f} GB (limit {max_gb:,.0f})")
    # An announced season with no episodes yet counts as nothing, but a request we know nothing about does not pass.
    if not total or wanted - episodes.keys():
        why.append("size unknown: Seerr has no episode count")
    if why:
        return Decision("hold", " and ".join(why))
    return Decision("approve", f"{len(wanted)} season(s), about {gb:,.0f} GB")


def auto_approvers(users: Sequence[Mapping[str, Any]]) -> list[str]:
    """People whose requests Seerr approves before this app can see them. Admins and managers are meant to."""
    out = []
    for u in users:
        bits = int(u.get("permissions") or 0)
        if bits & AUTO_APPROVE_BITS and not bits & (ADMIN | MANAGE_REQUESTS):
            out.append(str(u.get("displayName") or u.get("id")))
    return out


def alert_text(who: str, title: str, reason: str) -> str:
    # Names come from users: a zero-width space stops "@everyone" from pinging a chat.
    return f"{who} asked for {title}: {reason}. It is waiting in Seerr.".replace("@", "@​")


def decline_text(who: str, title: str, reason: str) -> str:
    return f"Declined {who}'s request for {title}: {reason}.".replace("@", "@​")
