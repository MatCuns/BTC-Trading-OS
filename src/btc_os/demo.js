const el=id=>document.getElementById(id),put=(id,v)=>{el(id).textContent=v??'—'}
function rows(id,obj){el(id).replaceChildren();for(const [k,v] of Object.entries(obj)){
 const r=document.createElement('div'),a=document.createElement('label'),b=document.createElement('span')
 r.className='item';a.textContent=k;b.textContent=v??'—';if(v==='NOT_OBSERVED'||v===false)b.className='warn';if(v==='OBSERVED'||v===true)b.className='good'
 r.append(a,b);el(id).append(r)
}}
function render(d){
 const old=Math.abs(Date.now()-Date.parse(d.updated))>45000,stopped=d.status==='STOPPED_FLAT'
 put('state',old&&!stopped?'Monitor senza aggiornamenti':d.status)
 put('time',new Date(d.updated).toLocaleString('it-IT'))
 put('alert',old&&!stopped?'Verifica posizione e stop su OKX DEMO. Ultimo stato noto.':d.fault||d.halt||(d.status==='OBSERVATION_ONLY'?'Nuovi ingressi sospesi. Verifica il report.':d.kill?'Uscita richiesta':''))
 put('percent',d.progress+'% · controllo 30 ore');el('bar').value=d.progress
 put('verdict','Esito 30h · '+(d['30h']||d.verdict));put('phase',(d.seconds/3600).toFixed(2)+' h totali · '+d.signal_instrument+' → '+d.instrument+' · '+(d.seconds>=108000?'osservazione successiva · '+(d['30h_plus_7d']||'report a 198 h'):'prima finestra'))
 el('metrics').replaceChildren()
 for(const [k,v] of Object.entries({['Equity '+(d.currency||'')]:d.equity,'Variazione equity':d.equity_delta,'Contratti DEMO (1 BTC)':d.position,'Drawdown massimo %':d.drawdown_pct})){
 const s=document.createElement('section'),l=document.createElement('label'),n=document.createElement('strong');l.textContent=k;n.textContent=v??'—';s.append(l,n);el('metrics').append(s)}
 const a=d.decision||{}
 rows('decision',{'Ultimo calcolo':a.score_at&&new Date(a.score_at).toLocaleTimeString(),'Campioni':a.samples,'Trend':a.signal,'Motivo':a.factor_reason,'Target ×':a.candidate,'Senza news ×':a.without_news,'Contributo news':a.contributions?.news,'Decisioni cambiate':d.counts.news_changes_target||0,'Copertura %':a.coverage!=null?(a.coverage*100).toFixed(1):null})
 rows('venue',{'GPU modello %':d.model_gpu_pct,'Disco libero MiB':d.free_disk_mib,'Prezzo DEMO':d.demo_price,'Prezzo feed':d.price,'Differenza bp':d.basis_bp,'Spread DEMO bp':d.spread_bp,'Carico medio':d.position_details?.avgPx,'PnL aperto':d.position_details?.upl,'Fee ordini registrate':d.reported_order_fee,'WebSocket privato':d.ws,'Riconciliato':d.reconciled,'Stop':d.protection,'Pendenti':d.pending,'Aperture con fill':d.counts.opening_fill||0,'Chiusure con fill':d.counts.closing_fill||0,'Stop eseguiti':d.counts.stop_fill||0,'Risposta ciclo ms':d.latency_ms})
 rows('sources',Object.fromEntries(Object.entries(d.sources||{}).map(([k,s])=>[k,s.state+' · '+s.errors+'/'+(s.successes+s.errors)])))
 rows('checks',d.gates)
 for(const [id,v] of Object.entries({order:d.last_order,params:[d.parameters,d.inputs,a.factors],errors:[d.errors,d.feed,d.metrics,d.counts,d.reasons,d.extractions]}))put(id,JSON.stringify(v,null,2))
}
async function refresh(){try{const r=await fetch('/api/demo/status',{cache:'no-store',signal:AbortSignal.timeout(4000)});if(!r.ok)throw Error();render(await r.json())}catch{put('state','Monitor non raggiungibile');put('alert','Dati non aggiornati. Verifica OKX DEMO.')}finally{setTimeout(refresh,3000)}}refresh()
