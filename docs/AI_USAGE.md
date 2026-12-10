# AI Tool Usage

I used AI tools throughout, in two phases. In segments 1–7, I built the service with ChatGPT and Claude chat, copying code into the project. In segments 8–16, I hardened, packaged and documented it with Claude Code, which works directly in the repository.

## Tools used

| Tool | Used for |
|---|---|
| **ChatGPT** and **Claude** (chat) | Segments 1–7: project setup, models, ingestion API, scoring, query endpoints, metrics. I described what I wanted, reviewed the code, and pasted it into the project. |
| **Claude Code** (Anthropic, agentic CLI/desktop) | Segments 8–16: pytest configuration, expanding the test suite, debugging the blank ReDoc page, Dockerfile and Compose, README, design document, this file |

## How the work was split

The project was built in segments. Each segment was a small, reviewable change with a clear "done" check:

| # | Segment | Primarily |
|---|---|---|
| 1–7 | Project skeleton, models and migrations, ingestion API, hygiene scoring, latest-health / unhealthy / metrics endpoints, OpenAPI | Design by me; code mostly AI-drafted (ChatGPT / Claude chat), reviewed and integrated by me |
| 8 | Configure pytest (`pytest.ini`) | AI-generated, reviewed |
| 9 | Run and fix tests; expand from 5 to 65 (later 83) (unit + integration) | AI-generated, reviewed |
| 10 | Fix blank ReDoc page | AI-diagnosed in the browser, one-line fix |
| 11–12 | Dockerfile, entrypoint, Compose for the full stack | AI-generated, reviewed and run |
| 13–15 | README, design doc, this document | AI-drafted, human-edited |
| — | Optional dashboard and `seed_demo` command | AI-generated; checked in a browser at desktop and phone width |
| — | Hardening: CI, health probes, idempotent ingestion, stored current state, pagination | Chosen by me to make the code match the design doc; AI-implemented as separate commits, each tested. The backfill migration was checked by comparing the flagged-station list before and after. |
| 16 | Final review and submission | Human |

**Rough split of AI-written vs. human-written code:** in segments 1–7, about 70–80% of the code was first drafted by AI. The design decisions behind it were mine: the data model, the scoring formula and the code structure. For segments 8–16: roughly 85–90% of the lines were first written by AI, including all the test tables, Docker files and documentation. All of it was reviewed, run, and checked against the brief by a human.

## Where AI was particularly helpful

- **Test writing.** Turning the scoring rules into parameterised boundary tables (`100 → 100`, `100.1 → 80`, ...) and listing the integration edge cases: late-arriving older reports, a station that recovered, every missing field, invalid thresholds.
- **Debugging.** The ReDoc page was blank with no server error. Claude Code opened the page in a browser and read the console (`Cannot use 'import.meta' outside a module`). It traced the cause to drf-spectacular's default `redoc@latest` CDN URL, which now serves an ES-module build, and pinned known-good versions. A human could find this too, but it would have taken longer.
- **Boilerplate.** Dockerfile (non-root user, layer caching, collectstatic), Compose health-check wiring, `.gitignore` / `.dockerignore`, and the OpenAPI response annotations.
- **Documentation structure.** Getting every bullet of the brief covered in the design document.
- **The optional dashboard.** A single dependency-free page built on the existing APIs. Claude Code checked it in a browser and caught two problems a code review would miss: the layout overflowed at phone width, and an offline station scoring 60 had a green ("healthy") score badge.

## Where AI struggled or needed human refinement

- **Plausible but wrong claims.** The first README draft said offline stations are "always flagged". Working the formula by hand showed this was false: an offline station with perfect latency and no errors scored exactly 60, which is *not below* 60. The AI wrote documentation that matched intent rather than code. Catching it turned up a real gap, so the rule was changed to flag offline stations explicitly, with tests.
- **Environment specifics.** Running the dev server through the desktop app's preview tool stalled silently. It had to be run directly from the shell. AI doesn't automatically know the quirks of a local machine.
- **Scope.** AI happily proposes more: queues, caches, authentication. The brief says not to over-engineer, so deciding what stays in the design doc and out of the code was a human call.
- **Segments 1–7 needed little rework.** I gave the chat tools a design up front (the models, the scoring rules and where each piece of logic lives), so most of the code needed only light edits. The friction came from copy-pasting between a chat window and the project: duplicated imports built up in `views.py` and were cleaned up later. Chat tools also can't run the code, so problems only showed up when I ran it myself. That is one reason I moved to Claude Code, which works in the repository and runs the tests, for the second half.

## Workflow: integrating AI suggestions vs. writing from scratch

1. **Give the AI a small, well-defined task** (one segment) with the brief as context.
2. **Read every diff** before accepting it. Code I couldn't explain was rewritten or removed.
3. **Verify by running, not by reading.** After each change:
   - `pytest` against real PostgreSQL
   - `makemigrations --check`
   - `spectacular --validate`
   - a manual smoke test with curl and the docs UIs against the Docker container
4. **Hand-check domain logic.** Scoring weights and thresholds were worked out on paper and compared with the test expectations.
5. **Decide myself, then let AI type.** Where judgement matters more than typing, I made the decision and AI only implemented it:
   - the data model: Station vs. HealthReport, indexes and database constraints
   - the scoring formula: the 40/30/30 weights and the latency and error bands
   - the code structure: views → serializers → services / selectors
   - what to leave out of scope

   Breaking the work into small segments kept each AI change small enough to review properly.
