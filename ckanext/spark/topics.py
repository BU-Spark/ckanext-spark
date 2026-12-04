"""The Data@Spark topic taxonomy.

This is the rolled-up ("academic disciplines") list of ~11 categories, NOT the
detailed 40-50 item breakdown. CKAN's topic model is flat, so only the top level
is representable -- the detailed list would need a hierarchy CKAN doesn't have.

Kept deliberately identical to `SPARK_TOPICS` in the Atlas project gallery
(spark-portfolio/hub/lib/data.ts) so a dataset and a project describe themselves
with the same words. If that list changes, change this one in the same PR.

Topics are modelled as CKAN *groups*, not free tags: groups are flat (so they
fit the constraint), but unlike tags they are a controlled vocabulary, they get
a browsable page each, and CKAN already facets search on them. The `featured`
tag is unrelated -- that's a flag, not a topic.

Each entry is (name, title). `name` is the CKAN group name: it is the URL
(/group/<name>) and the key datasets are joined on, so it is written down
explicitly rather than derived from the title. Deriving it would mean that
retitling a topic silently changes its URL and orphans every dataset filed
under the old one. Retitle freely; never edit a `name`.
"""

SPARK_TOPICS = [
    ("housing-urban-development", "Housing & Urban Development"),
    ("government-politics-public-policy", "Government, Politics & Public Policy"),
    ("criminal-justice-public-safety", "Criminal Justice & Public Safety"),
    ("education-learning", "Education & Learning"),
    ("immigration-community-social-services", "Immigration, Community & Social Services"),
    ("business-economy-work", "Business, Economy & Work"),
    ("health-medicine-wellbeing", "Health, Medicine & Wellbeing"),
    ("environment-sustainability", "Environment & Sustainability"),
    ("law-civil-rights", "Law & Civil Rights"),
    ("media-technology-communication", "Media, Technology & Communication"),
    ("arts-culture-humanities", "Arts, Culture & Humanities"),
]

# name -> title, for turning a search facet (which reports group names) back
# into something displayable.
TITLES = dict(SPARK_TOPICS)

# Display order and numbering for every page ("Topic 08 of 11"): by title, as
# the topic-directory index does (Arts = 01). SPARK_TOPICS keeps Atlas's order.
BY_TITLE = sorted(SPARK_TOPICS, key=lambda t: t[1])

# Quiet wayfinding colour and a one-line scope per topic (Data@Spark "topic
# directory" design). Every colour is >= 4.9:1 on the paper background, so it is
# safe for text. Teal stays reserved for brand and actions. Keyed by group name,
# so retitling a topic never breaks its colour. Atlas doesn't use these, so they
# are deliberately kept out of SPARK_TOPICS (which must stay identical to Atlas).
TOPIC_STYLE = {
    "housing-urban-development": ("#9a4a14", "Property, permits, transit and neighbourhoods."),
    "government-politics-public-policy": ("#5b4a9e", "Legislation, elections, census and city services."),
    "criminal-justice-public-safety": ("#a3372a", "Policing, courts, incidents and public-records requests."),
    "education-learning": ("#2f5ea8", "Schools, universities and research output."),
    "immigration-community-social-services": ("#6e5d1a", "Communities, demographics and social services."),
    "business-economy-work": ("#7a5a12", "Payrolls, permits, jobs and the local economy."),
    "health-medicine-wellbeing": ("#a8325e", "Public health, disparities and wellbeing."),
    "environment-sustainability": ("#3d7a2a", "Climate, mobility and sustainability."),
    "law-civil-rights": ("#4b5563", "Civil rights, violations and legal records."),
    "media-technology-communication": ("#1f6a8a", "Media, open-data quality and technology."),
    "arts-culture-humanities": ("#8a3b6f", "Archives, historical records, culture and the humanities."),
}
