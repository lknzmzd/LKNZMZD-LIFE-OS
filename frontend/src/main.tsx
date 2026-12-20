import { StrictMode, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import Finance from "./Finance";

type Module = {id:string; title:string; description:string; status:"available"|"planned"};
type Task = {id:number; title:string; priority:"Normal"|"High"; done:boolean};
type Person = {email:string};
type Snapshot = {person:Person; tasks:Task[]; modules:Module[]};
class ApiError extends Error {
  constructor(public status:number, message:string) { super(message); }
}
async function api<T>(path:string, method="GET", body?:unknown, signal?:AbortSignal):Promise<T> {
  const response = await fetch("/api/"+path, {
    method, signal:signal??AbortSignal.timeout(15000), credentials:"same-origin", cache:"no-store",
    headers:{"X-LifeOS-Request":"1", ...(body===undefined?{}:{"Content-Type":"application/json"})},
    body:body===undefined?undefined:JSON.stringify(body)
  });
  if(!response.ok) {
    const data=await response.json().catch(()=>({}));
    throw new ApiError(response.status, typeof data.detail==="string"?data.detail:"Request failed. Check the API connection.");
  }
  if(response.status===204) return undefined as T;
  return response.json();
}
async function snapshot(signal?:AbortSignal):Promise<Snapshot> {
  const person=await api<Person>("session","GET",undefined,signal);
  const [tasks,modules]=await Promise.all([
    api<Task[]>("tasks","GET",undefined,signal),api<Module[]>("modules","GET",undefined,signal)
  ]);
  return {person,tasks,modules};
}
function errorText(error:unknown) {
  return error instanceof ApiError?error.message:"Unable to reach LIFE OS. Check that the local services are running.";
}
function App() {
  const [data,setData] = useState<Snapshot|null>(null);
  const [loading,setLoading] = useState(true);
  const [email,setEmail] = useState("");
  const [password,setPassword] = useState("");
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const [title,setTitle] = useState("");
  const [priority,setPriority] = useState<Task["priority"]>("Normal");
  const [filter,setFilter] = useState("all");
  const locked = useRef(false);
  function clearPrivate() { setData(null); setTitle(""); setPriority("Normal"); setFilter("all"); setPassword(""); }
  useEffect(()=>{
    const controller=new AbortController();
    const timeout=window.setTimeout(()=>controller.abort(),10000);
    let active=true;
    snapshot(controller.signal).then(result=>{if(active)setData(result);})
      .catch(e=>{if(active && (!(e instanceof ApiError)||e.status!==401))setError(errorText(e));})
      .finally(()=>{window.clearTimeout(timeout);if(active)setLoading(false);});
    return ()=>{active=false;controller.abort();window.clearTimeout(timeout);};
  },[]);
  const signedIn=Boolean(data);
  useEffect(()=>{
    if(!signedIn)return;
    const controller=new AbortController();
    const verify=()=>{
      if(document.visibilityState!=="visible"||locked.current)return;
      api<Person>("session","GET",undefined,controller.signal).catch(e=>{
        if(!controller.signal.aborted && !locked.current && e instanceof ApiError && e.status===401){
          clearPrivate();setError("Session expired. Sign in again.");
        }
      });
    };
    document.addEventListener("visibilitychange",verify);
    const timer=window.setInterval(verify,30000);
    return ()=>{controller.abort();document.removeEventListener("visibilitychange",verify);window.clearInterval(timer);};
  },[signedIn]);
  async function perform(action:()=>Promise<void>, signin=false) {
    if(locked.current)return;
    locked.current=true;setBusy(true);setError("");
    try{await action();}
    catch(e){
      if(!signin && e instanceof ApiError && e.status===401) {
        clearPrivate();setError("Session expired. Sign in again.");
      } else setError(errorText(e));
    }finally{locked.current=false;setBusy(false);}
  }
  async function login(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const credentials={email:email.trim(),password};
    setPassword("");
    await perform(async()=>{
      await api<Person>("login","POST",credentials);
      setData(await snapshot());setEmail("");
    },true);
  }
  function logout() {
    void perform(async()=>{await api<void>("logout","POST");clearPrivate();});
  }
  function add(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value=title.trim();
    if(!data||!value||value.length>120||data.tasks.length>=100)return;
    void perform(async()=>{
      const task=await api<Task>("tasks","POST",{title:value,priority});
      setData(old=>old?{...old,tasks:[...old.tasks,task]}:old);setTitle("");
    });
  }
  function toggle(task:Task) {
    void perform(async()=>{
      const updated=await api<Task>("tasks/"+task.id,"PATCH",{done:!task.done});
      setData(old=>old?{...old,tasks:old.tasks.map(t=>t.id===updated.id?updated:t)}:old);
    });
  }
  function remove(task:Task) {
    void perform(async()=>{
      await api<void>("tasks/"+task.id,"DELETE");
      setData(old=>old?{...old,tasks:old.tasks.filter(t=>t.id!==task.id)}:old);
    });
  }
  if(loading || !data)return <div className="auth-shell"><section className="panel auth-panel">
    <div className="brand"><div className="mark">L</div><div><strong>LKNZMZD</strong><small>LIFE OS / v0.3.0</small></div></div>
    <h1>{loading?"Checking session…":"Owner sign in"}</h1>
    {!loading&&<><p className="muted">Use the owner account created on this machine.</p>
    <form className="auth-form" onSubmit={login}>
      <label>Email<input type="email" autoComplete="username" required maxLength={254} value={email} onChange={e=>setEmail(e.target.value)} disabled={busy}/></label>
      <label>Password<input type="password" autoComplete="current-password" required maxLength={128} value={password} onChange={e=>setPassword(e.target.value)} disabled={busy}/></label>
      <button disabled={busy}>{busy?"Signing in…":"Sign in"}</button>
    </form>
    {error&&<p className="error" role="alert">{error}</p>}
    <p className="muted auth-hint">First setup? Run the create-owner command in the repository README. No public registration is available.</p></>}
  </section></div>;
  const {person,tasks,modules}=data;
  const open=tasks.filter(t=>!t.done);
  const visible=tasks.filter(t=>filter==="all"||(filter==="done"?t.done:!t.done));
  return <div className="shell">
    <aside><div className="brand"><div className="mark">L</div><div><strong>LKNZMZD</strong><small>LIFE OS / 03</small></div></div>
      <nav aria-label="Workspace"><a href="#overview">Overview</a><a href="#planner">Life planner</a><a href="#finance">Finance</a><a href="#modules">Modules</a></nav>
      <div className="side-note"><span className="dot online"/>Owner session<small className="owner-email">{person.email}</small><button className="secondary signout" disabled={busy} onClick={logout}>Sign out</button></div>
    </aside>
    <main>
      <header id="overview"><div><p className="eyebrow">PERSONAL OPERATIONS</p><h1>Overview</h1><p className="muted">{new Intl.DateTimeFormat(undefined,{dateStyle:"full"}).format(new Date())}</p></div><span className="pill">LOCAL OWNER MODE</span></header>
      <div className="notice" role="status">Tasks and finance records are saved in PostgreSQL. Local-only development release; do not expose to the internet.</div>
      {error&&<p className="error" role="alert">{error}</p>}
      <section className="stats" aria-label="Workspace metrics">
        {[["Open tasks",open.length],["Completed",tasks.length-open.length],["High priority",open.filter(t=>t.priority==="High").length],["Available modules",modules.filter(m=>m.status==="available").length]].map(([label,value])=><article className="panel metric" key={label}><small>{label}</small><strong>{value}</strong></article>)}
      </section>
      <section className="panel planner" id="planner">
        <div className="heading"><h2>Life planner</h2><span className="muted">{tasks.length}/100 tasks</span></div>
        <form onSubmit={add}><input aria-label="Task title" placeholder="Add a task…" maxLength={120} required value={title} onChange={e=>setTitle(e.target.value)} disabled={busy}/><select aria-label="Priority" value={priority} onChange={e=>setPriority(e.target.value==="High"?"High":"Normal")} disabled={busy}><option>Normal</option><option>High</option></select><button disabled={busy||!title.trim()||tasks.length>=100}>Add task</button></form>
        <div className="filters" aria-label="Filter tasks">{["all","open","done"].map(item=><button type="button" className={filter===item?"selected":"secondary"} aria-pressed={filter===item} onClick={()=>setFilter(item)} key={item}>{item}</button>)}</div>
        {!visible.length?<p className="empty">No tasks in this view.</p>:<ul className="tasks">{visible.map(task=><li key={task.id}><label><input type="checkbox" checked={task.done} disabled={busy} onChange={()=>toggle(task)}/><span className={task.done?"done":""}>{task.title}</span></label><span className="muted">{task.priority}</span><button className="secondary" disabled={busy} aria-label={"Delete "+task.title} onClick={()=>remove(task)}>Delete</button></li>)}</ul>}
      </section>
      <Finance api={api} onExpired={()=>{clearPrivate();setError("Session expired. Sign in again.");}}/>
      <section id="modules"><div className="heading"><h2>Module directory</h2><button className="secondary" disabled={busy} onClick={()=>void perform(async()=>setData(await snapshot()))}>Refresh workspace</button></div>
        <div className="modules">{modules.map(module=><article className="panel module" key={module.id}><div className="heading"><span className={"pill "+module.status}>{module.status}</span></div><h3>{module.title}</h3><p className="muted">{module.description}</p>{module.id==="tasks"&&<a href="#planner">Open workspace</a>}{module.id==="finance"&&<a href="#finance">Open finance</a>}</article>)}</div>
      </section>
      <footer>LKNZMZD LIFE OS · v0.3.0 · No external integrations enabled</footer>
    </main>
  </div>;
}
createRoot(document.getElementById("root")!).render(<StrictMode><App/></StrictMode>);

