# Meridian | Agentic Business Intelligence

[![Meridian CI](https://github.com/73602pratik/agentic-ai-business-intelligence/actions/workflows/backend-ci.yml/badge.svg)](https://github.com/73602pratik/agentic-ai-business-intelligence/actions/workflows/backend-ci.yml)

Ask questions about retail sales, products and customers. Inspect the result as a chart, a table or SQL, then ask a follow-up or export a CSV.

**Try it** — Ask “Show monthly net revenue from January to November 2011.” Then ask “What about 2010?” Each result should cover the same eleven months. The Online Retail II dataset ends on 9 December 2011, so December is incomplete.

Live chat shows progress as Meridian plans a query, runs it and saves the answer. Choose **Stop waiting** to request cancellation. If the connection drops, **Try again** checks for a saved answer first. Rate any answer with **Helpful** or **Not helpful** and select the same rating again to clear it. Live feedback stays with the conversation. Demo feedback stays in this browser.

## University analytics

Open [University analytics](http://127.0.0.1:3000/university) or use the retail sidebar. Select the campus name to search by name, state abbreviation or IPEDS ID. Choose **Students**, **Faculty** or **Staff** to switch the chart, forecast and test results. **Export CSV** includes all three measures, with separate columns for test predictions.

**Ask Meridian** answers local, rule-based questions about the selected campus. Try “How many students in 2023?”, “Forecast faculty in 2027”, then “What about staff?” or “How did staff change from 2018 to 2023?” It reads the same numbers as the charts. It runs without a retail login, Databricks or a language model.

### Data and model

The [NCES IPEDS surveys](https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx?fromIpeds=true&gotoReportId=7) supply 6,924 campus-years of aggregate headcounts from 2012 to 2023. The sample includes 577 of 822 institutions in the 2023 public four-year sector (`HD2023`, `SECTOR=1`). Requiring positive counts in every year, including test years, favors institutions with continuous coverage. Results describe this group only. The input uses revised CSVs where available.

| Measure | IPEDS definition |
| --- | --- |
| Students | Fall enrollment, all students (`EF…A`, `EFALEVEL=1`, `EFTOTLT`) |
| Faculty | Full-time instructional employees with faculty status (`S…_IS`, `SISCAT=100`, `HRTOTLT`) |
| Staff | Full-time employees minus all full-time instructional employees (`S…_OC`, `STAFFCAT=2100` minus `2210`, `HRTOTLT`) |

The model fits ridge regression across campuses using log counts and three annual log changes per measure. Growth inputs, targets and predictions are capped at ±0.25 log units to limit extreme changes. Scaling and training for the test use only 2012–2021 counts. Both 2022 and 2023 are predicted from the 2021 cutoff. The benchmark repeats 2021 for both years.

| Test error (WAPE, lower is better) | Students | Faculty | Staff |
| --- | ---: | ---: | ---: |
| Ridge regression | 4.190% | 3.741% | 5.162% |
| Repeat 2021 | 4.186% | 4.141% | 5.660% |

WAPE divides total absolute error by total observed headcount across campuses and both test years. Enrollment did slightly worse than the benchmark. The model is refit through 2023 for five successive annual projections. **All 2024–2028 values are estimates.** The two-year test does not establish accuracy five years ahead.

### Run locally or retrain

The dashboard uses the bundled aggregate file. With frontend dependencies installed, run `npm --prefix frontend run dev` from the repository root for the website alone. If `dev:full` is already running, open the link above without starting a second server.

To rebuild the data and retrain, run these commands in Git Bash from the repository root with [uv](https://docs.astral.sh/uv/) installed.

```bash
uv run --python 3.12 data_engineering/university.py
npm --prefix frontend test
```

The first run downloads 37 official archives to the Git-ignored `data_engineering/data/raw/ipeds/` directory. Later runs reuse the cache and replace `frontend/src/app/university/data.json`. Review the printed scores and any data changes before committing a refreshed snapshot.

## Customer analytics

Choose **New chat → Customer segments** to explore recency, frequency and monetary value (RFM). The **Metric explorer** also offers seven customer measures alongside unique purchasing customers. Both views count known customers with at least one sale in the selected period. Separate lines on one invoice count as one purchase. Cancellation credits reduce net spend without adding purchases or resetting recency.

| Try asking | What the answer measures |
| --- | --- |
| Show repeat customer rate in 2011. | The percentage of buyers with at least two distinct sales invoices in the period. |
| Show customer retention rate from January to November 2011. | The percentage of buyers from January–November 2010 who also purchased in January–November 2011. |
| Show inactive customers in 2011. | Buyers whose most recent purchase was at least 90 days before the last covered day. |
| Show RFM segments in 2011. | Each buyer appears once. Inactive takes precedence. Among the remaining buyers, repeat buyers with at least £1,000 in net spend are High value. The others fall into Repeat or One-time. |
| Show the top five customers by net revenue in 2011. | Buyers ranked by net spend. Purchase frequency and recency are also available. The demo uses anonymous ranks. |

Annual 2011 retention compares 1 January–9 December in both years. A missing or overlapping prior period produces **No data**. For example, annual 2010 retention is unavailable because coverage starts in December 2009. A measured 0% means a prior group existed and none of those buyers returned.

## Accuracy checks

In live chat, try “Show monthly net revenue in France from January to November 2011.” Follow with “What about 2010?” and “How about 2011?” Each answer should keep France and the same eleven months. For “Show the top five customers by net revenue in the UK in 2011,” Meridian applies the UK filter to both sales and credits before ranking the buyers.

The [retail benchmark](backend/README.md#retail-benchmarks) checks 37 questions against the local Online Retail II file or a configured warehouse. It covers historical results, forecasts, customer metrics and unavailable requests. Free-form model planning has a separate opt-in check.

## Choose a starting point

| Goal | What you need | Instructions |
| --- | --- | --- |
| Explore the demo | Node.js 22.14+ and npm | [Demo](#demo) |
| Work on the live app | Node.js, uv, Python 3.12, PostgreSQL and Databricks | [Local development](#local-development) |
| Run the production build on one host | Docker Compose v2+, Node.js for first-time setup, Databricks | [Private deployment](#private-deployment) |

Run commands from the repository root in Git Bash. On a new machine, start with the demo.

## Demo

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open [Meridian](http://127.0.0.1:3000). The demo uses local aggregates and browser storage. It works without a database or API key. An existing live session may need to be signed out first. Stop the server with **Ctrl+C** before starting another mode.

## Local development

1. Follow the [backend setup](backend/README.md) to configure the database, keys, warehouse and model. Run the migrations before signing in.
2. Install the frontend dependencies and create the private sign-in file once.

```bash
npm --prefix frontend ci
npm --prefix frontend run setup:local
```

3. Start both services in **one terminal**.

```bash
npm --prefix frontend run dev:full
```

Open [Meridian](http://127.0.0.1:3000) and sign in as `user_a` or `user_b` with the corresponding `BI_PASSWORD_USER_*` from `frontend/.env.local`. The [API health endpoint](http://127.0.0.1:8000/api/v1/health) reports service availability. A live question also requires warehouse access.

On later runs, only the start command is needed. If a port is occupied, check the existing terminal first. Run checks in a second terminal. See the [workspace guide](frontend/README.md) for browser shortcuts, other backend ports and live tests.

## Private deployment

For Azure Container Apps with Microsoft Entra authentication and private PostgreSQL,
follow the [Azure deployment guide](azure/README.md). The following Compose instructions
are for a self-managed Docker host.

The Compose stack runs a standalone Next.js server, FastAPI and PostgreSQL 18. A one-off migration service applies Alembic revisions before FastAPI starts. Only the frontend is published, on `127.0.0.1:3000` by default.

**First start** — Generate separate passwords and API keys for this installation. The command refuses to overwrite an existing file.

```bash
npm --prefix frontend run setup:production
```

Edit the generated `.env.production` in the repository root. Set `DATABRICKS_SERVER_HOSTNAME`, `DATABRICKS_HTTP_PATH`, `LLM_DATABRICKS_ENDPOINT` and `DATABRICKS_TOKEN`. See [Databricks prerequisites](backend/README.md#databricks-prerequisites). Use the generated `BI_PASSWORD_USER_A` and `BI_PASSWORD_USER_B` for the two live accounts. Keep this file private and outside version control.

**Validate and start** — Use a clean shell because exported variables take precedence over the environment file. Run the following commands in the same Git Bash session.

```bash
dc() { docker compose --env-file .env.production -f compose.production.yaml "$@"; }
dc config --quiet
dc up --build -d --wait
dc ps -a
```

The migration service should exit with code 0. Check that the other three services are healthy. Open [Meridian](http://127.0.0.1:3000). For a different host port, set `MERIDIAN_PORT` in `.env.production` before startup.

**Verify the deployment** — From the repository root in Git Bash, run the first command after each release. It checks both sign-ins, the production environment, the migrated database and the metric catalog. It leaves chat history unchanged and makes no Databricks calls.

```bash
BI_TARGET=production npm --prefix frontend run check:live -- --ready
```

Run the next command once to test real warehouse data and model planning. It creates one saved conversation and can incur Databricks charges. The [browser checks](frontend/README.md#quality-checks) can then reopen the result.

```bash
BI_TARGET=production npm --prefix frontend run check:live -- --model
```

**Monitor** — Use `dc ps -a` and `dc logs --tail=60 migrate backend frontend` in the same shell. The backend probe checks PostgreSQL every 10 seconds without starting the warehouse. A failure during startup can indicate a failed migration. If readiness passes but a query fails, use the reported request ID to find the matching backend entry. Check SQL warehouse access for a failed annual benchmark and model endpoint permissions for a failed model request. Keep logs private.

**Updates and recovery** — Back up PostgreSQL and verify a restore before applying a release with migrations. Rebuild from the reviewed commit with `dc up --build -d --wait`. To stop, use `dc down`. The named PostgreSQL volume persists. Avoid `down -v` on a data-bearing deployment. Rolling back code does not undo migrations.

### Authenticated access through an HTTPS proxy

Use the private deployment above first. The optional proxy configuration pins the API to one HTTPS
origin and marks session cookies Secure even when the final hop uses HTTP. It does not provision
DNS, TLS or an identity provider. Keep the frontend bound to loopback.

1. Use a trusted Docker host with a host-local reverse proxy or tunnel. Protect **all paths** with an
   identity allowlist before enabling public routing. Enforce HTTPS, overwrite forwarded headers,
   preserve the public Host, disable API caching and response buffering, and allow streamed requests
   at least 125 seconds. Rate-limit sign-ins and queries. Keep ports 3000, 8000 and 5432 private.
2. In the root `.env.production`, set `BI_PUBLIC_HOST=bi.example.com` using your actual lowercase
   hostname without a scheme, port or path. Use dedicated production credentials. Each Meridian
   account has its own history. Assign each to one trusted person and never share passwords.
3. After the private readiness check passes, run these commands on the host from the repository root.

```bash
proxy_dc() { docker compose --env-file .env.production -f compose.production.yaml -f compose.proxy.yaml "$@"; }
proxy_dc config --quiet
proxy_dc up --build -d --wait
npm --prefix frontend run check:proxy
```

Use both Compose files for subsequent updates. The proxy check simulates external headers on
loopback and makes no warehouse calls. The private HTTP sign-in check will now be rejected.
Verify backups, monitoring and spending limits before enabling traffic. Route the approved hostname
to `http://127.0.0.1:3000` (adjust for `MERIDIAN_PORT`). From an external private browser window,
verify an unapproved visitor cannot reach the app or API. Confirm an approved user can sign in,
stream an answer and sign out. A live question can incur charges and saves history.
To revert, disable the public route first and run `dc up -d --wait` with only the private file.

#### Cloudflare Tunnel on Docker Desktop

For this alternative, finish the loopback proxy test above but skip the host-local route.
Use Docker Compose with `!reset` support. The final overlay removes the frontend port and
connects the tunnel only to the frontend network. Keep the PC awake and Docker Desktop running.

1. On a domain managed by Cloudflare, create a self-hosted Access application for the exact
   `BI_PUBLIC_HOST` across all paths. Enable email one-time PIN and allow only named email
   addresses. Avoid bypass policies. Record the application audience (AUD) and team name.
2. Create a remotely managed tunnel. Save only the tunnel token as a single line in
   `.env.cloudflare-token` next to `.env.production`. Restrict both files to the deployment
   account. Never paste a token into a command, issue or chat.
3. Configure the tunnel's published hostname to use `http://frontend:3000`. Preserve the
   external Host header. Enable [Access JWT validation](https://developers.cloudflare.com/tunnel/reference/origin-parameters/)
   with the correct team and audience. Enforce HTTPS and configure edge rate limits before startup.
4. From Git Bash in the repository root, apply all three files together.

```bash
edge_dc() { docker compose --env-file .env.production -f compose.production.yaml -f compose.proxy.yaml -f compose.cloudflare.yaml "$@"; }
edge_dc config --quiet
edge_dc up -d --wait
edge_dc ps
```

Expect no host port mappings. Check the tunnel status in Cloudflare and perform the external
checks above including a denied email address. The loopback check no longer applies here.
To take the site offline run `edge_dc stop cloudflared` and disable the published route.
Remove the stopped connector with `edge_dc rm -f cloudflared` before reverting to private mode.

## How a question runs

1. The [Next.js server](frontend/src/lib/server/README.md) checks the session and supplies the appropriate account key to FastAPI.
2. The supervisor recognizes explicit metric requests. More complex questions use the configured model for routing and planning.
3. The [semantic catalog](backend/app/semantic/catalog.yaml) defines the approved metrics and dimensions. The query engine validates the plan and parameterized SQL before execution on Databricks.
4. PostgreSQL keeps each account's conversations. The frontend renders the answer, including coverage limitations and supporting rows.

## Quality checks

[Meridian CI](.github/workflows/backend-ci.yml) runs on pull requests to `main` and pushes to `main`. It checks Python code, PostgreSQL migrations, API behavior, account isolation, frontend linting, TypeScript, unit tests, the production build and desktop and mobile browser flows. It also validates the Compose configuration with temporary credentials. Live Databricks checks are opt-in and can incur charges.

The demo uses precomputed aggregates from [Online Retail II](https://doi.org/10.24432/C5CG6D) by Daqing Chen, UCI Machine Learning Repository, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Reproduction instructions](frontend/README.md#demo-data) describe the local source file and transformation.
