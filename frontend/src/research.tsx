import {useEffect, useState} from 'react';
import {number} from './model';

const labels: Record<string, string> = {
    missing_minutes:'Missing minute marks in requested window',
    order_count:'Orders with fills',
    one_contract_orders:'Single-contract orders',
    one_contract_fees:'Single-contract fees',
    reentries_120s:'Same-side re-entries within 120s (closed episodes)',
    fee_total: 'Simulated fees',
    funding_total: 'Observed funding',
    realized_gross: 'Realized P&L before costs',
    realized_after_costs: 'Realized P&L after fees and funding',
    return_sample_minutes: 'Observed minutes',
    consecutive_minute_returns: 'Consecutive minute returns',
    sample_return: 'Observed PAPER return',
    benchmark_return: 'Buy and hold return after assumed costs',
    observed_max_drawdown: 'Observed maximum drawdown',
    observed_return_to_drawdown: 'Observed return / maximum drawdown',
    sharpe_per_minute: 'Sharpe per minute',
    sortino_per_minute: 'Sortino per minute',
    historical_var95_per_minute: 'Historical VaR 95% per minute',
    historical_es95_per_minute: 'Historical expected shortfall 95% per minute',
    return_variance_per_minute: 'Sample return variance per minute',
    notional_turnover: 'Observed notional turnover / starting equity',
    configured_slippage_bps: 'Configured slippage (bp)',
    mean_observed_spread_bps: 'Mean observed spread (bp)',
};
const tradeLabels: Record<string, string> = {
    n_closed: 'Completed episodes',
    win_rate: 'Win rate',
    profit_factor: 'Profit factor',
    payoff_ratio: 'Payoff ratio',
    mean_holding_seconds: 'Mean holding time (s)',
    excursion_sample_episodes: 'Episodes with usable price path',
    mean_mae_bps: 'Mean adverse excursion (bp)',
    mean_mfe_bps: 'Mean favorable excursion (bp)',
    entry_context_episodes: 'Episodes with prior intelligence snapshot',
};
type Cohort = Record<string, {n: number; net: number}>;
type Attribution = {
    coverage: string;
    pnl_by_utc_hour?: Cohort;
    pnl_by_utc_weekday?: Cohort;
    pnl_by_clock_session?: Cohort;
    pnl_by_entry_regime?: Cohort;
    factor_alignment_cohorts?: Cohort;
} & Partial<Record<keyof typeof tradeLabels, unknown>>;
type CurvePoint = {timestamp: string; paper: number; benchmark: number; drawdown: number | null};
type ResearchState = Record<string, unknown> & {
    completed_trade_attribution?: Attribution;
    normalized_curve?: CurvePoint[];
};

const percentage = /^(sample_return|benchmark_return|observed_max_drawdown|historical_var95_per_minute|historical_es95_per_minute|win_rate)$/;
function metric(key: string, value: unknown) {
    if (typeof value !== 'number') return 'Insufficient observations';
    return percentage.test(key) ? `${number(value * 100)}%` : number(value);
}

function CohortTable({label, rows}: {label: string; rows: Cohort | undefined}) {
    if (!rows || !Object.keys(rows).length) return null;
    const scale = Math.max(...Object.values(rows).map(row => Math.abs(row.net))) || 1;
    return <details className="inset">
        <summary>{label}</summary>
        <div className="table-scroll"><table aria-label={label}>
            <thead><tr><th scope="col">Period</th><th scope="col">Episodes</th><th scope="col">P&L after fees</th></tr></thead>
            <tbody>{Object.entries(rows).sort(([a],[b]) => a.localeCompare(b)).map(([key, item]) =>
                <tr key={key}><th scope="row">{key}</th><td>{item.n}</td>
                    <td className={item.net >= 0 ? 'green' : 'red'} style={{backgroundColor:
                        `rgba(${item.net >= 0 ? '79,224,182' : '239,120,128'},${0.25 * Math.abs(item.net) / scale})`
                    }}>{number(item.net)}</td></tr>)}</tbody>
        </table></div>
    </details>;
}

function ResearchCurve({points}: {points: CurvePoint[]}) {
    if (points.length < 2) return null;
    const values = points.flatMap(point => [point.paper, point.benchmark]);
    const low = Math.min(...values);
    const spread = Math.max(...values) - low || 1;
    const minutes = points.map(p => Math.floor(Date.parse(p.timestamp) / 60000));
    const span = Math.max(1, minutes[minutes.length - 1] - minutes[0]);
    const lines = (key: 'paper' | 'benchmark') => points.map((point, i) => {
        const cmd = i && minutes[i] === minutes[i - 1] + 1 ? 'L' : 'M';
        return `${cmd}${8 + 584 * (minutes[i] - minutes[0]) / span},${119 - 110 * (point[key] - low) / spread}`;
    }).join(' ');
    return <details className="inset">
        <summary>PAPER equity and net BTC buy and hold</summary>
        <svg viewBox="0 0 600 128" width="100%" role="img" aria-label="Normalized PAPER equity and BTC benchmark">
            <path d={lines('paper')} fill="none" stroke="#4fe0b6" strokeWidth="2"/>
            <path d={lines('benchmark')} fill="none" stroke="#56c7ff" strokeWidth="2"/>
        </svg>
        <p>Green PAPER equity · Blue BTC benchmark after assumed costs</p>
        <p>Latest observed drawdown {metric('observed_max_drawdown', points[points.length - 1].drawdown)}</p>
    </details>;
}

export function Research() {
    const [hours,setHours]=useState(24);
    const [until,setUntil]=useState('');
    const [stats, setStats] = useState<ResearchState | null>(null);
    useEffect(() => {
        setStats(null);
        let active = true;
        const controller = new AbortController();
        const update = () => {
            const query = new URLSearchParams({hours:String(hours)});
            if (until) {
                const end = new Date(until);
                if (!Number.isFinite(end.getTime())) { setStats({status:'invalid_time'}); return; }
                query.set('until', end.toISOString());
            }
            void fetch('/api/research?'+query, {signal: controller.signal}).then(response => {
                if (!response.ok) throw new Error('Research unavailable');
                return response.json();
            }).then(data => { if (active) setStats(data); }).catch(() => { if (active) setStats(null); });
        };
        update();
        const timer = setInterval(update, 60000);
        return () => { active = false; controller.abort(); clearInterval(timer); };
    }, [hours,until]);

    const attribution = stats?.completed_trade_attribution;
    return <section className="panel">
        <div className="panel-heading"><strong>Research and attribution</strong><span className="tag">PAPER</span></div>
        <div className="audit-tools"><span>Completed minutes</span>{[1,6,24,72].map(h=><button key={h} aria-pressed={hours===h} onClick={()=>setHours(h)}>{h}h</button>)}
            <label>Until (local) <input type="datetime-local" value={until} onChange={e=>setUntil(e.target.value)}/></label>
            <button onClick={()=>setUntil('')}>Now</button></div>
        {stats?.start && stats.end ? <p className="system-message">{new Date(String(stats.start)).toLocaleString()} – {new Date(String(stats.end)).toLocaleString()} · PostgreSQL · All PAPER activity</p> : null}
        {stats?.status==='ready' ? <div className="details">{Object.entries(labels).map(([key, label]) =>
            <div key={key}><span>{label}</span><code>{metric(key, stats[key])}</code></div>
        )}{Object.entries((stats.fees_by_origin ?? {}) as Record<string,number>).map(([key,fee])=><div key={key}><span>Fees · {key}</span><code>{number(fee,4)}</code></div>)}</div> : <p className="system-message">{String(stats?.status ?? 'Waiting for research history').replaceAll('_',' ')}</p>}
        <ResearchCurve points={stats?.normalized_curve ?? []}/>
        {attribution?.coverage === 'bounded_session_ledger' && <>
            <div className="panel-heading"><strong>Closed episodes</strong><span className="tag">AFTER FEES · BEFORE FUNDING</span></div>
            <p className="system-message">Only complete episodes within this window. Excursions use 10s samples for up to 100 recent episodes. Entry context covers up to 60.</p>
            <div className="details">{Object.entries(tradeLabels).map(([key, label]) =>
                <div key={key}><span>{label}</span><code>{metric(key, attribution[key])}</code></div>)}</div>
            <CohortTable label="UTC hour" rows={attribution.pnl_by_utc_hour}/>
            <CohortTable label="UTC weekday" rows={attribution.pnl_by_utc_weekday}/>
            <CohortTable label="Clock session" rows={attribution.pnl_by_clock_session}/>
            <CohortTable label="Market regime at entry" rows={attribution.pnl_by_entry_regime}/>
            <CohortTable label="Factor alignment at entry (overlapping cohorts)" rows={attribution.factor_alignment_cohorts}/>
        </>}
    </section>;
}
