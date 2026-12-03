# Changelog

Each release is a branch, `release/v<N>`, created from `main`. Before upgrading, run a backup ([how](docs/install.md#backups-and-restore)); databases from earlier versions are upgraded automatically on first start.

## Unreleased (branch `feature/home-server`)

- **Server mode** for a home server: `run.sh --host <address> [--port 443]` serves the app to your home network over **HTTPS**, with a **new self-signed certificate generated at every start** (or your own via `PFI_TLS_CERT`/`PFI_TLS_KEY`); its SHA-256 fingerprint is printed so you can check it in the browser.
- **Sign-in** with a password (`run.sh password`, stored as a scrypt hash), sessions per device, **Signed-in devices** page with sign-out, and a limit of 5 failed attempts per 15 minutes per address.
- Connections only from **private networks** by default (home LAN, Tailscale), configurable with `--allow`; Host-name checks extended to the server's names and addresses.
- Helpful start-up errors for port 443 permissions, ports in use and wrong addresses; systemd service, firewall and certificate guidance in the new [docs/server.md](docs/server.md).
- `run.sh` / `run.bat` pass options through to the app. Local mode is unchanged and still the default.

## v3.0.0 (2026-11-30): planning: schedules, linked transfers, rollover

- **Schedules** (new page): recurring bills and income (weekly, every 2 weeks, twice a month, monthly, every 3 months, yearly) with an amount tolerance and optional payee text. Each due date is matched to an imported transaction: paid, due, missed, skipped or upcoming. Cash-flow forecast per account, schedules suggested from your history, and bills on the Overview.
- **Linked transfers** (new page): the two sides of a card payment or a move between accounts are paired (opposite amounts, different accounts, up to 5 days apart). Clear matches that look like transfers are linked on import; others are suggested. Transfers with no other side are listed, and can be marked "other side not tracked". Linked transactions show ⇄ on Transactions.
- **Budget rollover** per category: what's left (or overspent) carries into the next month, starting from the month you turn it on.
- **QIF import** (bank, card and cash sections).
- **Custom report builder**: any measure (spending, income, net, count) by category level, merchant, account, month or weekday, optionally month by month; save reports.
- **Undo and redo** for category changes, bulk edits, splits, renames, notes, excluding, re-running rules and transfer links.
- **Local Python API** (`app/api.py`): read your data from your own scripts, read-only.
- Demo data now has realistic bill dates, schedules, rollover and a saved report.
- Database: new tables `schedules`, `schedule_skips`, `saved_reports`, `history`; new columns `transactions.transfer_id`, `transactions.transfer_external`, `categories.rollover_from`. Added automatically.
- **After upgrading:** transactions imported earlier aren't linked automatically (that happens on import). Open **Transactions → ⇄ Transfers** and use **Link all clear matches**, and check **Schedules → Suggested from your history**.

## v2.0.0 (2026-11-30): credit card rewards

- **Credit card rewards** for credit accounts: pick a card from a built-in catalog of 34 popular cards plus 3 generic templates (37 profiles, public terms only), with bonus categories, merchants, spending caps (shared caps too), rotating quarters, activation and points value.
- **Rewards page:** estimated rewards by card and month, effective rate, net of annual fee, **best card** for each kind of purchase, **missed rewards** by category and merchant, and reminders (rotating quarter not set up, bonus not activated, cap nearly used, unused card, terms out of date).
- Rewards shown on each card purchase in Transactions, with a ⚑ when another card would have earned more; top recommendations on the Overview.
- Stores that only take some networks (e.g. Costco, Visa only) are respected.
- Everything is calculated on your computer; nothing is downloaded.
- New database tables `card_programs` and `earn_rules` are added automatically.

## v1.0.0 (2026-11-23): local-only budgeting

- Import OFX/QFX, and CSV from any bank with a column mapping that's remembered; duplicates skipped; undo any import.
- Categories up to 3 levels; rename, move, delete; expense, income and transfer kinds.
- Rules with AND conditions on text, amount and direction; priorities; rename payees; re-apply.
- Bulk edit, split transactions, sorting, filters (including amount), CSV export.
- Monthly budgets with a usual amount and one-month overrides.
- Reports: spending and income by category (pie or bar, any level), income vs expenses, trends, merchants, net worth.
- Leave transactions or categories out of reports and budgets while keeping balances correct.
- Organisations, each in its own database file.
- Backups; Windows, macOS and Linux scripts; listens on 127.0.0.1 only, with no network access.
