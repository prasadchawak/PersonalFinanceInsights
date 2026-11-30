# Changelog

Each release is a branch, `release/v<N>`, created from `main`. Before upgrading, run a backup ([how](docs/install.md#backups-and-restore)); databases from earlier versions are upgraded automatically on first start.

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
