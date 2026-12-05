import {describe, expect, it} from 'vitest';
import {priceSegments, stitchPrices} from './market-history';

const archive = [
    {timestamp:'2026-12-05T18:00:00Z',price:'100'},
    {timestamp:'2026-12-05T18:00:15Z',price:'101'},
    {timestamp:'2026-12-05T18:01:00Z',price:'102'},
];
const current = [
    {timestamp:'2026-12-05T18:01:00Z',price:'103',equity:'10000',instrument:'BTC',source:'OKX'},
    {timestamp:'2026-12-05T18:01:01Z',price:'104',equity:'10000',instrument:'BTC',source:'OKX'},
    {timestamp:'2026-12-05T18:02:01Z',price:'91',equity:'10000',instrument:'OTHER',source:'OKX'},
];
describe('stored chart history', ()=>{
    it('prepends prices from before the app restart and retains the live tick at overlap', ()=>{
        const merged=stitchPrices(archive,current,'BTC','OKX');
        expect(merged.map(point=>point.price)).toEqual(['100','101','103','104']);
        expect(merged[0].equity).toBeNull();
    });
    it('does not draw a continuous market segment across missing observations', ()=>{
        expect(priceSegments(archive).map(segment=>segment.length)).toEqual([2,1]);
    });
});
