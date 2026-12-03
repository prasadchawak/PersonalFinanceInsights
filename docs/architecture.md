# Architecture

How Personal Finance Insights is built, and why. Read this before changing anything structural. For day-to-day development (setup, tests, conventions, adding a page), see [development.md](development.md).

**Contents:** [Goals](#goals-and-constraints) · [System overview](#system-overview) · [Modules](#modules) · [Request lifecycle](#request-lifecycle) · [Security model](#security-model) · [Server mode](#server-mode) · [Storage and organisations](#storage-and-organisations) · [Data model](#data-model) · [Lines and report views](#lines-and-report-views) · [Import pipeline](#import-pipeline) · [Rules engine](#rules-engine) · [Categories](#categories) · [Budgets and reports](#budgets-and-reports) · [Charts](#charts) · [Schedules](#schedules) · [Linked transfers](#linked-transfers) · [Undo and redo](#undo-and-redo) · [Local API](#local-python-api) · [Rewards engine](#rewards-engine) · [Schema changes](#schema-changes-and-migrations) · [Design decisions](#design-decisions)

## Goals and constraints

These are the rules the whole design follows. A change that breaks one of them is a bug, however useful it looks.

| # | Constraint | How it's enforced |
|---|---|---|
| 1 | **Your data never leaves your computer.** No cloud, no telemetry, no AI, no outside services. | No HTTP client in the code; the only dependencies are FastAPI, Uvicorn, Jinja2 and python-multipart. |
| 2 | **Nothing on the network can reach the app**, unless you choose server mode. | Local mode binds to `127.0.0.1` only. Server mode (`--host`) requires HTTPS, a password, and a private client address; see [Server mode](#server-mode). |
| 3 | **Other websites open in your browser can't reach it either.** | Host-header check (DNS rebinding) and Sec-Fetch-Site / Origin check (CSRF) in the middleware. |
| 4 | **Pages load nothing from outside.** | `Content-Security-Policy: default-src 'self'`; charts are server-rendered SVG; no CDNs or web fonts. |
| 5 | **Money is exact.** | Stored and computed as **integer cents**. Floats appear only in reward estimates, which are estimates by nature. |
| 6 | **Your data is plain files you control.** | One SQLite file per organisation in `data/`; backups are file copies. |
| 7 | **Easy to run anywhere.** | Pure Python 3.10+, no build step, no Node, no database server. `run.bat` / `run.sh` do everything. |

## System overview

```mermaid
flowchart LR
    subgraph PC["Your computer"]
        B["Web browser<br/>http://127.0.0.1:8765"]
        subgraph APP["Python process (python -m app)"]
            U["Uvicorn<br/>bound to 127.0.0.1"]
            M["Security & org middleware<br/>app/main.py"]
            R["Routes<br/>app/main.py"]
            D["Domain modules<br/>rules, categories, splits, budgets,<br/>reports, charts, rewards, schedules,<br/>transfers, history"]
            I["Importers<br/>ofx.py, qif.py, csv_import.py"]
            T["Jinja2 templates<br/>+ static CSS/JS"]
        end
        subgraph DATA["data/ folder"]
            O[("orgs.db<br/>names + file paths only")]
            F[("finance.db<br/>organisation 'Personal'")]
            X[("orgs/*.db<br/>other organisations")]
            S["staging/<br/>CSV uploads awaiting mapping"]
            K["backups/"]
        end
    end
    B -- "HTTP (loopback only)" --> U --> M --> R
    R --> D --> F & X
    R --> I
    R --> T
    M --> O
    R --> S
    INTERNET(("Internet")) -.-x|"no connection"| APP
```

Everything is server-rendered HTML. The browser receives a complete page for every request, forms POST back and are answered with a redirect (POST → redirect → GET). The only JavaScript is `app/static/app.js` (about 90 lines): auto-submitting dropdowns, select-all checkboxes and showing the custom date range. Every page works without it except select-all.

## Modules

| Module | Responsibility | Depends on |
|---|---|---|
| `app/__main__.py` | Entry point: reads `PFI_PORT`, opens the browser, starts Uvicorn on 127.0.0.1 | — |
| `app/main.py` | FastAPI app: lifespan start-up, security/org middleware, **all routes**, form parsing, template rendering | everything below |
| `app/db.py` | Paths and settings, SQLite connection, schema, default categories, views, migrations | — |
| `app/orgs.py` | Organisation registry (`data/orgs.db`): create, rename, remove, resolve from cookie | `db` |
| `app/normalize.py` | Parse dates and amounts, clean payee names, fingerprints | — |
| `app/importers/ofx.py` | OFX/QFX (SGML 1.x and XML 2.x) → `ParsedTxn` | `normalize` |
| `app/importers/csv_import.py` | Find header row, guess columns, validate a mapping, parse rows → `ParsedTxn` | `normalize` |
| `app/services.py` | Store an import (dedupe + rules), undo an import, balances, month summary | `rules` |
| `app/rules.py` | Rule conditions, validation, first-match evaluation, re-apply, match counts | — |
| `app/categories.py` | 3-level category tree: load, paths, descendants, create/rename/move/delete | — |
| `app/splits.py` | Save and remove splits (parts must add up exactly) | — |
| `app/budgets.py` | Default and per-month budgets, roll-up of spending into parents | `categories` |
| `app/reports.py` | Period ranges and all report queries (category totals, cash flow, trends, net worth, merchants) | `categories` |
| `app/charts.py` | Pure functions returning SVG markup: donut, horizontal bars, columns, lines, progress | — |
| `app/rewards.py` | Card catalog, card programs and earn rules, earn calculation with caps, best card, missed rewards, alerts | `categories` |
| `app/data/card_catalog.json` | Built-in public card terms, **generated** by `tools/build_card_catalog.py` | — |
| `app/schedules.py` | Recurring bills/income: due dates, matching to transactions, statuses, forecast, suggestions from history | `services` |
| `app/transfers.py` | Pairing the two sides of a transfer: candidates, auto-link on import, link/unlink, unpaired list | — |
| `app/history.py` | Undo/redo: snapshots of transactions before an edit, restore, redo | — |
| `app/api.py` | Read-only Python API for your own scripts (`Book`) | `reports`, `budgets`, `schedules` |
| `app/importers/qif.py` | QIF → `ParsedTxn` | `normalize` |
| `app/backup.py` | Consistent snapshot of every organisation database + the registry | `db`, `orgs` |
| `app/templates/` | Jinja2 pages; `base.html` has the navigation and org switcher, `_macros.html` shared bits | — |
| `app/static/` | `style.css` (light and dark), `app.js` | — |

Domain modules take a `sqlite3.Connection` as their first argument and never import `main`. That keeps them testable on their own and keeps HTTP concerns in one file.

## Request lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant MW as Middleware (main.py)
    participant REG as orgs.db
    participant RT as Route
    participant DB as Organisation DB
    B->>MW: GET/POST with Host, Sec-Fetch-Site, Origin, pfi_org and pfi_session cookies
    opt server mode
        MW->>MW: client address must be in an allowed network, else 403
    end
    MW->>MW: Host must be one of this server's names or addresses, else 403 "Forbidden host"
    alt POST, PUT, DELETE…
        MW->>MW: Sec-Fetch-Site must be same-origin/none (or Origin must be local), else 403 "Cross-site request blocked"
    end
    opt server mode
        MW->>MW: valid session (server.db)? else GET → 303 /login, other methods → 401
    end
    MW->>REG: resolve(cookie) → organisation (falls back to the first one)
    MW->>DB: ensure_initialised(path): create or upgrade schema once per process
    MW->>MW: db.current_db.set(path)  (a ContextVar, per request)
    MW->>RT: call_next(request)
    RT->>DB: db.connect() opens the current organisation's file
    RT-->>MW: HTML page (Jinja2) or 303 redirect
    MW->>MW: reset ContextVar, add CSP, nosniff, Referrer-Policy, Cache-Control: no-store
    MW-->>B: response
```

Start-up (FastAPI `lifespan`) runs once: rename a legacy `tally.db` if present, create the registry, initialise/upgrade **every** organisation database, and create `data/staging/`.

## Security model

| Threat | Defence | Where |
|---|---|---|
| Another device on the network | Local mode: listen on `127.0.0.1` only. Server mode: allowed networks (default private ranges), HTTPS, password sign-in | `__main__.py`, `server.py`, `auth.py`, middleware |
| Guessing the password | scrypt hash; 5 failed attempts per address per 15 minutes, then a wait | `auth.py` |
| A stolen session cookie | HttpOnly, Secure, SameSite=Lax; only its SHA-256 is stored; expires after 14 idle / 90 total days; sign out per device | `auth.py`, `/devices` |
| A malicious web page making your browser call the app (DNS rebinding) | Reject any `Host` other than `127.0.0.1`, `localhost` (and `testserver` for tests), plus, in server mode, the server's addresses and names | middleware |
| A malicious web page submitting a form to the app (CSRF) | For non-GET requests, require `Sec-Fetch-Site: same-origin`/`none`; for browsers without it, require a local `Origin`. Requests with neither header (curl, tests) are allowed, since they can't come from a web page. | middleware |
| Injected scripts or data leaving the page | CSP `default-src 'self'`, `form-action 'self'`, `frame-ancestors 'none'`, `base-uri 'none'`; Jinja2 autoescaping | middleware, templates |
| Leaking URLs (with filters) to other sites | `Referrer-Policy: same-origin` | middleware |
| Sensitive pages cached on disk | `Cache-Control: no-store` | middleware |
| Open redirects | `back()` only redirects to paths within the app | `main.py` |
| Path tricks in uploads | Upload names are reduced to the base name; staging tokens must match `[A-Za-z0-9_-]{10,40}` | `main.py` |
| SQL injection | Parameters (`?`) everywhere; the only built-in SQL fragments are from fixed lists (sort columns, operators) | all modules |
| Losing data | Deletes ask you to type the name; removed organisations are moved to `data/deleted/`; backups | routes, `orgs.py`, `backup.py` |

In local mode there is no login: the operating-system account is the security boundary. Encrypting the disk (BitLocker, FileVault, LUKS) protects the files at rest.

## Server mode

`app/server.py` (settings, certificates, port checks) and `app/auth.py` (password, sessions, rate limiting), standard library only. Server mode is on when the host isn't loopback; `main.CONFIG` is loaded from the environment when `app.main` is imported, and `python -m app` puts its command-line options into the environment before starting Uvicorn.

```mermaid
flowchart TD
    CLI["python -m app --host 192.168.1.50 --port 443"] --> L["server.load(): validate host, port,<br/>names, allowed networks"]
    L --> PW{"Password set?<br/>(server.db)"}
    PW -- no --> E1["Exit: run 'run.sh password'"]
    PW -- yes --> P["check_port(): bind test,<br/>helpful errors (privilege, in use, wrong address)"]
    P --> C{"PFI_TLS_CERT/KEY given?"}
    C -- yes --> U["Use them"]
    C -- no --> G["generate_certificate(data/tls):<br/>openssl (or the cryptography package),<br/>ECDSA P-256, SAN = names + addresses,<br/>key mode 600, swapped in atomically"]
    G & U --> F["Print URL and SHA-256 fingerprint"]
    F --> UV["uvicorn.run(host, port, ssl_certfile, ssl_keyfile)"]
```

- **No HSTS header**, deliberately: with a certificate that changes at every start, HSTS would stop browsers from letting the user accept the new one.
- `data/server.db` holds only `settings` (the scrypt password hash), `sessions` (SHA-256 of each token, times, address, user agent) and `failed_logins`. It's separate from the organisation databases and the registry, and isn't included in backups.
- Public paths without a session: `/login` and `/static/`. `/login`'s `next` only accepts paths inside the app.
- The client address is the TCP peer address (`proxy_headers=False`): the app isn't meant to sit behind a reverse proxy. If you add one, the allow-list must be rethought.

## Storage and organisations

```mermaid
flowchart TB
    C["Cookie pfi_org = 3"] --> RES["orgs.resolve()"]
    RES --> REG[("data/orgs.db<br/>table orgs: id, name, db_file")]
    REG -->|"id 1 → finance.db"| P[("data/finance.db")]
    REG -->|"id 3 → orgs/rental-a1b2.db"| Q[("data/orgs/rental-a1b2.db")]
    RES --> CV["db.current_db (ContextVar)"]
    CV --> CONN["db.connect() uses it"]
    DEL["Remove organisation"] -->|"file moved, not erased"| D["data/deleted/"]
```

- **One SQLite file per organisation**, with the identical schema. Nothing joins across organisations, so separation is physical, not a `WHERE org_id = …`.
- `data/orgs.db` holds only names and file paths; tests assert it never holds financial data.
- `db.connect()` with no argument opens the request's organisation. Code outside a request (tests, tools) passes a path or uses the default `finance.db`.
- Connections use `PRAGMA foreign_keys = ON` and WAL journaling (fast reads while writing; `backup.py` uses SQLite's backup API so snapshots are consistent while the app runs).
- `PFI_DATA_DIR` moves the whole folder; `PFI_DB` overrides the first organisation's file (used by tests).

## Data model

```mermaid
erDiagram
    accounts ||--o{ transactions : "has"
    accounts ||--o{ imports : "received"
    imports ||--o{ transactions : "added"
    categories ||--o{ categories : "parent of (≤3 levels)"
    categories ||--o{ transactions : "classifies"
    transactions ||--o{ splits : "divided into"
    categories ||--o{ splits : "classifies"
    categories ||--o{ budgets : "limited by"
    rules ||--|{ rule_conditions : "all must match"
    categories ||--o{ rules : "sets"
    accounts ||--o{ rules : "limits (optional)"
    accounts ||--o| card_programs : "credit card setup"
    card_programs ||--o{ earn_rules : "bonus rates"
    transactions |o--o| transactions : "transfer_id (other side)"
    accounts ||--o{ schedules : "paid from / into"
    categories |o--o{ schedules : "planned as"
    schedules ||--o{ schedule_skips : "dates not expected"

    accounts {
        int id PK
        text name UK
        text type "checking savings credit loan investment cash"
        int opening_balance_cents
    }
    transactions {
        int id PK
        int account_id FK
        text posted_date "yyyy-mm-dd"
        int amount_cents "negative = money out"
        text payee_raw "as exported"
        text payee "cleaned or renamed"
        text memo
        int category_id FK
        int category_locked "1 = set by hand"
        int excluded "1 = not in reports"
        text fingerprint "UNIQUE with account_id"
        int import_id FK
    }
    splits {
        int id PK
        int transaction_id FK
        int category_id FK
        int amount_cents "same sign; parts sum to the transaction"
    }
    categories {
        int id PK
        text name "unique per parent"
        text kind "expense income transfer"
        int parent_id FK
        int excluded
    }
    budgets {
        int id PK
        int category_id FK
        text month "default or yyyy-mm"
        int amount_cents
    }
    rules {
        int id PK
        int priority "lower runs first"
        int account_id FK
        int category_id FK
        text rename_to
        int set_excluded
    }
    rule_conditions {
        int id PK
        int rule_id FK
        text field "text payee memo amount direction"
        text op
        text value
        text value2 "upper bound for between"
    }
    imports {
        int id PK
        int account_id FK
        text filename
        text file_sha256
        int rows_new
        int rows_duplicate
    }
    import_profiles {
        int id PK
        text header_fingerprint UK
        text mapping_json
    }
    card_programs {
        int account_id PK
        text catalog_key
        text network
        text unit "cash points miles"
        real cpp "cents per unit"
        real base_rate
        int annual_fee_cents
    }
    earn_rules {
        int id PK
        int account_id FK
        real rate "units per dollar"
        text category_ids
        text merchants
        int cap_cents
        text cap_period "month quarter year"
        text cap_group
        text start_date
        text end_date
        int activated
    }
    schedules {
        int id PK
        int account_id FK
        text payee_match "description contains"
        int amount_cents "negative = bill"
        int tolerance_pct "0 = exact"
        text frequency "weekly ... yearly"
        text start_date "first due date"
        text end_date
        int active
    }
    schedule_skips {
        int schedule_id PK
        text due_date PK
    }
    saved_reports {
        int id PK
        text name
        text params_json
    }
    history {
        int id PK
        text label
        text state_json "rows before the change"
        int undone
    }

```

Columns not drawn above: `transactions.transfer_id` (the other side of a linked transfer, `ON DELETE SET NULL`) and `transactions.transfer_external` (1 = other side isn't tracked here), and `categories.rollover_from` (`yyyy-mm` budget rollover started, or NULL).

`rules.match_type` and `rules.pattern` are left over from version 1 (one text test per rule). They're kept so old databases open; `db.init()` copies them into `rule_conditions` once. New code reads only `rule_conditions`.

## Lines and report views

A transaction that has been split must be counted per part everywhere, and excluded money must be left out of reports but kept in balances. Two SQL views (defined in `db.LINES_VIEW`, recreated on every start) do this once, so no query has to remember the rules:

```mermaid
flowchart LR
    T["transactions"] -->|"no splits: 1 line"| L["tx_lines<br/>tx_id, account_id, posted_date, payee,<br/>amount_cents, category_id, is_split, excluded"]
    S["splits"] -->|"split: 1 line per part"| L
    CAT["categories (3 levels)"] -->|"excluded if the transaction or its category<br/>or any parent is excluded"| L
    L -->|"WHERE excluded = 0"| RL["report_lines"]
    RL --> REP["reports.py, budgets.py,<br/>services.month_summary"]
    L --> FIL["category filters on Transactions"]
    L --> RW["rewards.py (excluded still earns)"]
    T --> BAL["balances and net worth<br/>(raw transactions, never excluded)"]
```

**Rule of thumb:** reports and budgets read `report_lines`; anything about what a category contains reads `tx_lines`; balances read `transactions`.

## Import pipeline

```mermaid
flowchart TD
    A["Upload on /import<br/>(≤ 20 MB)"] --> B["Decode: UTF-8 (BOM) → cp1252 → latin-1"]
    B --> C{"OFX / QFX?"}
    C -- yes --> D["ofx.parse<br/>fingerprint = FITID"]
    C -- no --> Q{"QIF?"}
    Q -- yes --> QP["qif.parse<br/>fingerprint like CSV"]
    Q -- no --> E["csv_import.read_rows<br/>find_header_row"]
    E --> F{"Saved layout for this<br/>header fingerprint?"}
    F -- yes --> G["csv_import.parse with saved mapping"]
    F -- no --> H["Write data/staging/token.csv + .json<br/>(remembers account and organisation)"]
    H --> I["/import/map/token: suggest_mapping,<br/>preview, validate"]
    I -->|"Import (optionally save layout)"| G
    G --> J["fingerprint = hash(date, amount,<br/>description, n-th occurrence in file)"]
    D --> K["services.store"]
    QP --> K
    J --> K
    K --> L["clean_payee → first matching rule<br/>(category, rename, exclude)"]
    L --> M["INSERT OR IGNORE<br/>UNIQUE(account_id, fingerprint)"]
    M --> X["transfers.auto_link(new ids):<br/>clear matches that look like transfers"]
    X --> N["imports row: new / duplicate counts<br/>→ result page (Undo available)"]
```

- Duplicates are dropped by the database's `UNIQUE(account_id, fingerprint)` constraint, not by searching, so re-importing is always safe.
- The *n-th occurrence* in the CSV fingerprint keeps two genuinely identical rows (two coffees, same day, same price) while still recognising them on re-import.
- The original row is kept in `transactions.raw_json` for auditing.
- **Undo** deletes the transactions with that `import_id` (splits cascade).

## Rules engine

```mermaid
flowchart TD
    TX["Transaction<br/>(account, payee_raw, payee, memo, amount)"] --> R1["Rules ordered by priority, then id"]
    R1 --> R2{"Account matches<br/>(or rule has none)?"}
    R2 -- no --> NEXT["Next rule"]
    R2 -- yes --> R3{"Every condition matches?<br/>text / payee / memo / amount / direction"}
    R3 -- no --> NEXT
    R3 -- yes --> WIN["First match wins:<br/>set category, rename payee, exclude"]
    NEXT --> R2
```

- Text tests are case-insensitive; *payee* tests check both the bank's text and the shown name; *doesn't contain* must hold for all of them.
- Amount conditions compare the **absolute** amount; *direction* holds the sign. A typed negative amount is normalised to "money out" by `validate_conditions`.
- **When rules run:** `services.store` (every import) and `rules.apply_all` (after saving a rule, or *Re-run rules*). `apply_all` never touches split transactions and skips locked (hand-set) categories unless asked.
- `match_counts` evaluates every rule against every transaction to show *Matches* and *taken by earlier rule*.

## Categories

- Stored as an adjacency list (`parent_id`), at most **3 levels** (`categories.MAX_DEPTH`). `categories.load()` returns a `Tree` with paths (`Food › Groceries`), depth, descendants and height.
- A child always has its top-level parent's `kind`. Moving a category re-kinds its whole subtree.
- Names are unique per parent, case-insensitive (index `ux_cat_name`).
- Deleting moves children, transactions and rules up to the parent; for a top-level category they become uncategorised, and rules left with no action are deleted.
- The default tree is `db.DEFAULT_CATEGORIES`, inserted only when an organisation's `categories` table is empty, i.e. when it's created. See [customizing.md](customizing.md#default-categories).

## Budgets and reports

- `budgets.amounts_for(month)`: the month's own row wins over `month = 'default'`.
- `budgets.overview` gives each category the spending of itself **and all its descendants**, so a parent includes its children. The budget total only counts a budget when no ancestor also has one, so a parent and its children are never counted twice.
- `reports.period_range` turns a preset (`this_month`, `last_month`, `3m`, `6m`, `12m`, `ytd`, `last_year`, `all`, `custom`) into an inclusive `yyyy-mm-dd` range. Anything unknown means this month.
- `reports.category_totals(level=n)` rolls each line up to its ancestor at level *n*. Transfers are never counted as spending or income.
- Net worth uses raw `transactions` plus opening balances at each month end.
- **Rollover:** `budgets.rollover_carry(month)` sums *budget − spent* (spent including descendants, from `report_lines`) for every month from `categories.rollover_from` up to the month before, for each category with rollover on. `overview` adds it as `carry` and `available = budget + carry`, and uses `available` for *left*, the bar and *over*. Carries count in totals by the same "no covering ancestor" rule as budgets.
- **Custom reports:** `reports.custom(start, end, measure, group, by_month, account, category)` reads `report_lines` once and groups in Python (category level via `Tree.at_level`, merchant, account, month, weekday), folding the tail beyond 25 groups into *Everything else*. Saved reports are rows in `saved_reports` holding the query parameters, so relative periods stay relative.

## Charts

`app/charts.py` returns SVG strings (wrapped in `Markup`) that templates embed directly. No JavaScript and no chart library. At most 8 slices or bars per chart (7 named + "Other"), so colours are never reused. Colours come from CSS classes (`.s1`…`.s8`, `.s-other`) so dark mode is handled in `style.css`, and every mark has an SVG `<title>` for the hover tooltip. Every chart has a table under it with the same numbers.

## Schedules

All in `app/schedules.py`. A schedule is an expectation, never a transaction: nothing is ever inserted. Like rewards, matching is computed whenever a page needs it, so editing a schedule, importing, or recategorising updates every status at once.

```mermaid
flowchart TD
    S[("schedules<br/>+ schedule_skips")] --> DD["due_dates(schedule, from, to)<br/>monthly keeps the first date's day,<br/>clamped to month end; twice a month = day and day+14"]
    DD --> W["For each due date: window<br/>[due − early, due + late] by frequency"]
    TX[("transactions in that account")] --> F["Candidates: same direction, amount within<br/>tolerance, description contains payee text"]
    W --> M{"Unused candidate<br/>in the window?"}
    F --> M
    M -- "yes (closest)" --> P["paid"]
    M -- no --> K{"Skipped?"}
    K -- yes --> SK["skipped"]
    K -- no --> T{"Due date vs today"}
    T -- "future" --> U["upcoming"]
    T -- "past, within late window" --> DU["due"]
    T -- "past the late window" --> MI["missed"]
    U & DU --> FC["forecast(): balance + unpaid due/upcoming amounts per account"]
    H[("400 days of transactions")] --> SG["suggestions(): same account + payee + direction,<br/>≥3 payments, amounts within 20% of median,<br/>steady interval → frequency"]
```

- `compute(today, horizon_days, history_days)` returns `Occurrence`s (schedule, due, status, matched tx). `summary()` derives next due / last paid / missed per schedule; the Overview and Schedules page use these.
- Windows (`WINDOWS`): weekly 2/3 days, every 2 weeks and twice a month 3/4, monthly 4/7, quarterly 5/10, yearly 7/14 (early/late).
- *Twice a month* is detected separately from *every 2 weeks*: gaps of 10–19 days whose days of the month fall into exactly two clusters.

## Linked transfers

All in `app/transfers.py`; the link is `transactions.transfer_id` on **both** sides, pointing at each other.

```mermaid
flowchart LR
    I["services.store<br/>(new transaction ids)"] --> A["auto_link(ids)"]
    A --> C["candidates(): self-join on<br/>amount = −amount, different accounts,<br/>|date gap| ≤ 5, both unlinked,<br/>not split, not external"]
    C --> U{"Unique on both sides<br/>and looks like a transfer?"}
    U -- yes --> L["link(a, b): set transfer_id both ways;<br/>transfer category unless hand-set"]
    U -- no --> P["Suggested on /transfers"]
    P -->|"⇄ Link / Link all"| L
    L -->|"unlink / ON DELETE SET NULL"| N["unlinked"]
```

- *Looks like a transfer*: either side already has a transfer-kind category, or the description/memo matches `transfers._WORDS`.
- Pairs where a side is hand-set (🔒) to an expense or income category are never proposed.
- `unpaired()` = transfer-kind category, no link, not `transfer_external`. Reports already ignore transfers by category kind, so linking doesn't change any totals; it adds the pairing, the category, and the check.

## Undo and redo

`app/history.py` keeps a stack of snapshots in the organisation's own `history` table.

```mermaid
sequenceDiagram
    participant R as Route (edit)
    participant H as history.py
    participant DB as transactions + splits
    R->>H: record(label, ids)  (before the change)
    H->>DB: snapshot fields + splits of ids
    H->>H: delete redo entries, insert, keep the last 50
    R->>DB: make the change
    R->>H: forget_unchanged(id) keeps only rows that changed
    Note over R,H: Undo: snapshot current state of those rows,<br/>restore the saved one, store the current as the redo state.<br/>Redo does the same in reverse.
```

- Snapshot fields: `category_id, category_locked, payee, notes, excluded, transfer_id, transfer_external` and the transaction's splits. Rows deleted since are skipped; a `transfer_id` pointing at a deleted row restores as NULL.
- **To make a new edit undoable:** call `hid = history.record(c, "Label", ids)` before changing those transactions and `history.forget_unchanged(c, hid)` after. If you add a transaction field users can edit, add it to `history.FIELDS`.

## Local Python API

`app/api.py` exposes `Book`, which opens one organisation's database **read-only** (`mode=ro` and `PRAGMA query_only`) and calls the same functions the pages use (`reports`, `budgets`, `schedules`). It reads the organisation registry directly, so it works with any data folder and without the app running. It's documented in [development.md → Scripting your data](development.md#scripting-your-data).

## Rewards engine

All in `app/rewards.py`. No network: a card's terms come from the built-in catalog (copied into the organisation database when you choose a card, and editable there), and earnings are computed from your own transactions every time a page needs them. Nothing reward-related is stored per transaction.

```mermaid
flowchart TD
    subgraph Setup
        CAT["tools/build_card_catalog.py"] -->|"python tools/build_card_catalog.py"| JSON["app/data/card_catalog.json"]
        JSON -->|"apply_profile(account, key):<br/>category names → this organisation's ids"| CP[("card_programs + earn_rules")]
        UI["Card setup page"] -->|"edit settings and rules"| CP
    end
    subgraph Compute["compute(start, end)"]
        LN["tx_lines from Jan 1 of the start year<br/>(so yearly caps fill correctly), in date order"]
        LN --> SK{"Transfer, zero, or money in<br/>outside an expense category?"}
        SK -- yes --> SKIP["Ignored"]
        SK -- no --> EA["Actual: earn(card it was on, line, actual ledger)"]
        EA -->|"if it's a purchase"| BC["Best card: earn() on every accepted card<br/>without committing, pick the highest,<br/>then commit on the best ledger"]
    end
    CP --> Compute
    EA --> SUM["summarize: by card, by month,<br/>effective %, net of annual fee"]
    BC --> MISS["missed rewards by category and merchant,<br/>⚑ flags on Transactions"]
    CP --> REC["recommendations(today):<br/>top purchase groups × remaining caps"]
    CP --> ALR["alerts: rotating quarter missing, not activated,<br/>cap nearly used, card unused 5 months, terms > 6 months old"]
```

**`earn(program, line, ledger)`** for one purchase:
1. Find the card's rules that match (category or a descendant, merchant text, not an excluded merchant, within dates, activated) and pay more than the base rate, highest rate first.
2. Each rule takes as much of the purchase as its remaining cap allows for the period (`Ledger` tracks spend per *card × cap group × period*; rules with no group get their own).
3. Whatever is left earns the base rate.
4. Value in cents = Σ (dollars × rate) × `cpp`.
5. A refund (money in, in an expense category) earns the negative of the best matching rate; caps aren't refilled.

**Network acceptance:** `ACCEPTANCE` lists merchants that only take some networks (Costco US: Visa only). A card whose network is `Other` is assumed to be accepted, because the app doesn't know.

**Category matching:** the catalog refers to categories by **name** (`Dining`, `Groceries`, `Fuel`…). `apply_profile` resolves names against the organisation's tree, case-insensitively, preferring the shallowest match. Names it can't find are stored in `earn_rules.unmapped` and shown as *needs a category* until you pick one. That's why the catalog uses the [default category names](customizing.md#default-categories).

## Schema changes and migrations

There is no migration framework. `db.init()` runs on every start, for every organisation, and must be **idempotent**:

1. `_migrate()`: one-off structural rebuilds (e.g. version 1 categories → tree).
2. `SCHEMA`: `CREATE TABLE/INDEX IF NOT EXISTS`, so new tables appear automatically.
3. `_add_columns()`: each `(table, column, definition)` in `ADDED_COLUMNS` is added if missing. New columns **must** have a default.
4. `LINES_VIEW`: views are dropped and recreated, so they can change freely.
5. Data fix-ups (e.g. old single-pattern rules → conditions), each written so running it twice does nothing.

Step-by-step instructions: [development.md → Changing the database](development.md#changing-the-database).

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Server-rendered pages, no front-end framework | Nothing to build, nothing loaded from CDNs, works with a strict CSP, easy to read | Pages reload on each action |
| SQLite, raw SQL, no ORM | One file per organisation, zero setup, easy backups; queries are visible and testable | Hand-written SQL |
| Integer cents | No floating-point rounding errors in balances or budgets | Format on display (`money` filter) |
| One database file per organisation | Real separation; removing one is moving a file | Nothing reports across organisations |
| SVG charts drawn in Python | No JS library, works with the CSP, accessible titles | Simpler charts |
| Rules are first-match, AND-only | Predictable: you can always see which rule won and why | "OR" needs two rules |
| Import dedupe by fingerprint + UNIQUE constraint | Re-importing is always safe; no fuzzy matching surprises | A bank changing its description text creates new rows |
| Rewards computed on the fly, not stored | Editing a card's rules or a category instantly updates every estimate | Slower on very large histories (fine for personal data) |
| Public card catalog in the repo, user's cards only in their database | The repository reveals nothing about anyone's wallet | Terms must be updated by hand |
| Schedules match transactions; they never create them | Your data stays exactly what the bank sent; a schedule can't double-count | A bill that's paid but not imported yet shows as due/missed |
| Transfers linked as a pair on both rows | Either side shows where the money went; deleting one side clears the other automatically | Only 1:1 pairs (one payment split across two transfers isn't linked) |
| Undo by snapshots of the rows touched | Simple, exact, and works for any edit that goes through `history.record` | Only edits to transactions; deletes and settings aren't undoable |
| Loopback only, no login | Smallest attack surface for a single-user desktop app | Not reachable from a phone (the self-hosted version will add that, with sign-in) |
