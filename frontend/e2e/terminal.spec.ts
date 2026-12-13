import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';

test.beforeEach(async({request})=>{
  const headers={'X-BTC-OS':'paper-terminal'};
  await request.post('/api/paper/controls',{headers,data:{kill_switch:true,strategy_enabled:false}});
  await request.post('/api/paper/target',{headers,data:{client_id:randomUUID().replaceAll('-',''),target:0}});
  await expect.poll(async()=>Number((await (await request.get('/api/state')).json()).account.quantity),{timeout:10000}).toBe(0);
});

test('real backend state, navigation and accessible controls',async({page},info)=>{
  await page.goto('/');
  await expect(page.getByText('SYNTHETIC FIXTURE · Offline simulation.',{exact:false})).toBeVisible();
  await expect(page.getByRole('button',{name:'Unlock PAPER execution'})).toBeVisible();
  await page.getByRole('button',{name:'Unlock PAPER execution'}).click();
  await expect(page.getByRole('button',{name:'Engage kill switch'})).toBeVisible();
  await page.getByRole('button',{name:'Submit PAPER target'}).click();
  await expect(page.getByText('Target 0.25x; PAPER simulation').first()).toBeVisible();
  await page.getByRole('button',{name:'Orders',exact:true}).click();
  await expect(page.getByRole('columnheader',{name:/client id/i})).toBeVisible();
  await expect(page.getByRole('cell',{name:/FIXTURE-BTC-LINEAR/}).first()).toBeVisible();
  await page.getByRole('button',{name:'Intelligence',exact:true}).click();
  if (process.env.BTC_INTEL_ENABLED === 'true') {
    await expect(page.getByText('Shadow decision', {exact:true})).toBeVisible();
    await expect(page.getByText('Uncalibrated', {exact:true})).toBeVisible();
  } else {
    await expect(page.getByText('Intelligence is off.',{exact:false})).toBeVisible();
  }
  await page.getByRole('button',{name:'Analytics',exact:true}).click();
  await expect(page.getByText('Research and attribution')).toBeVisible();
  await page.getByRole('button',{name:'72h',exact:true}).click();
  await page.getByRole('button',{name:'System',exact:true}).click();
  await expect(page.getByRole('table',{name:'Decision history'})).toBeVisible();
  await page.getByRole('checkbox',{name:'Hide HOLD'}).uncheck();
  await expect(page.getByRole('cell',{name:'OPEN LONG',exact:true}).first()).toBeVisible();
  await page.getByRole('button',{name:'Overview',exact:true}).click();
  await expect(page.getByText('Reference strategy · PAPER')).toBeVisible();
  const priceChart = page.getByRole('img', {name:'Observed BTC price history'});
  await expect(priceChart).toBeVisible();
  await priceChart.hover();
  await expect(page.locator('.shared-cursor')).toHaveCount(2);
  await page.getByRole('button',{name:'Markets',exact:true}).click();
  await expect(page.getByText('Instrument and top of book',{exact:true})).toBeVisible();
  await expect(page.getByRole('table',{name:'Market comparison with the same weekly hour'})).toBeVisible();
  await expect(page.getByText('Execution controls',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Settings',exact:true}).click();
  await expect(page.getByText('Runtime assumptions')).toBeVisible();
  await page.getByRole('button',{name:'Overview',exact:true}).click();
  await page.getByRole('button',{name:'Engage kill switch'}).click();
  await expect(page.getByRole('button',{name:'Unlock PAPER execution'})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
  await page.screenshot({path:`test-results/terminal-${info.project.name}.png`,fullPage:true});
});

test('news timeline shows one original with expandable coverage', async ({page}) => {
  const document = {
    published_at: '2026-12-05T09:00:00Z',
    first_seen_at: '2026-12-05T09:03:00Z',
    novelty: 'original',
  };
  const original = {...document, id: 'original', title: 'Original disclosure', source: 'openai', verified_source: true};
  const media = [
    {...document, id: 'press-a', title: 'First coverage', source: 'coindesk', verified_source: false},
    {...document, id: 'press-b', title: 'Second coverage', source: 'decrypt', verified_source: false},
  ];
  await page.route('**/api/intelligence', route => route.fulfill({
    json: {
      status: 'ready',
      mode: 'shadow',
      recent_news: [...media, original],
      recent_events: [{id:'press-a', processed_at:'2026-12-05T09:05:00Z', status:'valid',
        extraction:{directional_implication:'bearish',relevance:0.8,extraction_reliability:0.9}}],
      news_review: {'press-a':'duplicate or linked coverage'},
      news_stories: [{key: 'story', primary: original, documents: [...media, original], coverage_sources: ['coindesk', 'decrypt']}],
    },
  }));
  await page.goto('/');
  await page.getByRole('button', {name: 'Intelligence', exact: true}).click();
  await expect(page.getByText('Original disclosure', {exact: true})).toHaveCount(1);
  await expect(page.getByText('First coverage', {exact: true})).toBeHidden();
  await page.getByText('Recent coverage from 2 outlets', {exact: true}).click();
  await expect(page.getByText('First coverage', {exact: true})).toBeVisible();
  await expect(page.getByText(/News · duplicate or linked coverage.*BTC relevance/)).toBeVisible();
  await expect(page.getByText('Second coverage', {exact: true})).toBeVisible();
});

test('multifactor controls and paired estimates stay distinct from actual fills',async({page})=>{
  await page.route('/api/paper/decisions**',route=>route.fulfill({json:{
    rows:[],truncated:false,comparison:{samples:20,different:8,intervals:19,segments:1,raw_target:{net_bp:-5.2},candidate:{net_bp:3.4},reasons:{insufficient_agreement:8,confirmed:12}}
  }}));
  await page.goto('/');
  await page.getByRole('button',{name:'System',exact:true}).click();
  const panel=page.getByRole('region',{name:'PAPER paired targets'});
  await expect(panel).toContainText('insufficient agreement 8');
  await expect(panel).toContainText('3.40 bp');
  await expect(panel).toContainText('-5.20 bp');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
});
