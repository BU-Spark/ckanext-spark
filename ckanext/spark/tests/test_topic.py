"""Tests for the topic page and topic index helpers (helpers_topic.py)."""

import pytest

import ckanext.spark.helpers as helpers
import ckanext.spark.helpers_topic as ht
from ckanext.spark.topics import SPARK_TOPICS


def _pkg(name, kind, source=None, groups=(), formats=("HTML",), org="bu-spark"):
    extras = [{"key": "kind", "value": kind}]
    if source:
        extras.append({"key": "source", "value": source})
    return {
        "name": name,
        "extras": extras,
        "organization": {"name": org, "title": org},
        "groups": [{"name": g, "title": g.title()} for g in groups],
        "resources": [{"format": f, "url": "https://example.org/x"} for f in formats],
    }


HOUSING = "housing-urban-development"
ITEMS = [
    _pkg("d7", "hosted", "BU-Spark/ds-boston-d7-indicators", [HOUSING], ("CSV", "csv", "HTML")),
    _pkg("bluebikes", "pointer", "Bluebikes", [HOUSING, "environment-sustainability"]),
    _pkg("rentsmart", "pointer", "Analyze Boston (data.boston.gov)", [HOUSING]),
    _pkg("311", "pointer", "Analyze Boston (data.boston.gov)",
         [HOUSING, "government-politics-public-policy"]),
    _pkg("acs", "pointer", "US Census Bureau", [HOUSING, "environment-sustainability"]),
]


@pytest.fixture(autouse=True)
def _anonymous_with_empty_cache(monkeypatch):
    helpers._cache.clear()
    monkeypatch.setattr(helpers, "_is_anonymous", lambda: True)
    yield
    helpers._cache.clear()


def test_analyze_boston_is_never_the_publisher():
    pub = ht.publisher(ITEMS[2])
    assert pub == {"external": True, "name": "City of Boston", "via": "Analyze Boston",
                   "source": "Analyze Boston (data.boston.gov)"}
    # The org fallback (no `source` extra) must not leak "Analyze Boston (external)" either.
    pkg = {"extras": [], "organization": {"name": "analyze-boston-external",
                                          "title": "Analyze Boston (external)"}}
    assert ht.publisher(pkg)["name"] == "City of Boston"


def test_other_publishers_credit_source_as_written():
    assert ht.publisher(ITEMS[1])["name"] == "Bluebikes"
    assert ht.publisher(ITEMS[4])["name"] == "US Census Bureau"  # not dataset_origin's "Census Bureau"
    spark = ht.publisher(ITEMS[0])
    assert spark["external"] is False and spark["name"] == "BU Spark!"
    assert spark["source"] == "BU-Spark/ds-boston-d7-indicators"


def test_entries_split_and_enrich():
    spark, ext = ht.topic_entries(ITEMS, HOUSING)
    assert [e["pkg"]["name"] for e in spark] == ["d7"]
    assert [e["pkg"]["name"] for e in ext] == ["bluebikes", "rentsmart", "311", "acs"]
    assert spark[0]["formats"] == ["CSV"]          # deduped, HTML dropped
    assert ext[0]["formats"] == []
    assert spark[0]["also_in"] == []
    assert ext[2]["also_in"] == [("government-politics-public-policy",
                                  "Government, Politics & Public Policy")]


def test_summary_from_items_runs_no_query(monkeypatch):
    monkeypatch.setattr(helpers.toolkit, "get_action", lambda a: pytest.fail("queried"))
    s = ht.topic_summary(HOUSING, ITEMS)
    assert (s["total"], s["spark"], s["external"]) == (5, 1, 4)
    assert s["publishers"] == [("City of Boston", 2), ("Bluebikes", 1), ("US Census Bureau", 1)]
    assert s["overlap"][0] == ("environment-sustainability", "Environment & Sustainability", 2)


def test_summary_queries_whole_topic_and_fails_soft(monkeypatch):
    calls = []

    def package_search(context, data_dict):
        calls.append(data_dict)
        return {"results": ITEMS}

    monkeypatch.setattr(helpers.toolkit, "get_action", lambda a: package_search)
    assert ht.topic_summary(HOUSING)["total"] == 5
    assert calls[0]["fq"] == 'groups:"%s"' % HOUSING

    def broken(context, data_dict):
        raise RuntimeError("solr down")

    monkeypatch.setattr(helpers.toolkit, "get_action", lambda a: broken)
    assert ht.topic_summary(HOUSING)["total"] == 0


def test_topic_numbers_follow_title_order():
    assert ht.topic_number("arts-culture-humanities") == (1, 11)
    assert ht.topic_number(HOUSING) == (8, 11)
    assert ht.topic_number("not-a-topic") is None


def test_directory_lists_every_topic_with_cached_split(monkeypatch):
    calls = []

    def package_search(context, data_dict):
        calls.append(data_dict)
        if data_dict.get("fq"):
            items = [{"name": HOUSING, "count": 9}]
        else:
            items = [{"name": HOUSING, "count": 10}]
        return {"count": 28, "search_facets": {"groups": {"items": items}}}

    monkeypatch.setattr(helpers.toolkit, "get_action", lambda a: package_search)
    d = ht.topic_directory()
    assert len(d) == len(SPARK_TOPICS)
    housing = next(t for t in d if t["name"] == HOUSING)
    assert (housing["num"], housing["count"], housing["spark"], housing["external"]) == (8, 10, 1, 9)
    assert housing["colour"] == "#9a4a14"
    ht.topic_directory()
    assert len(calls) == 2  # both facet queries served from cache the second time


@pytest.mark.ckan_config("ckan.plugins", "spark")
@pytest.mark.usefixtures("with_plugins")
def test_filter_url_keeps_search_and_drops_page(app):
    base = "/group/%s" % HOUSING
    with app.flask_app.test_request_context(base + "?q=rent&page=2&extras_kind=hosted&tags=x"):
        assert ht.topic_filter_url(HOUSING, "pointer") == base + "?q=rent&tags=x&extras_kind=pointer"
        assert ht.topic_filter_url(HOUSING, None) == base + "?q=rent&tags=x"
        assert ht.topic_filter_url(HOUSING, "bogus") == base + "?q=rent&tags=x"
    with app.flask_app.test_request_context(base):
        assert ht.topic_filter_url(HOUSING) == base


@pytest.mark.ckan_config("ckan.plugins", "spark")
@pytest.mark.usefixtures("with_plugins")
def test_topic_index_renders_directory(app):
    response = app.get("/group/")
    assert response.status_code == 200
    assert 'class="sp-tp-dir"' in response.text
    assert response.text.count('<li class="sp-t-') == len(SPARK_TOPICS)
    assert "08 / 11" in response.text
