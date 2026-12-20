import {useEffect,useRef,useState} from "react";
import type {FormEvent} from "react";

const currencies=["EUR","PLN","USD","GBP","AZN"] as const;
type Currency=typeof currencies[number];
const incomeCategories=["Salary","Business","Other income"];
const expenseCategories=["Housing","Utilities","Groceries","Transport","Health","Education","Subscriptions","Leisure","Shopping","Other expense"];
type Kind="income"|"expense";
type Transaction={id:number;booked_on:string;kind:Kind;category:string;amount_minor:number;currency:Currency;note:string;bill_id:number|null};
type Budget={id:number;category:string;amount_minor:number;spent_minor:number};
type Bill={id:number;name:string;category:string;amount_minor:number;due_day:number;due_on:string;paid:boolean};
type Goal={id:number;name:string;target_minor:number;saved_minor:number};
type Snapshot={month:string;currency:Currency;income_minor:number;expense_minor:number;net_minor:number;
  categories:{category:string;amount_minor:number}[];transactions:Transaction[];budgets:Budget[];bills:Bill[];goals:Goal[]};
type Api=<T>(path:string,method?:string,body?:unknown,signal?:AbortSignal)=>Promise<T>;
type Props={api:Api;onExpired:()=>void};
function today(){
  const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
}
function amount(m:number){return (m/100).toFixed(2)}
function minor(value:string,allowZero=false){
  if(!/^\d{1,7}(\.\d{1,2})?$/.test(value))throw new Error("Enter an amount with at most two decimal places.");
  const [whole,fraction=""]=value.split(".");
  const n=Number(whole)*100+Number(fraction.padEnd(2,"0"));
  if(n>100000000||n<(allowZero?0:1))throw new Error("Amount is outside the supported range.");
  return n;
}
function statusOf(e:unknown){return typeof e==="object"&&e!==null&&"status" in e?e.status:undefined;}
function message(e:unknown){return e instanceof Error?e.message:"Unable to complete the request.";}
function CategorySelect({value,onChange,list=expenseCategories}:{value:string;onChange:(s:string)=>void;list?:string[]}){
    return <select value={value} onChange={e=>onChange(e.target.value)}>{list.map(c=><option key={c}>{c}</option>)}</select>;
  }
function Finance({api,onExpired}:Props){
  const [month,setMonth]=useState(today().slice(0,7));
  const [currency,setCurrency]=useState<Currency>("EUR");
  const [data,setData]=useState<Snapshot|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [kind,setKind]=useState<Kind>("expense");
  const [category,setCategory]=useState("Groceries");
  const [booked,setBooked]=useState(today());
  const [value,setValue]=useState("");
  const [note,setNote]=useState("");
  const [editing,setEditing]=useState<number|null>(null);
  const [budgetCategory,setBudgetCategory]=useState("Groceries");
  const [budgetAmount,setBudgetAmount]=useState("");
  const [billName,setBillName]=useState("");
  const [billCategory,setBillCategory]=useState("Utilities");
  const [billAmount,setBillAmount]=useState("");
  const [dueDay,setDueDay]=useState("1");
  const [goalId,setGoalId]=useState<number|null>(null);
  const [goalName,setGoalName]=useState("");
  const [target,setTarget]=useState("");
  const [saved,setSaved]=useState("0");
  const [csvText,setCsvText]=useState("");
  const [query,setQuery]=useState("");
  const [paymentDates,setPaymentDates]=useState<Record<number,string>>({});
  const lock=useRef(false);
  const alive=useRef(true);
  const key="finance/snapshot?month="+month+"&currency="+currency;
  const money=(m:number)=>new Intl.NumberFormat(undefined,{style:"currency",currency}).format(m/100);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false};},[]);
  useEffect(()=>{
    const controller=new AbortController();
    setData(null);setError("");setNotice("");setEditing(null);setGoalId(null);setValue("");setNote("");setGoalName("");setTarget("");setSaved("0");setBudgetAmount("");setBillAmount("");setBillName("");setPaymentDates({});setBooked(month===today().slice(0,7)?today():month+"-01");
    api<Snapshot>(key,"GET",undefined,controller.signal).then(result=>{if(!controller.signal.aborted)setData(result);})
      .catch(e=>{if(!controller.signal.aborted){if(statusOf(e)===401)onExpired();else setError(message(e));}});
    return()=>controller.abort();
  },[key]);
  async function perform(action:()=>Promise<string|void>,refresh=true){
    if(lock.current)return;lock.current=true;setBusy(true);setError("");setNotice("");
    try{
      const result=await action();
      if(refresh){const snapshot=await api<Snapshot>(key);if(alive.current)setData(snapshot);}
      if(alive.current&&result)setNotice(result);
    }catch(e){if(alive.current){if(statusOf(e)===401)onExpired();else setError(message(e));}}
    finally{lock.current=false;if(alive.current)setBusy(false);}
  }
  function changeKind(k:Kind){setKind(k);setCategory(k==="expense"?"Groceries":"Salary");}
  function resetTransaction(){setEditing(null);setValue("");setNote("");}
  function submitTransaction(e:FormEvent){e.preventDefault();void perform(async()=>{
    const body={booked_on:booked,kind,category,amount_minor:minor(value),currency,note};
    await api(editing===null?"finance/transactions":"finance/transactions/"+editing,editing===null?"POST":"PUT",body);
    resetTransaction();return "Transaction saved.";
  });}
  function deleteRecord(resource:string,id:number,description:string){
    if(!window.confirm("Delete "+description+"?"+(resource==="bills"?" Recorded payments remain in the ledger.":"")))return;
    void perform(async()=>{await api("finance/"+resource+"/"+id,"DELETE");
      if(resource==="transactions"&&editing===id)resetTransaction();
      if(resource==="goals"&&goalId===id)resetGoal();return "Record deleted.";});
  }
  function resetGoal(){setGoalId(null);setGoalName("");setTarget("");setSaved("0");}
  function editTransaction(t:Transaction){
    setEditing(t.id);setBooked(t.booked_on);setKind(t.kind);setCategory(t.category);setValue(amount(t.amount_minor));setNote(t.note);
    document.getElementById("transaction-form")?.scrollIntoView({block:"center"});
  }
  function download(){
    void perform(async()=>{
      const response=await fetch("/api/finance/export?month="+month+"&currency="+currency,{credentials:"same-origin",cache:"no-store",signal:AbortSignal.timeout(15000)});
      if(response.status===401){onExpired();return;}
      if(!response.ok)throw new Error("Export failed.");
      const url=URL.createObjectURL(await response.blob());
      const a=document.createElement("a");a.href=url;a.download="lifeos-"+month+"-"+currency+".csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
      return "CSV exported.";
    },false);
  }
  function loadCsv(file:File|undefined){
    if(!file)return;
    if(file.size>512000){setError("CSV file exceeds 512 KB.");return;}
    file.text().then(text=>{if(alive.current)setCsvText(text);}).catch(()=>setError("Could not read CSV."));
  }
  const visible=data?.transactions.filter(t=>[t.note,t.category,t.kind,t.booked_on].join(" ").toLowerCase().includes(query.toLowerCase()))??[];
  const loaded=data!==null&&data.month===month&&data.currency===currency;
  return <section id="finance" className="finance">
    <div className="heading finance-heading"><div><h2>Personal finance</h2><p className="muted">Ledger, budgets, bills and savings · private local records</p></div>
      <div className="finance-controls"><label>Month<input aria-label="Month" type="month" min="2000-01" max="2099-12" value={month} disabled={busy} onChange={e=>{if(/^20\d\d-(0[1-9]|1[0-2])$/.test(e.target.value))setMonth(e.target.value);}}/></label><label>Currency<select aria-label="Currency" value={currency} disabled={busy} onChange={e=>setCurrency(e.target.value as Currency)}>{currencies.map(c=><option key={c}>{c}</option>)}</select></label></div>
    </div>
    {error&&<p className="error" role="alert">{error}</p>}{notice&&<p className="finance-notice" role="status">{notice}</p>}
    {!loaded?<div className="panel"><p>{error?"Could not load finance records.":"Loading finance records…"}</p><button disabled={busy} onClick={()=>void perform(async()=>{},true)}>Retry</button></div>:<>
    <div className="stats finance-stats">
      {[["Income",data.income_minor],["Expenses",data.expense_minor],["Net cash flow",data.net_minor]].map(([label,n])=><article className="panel metric" key={label}><small>{label}</small><strong className={label==="Net cash flow"&&Number(n)<0?"negative":""}>{money(Number(n))}</strong></article>)}
    </div>
    <div className="finance-grid">
      <article className="panel"><h3>Spending by category</h3>{!data.categories.length?<p className="muted">No expenses in this period.</p>:data.categories.map(c=><div key={c.category} className="bar-row"><div className="heading"><span>{c.category}</span><strong>{money(c.amount_minor)}</strong></div><progress aria-label={c.category} max={data.expense_minor||1} value={c.amount_minor}/></div>)}</article>
      <article className="panel" id="transaction-form"><h3>{editing===null?"Add transaction":"Edit transaction"}</h3>
        <form className="finance-form" onSubmit={submitTransaction}><fieldset disabled={busy}>
          <div className="finance-fields"><label>Type<select value={kind} onChange={e=>changeKind(e.target.value as Kind)}><option value="expense">Expense</option><option value="income">Income</option></select></label>
          <label>Date<input type="date" min={month+"-01"} max={month+"-"+new Date(Number(month.slice(0,4)),Number(month.slice(5)),0).getDate()} value={booked} onChange={e=>setBooked(e.target.value)} required/></label>
          <label>Category<CategorySelect value={category} onChange={setCategory} list={kind==="income"?incomeCategories:expenseCategories}/></label>
          <label>Amount ({currency})<input inputMode="decimal" placeholder="0.00" value={value} onChange={e=>setValue(e.target.value)} required maxLength={10}/></label></div>
          <label>Note<input maxLength={240} value={note} onChange={e=>setNote(e.target.value)} placeholder="Optional description"/></label>
          <div className="form-actions"><button>{editing===null?"Add transaction":"Save changes"}</button>{editing!==null&&<button type="button" className="secondary" onClick={resetTransaction}>Cancel</button>}</div>
        </fieldset></form>
      </article>
    </div>
    <article className="panel finance-ledger"><div className="heading"><h3>Transactions · {data.transactions.length}</h3><div className="finance-controls"><input aria-label="Search transaction list" placeholder="Search ledger…" value={query} onChange={e=>setQuery(e.target.value)}/><button className="secondary" disabled={busy} onClick={download}>Export CSV</button></div></div>
      {!visible.length?<p className="empty">No transactions match.</p>:<div className="finance-scroll"><table className="finance-table"><thead><tr><th>Date</th><th>Category / note</th><th>Amount</th><th>Actions</th></tr></thead><tbody>{visible.map(t=><tr key={t.id}><td>{t.booked_on}</td><td>{t.category}<small>{t.note}{t.bill_id?" · bill payment":""}</small></td><td className={t.kind==="income"?"positive":"negative"}>{t.kind==="income"?"+":"−"}{money(t.amount_minor)}</td><td><div className="form-actions">{t.bill_id===null&&<button className="secondary" disabled={busy} onClick={()=>editTransaction(t)}>Edit</button>}<button className="secondary" disabled={busy} onClick={()=>deleteRecord("transactions",t.id,"this transaction")}>Delete</button></div></td></tr>)}</tbody></table></div>}
    </article>
    <div className="finance-grid">
      <article className="panel"><h3>Monthly budgets</h3>
        {data.budgets.map(b=><div key={b.id} className="finance-item"><div className="heading"><strong>{b.category}</strong><button className="secondary" disabled={busy} onClick={()=>{setBudgetCategory(b.category);setBudgetAmount(amount(b.amount_minor));}}>Edit</button></div><div className="heading"><span className={b.spent_minor>b.amount_minor?"negative":""}>{money(b.spent_minor)} / {money(b.amount_minor)}</span><button className="secondary" disabled={busy} onClick={()=>deleteRecord("budgets",b.id,"this budget")}>Delete</button></div><progress max={b.amount_minor} value={Math.min(b.spent_minor,b.amount_minor)} aria-label={b.category+" budget"}/><small>{money(Math.abs(b.amount_minor-b.spent_minor))} {b.spent_minor>b.amount_minor?"over budget":"remaining"}</small></div>)}
        {!data.budgets.length&&<p className="muted">No budgets set for this month.</p>}
        <form className="finance-form" onSubmit={e=>{e.preventDefault();void perform(async()=>{await api("finance/budgets","PUT",{month,currency,category:budgetCategory,amount_minor:minor(budgetAmount)});setBudgetAmount("");return "Budget saved.";});}}><fieldset disabled={busy}><label>Category<CategorySelect value={budgetCategory} onChange={setBudgetCategory}/></label><label>Monthly limit<input inputMode="decimal" value={budgetAmount} onChange={e=>setBudgetAmount(e.target.value)} required/></label><button>Save budget</button></fieldset></form>
      </article>
      <article className="panel"><h3>Recurring bills</h3>
        {data.bills.map(b=><div className="finance-item" key={b.id}><div className="heading"><strong>{b.name}</strong><span className={b.paid?"positive":"muted"}>{b.paid?"Paid":money(b.amount_minor)}</span></div><small>{b.category} · due {b.due_on}</small>{!b.paid&&<label className="payment-date">Payment date<input type="date" min={month+"-01"} max={month+"-"+new Date(Number(month.slice(0,4)),Number(month.slice(5)),0).getDate()} value={paymentDates[b.id]??b.due_on} disabled={busy} onChange={e=>setPaymentDates(old=>({...old,[b.id]:e.target.value}))}/></label>}<div className="form-actions">{!b.paid&&<button disabled={busy} onClick={()=>{if(window.confirm("Record this bill as paid? This adds an expense; no payment is sent."))void perform(async()=>{await api("finance/bills/"+b.id+"/pay","POST",{month,booked_on:paymentDates[b.id]??b.due_on});return "Payment recorded.";});}}>Record paid</button>}<button className="secondary" disabled={busy} onClick={()=>deleteRecord("bills",b.id,"this recurring bill")}>Delete</button></div></div>)}
        {!data.bills.length&&<p className="muted">No recurring bills.</p>}
        <form className="finance-form" onSubmit={e=>{e.preventDefault();void perform(async()=>{await api("finance/bills","POST",{name:billName,category:billCategory,currency,amount_minor:minor(billAmount),due_day:Number(dueDay),start_month:month});setBillName("");setBillAmount("");return "Recurring bill saved.";});}}><fieldset disabled={busy}><label>Bill name<input value={billName} onChange={e=>setBillName(e.target.value)} required maxLength={100}/></label><div className="finance-fields"><label>Category<CategorySelect value={billCategory} onChange={setBillCategory}/></label><label>Amount<input inputMode="decimal" value={billAmount} onChange={e=>setBillAmount(e.target.value)} required/></label><label>Due day<input type="number" min={1} max={31} step={1} required value={dueDay} onChange={e=>setDueDay(e.target.value)}/></label></div><button>Add monthly bill</button></fieldset></form>
      </article>
      <article className="panel"><h3>Savings goals</h3><p className="muted">Manually tracked balances; not added to cash flow.</p>
        {data.goals.map(g=><div className="finance-item" key={g.id}><div className="heading"><strong>{g.name}</strong><span>{money(g.saved_minor)} / {money(g.target_minor)}</span></div><progress max={g.target_minor} value={Math.min(g.saved_minor,g.target_minor)} aria-label={g.name+" progress"}/><div className="form-actions"><button className="secondary" disabled={busy} onClick={()=>{setGoalId(g.id);setGoalName(g.name);setTarget(amount(g.target_minor));setSaved(amount(g.saved_minor));}}>Update</button><button className="secondary" disabled={busy} onClick={()=>deleteRecord("goals",g.id,"this goal")}>Delete</button></div></div>)}
        <form className="finance-form" onSubmit={e=>{e.preventDefault();void perform(async()=>{await api(goalId===null?"finance/goals":"finance/goals/"+goalId,goalId===null?"POST":"PUT",{name:goalName,currency,target_minor:minor(target),saved_minor:minor(saved,true)});resetGoal();return "Goal saved.";});}}><fieldset disabled={busy}><label>Goal name<input value={goalName} onChange={e=>setGoalName(e.target.value)} maxLength={100} required/></label><div className="finance-fields"><label>Target<input inputMode="decimal" value={target} onChange={e=>setTarget(e.target.value)} required/></label><label>Saved so far<input inputMode="decimal" value={saved} onChange={e=>setSaved(e.target.value)} required/></label></div><div className="form-actions"><button>{goalId===null?"Add goal":"Save goal"}</button>{goalId!==null&&<button type="button" className="secondary" onClick={resetGoal}>Cancel</button>}</div></fieldset></form>
      </article>
      <article className="panel"><h3>CSV import</h3><p className="muted">Import up to 500 records across supported currencies. Use the exact header shown below. Review dates, currencies and duplicate entries first.</p><code className="csv-header">date,kind,category,amount,currency,note</code>
        <form className="finance-form" onSubmit={e=>{e.preventDefault();if(!window.confirm("Import these ledger entries? An identical batch will be rejected, but overlapping batches may duplicate transactions."))return;void perform(async()=>{const r=await api<{imported:number}>("finance/import","POST",{text:csvText});setCsvText("");return "Imported "+r.imported+" transactions.";});}}><fieldset disabled={busy}><label>CSV file<input type="file" accept=".csv,text/csv" onChange={e=>loadCsv(e.target.files?.[0])}/></label><label>CSV contents<textarea value={csvText} onChange={e=>setCsvText(e.target.value)} maxLength={512000} rows={5} placeholder="Paste CSV here" required/></label><button disabled={!csvText.trim()}>Import transactions</button></fieldset></form>
      </article>
    </div></>}
  </section>;
}
export default Finance;
