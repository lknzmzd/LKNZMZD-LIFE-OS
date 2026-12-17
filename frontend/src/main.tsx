import { StrictMode, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type Module = {id:string; title:string; description:string; status:"available"|"planned"};
type Task = {id:number; title:string; priority:"Normal"|"High"; done:boolean};
type Connection = "connecting"|"online"|"offline";

function App() {
  const [modules,setModules] = useState<Module[]>([]);
  const [connection,setConnection] = useState<Connection>("connecting");
  const [attempt,setAttempt] = useState(0);
  const [tasks,setTasks] = useState<Task[]>([]);
  const [nextId,setNextId] = useState(1);
  const [title,setTitle] = useState("");
  const [priority,setPriority] = useState<Task["priority"]>("Normal");
  const [filter,setFilter] = useState("all");
  useEffect(()=>{
    const controller = new AbortController();
    const timeout = window.setTimeout(()=>controller.abort(), 8000);
    let active = true;
    setConnection("connecting");
    Promise.all(["health","modules"].map(async path=>{
      const response = await fetch("/api/"+path,{signal:controller.signal});
      if(!response.ok) throw new Error("API unavailable");
      return response.json();
    })).then(([health,registry])=>{
      if(!active) return;
      if(health.status!=="ok" || !Array.isArray(registry)) throw new Error("Invalid API response");
      setModules(registry);
      setConnection("online");
    }).catch(()=>{if(active){setConnection("offline");setModules([]);}})
      .finally(()=>window.clearTimeout(timeout));
    return ()=>{active=false;controller.abort();window.clearTimeout(timeout);};
  },[attempt]);
  const open = tasks.filter(task=>!task.done);
  const complete = tasks.length-open.length;
  const visible = tasks.filter(task=>filter==="all" || (filter==="done"?task.done:!task.done));
  function add(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value=title.trim();
    if(!value || value.length>120 || tasks.length>=100) return;
    setTasks(previous=>[...previous,{id:nextId,title:value,priority,done:false}]);
    setNextId(id=>id+1);
    setTitle("");
  }
  return <div className="shell">
    <aside><div className="brand"><div className="mark">L</div><div><strong>LKNZMZD</strong><small> LIFE OS / 01</small></div></div>
      <p className="section-label">WORKSPACE</p>
      <nav aria-label="Workspace"><a href="#overview">Overview</a><a href="#planner">Life planner</a><a href="#modules">Modules</a></nav>
      <div className="side-note"><span className={"dot "+connection}/>{connection==="online"?"API connected":connection==="offline"?"API offline":"Connecting"}<small>Local preview · v0.1.0</small></div>
    </aside>
    <main>
      <header id="overview"><div><p className="eyebrow">PERSONAL OPERATIONS / OVERVIEW</p><h1>Command your day.</h1><p className="muted">{new Intl.DateTimeFormat(undefined,{dateStyle:"full"}).format(new Date())}</p></div><span className="pill">LOCAL PREVIEW</span></header>
      <div className="notice" role="status">Temporary workspace. Tasks are discarded on reload. Do not enter sensitive personal information.</div>
      <section className="stats" aria-label="Workspace metrics">
        {[["Open tasks",open.length],["Completed",complete],["High priority",open.filter(t=>t.priority==="High").length],["Available modules",connection==="online"?modules.filter(m=>m.status==="available").length:"—"]].map(([label,value])=><article className="panel metric" key={label}><small>{label}</small><strong>{value}</strong></article>)}
      </section>
      <section className="panel planner" id="planner">
        <div className="heading"><div><p className="eyebrow">01 / EXECUTION</p><h2>Life planner</h2></div><span className="muted">{tasks.length}/100 tasks</span></div>
        <form onSubmit={add}><input aria-label="Task title" placeholder="Add a temporary task…" maxLength={120} required value={title} onChange={e=>setTitle(e.target.value)}/><select aria-label="Priority" value={priority} onChange={e=>setPriority(e.target.value==="High"?"High":"Normal")}><option>Normal</option><option>High</option></select><button disabled={!title.trim()||tasks.length>=100}>Add task</button></form>
        <div className="filters" aria-label="Filter tasks">{["all","open","done"].map(item=><button type="button" className={filter===item?"selected":"secondary"} aria-pressed={filter===item} onClick={()=>setFilter(item)} key={item}>{item}</button>)}</div>
        {!visible.length?<p className="empty">No tasks in this view. Add a task to get started.</p>:<ul className="tasks">{visible.map(task=><li key={task.id}><label><input type="checkbox" checked={task.done} onChange={()=>setTasks(previous=>previous.map(t=>t.id===task.id?{...t,done:!t.done}:t))}/><span className={task.done?"done":""}>{task.title}</span></label><span className="muted">{task.priority}</span><button className="secondary" aria-label={"Delete "+task.title} onClick={()=>setTasks(previous=>previous.filter(t=>t.id!==task.id))}>Delete</button></li>)}</ul>}
      </section>
      <section id="modules"><div className="heading"><div><p className="eyebrow">02 / SYSTEMS</p><h2>Module directory</h2></div><button className="secondary" disabled={connection==="connecting"} onClick={()=>setAttempt(a=>a+1)}>Refresh API</button></div>
        {connection!=="online"?<div className="panel empty" role="status">{connection==="offline"?"Module registry unavailable. Start the API and refresh.":"Loading module registry…"}</div>:<div className="modules">{modules.map((module,index)=><article className="panel module" key={module.id}><div className="heading"><small>0{index+1}</small><span className={"pill "+module.status}>{module.status}</span></div><h3>{module.title}</h3><p className="muted">{module.description}</p>{module.id==="tasks"&&<a href="#planner">Open workspace</a>}</article>)}</div>}
      </section>
      <footer> LKNZMZD LIFE OS · Foundation build · No external integrations enabled</footer>
    </main>
  </div>;
}
createRoot(document.getElementById("root")!).render(<StrictMode><App/></StrictMode>);
