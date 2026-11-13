"""Template helpers owned by the "home" area of the topic-directory design.

Add helpers here and list them in HELPERS; helpers.get_helpers() merges every
area's HELPERS, so areas never edit the same Python file.
"""

import logging

from ckan.plugins import toolkit

from ckanext.spark import helpers
from ckanext.spark.topics import SPARK_TOPICS, TOPIC_STYLE

log = logging.getLogger(__name__)

# Datasets previewed under each topic on the homepage.
PREVIEW = 4

# ponytail: one search for the whole catalog, grouped in Python. Ceiling: past
# 1000 datasets the topic counts and Spark/external splits undercount (and each
# refresh moves ~3MB of dataset dicts). Upgrade then: rows=PREVIEW per topic is
# 11 queries, so instead facet on groups + extras_kind for the counts and keep
# a small rows= for the previews.
ROWS = 1000


def publisher(pkg):
    """Who made a dataset: {'external', 'publisher', 'via'}. No queries.

    External pointers credit the real publisher: Analyze Boston is the City of
    Boston's portal, so it is the "via", never the maker. Spark datasets carry
    the project repo or collection in `publisher` (may be empty).
    """
    origin = helpers.dataset_origin(pkg)
    source = (helpers._extra(pkg, "source") or "").strip()
    if not origin["external"]:
        return {"external": False, "publisher": source, "via": ""}
    name = source or origin["source"]
    if "analyze boston" in name.lower():
        return {"external": True, "publisher": "City of Boston", "via": "Analyze Boston"}
    return {"external": True, "publisher": name, "via": ""}


def interleave(spark, external, limit=PREVIEW):
    """Alternate Spark and external, Spark first, so neither dominates a preview."""
    out = []
    for i in range(max(len(spark), len(external))):
        out += spark[i:i + 1] + external[i:i + 1]
    return out[:limit]


def group_directory(result):
    """Turn one package_search result into the homepage's topic directory.

    Topics are numbered in title order (the mockup's index) and every topic in
    the taxonomy is listed, empty or not.
    """
    by_topic = {name: ([], []) for name, _title in SPARK_TOPICS}
    for pkg in result.get("results", []):
        row = {"name": pkg["name"], "title": pkg.get("title") or pkg["name"]}
        row.update(publisher(pkg))
        for group in pkg.get("groups") or []:
            if group.get("name") in by_topic:
                by_topic[group["name"]][row["external"]].append(row)

    topics = []
    for num, (name, title) in enumerate(sorted(SPARK_TOPICS, key=lambda t: t[1]), 1):
        spark, external = by_topic[name]
        colour, scope = TOPIC_STYLE.get(name, (None, ""))
        topics.append({
            "num": num, "name": name, "title": title, "colour": colour,
            "scope": scope, "count": len(spark) + len(external),
            "spark": len(spark), "external": len(external),
            "preview": interleave(spark, external),
        })
    return {"total": result.get("count", 0), "topics": topics}


def _refresh():
    return group_directory(toolkit.get_action("package_search")(
        {}, {"rows": ROWS, "sort": "metadata_modified desc"}))


def unavailable():
    """Every topic, no counts, flagged so the page says "could not load", not "empty"."""
    return {**group_directory({}), "unavailable": True}


def directory():
    """The homepage's whole data: one cached search (anonymous only, see #7).

    helpers._cached calls logged-in users straight through, so a Solr error
    would reach them as a 500; catch it here so every visitor gets the page.
    """
    try:
        return helpers._cached("home_directory", _refresh, unavailable())
    except Exception:
        log.warning("Homepage directory search failed", exc_info=True)
        return unavailable()


HELPERS = {"spark_home_directory": directory}
