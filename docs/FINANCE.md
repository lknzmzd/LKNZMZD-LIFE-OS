# Personal finance (v0.3.0)

This is a manual private ledger, not a bank or brokerage connection. Select a calendar month and currency; totals and category spending belong only to that selection. Income and expenses are recorded as positive integer minor units with an explicit kind. EUR, PLN, USD, GBP and AZN are supported, each with two decimal places. No currency conversion, exchange-rate feed or aggregate mixed-currency balance is provided. Net cash flow means recorded income minus recorded expenses, not a bank balance.

## Workflow
- Add, edit or delete income and expense transactions. The selected month controls the ledger view.
- Set one budget per expense category, month and currency. Saving its category again updates the limit. Actual spending comes from the ledger.
- Create monthly bills from the selected month onward. The due day is clamped to the last day of shorter months. Recording a bill as paid adds exactly one linked expense for that bill/month; select the actual payment date first. The app does not send money, charge accounts or post future expenses automatically. Delete the linked expense to undo a recorded payment; deleting a bill stops showing its schedule but preserves recorded expenses. Change bill terms by deleting the schedule and creating a new one; past ledger entries remain.
- Savings goals show a manually entered saved amount versus target. They are separate from cash flow so savings are not double-counted. No investment recommendations are generated.

## CSV import and export

CSV is UTF-8, exact header:

```csv
date,kind,category,amount,currency,note
2026-02-01,income,Salary,2500.00,EUR,Example
2026-02-02,expense,Groceries,45.10,EUR,Example
```

All examples are synthetic. Dates use YYYY-MM-DD (years 2000–2099); decimal dot with zero to two fractional digits, positive amounts up to 1,000,000.00. Categories must match the type:
- income: Salary, Business, Other income
- expense: Housing, Utilities, Groceries, Transport, Health, Education, Subscriptions, Leisure, Shopping, Other expense

The importer validates all rows before committing, up to 500 records or 512 KB per batch. Duplicate detection rejects an identical set of rows (including reordered rows); overlapping different batches are **not** automatically deduplicated because identical payments can be legitimate. Imports can contain multiple months and currencies. Export is for the selected month/currency, transaction rows only; spreadsheet formula-like notes are prefixed with an apostrophe to avoid formula execution and may differ on re-import. CSV is neither a complete backup nor a safe merge/synchronization tool. For complete recovery use the PostgreSQL dump procedure.

## Upgrade and limits

Schema migration 2 is additive and preserves existing owner, sessions and tasks. Back up before upgrading; existing v0.2 databases upgrade on startup. A downgrade after migration is intentionally rejected. Limits: 5,000 ledger rows, 500 budget records, 100 recurring bills, 100 goals. No automated bank integrations, foreign exchange or audit ledger. All finance endpoints enforce the existing owner session, origin policy and database transaction locks; financial records remain in the local database. Application remains local-only, not production-approved.
