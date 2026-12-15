import json

import httpx
import pytest
from conftest import fixture

pytestmark = pytest.mark.anyio
key = "scoQbJZ"


async def test_filters(client, api):
    api["/api/global-data"] = fixture("genres")
    api["/api-v2/video-contents"] = fixture("search")
    genre = (await client.call_tool("fn_genres", {})).structured_content["genres"][0]
    assert genre["title"] == "جنایی"
    args = {"query": "پوست", "kind": "series", "genre_id": genre["genre_id"], "limit": 1, "offset": 2}
    result = (await client.call_tool("fn_search", args)).structured_content
    assert result["total"] == 45
    assert result["items"][0]["short_id"] == key
    assert dict(api.calls[-1].url.params) == {
        "types": "series",
        "order": "default",
        "genres": genre["genre_id"],
        "query": "پوست",
        "count": "1",
        "offset": "2",
    }


async def test_mixed_results_allowed_only_when_requested(client, api):
    catalog = fixture("search")
    movie = {**catalog["data"][0], "short_id": "scRvEd8", "type": "single_video"}
    catalog["data"].append(movie)
    api["/api-v2/video-contents"] = catalog
    for kind in ("series", "movie"):
        assert (await client.call_tool("fn_search", {"kind": kind})).is_error
    results = (await client.call_tool("fn_search", {})).structured_content["items"]
    assert [row["type"] for row in results] == ["series", "single_video"]


async def test_boolean_ratings_are_unknown_but_zero_is_numeric(client, api):
    catalog = fixture("search")
    series = catalog["data"][0]
    series.update(rate=False, imdb_rank_percent=True)
    catalog["data"].append({**series, "short_id": "scKZEWB", "rate": 0, "imdb_rank_percent": 100})
    api["/api-v2/video-contents"] = catalog
    missing, valid = (await client.call_tool("fn_search", {})).structured_content["items"]
    assert "rating_5" not in missing and "imdb_5" not in missing
    assert valid["rating_5"] == 0 and valid["imdb_5"] == 5


async def test_series(client, api):
    body = json.dumps({"props": {"pageProps": {"aggregate": fixture("series")}}})
    api["/contents/" + key] = lambda req: httpx.Response(
        200, text=f'<script id="__NEXT_DATA__" type="application/json">{body}</script>'
    )

    async def get(tool):
        return (await client.call_tool(tool, {"short_id": key})).structured_content

    title = await get("fn_title")
    assert title["imdb_5"] == 4.1 and title["summary"] == "پوست شیر"
    assert title["credits"][0]["artists"] == ["جمشید محمودی"]
    assert (await get("fn_episodes"))["episodes"][0]["duration"] == "01:17:07"
    assert (await get("fn_similar"))["items"][0]["url"].startswith("https://filmnet.ir/")
    assert (await client.call_tool("fn_episodes", {"short_id": key, "season": 4})).is_error
    assert len(api.calls) == 1


async def test_bad_inputs_and_unavailable(client, api):
    assert (await client.call_tool("fn_title", {"short_id": "../login"})).is_error
    assert (await client.call_tool("fn_search", {"limit": 0})).is_error
    assert not api.calls
    api["/contents/" + key] = lambda req: httpx.Response(200, text="no title")
    assert (await client.call_tool("fn_title", {"short_id": key})).is_error
    api["/api-v2/video-contents"] = {"data": []}
    assert (await client.call_tool("fn_search", {"query": "no match"})).structured_content["items"] == []
