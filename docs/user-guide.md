# User guide

A quick tour of every page. All screenshots use made-up demo data (see [Try it with demo data](#try-it-with-demo-data)). For every option in detail, see the [reference](reference.md); for card rewards, see [Credit card rewards](rewards.md).

Running the app on a home server for your phone and other devices? See [Running it on a home server](server.md) for setting it up and signing in.

**Contents:** [Getting started](#getting-started) · [Importing](#importing-statements) · [Transactions](#working-with-transactions) · [Splitting](#splitting-a-transaction) · [Rules](#rules) · [Categories](#categories) · [Budgets](#budgets) · [Schedules](#schedules-bills-and-income) · [Transfers](#linked-transfers) · [Reports](#reports) · [Undo](#undo-and-redo) · [Card rewards](rewards.md) · [Leaving money out of reports](#leaving-money-out-of-reports) · [Organisations](#organisations) · [Troubleshooting](#troubleshooting)

## Getting started

1. **Accounts →** add each account you track (checking, savings, credit card, loan). Set its *opening balance* to the balance just before the first transaction you'll import. Enter money owed on cards and loans as a negative number.
2. **Import →** upload a statement for each account (see below).
3. **Transactions →** give uncategorised transactions a category. Use **+ rule** on any row so the next import does it for you.
4. **Budgets →** set monthly limits. **Overview** and **Reports** fill in by themselves.

<img src="screenshots/overview.png" alt="Overview page: monthly totals, spending pie, account balances, budgets closest to their limit, and income vs expenses" width="900">

*Overview: this month's totals, spending by category, balances, the budgets closest to their limit, bills and income due in the next 10 days (and any missed), which card to use, and the last six months.*

## Importing statements

- Download **OFX / QFX** ("Quicken" / "Web Connect") from your bank if it's offered: it imports with no setup. **QIF** files (older Quicken format) work the same way.
- With **CSV**, the first file from each bank opens this mapping screen. Check the guessed columns and the preview, then import. Purchases must show red (negative). If they don't, tick **Flip sign**. The layout is remembered, so next time it's one click.
- Re-importing overlapping dates is safe, because duplicates are skipped. Every import can be **undone** from the import history.

<img src="screenshots/import-mapping.png" alt="CSV column mapping screen with the raw file, column choices and a preview" width="900">

## Working with transactions

- **Filter** by account, category (a parent includes its subcategories), month, text, **amount** (equals / more than / at least / less than / at most / between, typed as positive numbers) and **money in or out**. Typing a number such as `24.85` in the search box finds that exact amount.
- **Sort** by clicking any column header; click again to reverse.
- **Bulk edit:** tick rows (the header box ticks the whole page) or choose *all matching this filter*, then set a category, or **⊘ Exclude from reports** / **Include again**.
- On each row: **split** · **+ rule** (make a rule from this payee) · **edit** (rename the payee, add a note, exclude from reports). 🔒 means the category was set by hand, so rules won't change it.
- **Export CSV** downloads exactly what the current filter shows.
- **↶ Undo / ↷ Redo** at the top reverse your last changes (see [Undo and redo](#undo-and-redo)).
- **⇄ to/from *account*** under a payee means it's one side of a [linked transfer](#linked-transfers).

<img src="screenshots/transactions.png" alt="Transactions list with filters, sortable headers and two rows ticked for bulk edit" width="900">

## Splitting a transaction

Click **split** to divide one charge across categories, for example a store trip that was mostly household items plus some groceries. Enter each part as a positive number. **Remaining** must reach $0.00, and *Put the remainder on the last filled line* does the arithmetic for you. Reports and budgets use the parts.

<img src="screenshots/split.png" alt="Split editor dividing one purchase between Household and Groceries" width="900">

## Rules

A rule fires when **all** its conditions match:
- any number of text tests: contains, doesn't contain, starts with, equals, regex
- an amount: type a positive number and choose money out or in
- an account

It then sets a category, can rename the payee, and can exclude the transaction from reports.

- **The first matching rule wins.** Lower priority numbers run first. Put specific rules (e.g. *marketplace AND more than $150*) at a lower number than general ones (*marketplace*).
- **Matches** shows how many transactions each rule catches. *"+N taken by earlier rule"* means a higher-priority rule got there first: lower this rule's number.
- Saving a rule only touches **uncategorised** transactions unless you choose *re-apply to all*, or *…including hand-set 🔒*.

<img src="screenshots/rules.png" alt="Rules list with one rule open for editing, showing a text, amount and money-out condition" width="900">

## Categories

Categories can be up to **3 levels** deep, for example Food › Groceries › FreshMart. On this page you can:
- add a category, rename it, or move it (with everything under it) to a new parent
- delete a category: its subcategories and transactions move up to its parent
- **⊘ exclude** a category (see [Leaving money out of reports](#leaving-money-out-of-reports))

Use a *transfer* kind for card payments and moves between your own accounts, so they're never counted as spending.

<img src="screenshots/categories.png" alt="Category tree with rename, move and exclude controls; one category excluded" width="900">

## Budgets

Type a monthly amount next to any category. Then choose to save it as your **usual monthly budget**, or **only for this month** (enter 0 to skip a category for one month). A parent's spending includes its subcategories, and totals never count a parent and its children twice. Bars turn amber at 90% and red with **⚠ over** past 100%.

**↻ Roll over** (per category): what's left of the budget carries into the next month, and overspending is taken off next month's. The **Carried in** column shows the amount, and *Left* includes it. It starts from the month you tick it, so old months never count.

<img src="screenshots/budgets.png" alt="Budgets page with progress bars, a Roll over column and an amount carried into Dining" width="900">

## Schedules (bills and income)

**Schedules** lists your recurring bills and income: rent, utilities, subscriptions, salary. For each one you give the account, the expected amount (and how much it may vary), how often, the first due date, and optionally text the description contains. Nothing is ever posted for you: each due date is **matched to an imported transaction**, so the page shows:
- **Coming up** in the next 7–90 days, with **due, not seen yet** (date passed, still within a few days' grace) and **⚠ missed** (no matching payment arrived). **skip** marks one date as not expected.
- A **cash-flow forecast** per account: today's balance plus every scheduled amount not yet paid, with the lowest point and its date.
- **Suggested from your history:** payments that repeat at a steady interval with a similar amount. **+ Add schedule** creates it in one click.
- Every schedule with its next due date and when it was last paid. You can edit, pause or delete it.

The next 10 days of bills and income, and anything missed, also appear on the **Overview**.

<img src="screenshots/schedules.png" alt="Schedules page: upcoming and missed bills, cash-flow forecast and the list of schedules" width="900">

## Linked transfers

Paying a card from checking shows up twice, once in each account. **Transfers** (button on Transactions) pairs the two sides: opposite amounts, different accounts, at most 5 days apart.
- **Clear matches** that look like transfers (a transfer category, or words like *payment*, *transfer*, *autopay*) are linked automatically when you import, and the import result says how many.
- Other possible pairs are listed with **⇄ Link**, and **Link all clear matches** does them in one go.
- Linking gives both sides a transfer category (unless you set one by hand), so they're never counted as spending or income.
- **Transfers with no other side** lists transfer-category transactions with nothing matching. Either import the other account, or click **other side not tracked** for accounts you don't keep here.
- Linked transactions show **⇄ to/from *account*** on Transactions; **edit → unlink transfer** separates them.

<img src="screenshots/transfers.png" alt="Transfers page with counts and recently linked card payments and savings transfers" width="900">

<img src="screenshots/transactions-transfers.png" alt="Transactions showing card payments marked as linked transfers" width="900">

## Reports

Every report has a period picker (this month … all time, or custom dates), an account filter, and a table under the chart. Click any row to see its transactions. Hover over a bar or slice for the exact amount.

| Report | What it answers |
|---|---|
| **Spending / Income by category** | Where the money went. Choose **Pie or Bar**, how deep to break down (levels 1–3), or **Subcategories of** one category. |
| **Income vs expenses** | Monthly income, spending, net and savings rate. |
| **Spending over time** | Month-by-month for all spending or any one category. |
| **Merchants** | Who you pay most, as a pie or bar. Click a merchant for its trend and categories. |
| **Net worth** | Assets, debts and net worth at each month end. |

<img src="screenshots/report-spending-pie.png" alt="Spending by category as a pie chart with a table" width="900">

<img src="screenshots/report-subcategories-bar.png" alt="Bar chart of the subcategories of Food" width="900">

<img src="screenshots/report-income-vs-expenses.png" alt="Income vs expenses by month, with net and savings rate" width="900">

<img src="screenshots/report-merchants.png" alt="Top merchants as a bar chart with counts, averages and totals" width="900">

**＋ Build your own** makes any report from four choices: **what** (spending, income, net, or number of transactions), **by** (category at level 1, 2 or 3, merchant, account, month, or day of the week), **month by month** or not, and filters (period, account, category). Name it and **Save** to keep it under *Saved reports*.

<img src="screenshots/report-custom.png" alt="Custom report: Food spending by merchant, month by month, with a line chart, table and saved reports" width="900">

## Undo and redo

**↶ Undo** on Transactions reverses your last change: a category set on one or many transactions, a split, a rename or note, excluding, re-running rules, or linking a transfer. **↷ Redo** puts it back. The last 50 changes are kept. Imports have their own **Undo** in the import history. Deleting things (accounts, categories, rules, schedules, organisations) and editing budgets, rules or schedules can't be undone here.

## Leaving money out of reports

Some money would be counted twice. Example: you already count $400 a month going into a savings fund. If you later pay a $640 car repair *from* that fund and count it too, the same money shows up twice. **⊘ Exclude** the repair, and it stays out of reports and budgets. You can exclude:
- one transaction: **edit** → *Leave out of reports & budgets*
- many at once: the bulk bar
- a whole category, e.g. *Paid from savings fund*: tick **⊘ exclude** on Categories
- automatically: a rule with *and ⊘ exclude from reports & budgets*

Excluded rows stay visible (dimmed, marked ⊘) and **still count in balances and net worth**. Every report says what was left out: *"⊘ Not counted here: 1 excluded transaction ($640.00 out)"*.

## Organisations

Use organisations to keep separate books, for example for another person, a rental property or a business. Each has its own accounts, categories, rules and budgets, in **its own database file**. Switch with the menu at the top right. **⚙** lets you create, rename or remove one; a removed organisation's file is moved to `data/deleted/`, not erased.

<img src="screenshots/organisations.png" alt="Organisations page listing two organisations with their database files" width="900">

## Troubleshooting

| Problem | What to do |
|---|---|
| A rule doesn't change anything | Check **Matches**: *"taken by earlier rule"* means lower its priority number. Transactions with 🔒 (set by hand) or a split are skipped unless you re-apply *including hand-set*. |
| Totals don't match my bank statement | Card payments and transfers should use a *transfer* category, so they aren't counted as spending. Check for **⊘ excluded** transactions (each report shows them). For balances, check each account's **opening balance**. |
| CSV amounts are backwards | Delete that layout under *Import → Saved CSV layouts*, re-import, and tick **Flip sign**. |
| I imported the wrong file | *Import → history → Undo* removes everything that import added. |
| Page says *Cross-site request blocked* | Open the app at `http://127.0.0.1:8765` (not another address or a bookmark to an old port). |
| A card's rewards look wrong | Open the card from **Rewards → By card** and check its bonus rules: categories (anything shown as *needs a category* isn't mapped yet), the cap and period, dates, and whether the bonus is marked **activated**. Purchases need categories to match category bonuses. |
| Port 8765 is already in use | Windows: `set PFI_PORT=8766` then `run.bat`. macOS/Linux: `PFI_PORT=8766 sh run.sh`. |
| Starting fresh / moving computers | Stop the app and copy the whole `data` folder; it works across Windows, macOS and Linux. Run a backup (`backup.bat` or `sh backup.sh`) before any upgrade. |
| `run.sh` says Python is missing or too old (macOS/Linux) | Install Python 3.11+ as described in [Run it](install.md), or point to a newer one: `PYTHON=python3.12 sh run.sh`. |
| "Could not create the environment" (Linux) | Install the venv module: `sudo apt install python3-venv` on Debian/Ubuntu. |

## Try it with demo data

Start the app once first (so `.venv` exists), stop it, then:

**Windows**
```
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python tools\make_demo.py demo-data
set PFI_DATA_DIR=demo-data
run.bat
```

**macOS / Linux**
```sh
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python tools/make_demo.py demo-data
PFI_DATA_DIR=demo-data sh run.sh
```

This builds a separate folder of made-up accounts and transactions, plus three demo credit cards with rewards set up, which are the ones in these screenshots. To regenerate the screenshots, see the [development guide](development.md#demo-data-and-screenshots). Your real `data` folder isn't touched. Delete `demo-data` when you're done.

