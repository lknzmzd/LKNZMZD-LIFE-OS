"""Owner-only ledger, budgets, monthly obligations, savings and CSV exchange."""
import calendar
import csv
import hashlib
import io
import json
import re
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator

from backend.auth import authenticated
from backend.db import connection

router = APIRouter(prefix="/api/finance")
Currency = Literal["EUR","PLN","USD","GBP","AZN"]
Kind = Literal["income","expense"]
IncomeCategory = Literal["Salary","Business","Other income"]
ExpenseCategory = Literal["Housing","Utilities","Groceries","Transport","Health","Education","Subscriptions","Leisure","Shopping","Other expense"]
Category = IncomeCategory | ExpenseCategory
INCOME = {"Salary","Business","Other income"}
MAX_MINOR = 100_000_000
Money = Annotated[int, Field(strict=True, ge=1, le=MAX_MINOR)]
Saved = Annotated[int, Field(strict=True, ge=0, le=MAX_MINOR)]
Name = Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]
Note = Annotated[str, StringConstraints(max_length=240)]
Month = Annotated[str, StringConstraints(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")]
MAX_TRANSACTIONS = 5000
CSV_FIELDS = ["date","kind","category","amount","currency","note"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Transaction(Model):
    booked_on: date
    kind: Kind
    category: Category
    amount_minor: Money
    currency: Currency
    note: Note = ""

    @field_validator("booked_on")
    @classmethod
    def date_range(cls, value):
        if not 2000 <= value.year <= 2099:
            raise ValueError("Date outside supported range")
        return value

    @model_validator(mode="after")
    def category_matches(self):
        if (self.category in INCOME) != (self.kind=="income"):
            raise ValueError("Category does not match transaction kind")
        if "\x00" in self.note:
            raise ValueError("Invalid note")
        return self


class Budget(Model):
    month: Month
    currency: Currency
    category: ExpenseCategory
    amount_minor: Money


class Bill(Model):
    name: Name
    currency: Currency
    category: ExpenseCategory
    amount_minor: Money
    due_day: int = Field(strict=True,ge=1,le=31)
    start_month: Month

    @field_validator("name")
    @classmethod
    def no_nul(cls, value):
        if "\x00" in value: raise ValueError("Invalid name")
        return value


class Payment(Model):
    month: Month
    booked_on: date

    @model_validator(mode="after")
    def same_month(self):
        if self.booked_on.strftime("%Y-%m") != self.month:
            raise ValueError("Payment date must be in selected month")
        return self


class Goal(Model):
    name: Name
    currency: Currency
    target_minor: Money
    saved_minor: Saved = 0

    @field_validator("name")
    @classmethod
    def no_nul(cls,value):
        if "\x00" in value: raise ValueError("Invalid name")
        return value


class CSVImport(Model):
    text: str = Field(min_length=1,max_length=512000)


def month_bounds(month):
    start = date.fromisoformat(month+"-01")
    end = date(start.year+int(start.month==12),start.month%12+1,1)
    return start,end


@contextmanager
def finance_tx(request, write=False):
    with connection() as conn:
        owner = authenticated(conn,request)["id"]
        # Readers see a consistent finance snapshot; serialize competing mutations and imports.
        conn.execute("SELECT pg_advisory_xact_lock(75203405)" if write else
                     "SELECT pg_advisory_xact_lock_shared(75203405)")
        yield conn,owner


def limit(conn, owner, table, cap, additional=1):
    # table is chosen exclusively by internal callers, never input.
    count = conn.execute(f"SELECT count(*) AS n FROM {table} WHERE owner_id=%s",(owner,)).fetchone()["n"]
    if count+additional>cap:
        raise HTTPException(409,"Finance record limit reached")


def insert_transaction(conn,owner,body,bill_id=None,bill_month=None):
    return conn.execute(
        """INSERT INTO finance_transactions(owner_id,booked_on,kind,category,amount_minor,currency,note,bill_id,bill_month)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (owner,body.booked_on,body.kind,body.category,body.amount_minor,body.currency,body.note,bill_id,bill_month)
    ).fetchone()


def read_transactions(conn,owner,start,end,currency):
    return conn.execute("""SELECT id,booked_on,kind,category,amount_minor,currency,note,bill_id,bill_month
       FROM finance_transactions WHERE owner_id=%s AND booked_on>=%s AND booked_on<%s AND currency=%s
       ORDER BY booked_on DESC,id DESC""",(owner,start,end,currency)).fetchall()


@router.get("/snapshot")
def snapshot(month: Month,currency: Currency,request: Request):
    start,end=month_bounds(month)
    with finance_tx(request) as (conn,owner):
        transactions=read_transactions(conn,owner,start,end,currency)
        income=sum(t["amount_minor"] for t in transactions if t["kind"]=="income")
        expense=sum(t["amount_minor"] for t in transactions if t["kind"]=="expense")
        categories={}
        for t in transactions:
            if t["kind"]=="expense":
                categories[t["category"]]=categories.get(t["category"],0)+t["amount_minor"]
        budgets=conn.execute("SELECT id,category,amount_minor FROM finance_budgets WHERE owner_id=%s AND month=%s AND currency=%s ORDER BY category",(owner,start,currency)).fetchall()
        for b in budgets: b["spent_minor"]=categories.get(b["category"],0)
        bills=conn.execute("""SELECT b.id,b.name,b.category,b.amount_minor,b.due_day,b.start_month,
            EXISTS(SELECT 1 FROM finance_transactions t WHERE t.owner_id=b.owner_id AND t.bill_id=b.id AND t.bill_month=%s) AS paid
            FROM finance_bills b WHERE b.owner_id=%s AND b.currency=%s AND b.start_month<=%s ORDER BY b.due_day,b.id""",
            (start,owner,currency,start)).fetchall()
        for b in bills: b["due_on"]=date(start.year,start.month,min(b["due_day"],calendar.monthrange(start.year,start.month)[1]))
        goals=conn.execute("SELECT id,name,target_minor,saved_minor FROM finance_goals WHERE owner_id=%s AND currency=%s ORDER BY id",(owner,currency)).fetchall()
        return {"month":month,"currency":currency,"income_minor":income,"expense_minor":expense,"net_minor":income-expense,
                "categories":[{"category":k,"amount_minor":v} for k,v in sorted(categories.items(),key=lambda i:(-i[1],i[0]))],
                "transactions":transactions,"budgets":budgets,"bills":bills,"goals":goals}


@router.post("/transactions",status_code=201)
def create_transaction(body: Transaction,request: Request):
    with finance_tx(request,True) as (conn,owner):
        limit(conn,owner,"finance_transactions",MAX_TRANSACTIONS)
        return insert_transaction(conn,owner,body)


@router.put("/transactions/{record_id}")
def replace_transaction(record_id:int,body:Transaction,request:Request):
    with finance_tx(request,True) as (conn,owner):
        result=conn.execute("""UPDATE finance_transactions SET booked_on=%s,kind=%s,category=%s,amount_minor=%s,currency=%s,note=%s
            WHERE owner_id=%s AND id=%s AND bill_id IS NULL""",(body.booked_on,body.kind,body.category,body.amount_minor,body.currency,body.note,owner,record_id))
        if result.rowcount!=1: raise HTTPException(409,"Transaction missing or linked to a bill; delete and re-record linked payments")
        return {"id":record_id}


@router.put("/budgets")
def save_budget(body:Budget,request:Request):
    start,_=month_bounds(body.month)
    with finance_tx(request,True) as (conn,owner):
        existing=conn.execute("SELECT id FROM finance_budgets WHERE owner_id=%s AND month=%s AND currency=%s AND category=%s",(owner,start,body.currency,body.category)).fetchone()
        if not existing: limit(conn,owner,"finance_budgets",500)
        return conn.execute("""INSERT INTO finance_budgets(owner_id,month,currency,category,amount_minor) VALUES (%s,%s,%s,%s,%s)
          ON CONFLICT(owner_id,month,currency,category) DO UPDATE SET amount_minor=EXCLUDED.amount_minor RETURNING id""",
          (owner,start,body.currency,body.category,body.amount_minor)).fetchone()


@router.post("/bills",status_code=201)
def create_bill(body:Bill,request:Request):
    start,_=month_bounds(body.start_month)
    with finance_tx(request,True) as (conn,owner):
        limit(conn,owner,"finance_bills",100)
        return conn.execute("INSERT INTO finance_bills(owner_id,name,category,amount_minor,currency,due_day,start_month) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (owner,body.name,body.category,body.amount_minor,body.currency,body.due_day,start)).fetchone()


@router.post("/bills/{record_id}/pay",status_code=201)
def pay_bill(record_id:int,body:Payment,request:Request):
    start,_=month_bounds(body.month)
    with finance_tx(request,True) as (conn,owner):
        bill=conn.execute("SELECT * FROM finance_bills WHERE owner_id=%s AND id=%s",(owner,record_id)).fetchone()
        if not bill or start<bill["start_month"]: raise HTTPException(404,"Bill not found in this period")
        if conn.execute("SELECT 1 FROM finance_transactions WHERE owner_id=%s AND bill_id=%s AND bill_month=%s",(owner,record_id,start)).fetchone():
            raise HTTPException(409,"Payment already recorded for this month")
        limit(conn,owner,"finance_transactions",MAX_TRANSACTIONS)
        return insert_transaction(conn,owner,Transaction(booked_on=body.booked_on,kind="expense",category=bill["category"],
            amount_minor=bill["amount_minor"],currency=bill["currency"],note=bill["name"]),record_id,start)


@router.post("/goals",status_code=201)
def create_goal(body:Goal,request:Request):
    with finance_tx(request,True) as (conn,owner):
        limit(conn,owner,"finance_goals",100)
        return conn.execute("INSERT INTO finance_goals(owner_id,name,currency,target_minor,saved_minor) VALUES (%s,%s,%s,%s,%s) RETURNING id",
            (owner,body.name,body.currency,body.target_minor,body.saved_minor)).fetchone()


@router.put("/goals/{record_id}")
def edit_goal(record_id:int,body:Goal,request:Request):
    with finance_tx(request,True) as (conn,owner):
        if conn.execute("UPDATE finance_goals SET name=%s,currency=%s,target_minor=%s,saved_minor=%s WHERE owner_id=%s AND id=%s",
            (body.name,body.currency,body.target_minor,body.saved_minor,owner,record_id)).rowcount!=1:
            raise HTTPException(404,"Goal not found")
        return {"id":record_id}


@router.delete("/{resource}/{record_id}",status_code=204)
def delete_record(resource:Literal["transactions","budgets","bills","goals"],record_id:int,request:Request):
    table={"transactions":"finance_transactions","budgets":"finance_budgets","bills":"finance_bills","goals":"finance_goals"}[resource]
    with finance_tx(request,True) as (conn,owner):
        if conn.execute(f"DELETE FROM {table} WHERE owner_id=%s AND id=%s",(owner,record_id)).rowcount!=1:
            raise HTTPException(404,"Record not found")
    return Response(status_code=204)


def parse_csv(text):
    if len(text.encode("utf-8"))>512000:
        raise HTTPException(422,"CSV exceeds 512 KB")
    reader=csv.reader(io.StringIO(text.lstrip("\ufeff"),newline=""),strict=True)
    parsed=[]
    try:
        if next(reader,None)!=CSV_FIELDS: raise ValueError("Expected header: "+",".join(CSV_FIELDS))
        for row in reader:
            if len(parsed)>=500: raise ValueError("Maximum 500 rows per import")
            if len(row)!=6: raise ValueError("Expected six columns")
            d,kind,category,amount,currency,note=row
            if not re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,2})?",amount):
                raise ValueError("Use a positive decimal amount with up to two decimals")
            whole,_,fraction=amount.partition(".")
            minor=int(whole)*100+int(fraction.ljust(2,"0"))
            if not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}",d):
                raise ValueError("Use YYYY-MM-DD dates")
            parsed.append(Transaction(booked_on=date.fromisoformat(d),kind=kind,category=category,
                amount_minor=minor,currency=currency,note=note))
        if not parsed: raise ValueError("No transactions to import")
    except (csv.Error,ValueError,ValidationError):
        # Never echo financial input or raw Pydantic messages.
        raise HTTPException(422,f"Invalid CSV near line {max(1,reader.line_num)}. Check the documented format and allowed values.") from None
    return parsed


@router.post("/import",status_code=201)
def import_csv(body:CSVImport,request:Request):
    with finance_tx(request,True) as (conn,owner):
        rows=parse_csv(body.text)
        canonical=sorted(json.dumps(r.model_dump(mode="json"),sort_keys=True,ensure_ascii=False) for r in rows)
        digest=hashlib.sha256(json.dumps(canonical,ensure_ascii=False).encode()).hexdigest()
        if conn.execute("SELECT 1 FROM finance_imports WHERE owner_id=%s AND digest=%s",(owner,digest)).fetchone():
            raise HTTPException(409,"This exact batch was already imported")
        limit(conn,owner,"finance_transactions",MAX_TRANSACTIONS,len(rows))
        for row in rows: insert_transaction(conn,owner,row)
        conn.execute("INSERT INTO finance_imports VALUES (%s,%s)",(owner,digest))
        return {"imported":len(rows)}


def safe_cell(value):
    # Prevent spreadsheet formula interpretation, including leading whitespace.
    return "'"+value if value and (value[0] in "\t\r\n" or value.lstrip().startswith(("=","+","-","@"))) else value


@router.get("/export")
def export_csv(month:Month,currency:Currency,request:Request):
    start,end=month_bounds(month)
    with finance_tx(request) as (conn,owner):
        rows=read_transactions(conn,owner,start,end,currency)
        out=io.StringIO(newline="")
        writer=csv.writer(out)
        writer.writerow(CSV_FIELDS)
        for t in rows:
            amount=t["amount_minor"]
            writer.writerow([t["booked_on"].isoformat(),t["kind"],t["category"],f"{amount//100}.{amount%100:02d}",t["currency"],safe_cell(t["note"])])
        return Response(out.getvalue(),media_type="text/csv",headers={"Content-Disposition":f'attachment; filename="lifeos-{month}-{currency}.csv"'})
