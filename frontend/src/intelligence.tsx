import {useEffect, useState} from 'react';
import {number} from './model';

type Evidence = {
    expert: string;
    availability: string;
    score: number | null;
    quality: number;
    evidence_count: number;
    horizon: string;
    values: Record<string, string | number | null>;
};
type Document = {
    id: string;
    title: string;
    source: string;
    verified_source: boolean;
    first_seen_at: string;
    published_at: string | null;
    novelty: string;
};
type NewsStory = {
    key: string;
    primary: Document | null;
    documents: Document[];
    coverage_sources: string[];
    associations?: Record<string, string>;
};
type Intel = {
    status: string;
    mode: string;
    extractions?: Record<string,number>;
    asof_utc?: string;
    clock_sessions?: string[];
    reference_samples?: number;
    regime?: Record<string, string>;
    composite_score?: number | null;
    coverage?: number;
    news_validation?: {status: string; n: number; positive_after_costs?: number; horizon_minutes?: number};
    calibration?: {status: string; n: number; brier?: number; baseline_brier?: number;
        reliability?: {score_bin: number; predicted: number; observed: number; n: number}[]};
    sources?: {source: string; state: string; errors: number; successes: number; detail: string}[];
    inputs?: Record<string, string>;
    experts?: Evidence[];
    recent_news?: Document[];
    news_review?: Record<string, string>;
    news_stories?: NewsStory[];
    recent_events?: {reason?:string; id: string; status: string; processed_at: string; extraction: {
        directional_implication: string; quoted_claim: string; uncertainty_reason: string; relevance?: number; extraction_reliability?: number
    } | null}[];
    shadow?: {
        raw_target: number;
        suggested_target: number;
        reason: string;
        market_move_bps?: Record<string, number | null>;
        event: {news_age_seconds: number; ingestion_delay_seconds: number;
                processing_delay_seconds: number; priced_in_score: number | null;
                reaction_phase?: string} | null;
    };
};

const label = (value: string) => value.replaceAll('_', ' ');
const timestamp = (value: string | null | undefined) => value ? new Date(value).toLocaleString() : 'Unavailable';

export function Intelligence() {
    const [state, setState] = useState<Intel | null>(null);
    const [offline, setOffline] = useState(false);

    useEffect(() => {
        let cancelled = false;
        let timer: ReturnType<typeof setTimeout>;
        const abort = new AbortController();
        const update = async () => {
            try {
                const response = await fetch('/api/intelligence', {signal: abort.signal});
                if (!response.ok) throw new Error('Request failed');
                const result: Intel = await response.json();
                if (!cancelled) {
                    setState(result);
                    setOffline(false);
                }
            } catch {
                if (!cancelled) setOffline(true);
            } finally {
                if (!cancelled) timer = setTimeout(update, 5000);
            }
        };
        void update();
        return () => {
            cancelled = true;
            clearTimeout(timer);
            abort.abort();
        };
    }, []);

    if (!state || state.status !== 'ready') {
        return <section className="panel"><div className="panel-heading"><strong>Research mode</strong></div>
            <p className="system-message">{offline ? 'Intelligence endpoint unavailable' : state?.status === 'disabled'
                ? 'Intelligence is off. Set BTC_INTEL_ENABLED=true locally and restart.'
                : state?.status === 'unavailable' ? 'Intelligence storage or scoring unavailable' : 'Waiting for first analysis'}</p>
        </section>;
    }

    const stories = state.news_stories ?? (state.recent_news ?? []).map(document => ({
        key: document.id, primary: null, documents: [document], coverage_sources: []
    }));
    const renderDocument = (document: Document) => {
        const event = state.recent_events?.find(item => item.id === document.id);
        return <div key={document.id}>
            <strong>{document.title}</strong>
            <p>{label(document.source)}{document.verified_source === false && ' · Unconfirmed coverage'} · {label(document.novelty)} · Published {timestamp(document.published_at)} · Observed {timestamp(document.first_seen_at)}</p>
            {event && <p>{event.extraction?.directional_implication ?? event.status} · Analyzed {timestamp(event.processed_at)}</p>}
            {event && state.news_review?.[event.id] && <p>News · {state.news_review[event.id]}
                {event.extraction && <> · BTC relevance {number(event.extraction.relevance)} · Extraction reliability {number(event.extraction.extraction_reliability)}</>}</p>}
            {event?.reason && <p>{label(event.reason)}</p>}
            {event?.extraction?.uncertainty_reason && <p>{event.extraction.uncertainty_reason}</p>}
            {event?.extraction?.quoted_claim && <blockquote>{event.extraction.quoted_claim}</blockquote>}
        </div>;
    };

    return <>
        <section className="panel">
            <div className="panel-heading"><strong>Shadow decision</strong><span className="tag">OBSERVATION ONLY</span></div>
            {offline && <div className="notice inset">Connection lost. Showing the last received analysis.</div>}
            <div className="details">
                <div><span>As of</span><code>{timestamp(state.asof_utc)}</code></div>
                <div><span>Reference samples</span><code>{state.reference_samples ?? 0} / 60</code></div>
                <div><span>Clock sessions</span><code>{state.clock_sessions?.join(', ') || 'Outside configured sessions'}</code></div>
                {Object.entries(state.regime ?? {}).map(([axis, value]) =>
                    <div key={axis}><span>{label(axis)} regime</span><code>{label(value)}</code></div>)}
                <div><span>Reference target</span><code>{number(state.shadow?.raw_target)}×</code></div>
                <div><span>Suggested target</span><code>{number(state.shadow?.suggested_target)}×</code></div>
                <div><span>Reason</span><code>{label(state.shadow?.reason ?? 'Unavailable')}</code></div>
                {Object.entries(state.shadow?.market_move_bps ?? {}).map(([window, value]) =>
                    <div key={window}><span>{window} move (bp)</span><code>{number(value)}</code></div>)}
                {state.shadow?.event && <>
                    <div><span>News age (min)</span><code>{number(state.shadow.event.news_age_seconds / 60, 1)}</code></div>
                    <div><span>Acquisition delay (min)</span><code>{number(state.shadow.event.ingestion_delay_seconds / 60, 1)}</code></div>
                    <div><span>Processing delay (s)</span><code>{number(state.shadow.event.processing_delay_seconds, 1)}</code></div>
                    <div><span>Priced-in score (0–1)</span><code>{number(state.shadow.event.priced_in_score)}</code></div>
                    <div><span>Observed price reaction</span><code>{label(state.shadow.event.reaction_phase ?? 'unavailable')}</code></div>
                </>}
                <div><span>Priced-in probability</span><code>Uncalibrated</code></div>
            </div>
        </section>
        <section className="panel">
            <div className="panel-heading"><strong>Factor intelligence</strong><span className="tag">COVERAGE {number((state.coverage ?? 0) * 100, 0)}%</span></div>
            <div className="details">
                <div><span>Composite research score</span><code>{number(state.composite_score)}</code></div>
                {state.experts?.map(expert => <div key={expert.expert}>
                    <span>{label(expert.expert)} · {label(expert.availability)}</span>
                    <code>{number(expert.score)} · {expert.evidence_count} observations · {expert.horizon}</code>
                </div>)}
            </div>
            {state.experts?.filter(expert => Object.keys(expert.values).length > 0).map(expert =>
                <details className="inset" key={expert.expert}>
                    <summary>{label(expert.expert)} evidence</summary>
                    <div className="details">{Object.entries(expert.values).map(([key, value]) =>
                        <div key={key}><span>{label(key)}</span><code>{value ?? 'Unavailable'}</code></div>)}</div>
                </details>)}
        </section>
        <section className="panel">
            <div className="panel-heading"><strong>Event timeline</strong></div>
            {stories.length ? <div className="timeline">
                {stories.map(story => {
                    const head = story.primary ?? story.documents[0];
                    const related = story.documents.filter(document => document.id !== head.id);
                    const outlets = story.coverage_sources.length;
                    return <div key={story.key}><div>
                        {renderDocument(head)}
                        {related.length > 0 && <details className="inset">
                            <summary>{outlets > 0
                                ? `Recent coverage from ${outlets} outlet${outlets === 1 ? '' : 's'}`
                                : 'Related observations'}</summary>
                            {related.map(document => <div key={document.id}>
                                {renderDocument(document)}
                                {'associations' in story && !!story.associations?.[document.id] &&
                                    <p>{story.associations[document.id]}</p>}
                            </div>)}
                        </details>}
                    </div></div>;
                })}
            </div> : <p className="system-message">No observations from configured news sources yet.</p>}
        </section>
        <section className="panel">
            <div className="panel-heading"><strong>Model quality and source health</strong></div>
            <div className="details">
                {Object.entries(state.extractions ?? {}).map(([key,n])=><div key={key}><span>Ollama · {label(key)} this session</span><code>{n}</code></div>)}
                <div><span>Calibration sample</span><code>{state.calibration?.n ?? 0} · {label(state.calibration?.status ?? 'unknown')}</code></div>
                {state.news_validation && <div><span>News directional outcomes ({state.news_validation.horizon_minutes ?? 30} min)</span>
                    <code>{state.news_validation.n ? `${state.news_validation.positive_after_costs} / ${state.news_validation.n} positive after costs` : 'Insufficient observations'}</code></div>}
                {Object.entries(state.inputs ?? {}).map(([key, value]) => <div key={key}><span>{label(key)}</span><code>{label(value)}</code></div>)}
                {state.sources?.map(source => <div key={source.source}><span>{label(source.source)} · {source.state}</span>
                    <code>{label(source.detail)} · {source.errors}/{source.errors + source.successes} calls failed</code></div>)}
            </div>
            {!!state.calibration?.reliability?.length && <details className="inset">
                <summary>Chronological holdout reliability</summary>
                <p>Brier {number(state.calibration.brier, 3)} · Constant baseline {number(state.calibration.baseline_brier, 3)}</p>
                <svg viewBox="0 0 220 140" width="220" role="img" aria-label="Predicted versus observed holdout frequency">
                    <line x1="25" y1="115" x2="195" y2="15" stroke="#647781"/>
                    {state.calibration.reliability.map(bin => <circle key={bin.score_bin}
                        cx={25 + 170 * bin.predicted} cy={115 - 100 * bin.observed} r="4" fill="#4fe0b6">
                        <title>{bin.n} observations</title>
                    </circle>)}
                    <text x="60" y="134" fill="currentColor">Predicted frequency</text>
                </svg>
                <p>Vertical axis shows observed frequency.</p>
            </details>}
        </section>
    </>;
}
