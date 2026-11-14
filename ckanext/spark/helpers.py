"""Template helpers for the Data@Spark theme."""

import logging
import time
from urllib.parse import urlparse

from ckan.plugins import toolkit

from ckanext.spark.topics import SPARK_TOPICS, TOPIC_STYLE

log = logging.getLogger(__name__)

# How long homepage search results may be stale. Everything cached here is a
# "what's here lately" summary, so a tile reading a minute behind costs nothing;
# taking Solr off the per-request path is worth much more.
HOMEPAGE_CACHE_TTL_SECONDS = 60

# Back-compat alias: the topic-count TTL was named separately before the other
# three homepage searches were cached too.
TOPIC_COUNT_TTL_SECONDS = HOMEPAGE_CACHE_TTL_SECONDS

# key -> (fetched_at_monotonic, value). Module-level, so each uWSGI worker keeps
# its own copy: a few queries per TTL instead of one per request. Deliberately
# not Redis -- a shared cache is another moving part that can itself be down, for
# values this cheap to recompute. Assigning a whole tuple is atomic under the
# GIL, so a concurrent refresh costs a duplicate query, never a torn read.
_cache: dict = {}


def _is_anonymous():
    """True only if we're certain no user is logged in.

    This gates every cache read and write, because `package_search` filters on
    permission labels derived from the requesting user (see CKAN's
    logic/action/get.py, "enforce permission filter based on user"): a sysadmin
    gets `labels = None` and sees private datasets. Caching one user's results
    under a shared key would serve their private dataset titles to the next
    visitor.

    Fails CLOSED. Anything unexpected -- no request context (CLI, tests,
    background jobs), a CKAN version that moves `current_user` -- returns False,
    which bypasses the cache and costs a query. The opposite default would leak.
    """
    try:
        user = toolkit.current_user
    except Exception:
        return False
    if user is None:
        return False
    try:
        return bool(user.is_anonymous)
    except Exception:
        return False


def _cached(key, refresh, default):
    """Return `refresh()`'s value, memoised per worker for the TTL.

    Logged-in (or unknown) users always get a live call, so their view is never
    cached and never served from someone else's.

    A failed refresh serves the previous value and still resets the timer, so a
    struggling Solr is retried once per TTL rather than once per request. Solr
    being slow should degrade the homepage's tiles, not 500 the page.
    """
    if not _is_anonymous():
        return refresh()

    entry = _cache.get(key)
    now = time.monotonic()
    if entry is not None and now - entry[0] < HOMEPAGE_CACHE_TTL_SECONDS:
        return entry[1]

    value = entry[1] if entry is not None else default
    try:
        value = refresh()
    except Exception:
        log.warning("Homepage cache refresh failed for %s; serving stale", key,
                    exc_info=True)

    _cache[key] = (now, value)
    return value


def _refresh_topic_counts():
    """Ask Solr how many datasets sit in each group. One query, no dataset bodies.

    The same response carries the total number of datasets, which the homepage
    shows too, so it is kept rather than paid for with a second query.
    """
    result = toolkit.get_action("package_search")(
        {},
        {
            "rows": 0,
            "facet.field": ["groups"],
            # Measured at 304 datasets: identical to facet.limit=50 (27.8ms vs
            # 26.6ms median), because the cost is bounded by the number of
            # groups, not the number of datasets. Pinning -1 means the homepage
            # can't silently start dropping the least-used topics if
            # `search.facets.limit` is lowered or the taxonomy outgrows it.
            "facet.limit": -1,
        },
    )
    # Missing on a brand-new site with an empty index.
    items = result.get("search_facets", {}).get("groups", {}).get("items", [])
    return {
        "total": result.get("count", 0),
        "groups": {item["name"]: item["count"] for item in items},
    }


def _topic_summary():
    return _cached(
        "topic_counts", _refresh_topic_counts, {"total": 0, "groups": {}}
    )


def topic_counts():
    """Group name -> dataset count, cached like the other homepage searches.

    See ckanext-spark#7: an uncached version of this ran on every homepage load
    and coincided with the int container going unhealthy. Measured at 304
    datasets it is 27.8ms -- indistinguishable from the three `package_search`
    calls the homepage already made -- so this cache is not a proven fix for that
    incident. It removes the query from the hot path so it cannot cause the next
    one, and that is all it claims.
    """
    return _topic_summary()["groups"]


def dataset_count():
    """Total number of datasets the visitor can see, from the topic-count query.

    Shares that cached query, so showing it costs no Solr call of its own.
    """
    return _topic_summary()["total"]


# Orgs that only hold pointers to someone else's data. Fallback for datasets
# created before the seed tool started writing the `kind` extra.
EXTERNAL_ORGS = {"analyze-boston-external", "external-sources"}


def _extra(pkg, key):
    for e in pkg.get("extras") or []:
        if e.get("key") == key:
            return e.get("value")
    return None


def _short(label):
    """'Analyze Boston (data.boston.gov)' -> 'Analyze Boston'; 'US Census Bureau' -> 'Census Bureau'."""
    label = (label or "").split("(")[0].strip()
    if label.lower().startswith("us "):
        label = label[3:]
    return label


def dataset_origin(pkg):
    """{'external': bool, 'source': str} for a dataset dict. No queries.

    `kind` (hosted|pointer, written by the seed tool) wins; otherwise the owning
    organization decides. `source` is a short label for pointers only: the
    `source` extra, else the org title, else the first resource's host.
    """
    org = pkg.get("organization") or {}
    kind = _extra(pkg, "kind")
    if kind in ("hosted", "pointer"):
        external = kind == "pointer"
    else:
        external = org.get("name") in EXTERNAL_ORGS
    if not external:
        return {"external": False, "source": ""}
    source = _short(_extra(pkg, "source"))
    if not source and org.get("name") != "external-sources":
        source = _short(org.get("title"))
    if not source:
        resources = pkg.get("resources") or []
        url = resources[0].get("url") if resources else ""
        source = urlparse(url or "").hostname or ""
        source = source[4:] if source.startswith("www.") else source
    return {"external": True, "source": source[:24]}


def credit(pkg):
    """Who made a dataset: {'external', 'name', 'via', 'project'}. No queries.

    The one publisher rule every page uses. Hosted: BU Spark!, with the project
    (the `source` extra) when known. External: the real publisher, never the
    holding org. Analyze Boston pointers are the City of Boston's data,
    credited "via Analyze Boston"; others credit `source` as written (not
    dataset_origin's short label, which cuts "US Census Bureau" to "Census
    Bureau"), else the org title unless it is a listing bucket, else the host.
    """
    org = pkg.get("organization") or {}
    source = (_extra(pkg, "source") or "").strip()
    if not dataset_origin(pkg)["external"]:
        return {"external": False, "name": "BU Spark!", "via": None, "project": source}
    if "analyze boston" in source.lower() or org.get("name") == "analyze-boston-external":
        return {"external": True, "name": "City of Boston", "via": "Analyze Boston", "project": ""}
    name = source.split("(")[0].strip()
    if not name and org.get("name") not in EXTERNAL_ORGS:
        name = org.get("title") or ""
    if not name:
        resources = pkg.get("resources") or []
        name = urlparse((resources[0].get("url") if resources else "") or "").hostname or ""
        name = name[4:] if name.startswith("www.") else name
    return {"external": True, "name": name or toolkit._("an external publisher"),
            "via": None, "project": ""}


def datastore_preview(pkg):
    """First DataStore-backed resource of a dataset, with its first 10 rows.

    Dataset page only (never the homepage, see #7). Runs as the current user --
    no ignore_auth -- so a visitor sees only what datastore_search lets them.
    Fails closed: any error returns None and the template renders nothing.
    """
    try:
        res = next((r for r in pkg.get("resources") or []
                    if r.get("datastore_active")), None)
        if res is None:
            return None
        result = toolkit.get_action("datastore_search")(
            {}, {"resource_id": res["id"], "limit": 10})
        fields = [f for f in result["fields"] if f["id"] != "_id"]
        return {
            "resource": res,
            "fields": fields,
            "records": result["records"],
            "total": result.get("total"),
        }
    except Exception:
        log.warning("DataStore preview failed for %s", pkg.get("name"),
                    exc_info=True)
        return None


def topic_style(name):
    """(colour, scope) for a topic group name, or (None, "") if unknown."""
    return TOPIC_STYLE.get(name, (None, ""))


def get_helpers():
    from ckanext.spark import helpers_dataset, helpers_home, helpers_search, helpers_topic

    merged = {
        "spark_topic_style": topic_style,
        "spark_dataset_count": dataset_count,
        "spark_dataset_origin": dataset_origin,
        "spark_credit": credit,
        "spark_datastore_preview": datastore_preview,
    }
    for area in (helpers_home, helpers_topic, helpers_dataset, helpers_search):
        clash = set(merged) & set(area.HELPERS)
        assert not clash, f"helper name clash: {clash}"
        merged.update(area.HELPERS)
    return merged
