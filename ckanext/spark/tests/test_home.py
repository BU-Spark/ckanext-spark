"""Homepage topic directory: grouping, split counts, interleave, cap, caching."""

import pytest

import ckanext.spark.helpers as helpers
import ckanext.spark.helpers_home as home


def _pkg(name, groups, kind="hosted", source=""):
    extras = [{"key": "kind", "value": kind}]
    if source:
        extras.append({"key": "source", "value": source})
    return {"name": name, "title": name.upper(), "extras": extras,
            "groups": [{"name": g} for g in groups]}


HOUSING = "housing-urban-development"
RESULT = {
    "count": 7,
    "results": [
        _pkg("s1", [HOUSING], source="BU-Spark/ds-one"),
        _pkg("s2", [HOUSING, "law-civil-rights"]),
        _pkg("e1", [HOUSING], "pointer", "Analyze Boston (data.boston.gov)"),
        _pkg("e2", [HOUSING], "pointer", "US Census Bureau"),
        _pkg("e3", [HOUSING], "pointer", "Bluebikes"),
        _pkg("e4", [HOUSING], "pointer", "MBTA / MassDOT"),
        _pkg("stray", ["not-a-topic"]),
    ],
}


@pytest.fixture(autouse=True)
def _anonymous_with_empty_cache(monkeypatch):
    helpers._cache.clear()
    monkeypatch.setattr(helpers, "_is_anonymous", lambda: True)
    yield
    helpers._cache.clear()


def _topic(directory, name):
    return next(t for t in directory["topics"] if t["name"] == name)


def test_grouping_splits_interleaves_and_caps():
    d = home.group_directory(RESULT)
    housing = _topic(d, HOUSING)

    assert d["total"] == 7
    assert (housing["count"], housing["spark"], housing["external"]) == (6, 2, 4)
    # Spark first, alternating, capped at PREVIEW, search order kept within each side.
    assert [r["name"] for r in housing["preview"]] == ["s1", "e1", "s2", "e2"]
    assert housing["colour"] == "#9a4a14" and housing["scope"]

    law = _topic(d, "law-civil-rights")
    assert (law["count"], law["spark"], law["external"]) == (1, 1, 0)


def test_every_topic_listed_in_title_order_even_when_empty():
    d = home.group_directory({})
    titles = [t["title"] for t in d["topics"]]

    assert len(titles) == 11 and titles == sorted(titles)
    assert [t["num"] for t in d["topics"]] == list(range(1, 12))
    assert all(t["count"] == 0 and t["preview"] == [] for t in d["topics"])


def test_interleave_runs_out_on_one_side():
    assert home.interleave([1], [2, 3, 4, 5]) == [1, 2, 3, 4]
    assert home.interleave([1, 2, 3], []) == [1, 2, 3]


def test_analyze_boston_is_never_the_publisher():
    rows = {r["name"]: r for r in _topic(home.group_directory(RESULT), HOUSING)["preview"]}

    # The row keeps its dataset name (the link) next to the publisher credit.
    assert rows["e1"] == {"name": "e1", "title": "E1", "external": True,
                          "publisher": "City of Boston", "via": "Analyze Boston"}
    assert home.publisher(RESULT["results"][2]) == {
        "external": True, "publisher": "City of Boston", "via": "Analyze Boston"}
    assert home.publisher(RESULT["results"][3])["publisher"] == "US Census Bureau"
    assert home.publisher(RESULT["results"][0]) == {
        "external": False, "publisher": "BU-Spark/ds-one", "via": ""}


def test_analyze_boston_org_fallback_without_extras():
    pkg = {"name": "x", "extras": [],
           "organization": {"name": "analyze-boston-external",
                            "title": "Analyze Boston (external)"}}

    assert home.publisher(pkg) == {
        "external": True, "publisher": "City of Boston", "via": "Analyze Boston"}


def test_homepage_is_one_cached_search(monkeypatch):
    calls = []

    def package_search(context, data_dict):
        calls.append(data_dict)
        return RESULT

    monkeypatch.setattr(home.toolkit, "get_action", lambda action: package_search)

    for _ in range(10):
        d = home.directory()

    assert len(calls) == 1
    assert calls[0]["rows"] == home.ROWS
    assert _topic(d, HOUSING)["count"] == 6


def test_failed_search_serves_empty_directory_not_500(monkeypatch):
    def boom(context, data_dict):
        raise RuntimeError("solr down")

    monkeypatch.setattr(home.toolkit, "get_action", lambda action: boom)

    d = home.directory()
    assert d["unavailable"] and len(d["topics"]) == 11


def test_failed_search_for_logged_in_user_is_not_500(monkeypatch):
    def boom(context, data_dict):
        raise RuntimeError("solr down")

    monkeypatch.setattr(helpers, "_is_anonymous", lambda: False)
    monkeypatch.setattr(home.toolkit, "get_action", lambda action: boom)

    d = home.directory()
    assert d["unavailable"] and len(d["topics"]) == 11
    assert "home_directory" not in helpers._cache


def test_loaded_directory_is_not_flagged_unavailable(monkeypatch):
    monkeypatch.setattr(home.toolkit, "get_action", lambda action: lambda c, d: RESULT)

    assert "unavailable" not in home.directory()
