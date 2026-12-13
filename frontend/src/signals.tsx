import {useEffect, useState, type KeyboardEvent, type PointerEvent} from 'react';
import {number, type State} from './model';

export type TimeRange = {start: number; end: number};
type Point = {timestamp: string; long: number | null; short: number | null};
type Factor = {
    expert: string; source?: string | null; availability: string; asof_utc: string | null;
    raw_score: number | null; base_weight: number; effective_weight: number; contribution: number | null;
    expected_direction?: string | null; observed_move_bps?: number | null; reason?: string | null;
};
type Score = {long: number | null; short: number | null; coverage: number;
    coverage_adjusted_net?: number | null; factors: Factor[]};
type Profile = {
    status: string; weekday?: number; hour?: number; timezone?: string; utc_offset?: string;
    sessions?: string[]; matched_weeks?: number; sample_windows?: number;
    current?: Record<string, number>; typical?: Record<string, number>;
    ratios?: Record<string, number | null>; before_target?: number; after_target?: number;
    changed: boolean; reasons?: string[];
};
type Overview = {
    status: string; instrument?: string; asof_utc?: string;
    signals?: Score; market_profile?: Profile; history: Point[];
    sources?: {source: string; state: string; updated_at: string}[];
    inputs?: Record<string, string>;
};
export type Cursor = {range: TimeRange; time: number | null; setTime: (time: number | null) => void};

const clock = (value: string | number) => new Date(value).toLocaleTimeString();
const label = (value: string) => value.replaceAll('_', ' ');
const percent = (value: number | null | undefined) => value == null ? '—' : `${number(value * 100, 1)}%`;
export const timeX = (t: number, range: TimeRange) => (t - range.start) / Math.max(1, range.end - range.start) * 1000;

export function useSignalOverview(visible: boolean, instrument?: string) {
    const [snapshot, setSnapshot] = useState<Overview | null>(null);
    const [offline, setOffline] = useState(false);
    useEffect(() => {
        if (!visible || !instrument) return;
        const controller = new AbortController();
        let timer: ReturnType<typeof setTimeout>;
        const poll = async () => {
            try {
                const response = await fetch('/api/intelligence/overview', {signal: controller.signal});
                if (!response.ok) throw new Error('Overview unavailable');
                const result: Overview = await response.json();
                if (!controller.signal.aborted) {
                    setSnapshot(result);
                    setOffline(false);
                }
            } catch {
                if (!controller.signal.aborted) setOffline(true);
            } finally {
                if (!controller.signal.aborted) timer = setTimeout(poll, 5000);
            }
        };
        void poll();
        return () => { controller.abort(); clearTimeout(timer); };
    }, [visible, instrument]);
    return {snapshot: !snapshot?.instrument || snapshot.instrument === instrument ? snapshot : null, offline};
}

export function cursorPointer(event: PointerEvent<SVGSVGElement>, cursor: Cursor) {
    const frame = event.currentTarget.getBoundingClientRect();
    const value = Math.max(0, Math.min(1, (event.clientX - frame.left) / frame.width));
    cursor.setTime(cursor.range.start + value * (cursor.range.end - cursor.range.start));
}

export function cursorKey(event: KeyboardEvent<SVGSVGElement>, cursor: Cursor) {
    if (event.key === 'Escape') cursor.setTime(null);
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault();
        const value = (cursor.time ?? cursor.range.end) + (event.key === 'ArrowLeft' ? -60000 : 60000);
        cursor.setTime(Math.max(cursor.range.start, Math.min(cursor.range.end, value)));
    }
}

export function timeCursor(cursor?: Cursor) {
    if (!cursor || cursor.time == null || cursor.time < cursor.range.start || cursor.time > cursor.range.end) return null;
    const x = timeX(cursor.time, cursor.range);
    return <line className="shared-cursor" x1={x} x2={x} y1="0" y2="100%" vectorEffect="non-scaling-stroke"/>;
}

function scoreTrace(points: Point[], side: 'long' | 'short', range: TimeRange) {
    const paths: string[] = [];
    let prior = 0;
    for (const point of points) {
        const t = Date.parse(point.timestamp);
        const value = point[side];
        if (value === null) { prior = 0; continue; }
        const coord = `${timeX(t, range)},${75 - value * 65}`;
        if (!prior || t - prior > 90000) paths.push(`M ${coord} l .5,0`);
        else paths[paths.length - 1] += ` L ${coord}`;
        prior = t;
    }
    return paths.join(' ');
}

export function ScoreHistory({history, cursor}: {history: Point[]; cursor: Cursor}) {
    const points = history.filter(point => {
        const t = Date.parse(point.timestamp);
        return cursor.range.start <= t && t <= cursor.range.end;
    });
    const selected = cursor.time;
    const sample = selected == null ? points.at(-1) : points.filter(point =>
        Date.parse(point.timestamp) <= selected && selected - Date.parse(point.timestamp) <= 90000
    ).at(-1);
    return <div className="score-history">
        <div className="score-caption">
            <strong>Signal history</strong>
            <span>{sample ? clock(sample.timestamp) : 'No scores at this time'}</span>
            <span className="signal-long">LONG {number(sample?.long, 3)}</span>
            <span className="signal-short">SHORT {number(sample?.short, 3)}</span>
        </div>
        <svg viewBox="0 0 1000 80" preserveAspectRatio="none" role="img" aria-label="LONG and SHORT score history aligned to BTC"
            tabIndex={0} onPointerMove={event => cursorPointer(event, cursor)} onPointerLeave={() => cursor.setTime(null)}
            onKeyDown={event => cursorKey(event, cursor)} onBlur={() => cursor.setTime(null)}>
            <line x1="0" x2="1000" y1="42.5" y2="42.5" stroke="#20323d"/>
            <line x1="0" x2="1000" y1="75" y2="75" stroke="#20323d"/>
            {(['long','short'] as const).map(side =>
                <path key={side} fill="none" d={scoreTrace(points, side, cursor.range)}
                    className={`signal-trace ${side}`} strokeWidth={2} vectorEffect="non-scaling-stroke"/>)}
            {timeCursor(cursor)}
        </svg>
    </div>;
}

export function Signals({snapshot, offline, active}: {snapshot: Overview | null; offline: boolean;active?:boolean}) {
    const signal = offline ? undefined : snapshot?.signals;
    const profile = snapshot?.market_profile;
    return <section className="panel signals-panel">
        <div className="panel-heading"><strong>Signals</strong><span className="tag">{active && !offline ? "PAPER · FACTOR INPUTS" : "OBSERVATION ONLY"}</span></div>
        <div className="signal-sides">
            <div className="signal-long"><span>LONG</span><strong>{number(signal?.long, 3)}</strong></div>
            <div className="signal-short"><span>SHORT</span><strong>{number(signal?.short, 3)}</strong></div>
            <div><span>DATA COVERAGE</span><strong>{percent(signal?.coverage)}</strong></div>
        </div>
        {offline ? <p className="system-message">Connection lost</p> :
            snapshot?.status !== 'ready' && <p className="system-message">{snapshot?.status === 'disabled'
                ? 'Intelligence is off. Enable BTC_INTEL_ENABLED on this server.' : label(snapshot?.status ?? 'Waiting for first analysis')}</p>}
        {!!signal?.factors.length && <div className="table-scroll"><table aria-label="Signal source contributions">
            <thead><tr>{['Factor', 'Source time', 'Data state', 'Score', 'Base weight', 'Effective weight', 'Contribution'].map(title =>
                <th scope="col" key={title}>{title}</th>)}</tr></thead>
            <tbody>{signal.factors.map(f => <tr key={f.expert}>
                <th scope="row">{label(f.expert)}{f.source && <small className="signal-source">{label(f.source)}</small>}
                    {f.expert === 'news' && f.expected_direction && <small className="signal-source">
                        Expected: {f.expected_direction}{f.observed_move_bps != null && ` · Observed: ${number(f.observed_move_bps, 1)} bp`}
                    </small>}</th><td>{f.asof_utc ? new Date(f.asof_utc).toLocaleString() : '—'}</td>
                <td>{label(f.availability)}</td><td>{number(f.raw_score, 3)}</td>
                <td>{percent(f.base_weight)}</td><td>{percent(f.effective_weight)}</td><td>{number(f.contribution, 3)}</td>
            </tr>)}</tbody>
        </table></div>}
        {signal?.coverage_adjusted_net != null && <p className="system-message">
            Coverage-adjusted net {number(signal.coverage_adjusted_net, 3)}
        </p>}
        {!offline && (!!snapshot?.sources?.length || snapshot?.inputs) &&
            <details className="inset">
                <summary>Data source status</summary>
                <div className="details">
                    {snapshot.sources?.map(source => <div key={source.source}><span>{label(source.source)}</span>
                        <code>{label(source.state)} · {new Date(source.updated_at).toLocaleString()}</code></div>)}
                    {Object.entries(snapshot.inputs ?? {}).map(([source, status]) =>
                        <div key={source}><span>{label(source)}</span><code>{label(status)}</code></div>)}
                </div>
            </details>}
        {profile && <p className="system-message">{offline || snapshot?.status === 'stale' ? 'Last comparison, now stale. ' : ''}
            Historical conditions · {profile.changed
                ? `shadow target ${number(profile.before_target)}× → FLAT (${profile.reasons?.map(label).join(', ')})`
                : profile.status === 'ready' ? 'shadow target unchanged' : label(profile.status)}</p>}
    </section>;
}

const metricNames: Record<string, string> = {
    spread_bps: 'Spread (bp)', volatility_bps: '5-minute realized volatility (bp)',
    bid_contracts: 'Best bid size (contracts)', ask_contracts: 'Best ask size (contracts)',
};
const weekdays = ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'];

export function Markets({state, snapshot, offline}: {state: State; snapshot: Overview | null; offline: boolean}) {
    const q = state.quote;
    const spread = q ? 20000 * (Number(q.ask) - Number(q.bid)) / (Number(q.ask) + Number(q.bid)) : null;
    const profile = snapshot?.market_profile;
    const entries = [
        ['Last trade', q?.last], ['Best bid', q?.bid], ['Best ask', q?.ask],
        ['Live spread (bp)', spread], ['Best bid size (contracts)', q?.bid_size], ['Best ask size (contracts)', q?.ask_size],
        ['Quote age (s)', state.feed_age_seconds], ['Contract size (BTC)', state.instrument?.contract_btc],
        ['Settlement', state.instrument?.settle_ccy], ['Expiry', state.instrument?.expiry ? new Date(state.instrument.expiry).toLocaleDateString() : '—'],
    ];
    return <>
        <section className="panel">
            <div className="panel-heading"><strong>Instrument and top of book</strong><span className="tag">{state.instrument?.inst_id ?? 'DISCOVERY PENDING'}</span></div>
            <div className="details">{entries.map(([key, value]) => <div key={key}><span>{key}</span>
                <code>{value == null ? '—' : typeof value === 'number' ? number(value, 3) : value}</code></div>)}</div>
        </section>
        <section className="panel">
            <div className="panel-heading"><strong>Market versus matched history</strong></div>
            {profile?.weekday !== undefined && profile.hour !== undefined && <p className="system-message">
                {weekdays[profile.weekday-1]} · {String(profile.hour).padStart(2,'0')}:00 · {profile.timezone} ({profile.utc_offset}) · {profile.sessions?.join(', ') || 'Outside clock sessions'} · {profile.matched_weeks ?? 0} matching weeks
            </p>}
            {offline || snapshot?.status === 'stale' ? <p className="system-message">Historical comparison is stale.</p> :
                <p className="system-message">{label(profile?.status ?? snapshot?.status ?? 'Waiting for history')}</p>}
            <div className="table-scroll"><table aria-label="Market comparison with the same weekly hour">
                <thead><tr><th scope="col">Metric</th><th scope="col">Current 5 min</th><th scope="col">Typical</th><th scope="col">Difference</th></tr></thead>
                <tbody>{Object.entries(metricNames).map(([field, name]) => {
                    const ratio = profile?.ratios?.[field];
                    return <tr key={field}><th scope="row">{name}</th>
                        <td>{number(profile?.current?.[field], 3)}</td><td>{number(profile?.typical?.[field], 3)}</td>
                        <td>{ratio == null ? '—' : percent(ratio - 1)}</td>
                    </tr>;
                })}</tbody>
            </table></div>
        </section>
    </>;
}
