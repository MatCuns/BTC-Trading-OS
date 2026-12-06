import {useEffect, useState} from 'react';
import {number} from './model';

const labels: Record<string, string> = {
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
    const lines = (key: 'paper' | 'benchmark') => points.map((point, index) =>
        `${8 + 584 * index / (points.length - 1)},${119 - 110 * (point[key] - low) / spread}`).join(' ');
    return <details className="inset">
        <summary>PAPER equity and net BTC buy and hold</summary>
        <svg viewBox="0 0 600 128" width="100%" role="img" aria-label="Normalized PAPER equity and BTC benchmark">
            <polyline points={lines('paper')} fill="none" stroke="#4fe0b6" strokeWidth="2"/>
            <polyline points={lines('benchmark')} fill="none" stroke="#56c7ff" strokeWidth="2"/>
        </svg>
        <p>Green PAPER equity · Blue BTC benchmark after assumed costs</p>
        <p>Latest observed drawdown {metric('observed_max_drawdown', points[points.length - 1].drawdown)}</p>
    </details>;
}

export function Research() {
    const [stats, setStats] = useState<ResearchState | null>(null);
    useEffect(() => {
        let active = true;
        const controller = new AbortController();
        const update = () => {
            void fetch('/api/research', {signal: controller.signal}).then(response => {
                if (!response.ok) throw new Error('Research unavailable');
                return response.json();
            }).then(data => { if (active) setStats(data); }).catch(() => { if (active) setStats(null); });
        };
        update();
        const timer = setInterval(update, 15000);
        return () => { active = false; controller.abort(); clearInterval(timer); };
    }, []);

    const attribution = stats?.completed_trade_attribution;
    return <section className="panel">
        <div className="panel-heading"><strong>Research and attribution</strong><span className="tag">PAPER</span></div>
        {stats ? <div className="details">{Object.entries(labels).map(([key, label]) =>
            <div key={key}><span>{label}</span><code>{metric(key, stats[key])}</code></div>
        )}</div> : <p className="system-message">Research data unavailable</p>}
        <ResearchCurve points={stats?.normalized_curve ?? []}/>
        {attribution?.coverage === 'bounded_session_ledger' && <>
            <div className="panel-heading"><strong>Closed episodes</strong><span className="tag">AFTER FEES · BEFORE FUNDING</span></div>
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
