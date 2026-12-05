# Stato del progetto

Aggiornato il 5 dicembre 2026. R1 PAPER è installata sullo Xeon. Il candidato R2 è in `main` dalla [PR #7](https://github.com/MatCuns/BTC-Trading-OS/pull/7); il tag R2 e il collaudo del candidato sullo Xeon restano aperti.

## Implementato

- Backend Python 3.12/FastAPI e frontend React/TypeScript dark, sette sezioni, WebSocket push, grafico osservato, ordini/posizioni, rischio e diagnostica.
- Feed pubblico OKX EEA, discovery FUTURES/xperp senza swap hardcoded, size/precision lineari validate, clock sync, heartbeat/reconnect/stale, trade aggregati, funding opzionale. Fixture offline esplicita.
- Broker PAPER: fee/slippage configurati, partial fills, limiti, stop simulati; target long/short/flat, riduzioni, reverse in due fasi, client ID idempotenti.
- Risk engine indipendente: cap tecnico 5x/configurato 1x, budget trade 0,5%, daily loss/drawdown, costi, margine e blocco su persistenza/ordine/feed incerti. Kill switch UI e ReferenceStrategy opt-in, OFF al riavvio.
- PostgreSQL/Alembic: market/system e ledger PAPER/LIVE separati con CHECK e privilegi minimi; transazioni, checkpoint, startup reconciliation e storico durabile.
- START_PAPER.bat + wizard riprendibile, UPDATE_PAPER.bat, start/stop/health/doctor/verify, task al logon opzionale, backup e restore separato non distruttivo. Nessun prerequisito LLM.
- CI Linux/Windows, PostgreSQL reale, restore, controlli Python e frontend, browser desktop/mobile. Workflow release con ZIP comprensivo di UI compilata e SHA-256, eseguito solo dopo i check su main.

## Test e prove della release R1

- Localmente: ruff, mypy, **23 test Python unitari**, TypeScript, **2 test Vitest**, build Vite e **2 test browser desktop/mobile** con backend di test esplicitamente in memoria. Due integrazioni PostgreSQL sono escluse solo dal test locale senza DB.
- **CI PASS** sul codice `0992cd48ee719a72b83a79841df03012ee2b9b26`: [run 40213022097](https://github.com/MatCuns/BTC-Trading-OS/actions/runs/40213022097). **25 test Python su Linux/PostgreSQL 16 e 25 su Windows/PostgreSQL 17**, bootstrap riprendibile, privilegi minimi, backup con ruolo applicativo e restore completo isolato. Ruff/format/mypy PASS; 2 Vitest e 2 browser desktop/mobile con PostgreSQL reale PASS.
- **Windows runner PASS:** parsing di tutti gli script e first_run con configurazione esistente in **PowerShell 5.1**, installazione dipendenze/build UI, start/health/verify/stop; browser non aperto nel test. Nessun task permanente o installer OS eseguito in CI. Il percorso con scelte interattive e consensi installer sul server reale resta NOT TESTED.
- Probe pubblico reale: endpoint time e discovery OKX EEA rispondono 200/code 0. Trovato BTC-USD_UM_XPERP-310404, ctVal 0.0001 BTC, scadenza 4 aprile 2031. Un successivo smoke del connettore ha ricevuto una quote WebSocket reale (offset -173ms, lag puntuale 268ms); un altro probe ha avuto timeout. Non dichiarata affidabilità continuativa.
- Nessuna chiave, ordine reale, modifica di conto o attivazione LIVE.

## Non verificato / limiti espliciti

- Server Windows di Matteo: installazione R1, feed OKX, ordini PAPER, inversione, riavvio e ripristino isolato confermati il 5 dicembre 2026. RAM disponibile con Storj riferita da Matteo. Test hardware prolungato, backup su supporto fisicamente separato e benchmark GPU/LLM ancora aperti.
- Disponibilità dello strumento sul conto e demo, stop/margine/reduce-only effettivi exchange: NOT TESTED. Demo è una utility separata, non selezionabile dalla UI R1.
- Funding incompleto se API non disponibile o durante downtime; no modello di liquidazione/coda/market impact. Fee ipotizzate, nessuna valutazione di rendimento della strategia.
- data_root applicativo non trasferisce un cluster PostgreSQL esistente. Recovery unattended senza logon, gate LIVE e intelligence sono R3/R2.
- Release R1 collaudata sul server: **v0.1.0-paper**. Il candidato R2 è in collaudo sullo Xeon.

## R2 Intelligence in collaudo

- Implementati collector RSS, acquisizione X opzionale con consenso e quota, deduplica esatta e timestamp originale protetto sulle ripubblicazioni con lo stesso URL, timestamp, estrazione Ollama con schema e quarantena, storico PostgreSQL separato e dashboard Intelligence.
- Implementata la [valutazione di timing e movimento già prezzato](prompts/02_R2_INTELLIGENCE.md#timing-delle-news-e-movimento-già-prezzato) in osservazione. L'audit registra il target di riferimento e la stima corretta. Nessuna decisione R2 viene inviata al broker. Probabilità ancora assente.
- Contesto iniziale per macro, cross-asset, microstruttura, derivati, news e crypto breadth. FRED, X e feed macro strutturato restano opt-in. Esempi e fonti sono documentati in [OPERATIONS](OPERATIONS.md) e [OKX_COMPATIBILITY](OKX_COMPATIBILITY.md).
- Overview mostra pressione LONG/SHORT, contributi effettivi per fattore, freschezza delle fonti e storico allineato al prezzo. Markets mostra book e confronto con lo stesso giorno e ora locale delle settimane passate. Il nuovo profilo influisce solo sul target shadow e ne registra il prima/dopo.
- La [lista di copertura news finale](NEWS_SOURCES.md) elenca testate crypto, fonti ufficiali e whitelist X per crypto e aziende AI. Le integrazioni nuove restano da collaudare e attivare.
- Prima del tag R2 restano collaudo sullo Xeon con Ollama, campione di replay/forward test, scoring e copertura dei provider da estendere, attribution avanzata e calibrazione con esiti storici. Nessun aggiornamento automatico della release R1.

## Handoff

Sul server è stato avviato il candidato R2 in PAPER con quotazioni OKX e primi eventi RSS osservati. Il benchmark Ollama sul PC Windows resta da completare; lo script e i campioni sintetici sono nel repository. L'avvio R2 è esplicito, con migrazione amministrativa separata. Il progetto rimane PAPER; le verifiche di DEMO e le funzioni operative LIVE appartengono a R3.
