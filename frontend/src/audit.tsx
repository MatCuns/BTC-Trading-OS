import {useEffect,useState} from 'react';
import {number,type Row,type State} from './model';

const readable=(v:unknown)=>String(v ?? '—').replaceAll('_',' ');
const local=(v:unknown)=>v ? new Date(String(v)).toLocaleString() : '—';

export function ReferenceAudit({state}:{state:State}) {
    const row=state.reference?.last ?? {};
    const multi=state.reference?.strategy==='multifactor';
    const cells=[
        ['Last evaluation', local(row.at)],
        ['Decision',readable(row.action)],
        ['Reason',readable(row.signal)],
        ['Samples',number(row.samples ?? 0,0)+'/60'],
        ['Trend · 10 vs 60',number(row.trend_bp)+' bp'],
        ['Volatility · RMS',number(row.volatility_bp)+' bp'],
        ['Required |trend|',number(row.threshold_bp)+' bp'],
        ['Volatility ceiling',number(row.volatility_limit_bp)+' bp'],
        ...(multi ? [
            ['Factor check',readable(row.factor_reason)],
            ['Aligned factors',Array.isArray(row.aligned)?row.aligned.map(readable).join(' · ') || '—':'—'],
            ['Score time',local(row.score_at)],
            ['Coverage / minimum',number(row.coverage,3)+' / '+number(row.min_coverage,3)],
            ['Adjusted net',number(row.adjusted_net,4)],
            ['Multifactor target',readable(row.candidate)+'×'],
        ] : []),
        ['Reference target',readable(row.raw_target)+'×'],
        ['After filter',readable(row.target)+'×'],
        ['Contracts before',readable(row.current_contracts)],
        ['Target contracts',readable(row.desired_contracts)],
    ];
    return <section className="panel">
        <div className="panel-heading"><strong>{multi?'Multifactor strategy':'Reference strategy'} · PAPER</strong><span className="tag">{readable(state.reference?.gate)}</span></div>
        {state.last_fault && <p role="alert" className="notice inset">{Object.values(state.last_fault).filter(Boolean).map(readable).join(' · ')}</p>}
        {row.at ? <><div className="audit-cells">{cells.map(([k,v])=><div key={k}><span>{k}</span><strong>{v}</strong></div>)}</div>
            <p className="system-message">{readable(row.reason)} · {multi ? 'Two aligned factors including a market input · minimum signed net 0.02' : row.filter_enabled ? 'Entry cap enabled' : 'Intelligence in observation'}</p></>
            : <p className="system-message">Waiting for an enabled, unlocked strategy and fresh market data.</p>}
    </section>;
}

type Comparison = {
    samples:number;different:number;segments:number;intervals:number;
    raw_target:Row;candidate:Row;reasons:Record<string,number>;
};

function ComparisonPanel({pair}:{pair:Comparison}){
    return <section aria-label="PAPER paired targets">
        <h3>Reference vs multifactor · target estimates</h3>
        <div className="audit-cells">{[
            ['Decisions', number(pair.samples,0)],
            ['Targets differed',number(pair.different,0)],
            ['Paired intervals',number(pair.intervals,0)],
            ['Reference net', number(pair.raw_target.net_bp)+' bp'],
            ['Multifactor net',number(pair.candidate.net_bp)+' bp'],
            ['Continuous segments',number(pair.segments,0)]
        ].map(([label,value])=><div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
        <p className="system-message">{Object.entries(pair.reasons).map(([k,v])=>readable(k)+' '+v).join(' · ')}</p>
        <p className="system-message">Same window including HOLD. Estimates include fees, spread and slippage. Actual PAPER fills, stops and funding are shown separately in Analytics.</p>
    </section>;
}

export function DecisionArchive({filter}:{filter:string}) {
    const [hours,setHours]=useState(24);
    const [changes,setChanges]=useState(true);
    const [until,setUntil]=useState('');
    const [data,setData]=useState<{rows:Row[];truncated:boolean;comparison?:Comparison}|null>(null);
    const [error,setError]=useState(false);
    useEffect(()=>{
        const abort=new AbortController();
        setData(null);
        const load=async()=>{
            try {
                const args=new URLSearchParams({hours:String(hours),changes_only:String(changes)});
                if(until) args.set('until',new Date(until).toISOString());
                const response=await fetch('/api/paper/decisions?'+args,{signal:abort.signal});
                if(!response.ok) throw Error();
                const body=await response.json();
                if(!abort.signal.aborted){setData(body);setError(false);}
            } catch {if(!abort.signal.aborted) setError(true);}
        };
        void load();
        const timer=setInterval(load,60000);
        return ()=>{abort.abort();clearInterval(timer);};
    },[hours,changes,until]);
    const rows=data?.rows.filter(d=>JSON.stringify(d).toLowerCase().includes(filter.toLowerCase())) ?? [];
    return <>
        <div className="audit-tools">{[1,6,24,72].map(h=><button key={h} aria-pressed={hours===h} onClick={()=>setHours(h)}>{h}h</button>)}
        <label><input type="checkbox" checked={changes} onChange={e=>setChanges(e.target.checked)}/> Hide HOLD</label>
        <label>Until (local) <input type="datetime-local" value={until} onChange={e=>setUntil(e.target.value)}/></label>
        <button onClick={()=>setUntil('')}>Now</button></div>
        <p className="system-message">{error?'History unavailable':!data?'Loading history…':data.truncated?'Limited history · select an earlier end or shorter window':rows.length+' records'} · Trend / threshold / volatility in bp</p>
        {!error && data?.comparison && data.comparison.samples>0 && <ComparisonPanel pair={data.comparison}/>}
        {!error && <div className="table-scroll"><table aria-label="Decision history"><thead><tr>{['Time','Action','Origin','Reason','Signal','Factor check','Adjusted net','Trend','Threshold','Volatility','Raw → filtered','Contracts','Client ID'].map(h=><th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map(d=>{
            const a=(d.reference ?? d.inferred_reference ?? {}) as Row;
            return <tr key={String(d.decision_id)}><td>{local(d.timestamp)}</td><td>{readable(d.action)}</td>
            <td>{d.inferred_reference?'Inferred · legacy':readable(d.origin)}</td><td>{readable(d.reason)}</td>
            <td>{readable(a.signal)}</td><td>{readable(a.factor_reason)}</td><td>{number(a.adjusted_net,4)}</td><td>{number(a.trend_bp)}</td><td>{number(a.threshold_bp)}</td><td>{number(a.volatility_bp)}</td>
            <td>{readable(a.raw_target)} → {readable(a.target)}</td><td>{readable(a.current_contracts)} → {readable(a.desired_contracts)}</td><td>{String(d.client_id ?? '')}</td></tr>;
        })}</tbody></table></div>}
    </>;
}
