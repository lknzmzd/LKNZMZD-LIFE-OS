"""Schema v2. Money is stored as integer minor units, never floats."""
FINANCE_MIGRATION = """
CREATE TABLE finance_bills (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES owner_account(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK(char_length(btrim(name)) BETWEEN 1 AND 100),
    category TEXT NOT NULL,
    amount_minor BIGINT NOT NULL CHECK(amount_minor BETWEEN 1 AND 100000000),
    currency TEXT NOT NULL CHECK(currency IN ('EUR','PLN','USD','GBP','AZN')),
    due_day INTEGER NOT NULL CHECK(due_day BETWEEN 1 AND 31),
    start_month DATE NOT NULL CHECK(EXTRACT(DAY FROM start_month)=1)
);
CREATE TABLE finance_transactions (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES owner_account(id) ON DELETE CASCADE,
    booked_on DATE NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('income','expense')),
    category TEXT NOT NULL,
    amount_minor BIGINT NOT NULL CHECK(amount_minor BETWEEN 1 AND 100000000),
    currency TEXT NOT NULL CHECK(currency IN ('EUR','PLN','USD','GBP','AZN')),
    note TEXT NOT NULL DEFAULT '' CHECK(char_length(note)<=240),
    bill_id BIGINT REFERENCES finance_bills(id) ON DELETE SET NULL,
    bill_month DATE,
    UNIQUE(bill_id,bill_month)
);
CREATE INDEX finance_transaction_period ON finance_transactions(owner_id,currency,booked_on);
CREATE TABLE finance_budgets (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES owner_account(id) ON DELETE CASCADE,
    month DATE NOT NULL CHECK(EXTRACT(DAY FROM month)=1),
    currency TEXT NOT NULL CHECK(currency IN ('EUR','PLN','USD','GBP','AZN')),
    category TEXT NOT NULL,
    amount_minor BIGINT NOT NULL CHECK(amount_minor BETWEEN 1 AND 100000000),
    UNIQUE(owner_id,month,currency,category)
);
CREATE TABLE finance_goals (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES owner_account(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK(char_length(btrim(name)) BETWEEN 1 AND 100),
    currency TEXT NOT NULL CHECK(currency IN ('EUR','PLN','USD','GBP','AZN')),
    target_minor BIGINT NOT NULL CHECK(target_minor BETWEEN 1 AND 100000000),
    saved_minor BIGINT NOT NULL CHECK(saved_minor BETWEEN 0 AND 100000000)
);
CREATE TABLE finance_imports (
    owner_id INTEGER NOT NULL REFERENCES owner_account(id) ON DELETE CASCADE,
    digest TEXT NOT NULL,
    PRIMARY KEY(owner_id,digest)
);
"""
