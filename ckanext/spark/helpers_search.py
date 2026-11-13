"""Template helpers owned by the "search" area of the topic-directory design.

Add helpers here and list them in HELPERS; helpers.get_helpers() merges every
area's HELPERS, so areas never edit the same Python file.
"""

import logging
from urllib.parse import urlparse

from ckan.plugins import toolkit

from ckanext.spark.helpers import _extra, dataset_origin

log = logging.getLogger(__name__)

# The Spark / External filter is a plain CKAN search param: CKAN turns
# ?extras_kind=pointer into fq `extras_kind:"pointer"` like any facet field.
KIND_PARAM = "extras_kind"

# Pointer orgs are listing buckets, not makers: "Analyze Boston (external)"
# must never read as who made the data.
ORG_LABELS = {
    "analyze-boston-external": "City of Boston · via Analyze Boston",
    "external-sources": "Other external publishers",
}


def credit(pkg):
    """Who made a dataset: {'external', 'name', 'via', 'project'}. No queries.

    Hosted: BU Spark!, with the project (the `source` extra) when known.
    External: the real publisher. Analyze Boston pointers are the City of
    Boston's data, credited "via Analyze Boston"; others credit `source`.
    """
    org = pkg.get("organization") or {}
    source = (_extra(pkg, "source") or "").strip()
    if not dataset_origin(pkg)["external"]:
        return {"external": False, "name": "BU Spark!", "via": None, "project": source}
    if "analyze boston" in source.lower() or org.get("name") == "analyze-boston-external":
        return {"external": True, "name": "City of Boston", "via": "Analyze Boston", "project": ""}
    name = source.split("(")[0].strip()
    if not name and org.get("name") not in ORG_LABELS:
        name = org.get("title") or ""
    if not name:
        resources = pkg.get("resources") or []
        name = urlparse((resources[0].get("url") if resources else "") or "").hostname or ""
        name = name[4:] if name.startswith("www.") else name
    return {"external": True, "name": name or toolkit._("an external publisher"), "via": None, "project": ""}


def facet_label(field, value, default=None):
    """Display label for an active filter or facet row."""
    if field == KIND_PARAM:
        return {"hosted": toolkit._("Spark projects"), "pointer": toolkit._("External")}.get(value, value)
    if field == "organization" and value in ORG_LABELS:
        return ORG_LABELS[value]
    return default or value


def facet_title(field, default=None):
    if field == KIND_PARAM:
        return toolkit._("Made by")
    if field == "organization":
        return toolkit._("Publishers")
    return default or field


def kind_counts(package_type="dataset"):
    """{'all', 'spark', 'external'} for the current search, ignoring the kind filter.

    /dataset only (never the homepage, see #7): one rows=0 query that rebuilds
    CKAN's own fq (views/dataset.py _get_search_details) minus extras_kind, so
    the Spark / External tabs show what each would return. Runs as the current
    user, so private datasets count only for those who can see them. Fails
    closed: any error returns None and the tabs render without counts.
    """
    try:
        args = toolkit.request.args
        fq = "".join(
            ' %s:"%s"' % (k, v)
            for k, v in args.items(multi=True)
            if k not in ("q", "page", "sort", KIND_PARAM) and v
            and not k.startswith("_") and not k.startswith("ext_")
        )
        fq += " +dataset_type:%s" % package_type
        result = toolkit.get_action("package_search")({}, {
            "q": args.get("q", ""),
            "fq": fq.strip(),
            "rows": 0,
            "facet.field": [KIND_PARAM],
            "facet.limit": -1,
            "include_private": toolkit.config.get("ckan.search.default_include_private"),
        })
    except Exception:
        log.warning("Spark/External counts failed", exc_info=True)
        return None
    items = result.get("search_facets", {}).get(KIND_PARAM, {}).get("items", [])
    # extras_* is a stemmed text field, so "hosted" facets as "host".
    return {
        "all": result.get("count", 0),
        "spark": sum(i["count"] for i in items if i["name"].startswith("host")),
        "external": sum(i["count"] for i in items if i["name"] == "pointer"),
    }


HELPERS = {
    "spark_credit": credit,
    "spark_facet_label": facet_label,
    "spark_facet_title": facet_title,
    "spark_kind_counts": kind_counts,
}
