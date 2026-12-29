# Turn by Turn

A daily news page of new research on CA-for-SLA, interactional competence, and L2 and L1-L2 interaction. It runs on your own Cloudflare account.

## What you need

- [Node.js](https://nodejs.org) (the current LTS version)
- A free [Cloudflare account](https://dash.cloudflare.com/sign-up)
- A free [OpenAlex API key](https://openalex.org/settings/api)
- Probably the Workers Paid plan (about $5 a month). The daily update is likely too heavy for the free plan's 10 ms CPU limit. It has not been tested on the free plan.

## Set up

Run these in a terminal, one at a time.

1. Get the code and sign in to Cloudflare:

```bash
git clone https://github.com/mccombiesm/interaction-research-news.git
```

```bash
cd interaction-research-news
```

```bash
npx wrangler login
```

2. Create your own storage:

```bash
npx wrangler kv namespace create NEWS
```

It prints an `id`. Open `wrangler.jsonc` and replace the `id` under `kv_namespaces` with yours. If Wrangler offers to add it for you, say no.

On the free plan, also delete the `"limits"` line.

3. Publish:

```bash
npx wrangler deploy
```

It prints your page's address. If this is your first Worker, it first asks you to choose a `workers.dev` name.

4. Add your two secrets. Each command asks you to paste or type the value.

```bash
npx wrangler secret put OPENALEX_KEY
```

```bash
npx wrangler secret put FEEDBACK_KEY
```

`FEEDBACK_KEY` is a passphrase you make up. Make it long. Enter it once under "Owner sign-in" at the bottom of your page to save your ratings and reading log across devices.

The page stays empty until the first daily update, at 11:00 UTC.

## Preview on your computer first (optional)

This fills a local copy right away, without waiting. Put your OpenAlex key in a file named `.dev.vars` (git ignores it):

```
OPENALEX_KEY=your-key
```

```bash
npx wrangler dev --test-scheduled
```

Open http://localhost:8787/__scheduled, wait about two minutes, then open http://localhost:8787.

## Make it yours

| To change | Edit |
| --- | --- |
| Journals that are always listed | `JOURNALS` in `worker.js` |
| Keyword searches | `SEARCHES` in `worker.js` |
| Journal shown even when off topic | `ALWAYS` in `page.html` |
| Library link (set to BYU) | search for `Get via BYU` in `page.html` |
| Update time | `crons` in `wrangler.jsonc` (UTC) |

After any change, run `npx wrangler deploy` again.

To review your ratings, run `node feedback-report.mjs`. `research-feed.py` is an early prototype and is not needed.
