"""Tests for the "All datasets" search area (helpers_search.py, /dataset).

Read-only on purpose: the test config shares the site's database and Solr, so
nothing here creates, edits or deletes datasets (no clean_db / factories).
"""

import pytest
from werkzeug.datastructures import MultiDict

import ckanext.spark.helpers_search as hs


def _pkg(kind=None, source=None, org=None, url="https://example.org/x"):
    extras = []
    if kind:
        extras.append({"key": "kind", "value": kind})
    if source:
        extras.append({"key": "source", "value": source})
    return {
        "extras": extras,
        "organization": {"name": org, "title": org.title()} if org else None,
        "resources": [{"url": url}],
    }


@pytest.mark.parametrize("pkg, expected", [
    (_pkg("hosted", "BU-Spark/ds-police-overtime", "bu-spark"),
     ("BU Spark!", None, "BU-Spark/ds-police-overtime")),
    (_pkg("hosted", org="bu-spark"), ("BU Spark!", None, "")),
    # Analyze Boston pointers credit the City, never the listing org.
    (_pkg("pointer", "Analyze Boston (data.boston.gov)", "analyze-boston-external"),
     ("City of Boston", "Analyze Boston", "")),
    # Pre-`kind` datasets: the org decides, and still credits the City.
    (_pkg(org="analyze-boston-external"), ("City of Boston", "Analyze Boston", "")),
    (_pkg("pointer", "Bluebikes", "external-sources"), ("Bluebikes", None, "")),
    (_pkg("pointer", "MBTA / MassDOT", "external-sources"), ("MBTA / MassDOT", None, "")),
    (_pkg("pointer", "US Census Bureau", "external-sources"), ("US Census Bureau", None, "")),
    # No source: the bucket org is not a publisher; fall back to the host.
    (_pkg("pointer", org="external-sources", url="https://www.census.gov/acs"),
     ("census.gov", None, "")),
])
def test_credit(pkg, expected):
    c = hs.credit(pkg)
    assert (c["name"], c["via"], c["project"]) == expected
    assert c["external"] == (expected[0] != "BU Spark!")
    assert "external" not in c["name"].lower()


def test_facet_labels_never_credit_the_listing_org():
    assert hs.facet_label("organization", "analyze-boston-external") == "City of Boston · via Analyze Boston"
    assert hs.facet_label("organization", "bu-spark", "BU Spark!") == "BU Spark!"
    assert hs.facet_label("tags", "boston") == "boston"


class _Req:
    def __init__(self, pairs):
        self.args = MultiDict(pairs)


def _stub_search(monkeypatch, pairs, result=None, error=None):
    calls = []

    def package_search(context, data_dict):
        calls.append(data_dict)
        if error:
            raise error
        return result

    monkeypatch.setattr(hs.toolkit, "get_action", lambda name: package_search)
    monkeypatch.setattr(hs.toolkit, "request", _Req(pairs))
    return calls


def test_kind_counts_rebuilds_ckan_fq_without_the_kind_filter(monkeypatch):
    calls = _stub_search(
        monkeypatch,
        [("q", "boston"), ("groups", "housing-urban-development"), ("extras_kind", "pointer"),
         ("page", "2"), ("sort", "metadata_modified desc"), ("_tags_limit", "0"), ("ext_bbox", "1")],
        {"count": 10, "search_facets": {"extras_kind": {"items": [
            {"name": "pointer", "count": 9}, {"name": "host", "count": 1}]}}},
    )
    assert hs.kind_counts() == {"all": 10, "spark": 1, "external": 9}
    (dd,) = calls
    assert dd["q"] == "boston"
    assert dd["fq"] == 'groups:"housing-urban-development" +dataset_type:dataset'
    assert dd["rows"] == 0 and dd["facet.field"] == ["extras_kind"]


def test_kind_counts_fails_closed(monkeypatch):
    _stub_search(monkeypatch, [], error=RuntimeError("solr down"))
    assert hs.kind_counts() is None


@pytest.mark.ckan_config("ckan.plugins", "spark")
@pytest.mark.usefixtures("with_plugins")
def test_package_item_row(app):
    from ckan.plugins.toolkit import render_snippet

    pkg = dict(_pkg("pointer", "Analyze Boston (data.boston.gov)", "analyze-boston-external"),
               name="311-service-requests", title="311 service requests", type="dataset",
               notes="Boston 311 service requests.", metadata_modified="2026-11-13T20:39:47",
               groups=[{"name": "government-politics-public-policy",
                        "display_name": "Government, Politics & Public Policy"}],
               private=False, state="active")
    pkg["resources"][0]["format"] = "HTML"
    with app.flask_app.test_request_context():
        html = render_snippet("snippets/package_item.html", {"package": pkg})
    assert 'class="sp-row sp-t-government-politics-public-policy"' in html
    assert "sp-kind-ext" in html and "sp-kind-spark" not in html
    assert "City of Boston" in html and "via Analyze Boston" in html
    assert "Analyze Boston (external)" not in html
    assert "HTML" not in html  # link-only pointers list no formats
    assert 'href="/dataset/311-service-requests"' in html


@pytest.mark.ckan_config("ckan.plugins", "spark")
@pytest.mark.usefixtures("with_plugins")
def test_search_page_kind_tabs_and_pill(app):
    html = app.get("/dataset/?extras_kind=pointer&sort=title_string+asc").text
    seg = html.split('<nav class="sp-seg"', 1)[1].split("</nav>", 1)[0]
    # The tabs keep the other params and drop the kind (All) or replace it.
    assert 'href="/dataset/?sort=title_string+asc"' in seg
    assert "extras_kind=hosted" in seg
    assert seg.count('aria-current="true"') == 1
    assert 'aria-current="true">' in seg.split("External")[0].rsplit("<a", 1)[1]
    # Active-filter pill with a human label, and the kind survives a new search.
    assert "Made by:</span>" in html
    assert 'name="extras_kind" value="pointer"' in html
    # Filters render after the results (right column), not before them.
    assert html.index('class="primary') < html.index('class="secondary')
    assert "Analyze Boston (external)" not in html


@pytest.mark.usefixtures("with_plugins")
def test_facet_side_lists(app):
    # Rendered from fixed facets: the test Solr returns no rows for this site.
    from ckan.plugins.toolkit import render_snippet

    def facet(names):
        return {"title": "", "items": [
            {"name": n, "display_name": n, "count": 20 - i} for i, n in enumerate(names)]}

    topics = ["topic-%d" % i for i in range(11)]
    tags = ["pointer", "boston", "storage-pending", "analyze-boston", "transit"]
    facets = {"groups": facet(topics), "tags": facet(tags)}
    with app.flask_app.test_request_context("/dataset/"):
        t = render_snippet("snippets/facet_list.html",
                           {"name": "groups", "title": "Topics", "search_facets": facets})
        g = render_snippet("snippets/facet_list.html",
                           {"name": "tags", "title": "Tags", "search_facets": facets})
    # C's "All topics": all 11, never behind a more-link.
    assert t.count('class="sp-fo') == 11 and "sp-fg-more" not in t
    # Pipeline tags are not filters a student can use.
    assert "tags=boston" in g and "tags=transit" in g
    for tag in ("pointer", "storage-pending", "analyze-boston"):
        assert "tags=%s" % tag not in g


def test_home_card_grid_rows_have_the_stopgap():
    # home/index.html still puts package_item.html rows (li.sp-row) in its card
    # grid; until home drops that grid, search.css must stack them. Static check
    # because the test Solr has no rows, so GET / renders an empty grid.
    import os
    root = os.path.dirname(hs.__file__)
    home = open(os.path.join(root, "templates/home/index.html")).read()
    if "sp-grid" in home and "snippets/package_item.html" in home:
        css = open(os.path.join(root, "public/css/search.css")).read()
        assert ".sp-home .sp-grid:has(> .sp-row) { display: block; }" in css
