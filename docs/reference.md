# Reference

Every feature in detail. For a shorter tour with screenshots, see the [user guide](user-guide.md).

**Contents:** [Accounts](#accounts) · [Importing](#importing) · [Transactions](#transactions) · [Filters, sorting and export](#filters-sorting-and-export) · [Bulk edit](#bulk-edit) · [Split transactions](#split-transactions) · [Rules](#rules) · [Categories](#categories) · [Transfers](#transfers) · [Budgets](#budgets) · [Schedules](#schedules) · [Reports](#reports) · [Undo and redo](#undo-and-redo) · [Leaving money out of reports and budgets](#leaving-money-out-of-reports-and-budgets) · [Organisations](#organisations) · [Sign convention](#sign-convention)

## Accounts

- **Add** each account you track. Types: checking, savings, credit, loan, investment, cash.
- **Opening balance:** the balance just before the oldest transaction you'll import. Enter what you owe on cards and loans as a **negative** number. Balance = opening balance + every transaction in the account.
- **Edit:** rename an account, or change its institution, type or opening balance, at any time.
- **Delete:** open *Delete an account* on the Accounts page and type the account's name to confirm. This **permanently** removes its transactions (including splits), its import history and any rules limited to that account. Run a backup first ([how](install.md#backups-and-restore)).

## Importing

Download a statement from your bank's website and upload it on **Import**, choosing the account it belongs to.

| Format | How it's read | Duplicates |
|---|---|---|
| **OFX / QFX** (labelled "Quicken", "Money" or "Web Connect") | A standard format: no setup at all. Both the old SGML and the newer XML versions work. | Matched by the bank's own transaction ID (FITID), so they're exact. |
| **QIF** (older Quicken format) | No setup. Bank, credit card and cash sections are read; investment sections are skipped with a note. Dates are read as US month/day unless the file's dates only make sense as day/month. Split lines inside a QIF record are ignored (the transaction keeps its total; split it here if you like). | Like CSV: date, amount, payee and how many identical rows came before it in the file. |
| **CSV** | The first file from each bank opens a mapping screen. The app finds the header row (skipping any preamble), guesses the date, description, amount (or separate debit/credit columns) and memo columns, and shows a preview. Confirm, then import. | Matched by date, amount, description and how many times that same row appears in the file, so two identical coffees on the same day are both kept. |

- **Saved CSV layouts:** the mapping is remembered by the file's header row, so the next file from that bank imports in one click. Delete a saved layout under *Import → Saved CSV layouts* to set it up again.
- **Flip sign:** purchases must be negative (shown in red). Some banks export card purchases as positive numbers; tick **Flip sign** for those.
- **Overlapping dates are safe:** duplicates are skipped and counted in the import result.
- **Undo:** every import can be undone from the import history. That removes exactly the transactions it added.
- **Rules run on import:** each new transaction is checked against your [rules](#rules).
- Files up to 20 MB. Text encodings UTF-8 (with or without BOM), Windows-1252 and Latin-1 are recognised.

## Transactions

Each row shows date, payee, account, category and amount. On each row:
- **Category:** pick one. A category you set by hand is **locked (🔒)**, so rules never overwrite it.
- **edit:** rename the payee, add a note, or leave the transaction out of reports & budgets.
- **split:** divide it across categories (see [Split transactions](#split-transactions)).
- **+ rule:** start a rule from this payee.

## Filters, sorting and export

- **Filters:** account, category (a parent includes everything under it), month, text search, amount, money in/out, and excluded (show only / hide). Filters combine.
- **Amount filter:** equals, more than, at least, less than, at most or between. Always type **positive** numbers; choose money out or in separately.
- **Search box:** text matches description, memo and notes. A number such as `24.85` or `$3,200` finds transactions of exactly that amount.
- **Sorting:** click a column header (date, payee, account, category, amount); click again to reverse. Sorting keeps your filters.
- **Export CSV** downloads exactly what the current filter shows, including an `excluded_from_reports` column.

## Bulk edit

Tick rows (the header checkbox ticks the whole page), or choose **all N matching this filter** to act on every transaction the filter matches, not just the visible page. Then:
- pick a category and **Apply**, or
- **⊘ Exclude from reports** / **Include again**.

Setting one category on a split transaction replaces the split.

## Split transactions

Click **split** to divide one transaction across categories, for example one warehouse-club charge into Groceries and Household.
- Enter each part as a **positive** number. **Remaining** must reach $0.00; the parts must add up exactly. *Put the remainder on the last filled line* does the arithmetic.
- Reports, budgets and category filters use the parts, not the whole.
- Rules never change a split transaction. Choosing a single category for it (one at a time or in bulk) removes the split; so does **unsplit**.

## Rules

A rule fires when **all** of its conditions match (AND). For "either A or B", make two rules.

| Condition | Options |
|---|---|
| Description or memo / Description only / Memo only | contains, doesn't contain, starts with, equals, matches regex (all case-insensitive) |
| Amount | equals, more than, at least, less than, at most, between — typed as **positive** numbers |
| Direction | money out or money in |
| Account | any, or one account |

- "Description" matches both the bank's original text and the name shown in the app after a rename.
- A typed minus sign is read as "money out". An amount typed while *any amount* is selected means "equals".
- **Actions:** set a category, optionally rename the payee, optionally **⊘ exclude from reports & budgets**.
- **Order:** lower priority numbers run first (0 is allowed); with equal numbers, the older rule runs first. **The first matching rule wins.** Put specific rules (*AMAZON and more than $200 and money out → Electronics*) before general ones (*AMAZON → Shopping*).
- **Matches** shows how many transactions each rule catches now, and "*+N taken by earlier rule*" when an earlier rule catches them first.
- **When rules run:** on every import, and when you save a rule. By default only **uncategorised** transactions change. *Re-apply to all* also updates rule-set categories; *…including hand-set 🔒* updates everything except split transactions.

Example: *description contains "AMAZON"* **and** *amount more than 200* **and** *money out* → Electronics.

## Categories

- Up to **3 levels** deep, for example Food › Groceries › Warehouse club.
- **Kinds:** expense, income or transfer, set on the top level and shared by everything under it.
- **Add**, **rename**, or **move** a category (with everything under it) to a new parent. A move that would make the tree deeper than 3 levels is refused.
- **Delete:** its subcategories and transactions move up to its parent (or become uncategorised for a top-level category).
- **⊘ exclude** a category to leave it, and everything under it, out of reports and budgets.
- Filtering or reporting on a parent includes everything under it.
- New organisations start with a default tree. To change that tree for everyone, see [Customizing: default categories](customizing.md#default-categories).

## Transfers

Card payments and moves between your own accounts belong in a **transfer**-kind category (the default tree has *Transfers › Credit Card Payment / Between My Accounts / Investment Contribution*). Transfers are never counted as spending or income, so paying a card bill doesn't count the same purchases twice.

### Linked transfers

The two sides of one transfer can be **linked**: the money leaving one account and the same money arriving in another.

| | |
|---|---|
| **A possible pair** | Different accounts, exactly opposite amounts, dates at most **5 days** apart, neither side split or already linked, and neither side hand-set (🔒) to an expense or income category. |
| **Clear match** | Neither side could pair with any other transaction. |
| **Linked automatically on import** | Clear matches where a side is already in a transfer category, or its description or memo contains *payment*, *pmt*, *transfer*, *xfer*, *autopay*, *e-pay*, *bill pay*, *mobile deposit*, *online banking*, *to/from checking/savings*. |
| **Category when linking** | A side's existing transfer category is used for both; otherwise *Credit Card Payment* if either account is a credit card or loan, else *Between My Accounts*. A category you set by hand (🔒) is never changed. |
| **Transfers with no other side** | Transactions in a transfer category with no link. **Other side not tracked** hides one (for an account you don't keep in the app). |

- Link one pair with **⇄ Link**, or all clear matches with **Link all**. Unlink from the Transfers page or a transaction's **edit**.
- If one side is deleted (its import undone, or its account deleted), the other side's link is removed automatically.
- Linking and unlinking can be undone.

## Budgets

- Set a monthly amount for any category or subcategory.
- Save it as your **usual monthly budget** (applies to every month) or **only for this month** (overrides the usual one; enter 0 to skip a category for a month).
- A parent's spending includes everything under it. Totals never count a parent and its children twice.
- Bars turn amber at 90% and red with **⚠ over** past 100%. The Overview shows the budgets closest to their limit.

### Rollover

Tick **↻ Roll over** for a spending category (and Save) to carry its result forward each month:
- **Carried in** for a month = the sum, over every earlier month since rollover was turned on, of *that month's budget − that month's spending* (spending includes subcategories). Unspent money adds up; overspending is subtracted.
- **Available** = this month's budget + carried in. *Left* and the progress bar use the available amount.
- It starts in the month you were viewing when you ticked it, so turning it on never pulls in old history. Unticking turns it off and forgets the carried amount (turning it on again starts afresh).
- A category with rollover but no budget this month still shows its carried amount.
- In the totals at the top, a carried amount counts only where no parent category's budget already covers it, the same rule as budgets.

## Schedules

A schedule describes a payment you expect to repeat. Fields:

| Field | Meaning |
|---|---|
| Name | Shown everywhere |
| Account | Where the money leaves or arrives |
| Amount and direction | Expected amount; money out (bill) or money in (income). A typed minus sign means money out. |
| Amount can vary by | Exact, or ±5–50%. Use ±10–25% for utility bills. |
| How often | Weekly, every 2 weeks, twice a month, monthly, every 3 months, yearly |
| First due date | Later dates keep its day of the month; in shorter months the 29th–31st become the last day. *Twice a month* uses that day and the day 14 later (1st & 15th, 5th & 19th). |
| Ends | Optional last date |
| Description contains | Optional text; the transaction's description (original or renamed) must contain it |
| Category | For planning and the forecast; it doesn't change your transactions |

**Matching.** For each due date, the app looks for a transaction in the same account, in the same direction, within the amount range, with the text (if given), from a few days before to about a week after the due date (weekly: 2 before / 3 after; every 2 weeks and twice a month: 3 / 4; monthly: 4 / 7; every 3 months: 5 / 10; yearly: 7 / 14). The closest one is used, and a transaction is used for at most one due date of a schedule.

| Status | Meaning |
|---|---|
| ✓ paid | A transaction matched |
| due, not seen yet | The date has passed but the late window hasn't |
| ⚠ missed | Nothing matched and the late window has passed |
| skipped | You clicked **skip** for that date |
| upcoming | In the future |

- **Forecast:** for each account with schedules, today's balance plus every scheduled amount that's due or upcoming within the look-ahead, with the lowest point. Unscheduled spending isn't included.
- **Suggestions:** payees in one account with at least 3 payments in the last ~13 months, amounts within 20% of their median, at a steady weekly, two-weekly, twice-monthly, monthly, quarterly or yearly interval, still happening, and not already covered by a schedule. Transfers are never suggested.
- **Pause** keeps a schedule but hides it from upcoming, the forecast and the Overview. **Delete** removes it; your transactions are never affected.

## Reports

Every report has a period picker (this month, last 3/6/12 months, year to date, last year, all time, or custom dates), an account filter, and a table you can click through to the matching transactions. Charts are drawn by the app as SVG; nothing loads from the internet.

| Report | Options |
|---|---|
| Spending by category / Income by category | Pie or bar; roll up to level 1, 2 or 3; or **subcategories of** one category. Click any row to break it down further. |
| Income vs expenses | Income, spending, net and savings rate per month. |
| Spending over time | Month by month, for all spending or one category. |
| Merchants | Pie or bar, optionally within one category. Click a merchant for its monthly trend and the categories it falls under. To merge name variants, use a rule's *rename payee*. |
| Net worth | Assets, debts and net worth at each month end. |
| **＋ Build your own** | See below. |

### Custom reports

| Choice | Options |
|---|---|
| Show | Spending, Income, Net (income − spending), Number of transactions |
| by | Category (top level, level 2, level 3), Merchant, Account, Month, Day of the week |
| month by month | One line per group across the months of the period, with a table of months |
| Filters | Period, account, category (includes subcategories) |
| Chart | Bar or pie (single measure, no month breakdown); columns for month and weekday; lines for month by month |

The 25 largest groups are shown; the rest are added up as *Everything else*. Transfers never count, and excluded transactions are left out. **Save** keeps the choices under a name; a relative period like *Last 6 months* stays relative.

## Undo and redo

**↶ Undo** on the Transactions page reverses the most recent change, and pressing it again goes further back. **↷ Redo** re-applies what you undid. A new change after an undo clears what could be redone.

- **Covered:** setting a category (one row, bulk, or every transaction matching a filter), renaming a payee, notes, excluding/including, splitting and unsplitting, re-running rules, linking/unlinking transfers and marking *other side not tracked*.
- **Not covered:** imports (use **Undo** in the import history); deleting accounts, categories, rules, schedules or organisations; and changes to budgets, rules, categories and schedules themselves.
- The last **50** changes are kept, per organisation. A change that didn't actually change anything isn't recorded.

## Leaving money out of reports and budgets

Some money would otherwise be counted twice. Example: you budget $400 a month into a savings fund, then later pay a $640 car repair *from* that fund. Counting both double-counts the same money, so mark the repair as excluded (⊘). You can exclude:
- one transaction: **edit** → *Leave out of reports & budgets*;
- many: tick them or use *all matching this filter*, then **⊘ Exclude from reports** (or **Include again**);
- a whole category and everything under it: Categories → **⊘ exclude** (e.g. a *Paid from savings fund* category);
- automatically: a rule with *and ⊘ exclude from reports & budgets*.

Excluded transactions stay visible on Transactions (dimmed and marked ⊘), and they **still count in account balances and net worth**, because the money really moved. Overview, Reports and Budgets each say how much was left out, with a link to those transactions.

## Organisations

Separate sets of books, for example for another person, a rental property or a business.
- Each organisation has its own accounts, transactions, categories, rules and budgets, in **its own database file**: `data/finance.db` for the first one ("Personal"), and `data/orgs/<name>.db` for new ones.
- The list of organisations is kept in a separate small file, `data/orgs.db`, which holds only names and file locations.
- Switch with the menu at the top right; your browser remembers the last one you opened.
- **⚙** lets you create, rename or remove an organisation. Removing one moves its file to `data/deleted/` instead of erasing it.

## Sign convention

Everywhere in the app and its database: **negative = money out**, **positive = money in**. On a credit card, a purchase is negative and a payment or refund is positive. Where you type amounts (rules, filters, splits), you type positive numbers and choose the direction separately.
