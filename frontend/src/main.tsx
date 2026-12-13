import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Activity, Bitcoin, ArrowDownRight, ArrowUpRight, BarChart3, Check, ChevronRight, CircleHelp, Command, Database, Globe2, Layers3, LockKeyhole, Power, Radio, Settings2, ShieldCheck, TerminalSquare, Wallet, X} from 'lucide-react';
import { Intelligence } from './intelligence';
import {ReferenceAudit,DecisionArchive} from './audit';
import { Research } from './research';
import {hourHistory, number, rangeHistory, rowsFor, type ChartMark, type MarketMark, type Row, type State} from './model';
import {Markets, ScoreHistory, Signals, cursorKey, cursorPointer, timeCursor, timeX, useSignalOverview, type Cursor} from './signals';
import './style.css';

const pages=['Overview','Markets','Positions','Orders','Analytics','System','Settings','Intelligence'];
const icons=[Layers3,Globe2,Wallet,Activity,BarChart3,TerminalSquare,Settings2,Layers3];
async function send(path:string,body:unknown){
  const r=await fetch('/api/paper/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-BTC-OS':'paper-terminal'},body:JSON.stringify(body)});
  const result=await r.json();if(!r.ok)throw new Error(result.detail||'Request failed');return result;
}
function Chart({history,metric='price',cursor}:{history:ChartMark[];metric?:'price'|'equity';cursor?:Cursor}){
  if(history.length<2)return <div className="chart-empty"><Activity size={32}/><span>Waiting for price history</span><small>Only observed ticks are plotted. No synthetic history.</small></div>;
  const values=history.map(x=>Number(x[metric]));const min=Math.min(...values),max=Math.max(...values),span=max-min||1;
  const segments: {x:number;y:number}[][] = [];
  values.forEach((v,i)=>{
    const time=Date.parse(history[i].timestamp);
    if(!i || (cursor && time-Date.parse(history[i-1].timestamp)>90_000)) segments.push([]);
    segments.at(-1)!.push({x:cursor ? timeX(time,cursor.range) : i/(values.length-1)*1000,y:220-(v-min)/span*185});
  });
  return <div className="chart"><div className="axis">{[max,max-span/3,max-2*span/3,min].map((v,i)=><span key={i}>{number(v)}</span>)}</div><svg viewBox="0 0 1000 245" preserveAspectRatio="none" role="img" aria-label={metric==='price'?'Observed BTC price history':'Observed PAPER equity history'}
    tabIndex={cursor ? 0 : undefined}
    onPointerMove={cursor ? event=>cursorPointer(event,cursor) : undefined}
    onPointerLeave={cursor ? ()=>cursor.setTime(null) : undefined}
    onKeyDown={cursor ? event=>cursorKey(event,cursor) : undefined}
    onBlur={cursor ? ()=>cursor.setTime(null) : undefined}><defs><linearGradient id={'fill-'+metric} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#54dfb5" stopOpacity="0.18"/><stop offset="100%" stopColor="#54dfb5" stopOpacity="0"/></linearGradient></defs>{[35,97,158,220].map(y=><line key={y} x1="0" x2="1000" y1={y} y2={y} stroke="#1b2933" strokeDasharray="3 5"/>)}{segments.map(points=>{
      const xy=points.map(point=>`${point.x},${point.y}`).join(' ');
      return <g key={points[0].x}>{points.length===1 ? <circle cx={points[0].x} cy={points[0].y} r={2} fill="#54dfb5"/> : <><polygon points={`${points[0].x},245 ${xy} ${points.at(-1)!.x},245`} fill={`url(#fill-${metric})`}/><polyline points={xy} fill="none" stroke="#54dfb5" strokeWidth="2" vectorEffect="non-scaling-stroke"/></>}</g>;
    })}{timeCursor(cursor)}</svg><div className="chart-times"><span>{new Date(cursor?.range.start ?? history[0].timestamp).toLocaleTimeString()}</span><span>{new Date(cursor?.range.end ?? history.at(-1)!.timestamp).toLocaleTimeString()}</span></div></div>;
}

function useMarketHour(enabled:boolean, instrument?:string) {
  const [history,setHistory]=useState<{instrument:string; points:MarketMark[]} | null>(null);
  useEffect(()=>{
    if(!enabled || !instrument) return;
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const fetchHour = async()=>{
      try {
        const reply=await fetch('/api/market/hour',{signal:abort.signal,cache:'no-store'});
        if(!reply.ok) return;
        const result=await reply.json();
        if(!abort.signal.aborted && result.status==='ready') setHistory(result);
      } catch {
        // The socket's observed ticks remain visible during a history fetch outage.
      } finally {
        if(!abort.signal.aborted) timer=setTimeout(fetchHour,30_000);
      }
    };
    void fetchHour();
    return ()=>{abort.abort();clearTimeout(timer);};
  },[enabled,instrument]);
  return enabled && history?.instrument===instrument ? history?.points : undefined;
}
function Table({rows,filter=''}:{rows:Row[];filter?:string}){
  const data=rows.filter(x=>JSON.stringify(x).toLowerCase().includes(filter.toLowerCase())).slice().reverse();
  if(!data.length)return <div className="empty"><Layers3 size={26}/><p>No records to show</p><small>Activity appears here after a PAPER decision or execution.</small></div>;
  const keys=Object.keys(data[0]).filter(k=>!['environment_id','decision_id','id'].includes(k)).slice(0,8);
  return <div className="table-scroll"><table aria-label="PAPER records"><thead><tr>{keys.map(k=><th scope="col" key={k}>{k.replaceAll('_',' ')}</th>)}</tr></thead><tbody>{data.map((row,i)=><tr key={i}>{keys.map(k=><td key={k}>{typeof row[k]==='boolean'?(row[k]?'Yes':'No'):String(row[k]??'—')}</td>)}</tr>)}</tbody></table></div>;
}
function App(){
  const [state,setState]=useState<State|null>(null),[connection,setConnection]=useState('Connecting'),[page,setPage]=useState('Overview'),[range,setRange]=useState('15M'),[filter,setFilter]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[target,setTarget]=useState('0.25'),[stop,setStop]=useState('0.01');
  useEffect(()=>{let ws:WebSocket;let timer:ReturnType<typeof setTimeout>;let stopped=false;
    const connect=()=>{ws=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws`);ws.onopen=()=>setConnection('Connected');ws.onmessage=e=>{try{setState(JSON.parse(e.data))}catch{setError('Invalid server response')}};ws.onerror=()=>ws.close();ws.onclose=()=>{setConnection('Disconnected');if(!stopped)timer=setTimeout(connect,2000)}};connect();return()=>{stopped=true;clearTimeout(timer);ws?.close()};},[]);
  const act=async(path:string,body:unknown)=>{setBusy(true);setError('');try{await send(path,body)}catch(e){setError(e instanceof Error?e.message:'Request failed')}finally{setBusy(false)}};
  const healthy=connection==='Connected'&&state&&!state.risk_flags.some(x=>x!=='KILL_SWITCH');
  const multi=state?.reference?.strategy==="multifactor";
  const fixture=state?.quote?.source==='SYNTHETIC_FIXTURE';
  const ticks=rangeHistory(state?.history||[],range);
  const storedHour=useMarketHour(page==='Overview' && range==='1H',state?.instrument?.inst_id);
  const history=storedHour?.length ? hourHistory(storedHour,ticks) : ticks;
  const [cursorTime,setCursorTime]=useState<number|null>(null);
  const {snapshot,offline}=useSignalOverview(page==='Overview'||page==='Markets',state?.instrument?.inst_id);
  const end=Date.parse(history.at(-1)?.timestamp??'');
  const duration=(range==='5M'?300:range==='15M'?900:3600)*1000;
  const cursor=page==='Overview'&&Number.isFinite(end) ? {time:cursorTime,setTime:setCursorTime,range:{start:end-duration,end}} : undefined;

  return <div className="shell"><aside><a className="brand" href="#" aria-label="BTC Quant OS home" onClick={()=>setPage('Overview')}><span className="brand-icon"><Bitcoin size={23}/></span><span>BTC<span className="muted">QUANT</span><small>OPERATING SYSTEM</small></span></a><div className="workspace">WORKSPACE <span>01</span></div><nav aria-label="Main navigation">{pages.map((p,i)=>{const Icon=icons[i];return <button key={p} onClick={()=>{setPage(p);setFilter('');setCursorTime(null)}} className={page===p?'active':''}><Icon size={17}/>{p}{p==='Overview'&&<span className="nav-dot"/>}</button>})}</nav><div className="sidebar-bottom"><div className="local"><span className="dot"/> LOCAL INSTANCE<small>127.0.0.1 · Windows target</small></div><div className="profile"><span>MC</span><div>Matteo Cunsolo<small>Research workspace</small></div><Command size={15}/></div></div></aside><main><header><div className="breadcrumb">Workspace <ChevronRight size={13}/><strong>{page}</strong></div><div className="header-status"><span className="pill paper">INTERNAL PAPER</span><span className="live"><LockKeyhole size={12}/> LIVE DISABLED</span><span className={healthy?'green':'amber'}><Radio size={13}/> {connection}</span></div></header><div className="content"><div className="page-title"><div><div className="eyebrow">RESEARCH & EXECUTION TERMINAL</div><h1>{page==='Overview'?'Market overview':page}</h1><p>One market. Explicit risk. Every decision traceable.</p></div><span className="session"><span className="dot"/>{state?`Session ${Math.floor(state.system.uptime_seconds/60)}m`:'Starting session'}</span></div>
    {error&&<div className="error" role="alert"><span>{error}</span><button aria-label="Dismiss error" onClick={()=>setError('')}><X size={15}/></button></div>}
    {connection!=='Connected'&&<div className="notice">Terminal disconnected. Values may be stale; controls are unavailable until reconnection.</div>}
    {state&&!state.system.reconciled&&<div className="error" role="alert">Ledger is unavailable or requires reconciliation. Account KPIs are unknown; restart after resolving the database error.</div>}
    {fixture&&<div className="notice">SYNTHETIC FIXTURE · Offline simulation. Prices and fills are generated; this is not a market performance report.</div>}
    {!state?<div className="loading"><Activity/> Connecting to the local PAPER engine…<small>Launch START_PAPER.bat if the server is not running.</small></div>:<>
    {['Overview','Analytics'].includes(page)&&<><div className="stats"><article><span>BTC / {state.instrument?.settle_ccy||'—'} <Globe2 size={15}/></span><h2>{number(state.quote?.last)}</h2><small>{state.instrument?.inst_id||'Discovery pending'}</small></article><article><span>PAPER EQUITY <Wallet size={15}/></span><h2>{number(state.equity)}<em>{state.instrument?.settle_ccy||'USD'}</em></h2><small className={Number(state.unrealized_pnl)>=0?'green':'red'}>{Number(state.unrealized_pnl)>=0?<ArrowUpRight size={13}/>:<ArrowDownRight size={13}/>} {number(state.unrealized_pnl)} unrealized PnL</small></article><article><span>GROSS EXPOSURE <BarChart3 size={15}/></span><h2>{number(state.leverage)}<em>×</em></h2><small>{number(state.notional)} notional · {state.assumptions.max_leverage}× configured cap</small></article><article><span>RISK STATUS <ShieldCheck size={15}/></span><h2 className={state.risk_flags.length?'amber':'green'}>{state.risk_flags.length?'GUARDED':'READY'}</h2><small>{state.risk_flags.join(' · ')||'All PAPER gates clear'}</small></article></div><div className="market-grid"><section className="panel price-panel"><div className="panel-heading"><div><span className="bitcoin"><Bitcoin size={18}/></span><strong>{page==='Analytics'?'PAPER equity':'Bitcoin'}</strong><span className="tag">{page==='Analytics'?'SIMULATED':'BTC'}</span></div><div className="ranges" aria-label="Chart time range">{['5M','15M','1H'].map(r=><button className={range===r?'selected':''} key={r} onClick={()=>{setRange(r);setCursorTime(null)}}>{r}</button>)}</div></div><div className="chart-label"><strong>{number(page==='Analytics'?state.equity:state.quote?.last)}</strong><span>{storedHour?.length ? 'OBSERVED MARKET HISTORY' : 'OBSERVED SESSION HISTORY'}</span></div><Chart history={history} metric={page==='Analytics'?'equity':'price'} cursor={cursor}/>{cursor&&<ScoreHistory history={snapshot?.history??[]} cursor={cursor}/>}<div className="chart-footer"><span><span className="dot"/>{fixture?'Fixture feed':'OKX · EEA public feed'}</span><span>{storedHour?.length ? 'Stored minute marks + live ticks' : 'Tick chart'} · {history.length} observations</span></div></section><section className="panel risk-panel"><div className="panel-heading"><strong>Execution controls</strong><ShieldCheck size={17}/></div><div className="risk-item"><span>Kill switch</span><strong className={state.account.kill_switch?'amber':'green'}>{state.account.kill_switch?'ENGAGED':'RELEASED'}</strong></div><button className={state.account.kill_switch?'primary':'danger'} disabled={busy||connection!=='Connected'} onClick={()=>act('controls',{kill_switch:!state.account.kill_switch})}><Power size={15}/>{state.account.kill_switch?'Unlock PAPER execution':'Engage kill switch'}</button><small className="helper">Blocks entries and cancels open entry orders. Protective reductions remain active.</small><div className="risk-divider"/><label className="toggle"><span>{multi?"Multifactor strategy":"Reference strategy"}<small>Experimental · default OFF</small></span><input type="checkbox" aria-label={multi?"Enable multifactor strategy":"Enable reference strategy"} disabled={busy||connection!=='Connected'} checked={state.account.strategy_enabled} onChange={e=>act('controls',{strategy_enabled:e.target.checked})}/></label><div className="manual"><small className="helper">Manual order only</small><label>Target exposure (×)<input aria-label="Target exposure" type="number" min="-5" max="5" step="0.05" value={target} onChange={e=>setTarget(e.target.value)}/></label><label>Stop distance (fraction)<input aria-label="Stop distance" type="number" min="0.001" max="0.25" step="0.001" value={stop} onChange={e=>setStop(e.target.value)}/></label><button disabled={busy||connection!=='Connected'} onClick={()=>act('target',{client_id:crypto.randomUUID().replaceAll('-',''),target:Number(target),stop_fraction:Number(stop)})}>Submit PAPER target <ChevronRight size={14}/></button><button disabled={busy||connection!=='Connected'} onClick={()=>act('target',{client_id:crypto.randomUUID().replaceAll('-',''),target:0})}>Flatten PAPER position</button></div></section></div></>}
    {page==='Overview'&&<ReferenceAudit state={state}/>}
    {page==='Overview'&&<div className="lower-grid"><section className="panel"><div className="panel-heading"><strong>Decision timeline</strong><span className="tag">PAPER AUDIT</span></div>{state.decisions.length?<div className="timeline">{state.decisions.slice(-4).reverse().map(d=><div key={String(d.decision_id)}><span className="timeline-icon"><Check size={12}/></span><div><strong>{String(d.action)}</strong><p>{String(d.reason)}</p></div><time>{new Date(String(d.timestamp)).toLocaleTimeString()}</time></div>)}</div>:<div className="empty">No decisions recorded yet</div>}</section><section className="panel"><div className="panel-heading"><strong>System pulse</strong><span className="green"><Activity size={15}/></span></div><div className="pulse"><div><span><Database size={14}/> PostgreSQL</span><b className={state.system.database?'green':'red'}>{state.system.database?'Connected':'Unavailable'}</b></div><div><span><Radio size={14}/> Quote freshness</span><b>{state.feed_age_seconds===null?'No quote':`${number(state.feed_age_seconds,1)}s`}</b></div><div><span><ShieldCheck size={14}/> Reconciliation</span><b>{state.system.reconciled?'Complete':'Required'}</b></div><div><span><LockKeyhole size={14}/> Live adapter</span><b className="muted">Disabled by design</b></div></div></section></div>}
    {['Positions','Orders','Analytics'].includes(page)&&<section className="panel"><div className="panel-heading"><strong>{page==='Analytics'?'Execution ledger · latest 100 fills':page}</strong><input aria-label="Filter records" className="filter" placeholder="Filter records…" value={filter} onChange={e=>setFilter(e.target.value)}/></div><Table rows={rowsFor(state,page)} filter={filter}/></section>}
    {page==='Markets'&&<Markets state={state} snapshot={snapshot} offline={offline}/>}
    {page==='Overview'&&<Signals snapshot={snapshot} offline={offline} active={multi && state.account.strategy_enabled && !state.account.kill_switch}/>}
    {page==='Intelligence'&&<Intelligence/>}
    {page==='Analytics'&&<Research/>}
    {page==='System'&&<><section className="panel"><div className="panel-heading"><strong>Runtime diagnostics</strong><span className="tag">REDACTED</span></div><p className="system-message">{state.system.feed_message}</p><div className="details">{Object.entries(state.system.feed).map(([k,v])=><div key={k}><span>{k.replaceAll('_',' ')}</span><code>{String(v??'Unavailable')}</code></div>)}</div></section><section className="panel"><div className="panel-heading"><strong>Decision / event log</strong><input aria-label="Filter logs" placeholder="Filter logs…" value={filter} onChange={e=>setFilter(e.target.value)}/></div><DecisionArchive filter={filter}/></section></>}
    {page==='Settings'&&<section className="panel"><div className="panel-heading"><strong>Runtime assumptions</strong><Settings2 size={17}/></div><p className="system-message">Risk and execution parameters are configured locally in .env. Restart to apply. No account credentials are required for PAPER.</p><div className="details">{Object.entries(state.assumptions).map(([k,v])=><div key={k}><span>{k.replaceAll('_',' ')}</span><code>{v}</code></div>)}</div><div className="notice inset"><CircleHelp size={16}/> Fees are configured assumptions, not verified account rates. Queue position, liquidation, exchange outages and intratick stop execution are not fully modeled.</div></section>}
    <div className="context"><span><ShieldCheck size={14}/>{state.reason}</span><span>Engine v{state.system.version}</span></div></>}
    <footer><span>BTC QUANT OS <span className="muted">/</span> LOCAL RESEARCH WORKSPACE</span><span>Internal simulation · No real orders</span></footer></div></main></div>;
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
