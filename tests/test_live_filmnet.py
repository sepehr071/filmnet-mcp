import pytest

pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_catalog(client):
    async def get(name, **args):
        r = await client.call_tool("fn_" + name, args)
        assert not r.is_error, r.content
        return r.structured_content

    genres = (await get("genres"))["genres"]
    crime = next(x for x in genres if x["title"] == "جنایی")
    movies = await get("search", kind="movie", genre_id=crime["genre_id"], order="latest", limit=3)
    assert movies["items"] and all(x["type"] == "single_video" and "جنایی" in x["genres"] for x in movies["items"])
    series = await get("search", query="پوست شیر", kind="series", limit=5)
    key = next(x["short_id"] for x in series["items"] if x.get("original") == "The Lion Skin")
    title = await get("title", short_id=key)
    assert title["credits"] and title["seasons"]
    assert (await get("episodes", short_id=key, season=1, limit=1))["episodes"][0]["episode"] == 1
    assert (await get("similar", short_id=key, limit=2))["items"]
