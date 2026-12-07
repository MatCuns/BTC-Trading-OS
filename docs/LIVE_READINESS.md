# Verifiche prima di considerare OKX LIVE

**Esito attuale: NOT READY.** La baseline disponibile è un collaudo PAPER di 26 ore con zero osservazioni di calibrazione. Dettagli in [roadmap](R3_ROADMAP.md).

| Verifica | Stato | Evidenza richiesta |
| --- | --- | --- |
| Feed pubblico e riconciliazione PAPER | PASS R2 | 312 campioni operativi sullo Xeon, commit e intervallo in roadmap. |
| Recovery automatico su Windows | NOT TESTED | Riavvio e recupero dopo interruzione, senza bypass del kill switch. |
| Idoneità X-Perps sul conto | NOT TESTED | Probe privato regionale e prodotto esplicitamente autorizzato nel conto previsto. |
| Ordini e ledger DEMO separati | NOT TESTED | Mock di idempotenza e replay stati, fill parziali, revoca, disconnessione e riconciliazione DEMO. |
| Protezioni exchange, rischio e incidenti | NOT TESTED | Stop exchange-side, quote stale, loss limits, restituzione di ordini incerti, sessioni e rollover. |
| Forward test quantitativo | NOT TESTED | Evidenza fuori campione cronologica, comparabile con benchmark e al netto dei costi. |
| Autorizzazione LIVE | NOT TESTED | Decisione umana separata dopo prove e idoneità, compatibilità, audit e verifica di assenza di ordini pendenti non sicuri. |
