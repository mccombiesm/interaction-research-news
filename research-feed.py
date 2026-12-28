#!/usr/bin/env python3
"""Build news.html: recent research on CA-SLA, interactional competence and L1-L2 interaction.

Run:  python3 research-feed.py
Uses only the standard library, Crossref and OpenAlex. No accounts or keys.
"""
import datetime as dt
import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

DAYS = 60
HERE = Path(__file__).resolve().parent
SEEN_FILE = HERE / "seen.json"
OUT_FILE = HERE / "news.html"

# Core journals: every new article is listed. Edit freely (name: ISSN).
JOURNALS = {
    "Research on Language and Social Interaction": "0835-1813",
    "Applied Linguistics": "0142-6001",
    "The Modern Language Journal": "0026-7902",
    "Language Learning": "0023-8333",
    "Classroom Discourse": "1946-3014",
    "Journal of Pragmatics": "0378-2166",
    "System": "0346-251X",
    "Linguistics and Education": "0898-5898",
}

# Keyword searches across all other journals (OpenAlex title and abstract).
SEARCHES = [
    '"interactional competence"',
    '"conversation analysis" "second language"',
    '"conversation analysis" L2',
    '"conversation analysis" "language learning"',
    '"conversation analytic" L2',
    '"CA-SLA"',
    '"CA-for-SLA"',
    '"L1-L2 interaction"',
    '"second language interaction"',
    '"native and non-native speakers" interaction',
]

L2 = r"\b(L2|second[- ]language|foreign[- ]language|additional language|language learn\w*|EFL|ESL|SLA)\b"
CA = r"conversation[- ]analy"
L1L2 = (r"\bL1\s*[-–/]\s*L2\b|\bL2\s*[-–/]\s*L1\b|\b(non-?native)\b.{0,80}\b(interaction|conversation|talk)"
        r"|\b(interaction|conversation|talk)\b.{0,80}\bnon-?native")
SKIP_TITLES = r"^(editorial board|issue information|table of contents|contents|front matter|corrigendum|erratum)\b"


def tags_for(text):
    def has(pattern):
        return re.search(pattern, text, re.I) is not None

    tags = []
    if has(r"interactional competenc"):
        tags.append("Interactional competence")
    if has(r"\bCA-(for-)?SLA\b") or (has(CA) and has(L2)):
        tags.append("CA + L2")
    if has(L1L2) and has(r"interaction|conversation|talk") and has(r"language|speaker|learner|linguistic"):
        tags.append("L1-L2 interaction")
    if has(r"\b(L2|second[- ]language)( classroom| peer)? (interaction(s|al)?|talk|conversations?)\b") and has(r"language|speaker|learner|linguistic"):
        tags.append("L2 interaction")
    return tags


def get_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "research-feed/0.1"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                return json.load(response)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def clean(text):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"^abstract[:\s]*", "", text, flags=re.I)


def from_crossref(name, issn, since, today):
    query = urllib.parse.urlencode({
        "filter": f"from-created-date:{since},type:journal-article",
        "rows": 200,
        "select": "DOI,title,abstract,author,created",
    })
    message = get_json(f"https://api.crossref.org/journals/{issn}/works?{query}")["message"]
    if message["total-results"] > len(message["items"]):
        raise RuntimeError(f"only the first {len(message['items'])} of {message['total-results']} fetched")
    for work in message["items"]:
        yield {
            "doi": work["DOI"].lower(),
            "title": clean(" ".join(work.get("title", []))),
            "abstract": clean(work.get("abstract")),
            "authors": [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in work.get("author", [])],
            "journal": name,
            "date": work["created"]["date-time"][:10],
            "core": True,
        }


def openalex_abstract(work):
    index = work.get("abstract_inverted_index") or {}
    words = sorted((pos, word) for word, positions in index.items() for pos in positions)
    return clean(" ".join(word for _, word in words))


def openalex(filters, per_page):
    query = urllib.parse.urlencode({"filter": filters, "per-page": per_page, "sort": "publication_date:desc"})
    return get_json(f"https://api.openalex.org/works?{query}")


def from_openalex(search, since, today):
    data = openalex(
        f"title_and_abstract.search:{search},from_publication_date:{since},to_publication_date:{today},type:article|review",
        100,
    )
    for work in data["results"]:
        source = (work.get("primary_location") or {}).get("source") or {}
        # Journals only: this drops repository uploads such as Zenodo.
        if source.get("type") != "journal":
            continue
        yield {
            "doi": (work.get("doi") or "").lower().replace("https://doi.org/", ""),
            "url": work.get("id"),
            "title": clean(work.get("title")),
            "abstract": openalex_abstract(work),
            "authors": [a["author"]["display_name"] for a in work.get("authorships", [])],
            "journal": source.get("display_name", ""),
            "date": work["publication_date"],
            "core": False,
        }


def fill_abstracts(items, problems):
    missing = [i for i in items if i["core"] and not i["abstract"]]
    for start in range(0, len(missing), 50):
        batch = {i["doi"]: i for i in missing[start:start + 50]}
        try:
            for work in openalex("doi:" + "|".join(batch), 50)["results"]:
                item = batch.get((work.get("doi") or "").lower().replace("https://doi.org/", ""))
                if item:
                    item["abstract"] = openalex_abstract(work)
        except Exception as error:
            problems.append(f"Abstract lookup: {error}")


def collect(today):
    since = today - dt.timedelta(days=DAYS)
    items, keys, problems = [], set(), []
    sources = [(name, from_crossref, (name, issn)) for name, issn in JOURNALS.items()]
    sources += [(f"Search {s}", from_openalex, (s,)) for s in SEARCHES]
    for label, fetch, args in sources:
        try:
            for item in fetch(*args, since, today):
                title_key = re.sub(r"\W+", "", item["title"].lower())
                if not title_key or re.search(SKIP_TITLES, item["title"], re.I):
                    continue
                if title_key in keys or (item["doi"] and item["doi"] in keys):
                    continue
                keys.update(k for k in (title_key, item["doi"]) if k)
                items.append(item)
        except Exception as error:
            problems.append(f"{label}: {error}")
        time.sleep(1.1)  # Crossref's public limit is about one request a second
    fill_abstracts(items, problems)
    for item in items:
        item["tags"] = tags_for(f"{item['title']} {item['abstract']}")
    # Search hits must pass the same topic test; core journal articles are all kept.
    return [i for i in items if i["core"] or i["tags"]], problems


def mark_new(items, today):
    """Record when each article first appeared here. Nothing counts as new on the first run."""
    seen = json.loads(SEEN_FILE.read_text()) if SEEN_FILE.exists() else None
    record = dict(seen or {})
    for item in items:
        key = item["doi"] or item["title"].lower()
        record.setdefault(key, str(today) if seen is not None else "")
        item["new"] = record[key] == str(today)
    SEEN_FILE.write_text(json.dumps(record, indent=1))


def card(item):
    esc = html.escape
    link = f"https://doi.org/{urllib.parse.quote(item['doi'])}" if item["doi"] else item["url"]
    authors = ", ".join(item["authors"][:4]) + (" et al." if len(item["authors"]) > 4 else "")
    chips = "".join(f"<span class='tag'>{esc(t)}</span>" for t in item["tags"])
    if item["new"]:
        chips = "<span class='tag new'>New</span>" + chips
    abstract = (f"<details><summary>Abstract</summary><p>{esc(item['abstract'])}</p></details>"
                if item["abstract"] else "<p class='meta'>No abstract available</p>")
    return (f"<article data-tags='{esc('|'.join(item['tags']))}'>"
            f"<h3><a href='{esc(link)}' target='_blank' rel='noopener'>{esc(item['title'])}</a></h3>"
            f"<p class='meta'>{esc(authors)}</p>"
            f"<p class='meta'><em>{esc(item['journal'])}</em> · {item['date']} {chips}</p>{abstract}</article>")


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Interaction research news</title>
<style>
:root{color-scheme:light dark}
body{font:16px/1.5 system-ui,sans-serif;max-width:760px;margin:0 auto;padding:24px 16px}
h1{margin:0}h2{margin-top:32px;font-size:1.15rem}h3{font-size:1rem;margin:0 0 4px}
article{border-top:1px solid #8884;padding:14px 0}
.meta{margin:2px 0;font-size:.85rem;opacity:.75}
.tag{display:inline-block;border:1px solid #8886;border-radius:10px;padding:0 8px;margin-left:4px;font-size:.75rem}
.new{background:#c2410c;border-color:#c2410c;color:#fff}
input{font:inherit;width:100%;box-sizing:border-box;padding:8px;margin:16px 0 8px}
button{font:inherit;font-size:.85rem;margin:0 4px 4px 0;padding:3px 12px;border-radius:14px;border:1px solid #8886;background:none;color:inherit;cursor:pointer}
button[aria-pressed=true]{background:#2563eb;border-color:#2563eb;color:#fff}
summary{cursor:pointer;font-size:.85rem}
.warn{border:1px solid #c2410c;border-radius:8px;padding:8px 12px}
</style></head><body>
__BODY__
<script>
let tag = "";
const box = document.querySelector("input");
function apply() {
  const q = box.value.toLowerCase();
  document.querySelectorAll("article").forEach(a => {
    a.hidden = !(a.textContent.toLowerCase().includes(q) && (!tag || a.dataset.tags.split("|").includes(tag)));
  });
  document.querySelectorAll("section").forEach(s => {
    const n = s.querySelectorAll("article:not([hidden])").length;
    s.querySelector(".count").textContent = n;
    s.hidden = n === 0;
  });
}
box.addEventListener("input", apply);
document.querySelectorAll("button").forEach(b => b.addEventListener("click", () => {
  tag = b.dataset.tag;
  document.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", x === b));
  apply();
}));
apply();
</script></body></html>
"""


def section(title, items):
    cards = "".join(card(i) for i in sorted(items, key=lambda i: (i["new"], i["date"]), reverse=True))
    return f"<section><h2>{title} (<span class='count'>{len(items)}</span>)</h2>{cards}</section>"


def build(items, problems, today):
    body = [f"<h1>Interaction research news</h1><p class='meta'>Built {today} · last {DAYS} days · "
            f"{sum(i['new'] for i in items)} new today</p>"]
    if problems:
        lines = "".join(f"<li>{html.escape(p)}</li>" for p in problems)
        body.append(f"<div class='warn'>Some sources failed, so this page is incomplete:<ul>{lines}</ul></div>")
    body.append("<input type='search' placeholder='Filter by word, author or journal' aria-label='Filter'>")
    names = ["Interactional competence", "CA + L2", "L1-L2 interaction", "L2 interaction"]
    body.append("<div><button data-tag='' aria-pressed='true'>All</button>" + "".join(
        f"<button data-tag='{n}' aria-pressed='false'>{n}</button>" for n in names) + "</div>")
    body.append(section("On your topics: core journals", [i for i in items if i["core"] and i["tags"]]))
    body.append(section("On your topics: other journals (quality varies)",
                        [i for i in items if not i["core"] and i["tags"]]))
    body.append(section("Everything else in core journals", [i for i in items if not i["tags"]]))
    OUT_FILE.write_text(PAGE.replace("__BODY__", "".join(body)), encoding="utf-8")


def main():
    today = dt.date.today()
    items, problems = collect(today)
    if not items:
        raise SystemExit("Nothing fetched; page left unchanged.\n" + "\n".join(problems))
    mark_new(items, today)
    build(items, problems, today)
    core = sum(i["core"] for i in items)
    print(f"{len(items)} articles ({core} from core journals, {len(items) - core} from search), "
          f"{sum(bool(i['tags']) for i in items)} on topic")
    for problem in problems:
        print("PROBLEM:", problem)


if __name__ == "__main__":
    main()
