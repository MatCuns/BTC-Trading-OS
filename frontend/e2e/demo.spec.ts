import {test, expect} from '@playwright/test';

test('DEMO distinguishes simulated venue and public feed, with no browser orders',async({page,request})=>{
  const result=await request.get('/demo');
  expect(result.ok()).toBe(true);
  const mutations:string[]=[];
  page.on('request',req=>{ if(req.method()!=='GET') mutations.push(req.url()); });
  await page.route('**/api/demo/status', route=>route.fulfill({json:{
    instrument:'BTC-USD_UM_XPERP-310328',signal_instrument:'BTC-USD_UM_XPERP-310404',
    updated:new Date().toISOString(),status:'PROTECTED',position:'0.0384',progress:12,
    equity:'10000',currency:'USD',seconds:12960,verdict:'RUNNING',counts:{news_changes_target:2},
    gates:{opening_fill:'OBSERVED',closing_fill:'NOT_OBSERVED'},decision:{candidate:'0.25',without_news:'0'}
  }}));
  await page.goto('/demo');
  await expect(page.getByText('PROTECTED',{exact:true})).toBeVisible();
  await expect(page.getByText('0.0384',{exact:true})).toBeVisible();
  await expect(page.getByText('NOT_OBSERVED',{exact:true})).toBeVisible();
  await expect(page.locator('#phase')).toContainText('310404 → BTC-USD_UM_XPERP-310328');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
  expect(mutations).toEqual([]);
});
