# AI Tool Usage

> **TODO (author):** Sections marked ✏️ describe *my* process for the first part of the project (segments 1–7). Fill them in before submitting. The rest records the second part (segments 8–16), done with Claude Code, and is accurate as written.

## Tools used

| Tool | Used for |
|---|---|
| ✏️ *e.g. ChatGPT / Copilot / Claude: fill in* | Segments 1–7: project setup, models, ingestion API, scoring, query endpoints, metrics |
| **Claude Code** (Anthropic, agentic CLI/desktop) | Segments 8–16: pytest configuration, expanding the test suite, debugging the blank ReDoc page, Dockerfile and Compose, README, design document, this file |

## How the work was split

The project was built in segments. Each segment was a small, reviewable change with a clear "done" check:

| # | Segment | Primarily |
|---|---|---|
| 1–7 | ✏️ Project skeleton, models and migrations, ingestion API, hygiene scoring, latest-health / unhealthy / metrics endpoints, OpenAPI | ✏️ |
| 8 | Configure pytest (`pytest.ini`) | AI-generated, reviewed |
| 9 | Run and fix tests; expand from 5 to 61 (unit + integration) | AI-generated, reviewed |
| 10 | Fix blank ReDoc page | AI-diagnosed in the browser, one-line fix |
| 11–12 | Dockerfile, entrypoint, Compose for the full stack | AI-generated, reviewed and run |
| 13–15 | README, design doc, this document | AI-drafted, human-edited |
| 16 | Final review and submission | Human |

**Rough split of AI-written vs. human-written code:** ✏️ *estimate for segments 1–7.* For segments 8–16: roughly 85–90% of the lines were first written by AI, including all the test tables, Docker files and documentation. All of it was reviewed, run, and checked against the brief by a human.

## Where AI was particularly helpful

- **Test writing.** Turning the scoring rules into parameterised boundary tables (`100 → 100`, `100.1 → 80`, ...) and listing the integration edge cases: late-arriving older reports, a station that recovered, every missing field, invalid thresholds.
- **Debugging.** The ReDoc page was blank with no server error. Claude Code opened the page in a browser and read the console (`Cannot use 'import.meta' outside a module`). It traced the cause to drf-spectacular's default `redoc@latest` CDN URL, which now serves an ES-module build, and pinned known-good versions. A human could find this too, but it would have taken longer.
- **Boilerplate.** Dockerfile (non-root user, layer caching, collectstatic), Compose health-check wiring, `.gitignore` / `.dockerignore`, and the OpenAPI response annotations.
- **Documentation structure.** Getting every bullet of the brief covered in the design document.

## Where AI struggled or needed human refinement

- **Plausible but wrong claims.** The first README draft said offline stations are "always flagged". Working the formula by hand showed this was false: an offline station with perfect latency and no errors scored exactly 60, which is *not below* 60. The AI wrote documentation that matched intent rather than code. Catching it turned up a real gap, so the rule was changed to flag offline stations explicitly, with tests.
- **Environment specifics.** Running the dev server through the desktop app's preview tool stalled silently. It had to be run directly from the shell. AI doesn't automatically know the quirks of a local machine.
- **Scope.** AI happily proposes more: queues, caches, authentication. The brief says not to over-engineer, so deciding what stays in the design doc and out of the code was a human call.
- ✏️ *Add anything from segments 1–7 where AI output needed significant rework.*

## Workflow: integrating AI suggestions vs. writing from scratch

1. **Give the AI a small, well-defined task** (one segment) with the brief as context.
2. **Read every diff** before accepting it. Code I couldn't explain was rewritten or removed.
3. **Verify by running, not by reading.** After each change:
   - `pytest` against real PostgreSQL
   - `makemigrations --check`
   - `spectacular --validate`
   - a manual smoke test with curl and the docs UIs against the Docker container
4. **Hand-check domain logic.** Scoring weights and thresholds were worked out on paper and compared with the test expectations.
5. **Write from scratch** where judgement matters more than typing: ✏️ *e.g. the data model, the scoring formula, the scope decisions.*
