# Ticket Router Evals

An open-source exam for an AI support-ticket router, plus a public website that shows its scores.
200 hand-labelled support tickets with known right answers; a harness that runs any router on any
model, scores it and compares runs. Every published number comes from a committed results file and
can be re-checked from this repo without an API key.

> **Status: in progress.** The dataset (version 1.0, frozen) and the harness are done. All three
> routers, v1, v2 and v3, are built and scored on the dev set ([`results/`](results/)). v3 was
> tuned on those same tickets, so its dev scores flatter it; the locked test set has not been run
> yet. The reply judge, the website, the scorecard image and the regression check are still being
> built.

The router triages tickets for **Ledgerly**, a fictional cloud accounting app for small businesses
in Pakistan and the UAE. For each ticket it returns one JSON object: the team, the urgency (P1 to
P4), whether a human must step in, the issues, the customer's language (English, Urdu, Roman Urdu
or mixed), a draft reply and one sentence of reasoning. The headline metric is **P1 recall**: of
the true emergencies, how many it caught.

## Quickstart

You need [git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/getting-started/installation/).
uv installs the right Python (3.14) on its own.

**1. Install.**

```sh
git clone https://github.com/Toolshed-Agency/Ticket-Router-Evals.git
cd Ticket-Router-Evals
uv sync
```

**2. Re-check a published run, no key needed.** `rescore` recomputes every metric in a results
file from its stored outputs and exits 0 when they match:

```sh
uv run ticket-evals rescore results/20261207t095333z-v1-gemini-3-1-flash-lite-dev-x3.json
```

**3. Run the router yourself**, on the free tier. Get a key from
[Google AI Studio](https://aistudio.google.com/apikey) on a project with no billing account
attached, copy `.env.example` to `.env` and set `GEMINI_API_KEY` in it. Then:

```sh
uv run --env-file .env ticket-evals run --router v1 --model gemini-3.1-flash-lite --split dev --limit 20 --no-judge
```

`--limit 20` scores the first 20 dev tickets, prints a summary and writes nothing. Without
`--limit`, a run writes `results/<run-id>.json`. Replies are cached, so rerunning a finished
command costs no calls. The free tier allows 15 requests a minute and 500 a day per model; a run
that hits the daily limit stops with exit code 3, and the same command the next day picks up where
it stopped.

`uv run ticket-evals compare <a.json> <b.json>` compares two runs metric by metric and lists the
tickets that flipped. `uv run ticket-evals validate-data` checks the dataset. Every command has
`--help`.

## Bring your own tickets

**Your own router.** A router is any class with a `name` and a `predict` method that takes one
`Ticket` and returns one `RouterOutput` (both in [`router/schema.py`](router/schema.py)). It is
built with the harness's model client, which handles the provider, the cache, retries, cost and
latency. When it cannot produce a valid answer it raises `InvalidOutput` with the model's text,
which counts as wrong on every field.

```python
from harness.contracts import InvalidOutput
from harness.model import ModelClient
from router.schema import RouterOutput, Ticket


class MyRouter:
    name = "my-router"

    def __init__(self, client: ModelClient) -> None:
        self._client = client

    def predict(self, ticket: Ticket) -> RouterOutput:
        ...  # call self._client.generate(...), then build a RouterOutput
```

Save it as `my_router.py` in the repo root and run it with `--router my_router:MyRouter`.
[`router/v1.py`](router/v1.py) is a complete example in about 60 lines.

**Your own tickets.** Any JSONL file in the ticket-record format runs with `--data`, in place of
`--split`:

```sh
uv run --env-file .env ticket-evals run --router v1 --model gemini-3.1-flash-lite --data my_tickets.jsonl
uv run ticket-evals validate-data --data my_tickets.jsonl
```

The format is [`docs/schemas/ticket-record.schema.json`](docs/schemas/ticket-record.schema.json):
each line holds the ticket's inputs and its right answers (`gold`); `meta` and `canary` are
optional.

## Where things are

| Path | What it holds |
|---|---|
| [`data/`](data/) | The 200 tickets: 150 dev, 50 test (locked until the final runs) |
| [`router/`](router/) | The routers and their prompts |
| [`harness/`](harness/), [`evals/`](evals/) | The harness, the metrics and the `ticket-evals` command |
| [`results/`](results/) | One file per run, committed, never edited |
| [`context/policies.md`](context/policies.md) | Ledgerly's policy, which draft replies are graded against |
| [`docs/labeling-guide.md`](docs/labeling-guide.md) | How every ticket was labelled |
| [`docs/engineering/specs/`](docs/engineering/specs/) | The design spec: every decision and why |

## Website

The report card website (scores, comparisons and every ticket the router got right or wrong) is
not live yet. Its address will be added here when it is.

## License

Code: [MIT](LICENSE). Data: [CC BY 4.0](data/LICENSE). Ledgerly, its customers and every name,
email, phone number and account id in the tickets are fictional.

---

Built by [Toolshed](https://toolshedservices.com).
