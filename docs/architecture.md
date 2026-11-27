# How a refresh reaches the dashboard

```mermaid
flowchart LR
    A[NYC Open Data · 311] -->|DOT requests in 28 complete days| B[Python · paginated CSV extract]
    B --> C[DuckDB staging and facts]
    C --> D{Quality checks}
    D -->|Pass| E[Publish analytics.duckdb]
    D -->|Fail| F[Keep previous warehouse]
    E -->|Read-only mount| G[Metabase · four linked questions]
    G --> H[Date and borough filters]
    E --> I[GitHub Actions artifact]
    G -->|Rendered screenshots| I
```

**Data state.** Each refresh rebuilds the window, including closure timestamps revised since the previous run. A staged database is validated and closed before atomic replacement. A local update retains the previous file as `analytics.duckdb.bak`. Run only one local refresh at a time. The Actions concurrency group serializes hosted builds.

**BI state.** The Metabase application database lives in the Docker volume `metabase-state`; it contains accounts, saved questions and the dashboard. Analytical records live in the separately mounted warehouse. For a small local team, this keeps setup simple. Back up the application volume while stopped if you customize dashboards or permissions. For a shared always-on deployment, use PostgreSQL for Metabase application metadata and terminate HTTPS at your ingress.

**Deployment boundary.** The hosted workflow builds and tests a fresh instance, then publishes a portable warehouse and rendered previews. A running local installation takes an update when its operator installs the artifact or runs the refresh locally and restarts Metabase to reopen the file.
