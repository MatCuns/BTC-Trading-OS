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
    sharpe_per_minute: 'Sharpe per minute',
    sortino_per_minute: 'Sortino per minute',
    historical_var95_per_minute: 'Historical VaR 95% per minute',
    historical_es95_per_minute: 'Historical expected shortfall 95% per minute',
};

export function Research() {
    const [stats, setStats] = useState<Record<string, number | null> | null>(null);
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

    return <section className="panel">
        <div className="panel-heading"><strong>Research and attribution</strong><span className="tag">PAPER</span></div>
        {stats ? <div className="details">{Object.entries(labels).map(([key, label]) => {
            const value = stats[key];
            const percent = key.includes('return') && key.endsWith('return') || /drawdown|var95|es95/.test(key);
            return <div key={key}><span>{label}</span><code>{value == null ? 'Insufficient observations'
                : percent ? `${number(value * 100)}%` : number(value)}</code></div>;
        })}</div> : <p className="system-message">Research data unavailable</p>}
    </section>;
}
