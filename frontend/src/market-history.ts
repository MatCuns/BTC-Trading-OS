import {useEffect, useState} from 'react';
import {type State} from './model';

export type PricePoint = {timestamp: string; price: string};
type PersistedHistory = {
    instrument?: string; source?: string; status: string; points: PricePoint[];
};

export function stitchPrices(
    persisted: PricePoint[], live: State['history'], instrument?: string, source?: string
): State['history'] {
    const current = live.filter(point => point.instrument === instrument && point.source === source);
    const first = current.length ? Date.parse(current[0].timestamp) : Infinity;
    return [
        ...persisted.filter(point => Date.parse(point.timestamp) < first)
            .map(point => ({...point, equity: null, instrument, source})),
        ...current,
    ];
}

export function priceSegments<T extends {timestamp: string}>(history: T[]): T[][] {
    const groups: T[][] = [];
    let prior: T | undefined;
    for (const point of history) {
        if (!prior || Date.parse(point.timestamp) - Date.parse(prior.timestamp) > 30_000) {
            groups.push([]);
        }
        groups[groups.length - 1].push(point);
        prior = point;
    }
    return groups;
}

export function useMarketHistory(enabled: boolean, instrument?: string, source?: string) {
    const [persisted, setPersisted] = useState<PersistedHistory | null>(null);
    const [error, setError] = useState(false);
    useEffect(() => {
        if (!enabled || !instrument || !source) return;
        const abort = new AbortController();
        let timer: ReturnType<typeof setTimeout>;
        const poll = async () => {
            try {
                const response = await fetch('/api/market/history', {signal: abort.signal});
                if (!response.ok) throw new Error('Market history unavailable');
                const result: PersistedHistory = await response.json();
                if (!abort.signal.aborted) {
                    setPersisted(result);
                    setError(false);
                }
            } catch {
                if (!abort.signal.aborted) setError(true);
            } finally {
                if (!abort.signal.aborted) timer = setTimeout(poll, 45_000);
            }
        };
        void poll();
        return () => { abort.abort(); clearTimeout(timer); };
    }, [enabled, instrument, source]);
    const current = persisted?.instrument === instrument && persisted?.source === source ? persisted : null;
    return {
        points: current?.points ?? [],
        status: error ? 'unavailable' : current?.status ?? 'waiting',
    };
}
