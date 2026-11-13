"""Tests for the topic-directory dataset page (helpers_dataset + package/read.html).

No test creates or deletes anything: the dev containers share one database with
the main site, so the page tests only read seed datasets and skip when absent.
"""

import pytest

import ckanext.spark.helpers_dataset as hd


def _pkg(kind, source="", resources=(), tags=(), groups=(), org=None, **kw):
    extras = [{"key": "kind", "value": kind}, {"key": "license_note", "value": "see source"},
              {"key": "storage", "value": "pending-osn"}]
    if source:
        extras.append({"key": "source", "value": source})
    kw.setdefault("name", "x")
    return dict(
        id="11111111-2222-3333-4444-555555555555",
        extras=extras,
        resources=[{"url": u} for u in resources],
        tags=[{"name": t} for t in tags],
        groups=[{"name": g} for g in groups],
        organization=org or {"name": "bu-spark", "title": "BU Spark!"},
        **kw,
    )


ANALYZE_BOSTON = _pkg(
    "pointer", "Analyze Boston (data.boston.gov)",
    resources=["https://data.boston.gov/dataset/311-service-requests"],
    tags=["boston", "pointer"],
    groups=["government-politics-public-policy", "housing-urban-development"],
    org={"name": "analyze-boston-external", "title": "Analyze Boston (external)"},
)


def test_analyze_boston_pointer_credits_city_of_boston():
    p = hd.dataset_profile(ANALYZE_BOSTON)
    assert p["external"] is True
    assert p["publisher"] == "City of Boston"
    assert p["via"] == "Analyze Boston"
    assert p["site"] == "Analyze Boston"
    assert p["landing"] == "https://data.boston.gov/dataset/311-service-requests"
    assert p["host"] == "data.boston.gov"
    assert "(external)" not in p["credit"]
    assert p["credit"] == "Published by City of Boston · via Analyze Boston"
    assert p["tags"] == ["boston"]


def test_analyze_boston_pointer_without_source_extra_still_credits_city():
    pkg = dict(ANALYZE_BOSTON, extras=[{"key": "kind", "value": "pointer"}])
    assert hd.dataset_profile(pkg)["publisher"] == "City of Boston"


def test_other_pointer_credits_its_source_and_names_the_host():
    p = hd.dataset_profile(_pkg("pointer", "US Census Bureau", resources=["https://data.census.gov"],
                                org={"name": "external-sources", "title": "External sources"}))
    assert p["publisher"] == "US Census Bureau"
    assert p["via"] == ""
    assert p["site"] == "data.census.gov"
    assert p["credit"] == "Published by US Census Bureau"


def test_hosted_dataset_links_repo_license_and_pending_files():
    p = hd.dataset_profile(_pkg(
        "hosted", "BU-Spark/ds-police-overtime",
        resources=["https://github.com/BU-Spark/ds-police-overtime", "http://x/datastore/dump/1"],
        tags=["police", "storage-pending"]))
    assert p["external"] is False
    assert p["publisher"] == "BU Spark!"
    assert p["repo"] == "https://github.com/BU-Spark/ds-police-overtime"
    assert p["site"] == "GitHub"
    assert p["license_text"] == "See source"
    assert p["license_url"] == p["repo"]
    assert p["pending"] is True
    assert p["tags"] == ["police"]
    assert p["credit"] == "From BU-Spark/ds-police-overtime"


def test_hosted_repo_falls_back_to_owner_slash_name_source():
    p = hd.dataset_profile(_pkg("hosted", "BU-Spark/some-repo"))
    assert p["repo"] == "https://github.com/BU-Spark/some-repo"
    # Free text is never turned into a URL.
    assert hd.dataset_profile(_pkg("hosted", "Spark BPI public-records collection"))["repo"] == ""


def test_real_license_wins_over_seed_note():
    p = hd.dataset_profile(_pkg("hosted", license_id="cc-by", license_title="CC-BY",
                                license_url="https://example.org/cc-by"))
    assert (p["license_text"], p["license_url"]) == ("CC-BY", "https://example.org/cc-by")


def test_non_http_resource_urls_are_never_linked():
    p = hd.dataset_profile(_pkg("pointer", "Somewhere", resources=["javascript:alert(1)"]))
    assert p["landing"] == ""


def test_visible_extras_hide_seed_bookkeeping():
    pkg = _pkg("hosted", "BU-Spark/r")
    pkg["extras"].append({"key": "spatial", "value": "Boston"})
    assert hd.visible_extras(pkg) == [("spatial", "Boston")]


def test_dataset_topics_follow_taxonomy_order_and_skip_unknown_groups():
    names = [t["name"] for t in hd.dataset_topics(ANALYZE_BOSTON)]
    assert names == ["housing-urban-development", "government-politics-public-policy"]
    assert hd.dataset_topics(_pkg("hosted", groups=["not-a-topic"])) == []
    assert hd.dataset_topics(ANALYZE_BOSTON)[0]["colour"] == "#9a4a14"


def test_related_datasets_one_search_interleaved(monkeypatch):
    calls = []
    found = [_pkg("hosted", name="s1", groups=["housing-urban-development"]),
             _pkg("hosted", name="s2", groups=["government-politics-public-policy"]),
             _pkg("pointer", "Bluebikes", name="e1", groups=["housing-urban-development"])]

    def package_search(context, data_dict):
        calls.append(data_dict)
        return {"results": found}

    monkeypatch.setattr(hd.toolkit, "get_action", lambda name: package_search)
    out = hd.related_datasets(ANALYZE_BOSTON, limit=6)
    assert len(calls) == 1
    assert calls[0]["fq"] == ('groups:("housing-urban-development" OR "government-politics-public-policy")'
                              ' -id:"11111111-2222-3333-4444-555555555555"')
    assert [r["pkg"]["name"] for r in out] == ["s1", "e1", "s2"]
    assert [r["topic"] for r in out] == ["housing-urban-development", "housing-urban-development",
                                         "government-politics-public-policy"]


def test_related_datasets_reach_spark_results_sorted_after_many_externals(monkeypatch):
    # Live order on /dataset/311-service-requests: 12 newer pointers, then the hosted ones.
    found = ([_pkg("pointer", "Bluebikes", name="e%d" % i, groups=["housing-urban-development"])
              for i in range(12)]
             + [_pkg("hosted", name="s%d" % i, groups=["housing-urban-development"]) for i in range(5)])

    def package_search(context, data_dict):
        return {"results": found[:data_dict["rows"]]}

    monkeypatch.setattr(hd.toolkit, "get_action", lambda name: package_search)
    out = [r["pkg"]["name"] for r in hd.related_datasets(ANALYZE_BOSTON, limit=6)]
    assert out == ["s0", "e0", "s1", "e1", "s2", "e2"]


def test_related_datasets_fail_closed(monkeypatch):
    def boom(context, data_dict):
        raise RuntimeError("solr down")

    monkeypatch.setattr(hd.toolkit, "get_action", lambda name: boom)
    assert hd.related_datasets(ANALYZE_BOSTON) == []
    assert hd.related_datasets(_pkg("hosted")) == []  # no topics: no query at all


def _get_or_skip(app, url):
    resp = app.get(url, status=None)
    if resp.status_code == 404:
        pytest.skip("seed dataset not in this database")
    assert resp.status_code == 200
    return resp.text


@pytest.mark.ckan_config("ckan.plugins", "spark datastore")
@pytest.mark.usefixtures("with_plugins")
def test_pointer_page_credits_publisher_not_holding_org(app):
    html = _get_or_skip(app, "/dataset/311-service-requests")
    assert "Published by</span>City of Boston" in html
    assert "Get it from Analyze Boston" in html
    assert "https://data.boston.gov/dataset/311-service-requests" in html
    assert "Analyze Boston (external)" not in html
    assert 'class="sp-crumb-topic sp-t-housing-urban-development"' in html
    assert 'href="/organization/' not in html.split('class="breadcrumb"', 1)[1].split("</ol>", 1)[0]


@pytest.mark.ckan_config("ckan.plugins", "spark datastore")
@pytest.mark.usefixtures("with_plugins")
def test_hosted_page_hides_raw_seed_extras(app):
    html = _get_or_skip(app, "/dataset/bpd-court-overtime-2012-2022")
    assert "pending-osn" not in html
    assert ">license_note<" not in html and ">kind<" not in html
    assert "https://github.com/BU-Spark/ds-police-overtime" in html
    assert "Moving to Spark storage." in html
    assert 'class="sp-crumb-topic sp-t-criminal-justice-public-safety"' in html
