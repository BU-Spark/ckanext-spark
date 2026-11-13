"""Template helpers owned by the "topic" area of the topic-directory design.

Add helpers here and list them in HELPERS; helpers.get_helpers() merges every
area's HELPERS, so areas never edit the same Python file.

Serves the topic page (group/read.html) and the topic index (group/index.html).
"""

import logging
from collections import Counter
from urllib.parse import urlencode

from ckan.plugins import toolkit

from ckanext.spark import helpers
from ckanext.spark.topics import SPARK_TOPICS, TITLES, TOPIC_STYLE

log = logging.getLogger(__name__)

# The Solr field CKAN indexes the `kind` extra under. CKAN's group read view
# turns any unknown query param into an fq, so ?extras_kind=hosted filters the
# topic's datasets server side: counts and pagination stay right, no JS needed.
KIND_PARAM = "extras_kind"
KINDS = ("hosted", "pointer")

# ponytail: one search of up to this many rows feeds the topic header; the
# largest topic holds 13. Past it the counts undercount; switch to facets then.
SUMMARY_ROWS = 1000

# Numbered in title order, like the homepage index (helpers_home.py).
_BY_TITLE = sorted(SPARK_TOPICS, key=lambda t: t[1])
_NUMBER = {name: i for i, (name, _title) in enumerate(_BY_TITLE, 1)}


def topic_number(name):
    """(position, total) of a topic in title order, or None if not a topic."""
    n = _NUMBER.get(name)
    return (n, len(_BY_TITLE)) if n else None


def publisher(pkg):
    """Who made a dataset: {'external', 'name', 'via', 'source'}. No queries.

    Spark datasets are made by BU Spark!; `source` is their project repo.
    Analyze Boston only hosts the City of Boston's data, so it is never named as
    the maker: it becomes "City of Boston" via "Analyze Boston". Other external
    entries are credited to their `source` extra as written.
    """
    origin = helpers.dataset_origin(pkg)
    source = (helpers._extra(pkg, "source") or "").strip()
    if not origin["external"]:
        return {"external": False, "name": "BU Spark!", "via": None, "source": source}
    label = source.split("(")[0].strip() or origin["source"]
    if "analyze boston" in label.lower():
        return {"external": True, "name": "City of Boston", "via": "Analyze Boston",
                "source": source}
    return {"external": True, "name": label or toolkit._("an external publisher"),
            "via": None, "source": source}


def _topic_title(group):
    return TITLES.get(group.get("name")) or group.get("display_name") or group.get("title") or group.get("name")


def topic_entries(items, name):
    """Split search results into (spark, external) lists of entry dicts.

    Each entry: pkg, publisher, formats (no HTML: every pointer is a web page),
    also_in [(group name, title)] for the dataset's other topics.
    """
    spark, external = [], []
    for pkg in items or []:
        formats = []
        for res in pkg.get("resources") or []:
            fmt = (res.get("format") or "").strip().upper()
            if fmt and fmt != "HTML" and fmt not in formats:
                formats.append(fmt)
        entry = {
            "pkg": pkg,
            "publisher": publisher(pkg),
            "formats": formats,
            "also_in": [(g["name"], _topic_title(g)) for g in pkg.get("groups") or []
                        if g.get("name") and g["name"] != name],
        }
        (external if entry["publisher"]["external"] else spark).append(entry)
    return spark, external


def topic_summary(name, items=None):
    """Counts for the topic header and side rail.

    `items` is the topic's whole, unfiltered dataset list when the caller already
    has it (the page holds every result), so no extra query runs. Otherwise one
    package_search over the topic, as the current user. Topic page only, never
    the homepage (#7). A failed search yields an empty summary, not a 500.
    """
    if items is None:
        try:
            items = toolkit.get_action("package_search")({}, {
                "fq": 'groups:"%s"' % name,
                "rows": SUMMARY_ROWS,
                "include_private": True,
            })["results"]
        except Exception:
            log.warning("Topic summary search failed for %s", name, exc_info=True)
            items = []
    spark, external = topic_entries(items, name)
    publishers = Counter(e["publisher"]["name"] for e in external)
    overlap = Counter(g for e in spark + external for g, _t in e["also_in"])
    by_count = lambda kv: (-kv[1], kv[0])  # noqa: E731
    return {
        "total": len(spark) + len(external),
        "spark": len(spark),
        "external": len(external),
        "publishers": sorted(publishers.items(), key=by_count),
        "overlap": [(g, TITLES.get(g, g), c) for g, c in sorted(overlap.items(), key=by_count)],
    }


def topic_filter_url(name, kind=None, group_type="group"):
    """This topic page with the Spark/External toggle set to `kind` (None = all).

    Keeps q, sort and facet params; drops page, since the result set changes.
    """
    params = [(k, v) for k, v in toolkit.request.args.items(multi=True)
              if k not in (KIND_PARAM, "page")]
    if kind in KINDS:
        params.append((KIND_PARAM, kind))
    url = toolkit.url_for(group_type + ".read", id=name)
    return url + ("?" + urlencode(params) if params else "")


def _refresh_external_counts():
    """Group name -> number of external (pointer) datasets. One facet query."""
    result = toolkit.get_action("package_search")({}, {
        "rows": 0,
        "fq": '%s:"pointer"' % KIND_PARAM,
        "facet.field": ["groups"],
        "facet.limit": -1,
    })
    items = result.get("search_facets", {}).get("groups", {}).get("items", [])
    return {item["name"]: item["count"] for item in items}


def topic_directory():
    """All 11 topics in title order with number, colour, scope and the
    Spark/external split. Cached like the homepage counts (anonymous only)."""
    external = helpers._cached("topic_external_counts", _refresh_external_counts, {})
    counts = helpers.topic_counts()
    out = []
    for num, (name, title) in enumerate(_BY_TITLE, 1):
        colour, scope = TOPIC_STYLE.get(name, (None, ""))
        count = counts.get(name, 0)
        ext = min(external.get(name, 0), count)
        out.append({"num": num, "name": name, "title": title, "colour": colour,
                    "scope": scope, "count": count, "external": ext,
                    "spark": count - ext})
    return out


HELPERS = {
    "spark_topic_number": topic_number,
    "spark_topic_publisher": publisher,
    "spark_topic_entries": topic_entries,
    "spark_topic_summary": topic_summary,
    "spark_topic_filter_url": topic_filter_url,
    "spark_topic_directory": topic_directory,
}
