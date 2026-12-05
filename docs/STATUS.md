# Stato del progetto

Aggiornato il 5 dicembre 2026. La fase attuale è **R2 Intelligence in collaudo PAPER**. R1 `v0.1.0-paper` è la release stabile e il core è stato provato sullo Xeon. Il candidato R2 è su `main` e ha già girato sullo stesso server.

| Fase | Stato | Evidenza |
| --- | --- | --- |
| R1 PAPER | Release pubblicata; collaudo del core sullo Xeon eseguito | Avvio, quotazioni OKX, ordini simulati, inversione, riavvio e restore isolato confermati il 5 dicembre. Dettagli in [ACCEPTANCE](ACCEPTANCE.md). |
| R2 Intelligence | Candidato PAPER sullo Xeon; validazione in corso | Quotazioni OKX, dashboard R2 e primi eventi RSS osservati; modello locale in benchmark. Modifiche in [PR #7](https://github.com/MatCuns/BTC-Trading-OS/pull/7), [PR #8](https://github.com/MatCuns/BTC-Trading-OS/pull/8) e piano fonti in [PR #10](https://github.com/MatCuns/BTC-Trading-OS/pull/10). |
| R3 Operations | Pianificata | Recovery unattended, verifiche DEMO e gate operativi LIVE. [Roadmap R3](prompts/03_R3_OPERATIONS.md). |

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

- Matteo ha riferito RAM disponibile durante le prove con Storj attivo. Test hardware prolungato, backup su supporto fisicamente separato e benchmark GPU/LLM ancora aperti.
- Disponibilità dello strumento sul conto e demo, stop/margine/reduce-only effettivi exchange: NOT TESTED. Demo è una utility separata, non selezionabile dalla UI R1.
- Funding incompleto se API non disponibile o durante downtime; no modello di liquidazione/coda/market impact. Fee ipotizzate, nessuna valutazione di rendimento della strategia.
- data_root applicativo non trasferisce un cluster PostgreSQL esistente.

## R2 Intelligence in collaudo

- Implementati collector RSS, acquisizione X opzionale con consenso e quota, deduplica esatta e timestamp originale protetto sulle ripubblicazioni con lo stesso URL, timestamp, estrazione Ollama con schema e quarantena, storico PostgreSQL separato e dashboard Intelligence.
- Implementata la [valutazione di timing e movimento già prezzato](prompts/02_R2_INTELLIGENCE.md#timing-delle-news-e-movimento-già-prezzato) in osservazione. L'audit registra ritardo di acquisizione, movimento del prezzo, score euristico e target prima e dopo il filtro, quando i dati necessari sono disponibili. Il target è solo shadow. La probabilità in dashboard resta `Uncalibrated`.
- Contesto iniziale per macro, cross-asset, microstruttura, derivati, news e crypto breadth. FRED, X e feed macro strutturato restano opt-in. Esempi e fonti sono documentati in [OPERATIONS](OPERATIONS.md) e [OKX_COMPATIBILITY](OKX_COMPATIBILITY.md).
- Overview mostra pressione LONG/SHORT, contributi per fattore, freschezza delle fonti e storico degli score allineato al grafico della sessione. Markets confronta spread, volatilità e quantità al miglior bid e ask con lo stesso giorno e ora locale delle settimane passate. Il profilo richiede almeno tre settimane comparabili e registra il target shadow prima e dopo il filtro.
- La [copertura news](NEWS_SOURCES.md) riporta i feed configurati, le prove dei feed candidati e la whitelist X proposta. Il parser ha acquisito il comunicato OpenAI–Anthropic di prova; l'associazione automatica di articoli riscritti su domini diversi resta da validare e implementare.

## Prossimi passi della fase R2

1. **In parallelo al benchmark:** collaudare le fonti candidate già in roadmap, il collegamento tra copie dello stesso evento e il replay con prezzo e timestamp disponibili all'epoca. Usare il caso OpenAI–Anthropic come prova di copertura e uno shock sintetico separato per il caso di ingresso tardivo.
2. **Dopo il benchmark:** scegliere modello e configurazione e verificare sullo Xeon qualità dell'estrazione, latenza e risorse con il candidato PAPER e Storj attivi.
3. **Prima del tag R2:** completare replay e forward test, copertura e scoring dei fattori, attribuzione dei contributi e validazione cronologica fuori campione prima di esporre una probabilità calibrata. I criteri sono nel [prompt R2](prompts/02_R2_INTELLIGENCE.md).
