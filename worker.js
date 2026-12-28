// Daily research feed: CA-SLA, interactional competence, L2 and L1-L2 interaction.
// The cron trigger fetches Crossref and OpenAlex into KV; the site reads from KV.
import PAGE from "./page.html";

const DAYS = 60;

// Core journals: every new article is listed. [name, ISSN]
const JOURNALS = [
  ["Research on Language and Social Interaction", "0835-1813"],
  ["Applied Linguistics", "0142-6001"],
  ["The Modern Language Journal", "0026-7902"],
  ["Language Learning", "0023-8333"],
  ["Classroom Discourse", "1946-3014"],
  ["Journal of Pragmatics", "0378-2166"],
  ["System", "0346-251X"],
  ["Linguistics and Education", "0898-5898"],
];

// Keyword searches across other journals (OpenAlex title and abstract).
const SEARCHES = [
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
];

const LANGUAGE = /language|speaker|learner|linguistic/i;
const L2 = /\b(L2|second[- ]language|foreign[- ]language|additional language|language learn\w*|multilingual|EFL|ESL|SLA)\b/i;
const CA = /conversation[- ]analy/i;
const TALK = /\b(interaction\w*|talk|conversation\w*|repair|turn[- ]taking)\b/i;
const L1L2 = /\bL1\s*[-–/]\s*L2\b|\bL2\s*[-–/]\s*L1\b|\bnon-?native\b.{0,80}\b(interaction|conversation|talk)|\b(interaction|conversation|talk)\b.{0,80}\bnon-?native/i;
// Statistical "interaction effects" are not talk.
const STATS = /\binteraction (effects?|terms?)\b|\btreatment interaction\b|\binteraction between\b/gi;
const SKIP_TITLES = /^(editorial board|issue information|table of contents|contents|front matter|corrigendum|erratum)\b/i;

export function tagsFor(text) {
  const tags = [];
  const language = LANGUAGE.test(text);
  if (/interactional competenc/i.test(text)) tags.push("Interactional competence");
  if (/\bCA-(for-)?SLA\b/i.test(text) || (CA.test(text) && L2.test(text))) tags.push("CA + L2");
  if (language && L1L2.test(text)) tags.push("L1-L2 interaction");
  if (language && L2.test(text) && TALK.test(text.replace(STATS, ""))) tags.push("L2 interaction");
  if (CA.test(text)) tags.push("Conversation analysis");
  return tags;
}

const ENTITIES = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };

function clean(text) {
  return (text || "")
    .replace(/&(amp|lt|gt|quot|apos|nbsp);/g, (_, name) => ENTITIES[name])
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/^abstract[:\s]*/i, "");
}

function openalexAbstract(index) {
  const words = [];
  for (const [word, positions] of Object.entries(index || {})) {
    for (const position of positions) words[position] = word;
  }
  return clean(words.filter(Boolean).join(" "));
}

const doiOf = (url) => (url || "").toLowerCase().replace("https://doi.org/", "");

async function getJson(url) {
  const response = await fetch(url, { headers: { "User-Agent": "research-feed/0.2" } });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function openalex(env, filter, perPage) {
  const query = new URLSearchParams({
    filter,
    "per-page": perPage,
    sort: "publication_date:desc",
    select: "id,doi,title,publication_date,primary_location,authorships,abstract_inverted_index",
  });
  if (env.OPENALEX_KEY) query.set("api_key", env.OPENALEX_KEY);
  return getJson(`https://api.openalex.org/works?${query}`);
}

async function fromCrossref([name, issn], since) {
  const query = new URLSearchParams({
    filter: `from-created-date:${since},type:journal-article`,
    rows: 200,
    select: "DOI,title,abstract,author,created",
  });
  const { message } = await getJson(`https://api.crossref.org/journals/${issn}/works?${query}`);
  return message.items.map((work) => ({
    doi: work.DOI.toLowerCase(),
    title: clean((work.title || []).join(" ")),
    abstract: clean(work.abstract),
    authors: (work.author || []).map((a) => `${a.given || ""} ${a.family || ""}`.trim()),
    journal: name,
    date: work.created["date-time"].slice(0, 10),
    core: true,
  }));
}

async function fromOpenalex(env, search, since, today) {
  const filter = `title_and_abstract.search:${search},from_publication_date:${since},to_publication_date:${today},type:article|review`;
  const { results } = await openalex(env, filter, 50);
  // Journals only: this drops repository uploads such as Zenodo.
  return results
    .filter((work) => work.primary_location?.source?.type === "journal")
    .map((work) => ({
      doi: doiOf(work.doi),
      url: work.id,
      title: clean(work.title),
      abstract: openalexAbstract(work.abstract_inverted_index),
      authors: work.authorships.map((a) => a.author.display_name),
      journal: clean(work.primary_location.source.display_name),
      date: work.publication_date,
      core: false,
    }));
}

const titleKey = (title) => title.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export async function update(env, now = new Date()) {
  const today = now.toISOString().slice(0, 10);
  const since = new Date(now - DAYS * 864e5).toISOString().slice(0, 10);
  const previous = await env.NEWS.get("data", "json");

  const fetched = [];
  const problems = [];
  const sources = [
    ...JOURNALS.map((j) => [j[0], () => fromCrossref(j, since)]),
    ...SEARCHES.map((s) => [`Search ${s}`, () => fromOpenalex(env, s, since, today)]),
  ];
  for (const [label, run] of sources) {
    try {
      fetched.push(...(await run()));
    } catch (error) {
      problems.push(`${label}: ${error.message}`);
    }
    await pause(1100); // Crossref's public limit is about one request a second
  }

  // Start from yesterday's list so a failed source does not empty the page.
  const items = new Map();
  const titles = new Map();
  for (const item of previous?.items || []) {
    if (item.date >= since) {
      items.set(item.key, item);
      titles.set(titleKey(item.title), item.key);
    }
  }
  for (const item of fetched) {
    const slug = titleKey(item.title);
    if (!slug || SKIP_TITLES.test(item.title)) continue;
    const key = titles.get(slug) || item.doi || slug;
    const old = items.get(key);
    if (old?.core && !item.core) continue;
    items.set(key, {
      ...item,
      key,
      abstract: item.abstract || old?.abstract || "",
      // On the very first run nothing should look new, so use the article's own date.
      firstSeen: old?.firstSeen || (previous ? today : item.date),
    });
    titles.set(slug, key);
  }

  const missing = [...items.values()].filter((i) => i.core && !i.abstract && i.doi);
  for (let start = 0; start < missing.length; start += 50) {
    const batch = new Map(missing.slice(start, start + 50).map((i) => [i.doi, i]));
    try {
      const { results } = await openalex(env, `doi:${[...batch.keys()].join("|")}`, 50);
      for (const work of results) {
        const item = batch.get(doiOf(work.doi));
        if (item) item.abstract = openalexAbstract(work.abstract_inverted_index);
      }
    } catch (error) {
      problems.push(`Abstract lookup: ${error.message}`);
      break;
    }
  }

  const list = [];
  for (const item of items.values()) {
    item.tags = tagsFor(`${item.title} ${item.abstract}`);
    // Search hits must be on topic; core journal articles are all kept.
    if (item.core || item.tags.length) list.push(item);
  }
  list.sort((a, b) => b.date.localeCompare(a.date));

  const data = {
    updated: fetched.length ? now.toISOString() : previous?.updated || null,
    days: DAYS,
    problems,
    items: list,
  };
  await env.NEWS.put("data", JSON.stringify(data));
  console.log(`saved ${list.length} articles, ${problems.length} problems`, problems);
  return data;
}

// Only an excerpt of each abstract is published, with a link to the full article.
export function publicView(data) {
  return {
    ...data,
    items: data.items.map(({ key, abstract, ...item }) => ({
      ...item,
      abstract: abstract.length > 500 ? `${abstract.slice(0, 500).replace(/\s+\S*$/, "")}…` : abstract,
    })),
  };
}

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    const headers = { "X-Robots-Tag": "noindex, nofollow", "Cache-Control": "public, max-age=300" };
    if (pathname === "/") {
      return new Response(PAGE, { headers: { ...headers, "Content-Type": "text/html; charset=utf-8" } });
    }
    if (pathname === "/data.json") {
      const data = await env.NEWS.get("data", "json");
      return Response.json(data ? publicView(data) : { updated: null, problems: [], items: [] }, { headers });
    }
    return new Response("Not found", { status: 404 });
  },

  async scheduled(controller, env, ctx) {
    ctx.waitUntil(update(env));
  },
};
