"""Filmnet catalog metadata. Media files are never returned."""

import html
import json
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from .http import SITE, ApiError, fetch
from .registry import tool

Content = Annotated[
    str, Field(pattern=r"^sc[a-zA-Z0-9]{3,15}$", description="Filmnet short_id from fn_search, e.g. scoQbJZ.")
]
Limit = Annotated[int, Field(ge=1, le=20)]


def rating(value):
    return round(value / 20, 2) if type(value) in (int, float) and 0 <= value <= 100 else None


def card(item):
    key = item["short_id"]
    genres = [
        v["title"] for group in item.get("categories") or [] if group.get("type") == "genre" for v in group["items"]
    ]
    return {
        "short_id": key,
        "title": item["title"],
        "original": item.get("original_name"),
        "type": item.get("type"),
        "year": item.get("year"),
        "duration": item.get("duration"),
        "rating_5": rating(item.get("rate")),
        "imdb_5": rating(item.get("imdb_rank_percent")),
        "age": item.get("age_restriction"),
        "genres": genres,
        "url": f"{SITE}/contents/{key}",
    }


async def detail(key):
    page = await fetch(f"{SITE}/contents/{key}", html=True)
    data = re.search(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if data:
        try:
            agg = json.loads(data[1])["props"]["pageProps"]["aggregate"]
            if agg["video_content"]["short_id"] == key:
                return agg
        except (ValueError, TypeError, KeyError):
            pass
    raise ApiError("Filmnet did not return this title. Check its short_id with fn_search.")


@tool("List Filmnet genres")
async def fn_genres():
    """Get Persian genre names and genre IDs to filter fn_search."""
    groups = await fetch(f"{SITE}/api/global-data")
    return {
        "genres": [
            {"genre_id": x["id"], "title": x["title"]}
            for g in groups["categories"]
            if g["type"] == "genre"
            for x in g["items"]
        ]
    }


@tool("Search movies and series")
async def fn_search(
    query: Annotated[
        str, Field(max_length=100, description="Persian or original title, e.g. پوست شیر. Leave empty to browse.")
    ] = "",
    kind: Literal["all", "movie", "series"] = "all",
    genre_id: Annotated[UUID | None, Field(description="Optional UUID from fn_genres.")] = None,
    order: Literal["default", "latest"] = "default",
    limit: Limit = 8,
    offset: Annotated[int, Field(ge=0, le=10000)] = 0,
):
    """Search Filmnet by title or browse recent films and series by genre."""
    params = {
        "query": query.strip(),
        "types": {"movie": "single_video", "series": "series"}.get(kind),
        "genres": str(genre_id) if genre_id else None,
        "order": order,
        "count": limit,
        "offset": offset,
    }
    data = await fetch(f"{SITE}/api-v2/video-contents", params)
    if not isinstance(data.get("data"), list):
        raise ApiError("Filmnet returned an unexpected catalog response.")
    rows = data["data"][:limit]
    if params["types"] and any(row.get("type") != params["types"] for row in rows):
        raise ApiError("Filmnet returned a different content type than requested.")
    return {"total": data.get("meta", {}).get("total_items_count"), "items": [card(x) for x in rows]}


@tool("Title synopsis, cast and seasons")
async def fn_title(short_id: Content):
    """Get a Filmnet synopsis, age restriction, credits, ratings and season counts."""
    data = await detail(short_id)
    video = data["video_content"]
    summary = html.unescape(re.sub("<[^>]+>", " ", video.get("summary") or ""))
    seasons = (data.get("series") or {}).get("seasons") or []
    return {
        **card(video),
        "summary": " ".join(summary.split())[:1200],
        "credits": [{"role": c["role"], "artists": c["artists"][:12]} for c in (data.get("cast") or [])[:10]],
        "seasons": [{"season": s["season"], "episodes": len(s.get("episodes") or [])} for s in seasons],
    }


@tool("Episodes of one season")
async def fn_episodes(
    short_id: Content,
    season: Annotated[int, Field(ge=1, le=500)] = 1,
    limit: Limit = 10,
    offset: Annotated[int, Field(ge=0, le=10000)] = 0,
):
    """List episode numbers, names, durations and links for a season from fn_title."""
    data = await detail(short_id)
    for s in (data.get("series") or {}).get("seasons") or []:
        if s["season"] == season:
            rows = s.get("episodes") or []
            return {
                "total": len(rows),
                "episodes": [{**card(r), "episode": r.get("episode")} for r in rows[offset : offset + limit]],
            }
    raise ApiError("Season unavailable. Check fn_title for available seasons.")


@tool("Related Filmnet titles")
async def fn_similar(short_id: Content, limit: Limit = 6):
    """Find related titles recommended on a Filmnet title page."""
    video = (await detail(short_id))["video_content"]
    rows = ((video.get("similarities") or {}).get("configuration") or {}).get("items") or []
    return {"items": [card(x["video_content"]) for x in rows if x.get("video_content")][:limit]}
