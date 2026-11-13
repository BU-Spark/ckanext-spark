"""Template helpers owned by the "dataset" area of the topic-directory design.

Add helpers here and list them in HELPERS; helpers.get_helpers() merges every
area's HELPERS, so areas never edit the same Python file.

Dataset page only. Nothing here may be called from the homepage (#7): the one
query (related_datasets) is a per-dataset package_search.
"""

import logging
import re
from urllib.parse import urlparse

from ckan.plugins import toolkit

from ckanext.spark.helpers import _extra, dataset_origin
from ckanext.spark.topics import SPARK_TOPICS, TOPIC_STYLE

log = logging.getLogger(__name__)

# Extras the seed tool writes for its own bookkeeping. The page presents them
# (made by / license / files pending), so "Additional info" must not repeat them raw.
SEED_EXTRAS = {"kind", "storage", "license_note", "source"}

# Tags that only mirror a seed extra; the kind marker and the files note say it better.
INTERNAL_TAGS = {"pointer", "storage-pending"}

_REPO = re.compile(r"[\w.-]+/[\w.-]+")


def _host(url):
    host = urlparse(url or "").hostname or ""
    return host[4:] if host.startswith("www.") else host


def _is_url(url):
    return urlparse(url or "").scheme in ("http", "https")


def dataset_topics(pkg):
    """The dataset's topic groups in taxonomy order: [{name, title, colour}].

    Taxonomy order, not pkg['groups'] order, so a dataset's "home" topic (the
    first one, used for the breadcrumb) is stable across edits.
    """
    have = {g.get("name") for g in pkg.get("groups") or []}
    return [{"name": n, "title": t, "colour": TOPIC_STYLE[n][0]}
            for n, t in SPARK_TOPICS if n in have and n in TOPIC_STYLE]


def dataset_profile(pkg):
    """Who made a dataset and where its files live, for the page header. No queries.

    publisher - who to credit. Pointers credit the real publisher, never the
                holding org: Analyze Boston pointers are "City of Boston" (via
                Analyze Boston); others credit their `source` extra.
    site      - what to call the place the data lives ("Analyze Boston",
                "data.census.gov"); `landing` is its URL.
    repo      - a hosted dataset's source repository URL, if known.
    """
    external = dataset_origin(pkg)["external"]
    source = (_extra(pkg, "source") or "").strip()
    note = (_extra(pkg, "license_note") or "").strip()
    resources = pkg.get("resources") or []
    urls = [r.get("url") for r in resources if _is_url(r.get("url"))]

    if external:
        org_title = ((pkg.get("organization") or {}).get("title") or "")
        label = source or org_title
        landing = urls[0] if urls else ""
        if "analyze boston" in label.lower():
            publisher, via = "City of Boston", "Analyze Boston"
        else:
            # "Foo (foo.org)" -> "Foo"; an org title like "External sources" is not a publisher.
            publisher = source.split("(")[0].strip() or _host(landing)
            via = ""
        repo = ""
        site = via or _host(landing) or publisher
        credit = "Published by " + publisher + (" · via " + via if via else "")
    else:
        publisher, via = "BU Spark!", ""
        repo = next((u for u in urls if _host(u) == "github.com"), "")
        if not repo and _REPO.fullmatch(source):
            repo = "https://github.com/" + source
        landing = repo
        site = "GitHub" if repo else ""
        credit = ("From " + source) if source else "BU Spark!"

    if pkg.get("license_id") and pkg.get("license_title"):
        license_text, license_url = pkg["license_title"], pkg.get("license_url") or ""
    elif note:
        license_text = note[:1].upper() + note[1:]
        license_url = landing if note.lower() == "see source" else ""
    else:
        license_text, license_url = "", ""

    tags = [t.get("name") for t in pkg.get("tags") or []]
    storage = _extra(pkg, "storage") or ""
    return {
        "external": external,
        "publisher": publisher,
        "via": via,
        "site": site,
        "landing": landing,
        "host": _host(landing),
        "repo": repo,
        "source": source,
        "credit": credit,
        "license_text": license_text,
        "license_url": license_url,
        "pending": "storage-pending" in tags or storage.startswith("pending"),
        "tags": [t for t in tags if t not in INTERNAL_TAGS],
    }


def visible_extras(pkg):
    """Sorted (key, value) extras minus the seed tool's bookkeeping keys."""
    return sorted((e["key"], e["value"]) for e in pkg.get("extras") or []
                  if e.get("key") not in SEED_EXTRAS)


def related_datasets(pkg, limit=6):
    """Up to `limit` other datasets sharing a topic, Spark and external interleaved.

    One package_search, run as the current user (so private datasets follow
    normal permissions). Fails closed to [] -- a slow Solr drops the section,
    never the page. Each item is {"pkg": dict, "topic": shared topic name}.
    """
    names = [t["name"] for t in dataset_topics(pkg)]
    if not names or not pkg.get("id"):
        return []
    # Group names are CKAN-validated ([a-z0-9_-]) and id is a UUID, so quoting is enough.
    fq = 'groups:(%s) -id:"%s"' % (" OR ".join('"%s"' % n for n in names), pkg["id"])
    try:
        found = toolkit.get_action("package_search")(
            # ponytail: one page of 100 covers the whole topic (catalog is ~28 datasets), so
            # interleaving sees every Spark result; past 100 per topic, run two searches
            # (fq extras_kind:hosted / -extras_kind:hosted, rows=limit each).
            {}, {"fq": fq, "rows": 100, "sort": "metadata_modified desc"})["results"]
    except Exception:
        log.warning("Related datasets failed for %s", pkg.get("name"), exc_info=True)
        return []
    spark = [p for p in found if not dataset_origin(p)["external"]]
    ext = [p for p in found if dataset_origin(p)["external"]]
    mixed = []
    while spark or ext:
        mixed += [lst.pop(0) for lst in (spark, ext) if lst]
    out = []
    for p in mixed[:limit]:
        have = {g.get("name") for g in p.get("groups") or []}
        out.append({"pkg": p, "topic": next((n for n in names if n in have), names[0])})
    return out


HELPERS = {
    "spark_dataset_topics": dataset_topics,
    "spark_dataset_profile": dataset_profile,
    "spark_visible_extras": visible_extras,
    "spark_related_datasets": related_datasets,
}
