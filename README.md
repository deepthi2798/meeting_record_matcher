# Meeting Record Matching System

Matches CRM meeting records against Calendar events, scores confidence,
evaluates against partial ground truth, and serves predictions via a REST API.

## How to run

**macOS / Linux:**

```bash
pip install -r requirements.txt

./run.sh pipeline    # runs ingestion -> matching -> evaluation, writes outputs/
./run.sh api         # starts the REST API on :8000
./run.sh test        # runs the test suite
```

**Windows (PowerShell):** `run.sh` won't execute directly (`chmod` and `./`
aren't a thing in PowerShell) — call the underlying commands instead:

```powershell
pip install -r requirements.txt

python main.py --data-dir data --out outputs   # pipeline (use "py" instead of "python" if that's not recognized)
uvicorn src.api:app --host 0.0.0.0 --port 8000  # API
pytest tests/                                    # tests
```

If you do have `bash` available on Windows (Git Bash, WSL), `bash run.sh pipeline` also works without needing `chmod` or `./`.

`outputs/matches.json`, `outputs/all_candidates.json`, and
`outputs/evaluation_report.json` are written by the pipeline run.

### API

Start it with:

```bash
./run.sh api
# or, if run.sh doesn't execute on your OS (e.g. Windows PowerShell):
uvicorn src.api:app --host 0.0.0.0 --port 8000
```

Once it's running you'll see `Uvicorn running on http://0.0.0.0:8000`. Leave
that terminal open (closing it or `Ctrl+C` stops the server), and view it
from a browser at `http://localhost:8000` (the `0.0.0.0` in the startup log
just means "listening on all interfaces" — you always browse via `localhost`).

**Interactive docs (try every endpoint from the browser, no curl needed):**

```
http://localhost:8000/docs
```

This is auto-generated Swagger UI — expand an endpoint, click "Try it out,"
fill in any parameters, and click "Execute" to see the live response.

**Endpoints:**

| Endpoint | Description | Try it directly |
|---|---|---|
| `GET /health` | liveness check | `http://localhost:8000/health` |
| `GET /matches` | all accepted matches with confidence + reasons | `http://localhost:8000/matches` |
| `GET /matches/crm/{crm_id}` | best match for one CRM record | `http://localhost:8000/matches/crm/CRM-1001` |
| `GET /candidates?crm_id=&calendar_id=` | raw pairwise score for any pair, matched or not (e.g. a labeled-false pair like CRM-1001/CAL-A8, to see why it was rejected) | `http://localhost:8000/candidates?crm_id=CRM-1001&calendar_id=CAL-A8` |
| `POST /rescore` | recompute from the JSON files on disk (no browser — use `/docs` or curl) | — |

`GET` endpoints can be opened directly in any browser. For the `POST`
endpoint, use the `/docs` UI, or from a second terminal:

```bash
curl -X POST http://localhost:8000/rescore
```

## Results (on the provided data + labels)

- 20 CRM records, 22 calendar records.
- 1 intra-source duplicate pair correctly detected: **CAL-A5 / CAL-A6**
  (labeled duplicate=true).
- 17 cross-source matches accepted (of 20 CRM records; 3 have no calendar
  counterpart, which is correct — see "records with no match" below).
- On the 13 labeled cross-source pairs (8 true, 5 false):
  **precision = 1.0, recall = 1.0, F1 = 1.0** — every labeled true pair is
  recovered, every labeled false pair is rejected.
- 9 additional matches were predicted beyond the labeled set. I manually
  reviewed all 9 against the source data; all look correct (e.g.
  CRM-1013 -> CAL-A14, an internal "LP Advisory Committee Prep" meeting with
  no client on file, matched on date/time/attendee-overlap alone).

Run `./run.sh pipeline` to regenerate these numbers.

## Approach

**Pipeline:** ingest -> normalize -> dedup (intra-source) -> pairwise feature
scoring -> greedy 1:1 assignment -> evaluate.

**Matching strategy:** weighted heuristic scoring, not a trained model. With
20x22 records and only 13 labeled pairs, there isn't enough data to fit or
validate a model responsibly — a hand-weighted scorer that I can inspect and
justify feature-by-feature is more trustworthy here, and the problem
statement explicitly allows it. Each CRM/Calendar pair gets scored on:

- **date** (exact day match, small tolerance for date-boundary slippage)
- **time** (close in minutes; see timezone handling below)
- **name** (client name vs. attendee email local-parts)
- **company** (client company vs. attendee email domains, and vs. title/description text)
- **subject/text** (string + token-overlap similarity between subject/notes and title/description)
- **owner** (relationship_owner vs. organizer/attendees)
- **location** (coarse virtual/in-person bucket — kept low-weight, see below)

Weights shift for **internal meetings** (no client_name/company on file):
name/company weight is zeroed out entirely rather than scored as 0, and
redistributed to subject-text and owner/attendee-overlap, which are the only
real signal available for those records.

Candidates are generated with a same-day (±1 day) blocking filter, scored,
then assigned greedily (highest score first, enforcing one CRM record and
one calendar record can each be used only once). This is simpler than an
optimal bipartite assignment (e.g. Hungarian algorithm) — adequate here, and
noted as the first thing I'd swap in if the dataset grew.

## Key decisions on messy data

- **Malformed date** (`CRM-1008`: `"03-15/2025"` instead of `"2025-03-15"`):
  parsed with a fallback that tries a few known formats, then falls back to
  pulling three numeric groups and guessing which is the year (>31). Verified
  it still matches correctly (see `test_malformed_crm_date_still_matches`).

- **Mixed timezone representation**: most calendar timestamps are naive local
  time, but `CAL-A4` is explicit UTC (`...19:00:00Z`) while its matching CRM
  record says `14:00` — a 5-hour offset. Rather than hardcode one offset (I
  couldn't fully confirm daylight saving vs. standard time from 20 records),
  the time-proximity feature tries a small set of plausible offsets (0h, 4h,
  5h) whenever a "Z" suffix is present and keeps the best alignment. This is
  flagged in the code as an assumption worth confirming with the data owner.

- **Conflicting location fields**: e.g. `CRM-1002` says "NYC Office" while its
  true match `CAL-A2` says "Zoom - https://...". Location is real signal but
  unreliable as ground truth (a meeting can be rescheduled to virtual and the
  CRM record never updated), so it's normalized to a coarse
  virtual/in-person/unknown bucket and given the *lowest* feature weight —
  useful as a tie-breaker, never a deciding factor.

- **Duplicate record within a source**: `CAL-A5` / `CAL-A6` both describe the
  same Pinnacle Group investor update, ~30 minutes apart, with overlapping
  attendees. Detected generically (same day, attendee-overlap ≥ 0.4, title
  similarity ≥ 0.4 by either character-level or token-level comparison — the
  two titles are worded in different order, so token overlap catches it
  where a naive string-diff wouldn't). One record is picked as canonical
  (more complete attendee list, ties broken by earlier `created_at`) and only
  it competes for a cross-source match; the other is excluded from matching
  entirely rather than left free to create a second, spurious match.

- **Records genuinely present in only one source**: e.g. `CRM-1010` (Northwind
  strategy call) and `CRM-1020` (Northwind follow-up) have no calendar
  counterpart in the data; `CAL-A11` (tentative client reception, no
  attendees/location) and the recurring `CAL-A3`/`CAL-A18` "Weekly Team Sync"
  instances have no CRM counterpart. The system leaves these unmatched
  (confidence "none") instead of forcing a low-quality match — a threshold
  (`LOW_THRESHOLD = 0.45`) exists specifically to allow "no match" as a valid
  output.

- **Recurring events aren't duplicates**: `CAL-A3` and `CAL-A18` are the same
  recurring "Weekly Team Sync" series but on different dates — the dedup
  logic requires same-day timestamps, so different occurrences of a
  recurring meeting are correctly treated as distinct events, not folded
  together.

- **State/status conflicts** (`CRM-1009`: status is "Cancelled", notes say it
  was rescheduled to 3/26): I chose to still match it to `CAL-A10` (the
  original 3/19 calendar entry) — the CRM record and the calendar event both
  refer to the *same originally-scheduled* real-world meeting, even though it
  didn't happen as planned. Matching describes "do these records refer to
  the same meeting," not "was the meeting successful," so I treat status as
  informational, not as a matching signal. This is a judgment call, flagged
  here for review.

- **Obfuscated email** (`CAL-A16` attendee `"raj.patel[at]atlasvc.com"`):
  normalized `[at]`/`(at)` to `@` before parsing domain/local-part.

## What I'd do with more time

- Replace greedy assignment with an optimal bipartite matching (Hungarian
  algorithm / `scipy.optimize.linear_sum_assignment`) for correctness at
  larger scale — greedy can occasionally strand a better global pairing.
- Confirm the UTC-offset assumption for `CAL-A4`-style timestamps with
  whoever owns the calendar integration, instead of testing candidate offsets.
- Add a small labeled validation set specifically for the "internal meeting"
  case (no client on file) — right now it's inferred and reasoned about, but
  I only have a few real examples to check it against.
- Property-based/fuzz tests for the date parser given more exotic malformed
  formats than the one example in this dataset.

## AI tool usage

I used Claude (via the Claude.ai coding environment) to help scaffold the
module layout, write the normalization/feature functions, and draft this
README from decisions made while inspecting the data. I reviewed every
labeled pair and every messy-data case by hand first (reading through all 20
CRM records and 22 calendar records) so the matching *rules* reflect my own
read of the data, not a default the model suggested — the timezone-offset
handling and the "cancelled but still matches" call in particular were
decisions I made by inspecting the specific records, not something an LLM
proposed. Where AI-generated code needed correction: an early version of the
duplicate-title check used only character-level string similarity
(`SequenceMatcher`), which scored `CAL-A5`/`CAL-A6`'s titles too low because
the words are in a different order ("Investor Update - Pinnacle" vs.
"Pinnacle Group - Q1 Update"); I caught this by checking the pipeline output
against the labeled duplicate and fixed it by adding a token-overlap
(Jaccard) comparison alongside the character-level one.

Time spent: ~3.5 hours.