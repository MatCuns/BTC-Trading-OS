# Stato del progetto

## R3.4 • 18 dicembre 2026

Base [R3.3](https://github.com/MatCuns/BTC-Trading-OS/commit/74e3698bdfbfe44982deb930b7ece849bb98d071). [START.bat](START_HERE.md) gestisce setup, aggiornamento e accesso grafico OKX DEMO. Suite locale con PostgreSQL isolato e avvio simulato. Le prove native della finestra sono nella CI Windows. Restano da verificare sullo Xeon il desktop remoto, le credenziali, gli ordini DEMO e i report a 30 e 198 ore. LIVE disabilitato.

## R3.3 • 14 dicembre 2026

Partenza da [R3.2](https://github.com/MatCuns/BTC-Trading-OS/commit/6007df21c410e7b6bb81ced5b32659faaa8c7806). Implementati runner OKX DEMO, monitor, journal e [avvio Windows](START_HERE.md). Verificati localmente PostgreSQL, API simulate, dashboard desktop e mobile e i due cataloghi pubblici EEA. Restano da verificare sullo Xeon chiave, permessi, ciclo ordini e stop sul conto DEMO, 30 ore e settimana successiva. LIVE disabilitato.

## R3.2 • 13 dicembre 2026

Il profilo di prova seleziona la strategia multifattoriale PAPER e conserva la Reference come termine di confronto. L'avvio resta bloccato fino all'attivazione esplicita nella UI. Il test combinato include Intelligence, disponibilità delle fonti, stime su target appaiati e contabilità PAPER. Il monitor non invia ordini. Restano aperti il collaudo sullo Xeon, la qualità fuori campione e la verifica indipendente su conto OKX DEMO. LIVE disabilitato. [Procedura](START_HERE.md).

### Storico R3.1

Aggiornato il 13 dicembre 2026. **R3.1 PAPER** parte da [main dopo la PR 19](https://github.com/MatCuns/BTC-Trading-OS/commit/c7b1e23d5d2d71dffdeb5528252bdc1633ca7b36). Il collaudo di R3.0 ha mostrato una perdita di riconciliazione durante il test lungo, risolta al riavvio. La causa storica resta ignota. Il monitoraggio successivo ha raccolto 1.919 campioni sani in 16 ore. Il ciclo PAPER ha prodotto ordini simulati e HOLD regolari. Lo storico 0.3.0 non identifica sempre quale soglia abbia imposto il flat.

La [procedura di aggiornamento](START_HERE.md) porta la diagnostica su 0.3.1. La CI di [PR 20](https://github.com/MatCuns/BTC-Trading-OS/pull/20) ha verificato su Windows il passaggio da una configurazione di prova con chiave fittizia, avvio e arresto. Restano da verificare sullo Xeon le soglie registrate, le fonti alternative, i costi per finestra e il recupero Windows. L'accesso DEMO per lo strumento esatto è separato. LIVE resta disabilitato. [Roadmap R3](R3_ROADMAP.md).

| Fase | Stato | Evidenza |
| --- | --- | --- |
| R1 PAPER | Release pubblicata; collaudo del core sullo Xeon eseguito | Avvio, quotazioni OKX, ordini simulati, inversione, riavvio e restore isolato confermati il 5 dicembre. Dettagli in [ACCEPTANCE](ACCEPTANCE.md). |
| R2 Intelligence | Modello scelto; collaudo PAPER in corso | Quotazioni OKX, dashboard R2 e primi eventi RSS osservati. Ollama installato e Qwen3 selezionato con il benchmark locale. Modifiche in [PR #7](https://github.com/MatCuns/BTC-Trading-OS/pull/7), [PR #8](https://github.com/MatCuns/BTC-Trading-OS/pull/8) e piano fonti in [PR #10](https://github.com/MatCuns/BTC-Trading-OS/pull/10). |
| R3 Operations | Software implementato, collaudo Xeon e conto DEMO aperti | News anticipatorie in shadow, grafico 1H, controllo Windows, retention manuale e ordini OKX DEMO separati. [Roadmap R3](R3_ROADMAP.md). |

### Verifica News sullo Xeon · 11 dicembre 2026

Su R3 `v0.3.0-live-gated`, nelle 72 ore osservate lo score News era assente in tutti i 4.312 campioni del composito. Dei 160 eventi analizzati dall'audit, 122 avevano la fonte non confermata come primo motivo di esclusione. Lo scorer aggiornato accetta CoinDesk e Decrypt con un singolo articolo idoneo e impatto ridotto. La nuova regola va verificata in shadow sullo Xeon dopo il test PAPER in corso, controllando gli eventi con punteggio e gli esiti a 30 minuti. [Criteri e formula](R3_ROADMAP.md#news-anticipatorie).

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

- Matteo ha riferito RAM disponibile durante le prove con Storj attivo. Restano aperti il collaudo prolungato con il modello integrato e il backup su supporto fisicamente separato.
- Disponibilità dello strumento sul conto e demo, stop/margine/reduce-only effettivi exchange: NOT TESTED. Demo è una utility separata, non selezionabile dalla UI R1.
- Funding incompleto se API non disponibile o durante downtime; no modello di liquidazione/coda/market impact. Fee ipotizzate, nessuna valutazione di rendimento della strategia.
- data_root applicativo non trasferisce un cluster PostgreSQL esistente.

## R2 Intelligence in collaudo

- Implementati collector RSS, acquisizione X opzionale con consenso e quota, deduplica esatta e timestamp originale protetto sulle ripubblicazioni con lo stesso URL, timestamp, estrazione Ollama con schema e quarantena, storico PostgreSQL separato e dashboard Intelligence.
- Implementata la [valutazione di timing e movimento già prezzato](prompts/02_R2_INTELLIGENCE.md#timing-delle-news-e-movimento-già-prezzato) in osservazione. L'audit registra ritardo di acquisizione, movimento del prezzo, score euristico e target prima e dopo il filtro, quando i dati necessari sono disponibili. Il target è solo shadow. La probabilità in dashboard resta `Uncalibrated`.
- Contesto iniziale per macro, cross-asset, microstruttura, derivati, news e crypto breadth. FRED, X e feed macro strutturato restano opt-in. Esempi e fonti sono documentati in [OPERATIONS](OPERATIONS.md) e [OKX_COMPATIBILITY](OKX_COMPATIBILITY.md).
- Overview mostra pressione LONG/SHORT, contributi per fattore, freschezza delle fonti e storico degli score allineato al grafico della sessione. Markets confronta spread, volatilità e quantità al miglior bid e ask con lo stesso giorno e ora locale delle settimane passate. Il profilo richiede almeno tre settimane comparabili e registra il target shadow prima e dopo il filtro.
- Aggiunti OpenAI, CoinDesk e Decrypt. La timeline raggruppa le riprese collegate esplicitamente allo stesso documento primario, mostra il relativo orario originale e conta le testate distinte nella vista recente. Articoli con associazione incerta restano separati. [Copertura news](NEWS_SOURCES.md).
- Replay sintetici per crollo e rally, fonte primaria acquisita in ritardo, aggiornamento distinto, storico mancante e forte movimento senza news. Il replay PostgreSQL verifica che le riprese non spostino l'orario originale e che una quotazione acquisita dopo la decisione resti fuori dal calcolo.
- `STOP_PAPER.bat` consente di fermare dal candidato Windows il processo PAPER della stessa installazione. Usa il controllo di appartenenza del processo già presente in `scripts/stop.ps1`.
- Il [rollback da R2 Final RC](OPERATIONS.md#rollback-da-r2-final-rc-a-r2-replay) usa il dump pre-aggiornamento e prepara un database isolato per riavviare R2-Replay con la revisione `0002` e il ruolo applicativo esistente.

### Modello locale scelto

Qwen3 1.7B **Q4_K_M** sulla GTX 1050 Ti da 4 GB. Il candidato riusa la configurazione Ollama `qwen3:1.7b`, `num_ctx=2048`, `num_predict=256`, `temperature=0.1`, `think=false`, `keep_alive=2m`. Il worker invia una richiesta di estrazione alla volta.

- **Baseline V3, 220 richieste per modello.** Qwen ha ottenuto 64,82 contro 56,48 di Granite 4.2, 6 falsi allarmi su 30 contro 25 e P95 di 3,11 s contro 6,27 s. V3 si è fermato dopo la fase contesti. I risultati si riferiscono alla baseline.
- **Prova thinking a 2.048 di contesto.** Entrambi i modelli erano interamente in GPU. Con thinking attivo e 256 token di output entrambi hanno prodotto 0/24 risposte valide per troncamento. Con 512 token, Qwen 3/5 e Granite 0/5. Sugli stessi 24 casi con thinking disattivato, Qwen ha prodotto 22/24 risposte valide.
- **Uso in R2.** Entrambi i modelli hanno ottenuto 0/50 sui casi con direzione preferita in baseline. L'uso previsto è estrarre e citare i fatti e filtrarli per rilevanza per BTC. Il prompt richiede un legame diretto o indiretto plausibile fondato sul testo e distingue rilevanza, centralità e affidabilità dell'estrazione. Il target resta in shadow e l'esecuzione PAPER resta deterministica.
- **Prova mirata del prompt aggiornato.** Qwen3 Q4_K_M su Ollama 0.9.6, Linux/CPU, ha restituito JSON valido e citazioni letterali in tre casi sintetici. Meteo locale e menzione incidentale di Bitcoin hanno dato `unrelated` con rilevanza 0. La decisione sui tassi con un effetto sulla liquidità ha dato `cross_asset` con rilevanza 0,6 e direzione `uncertain`.
- **Primo collaudo sullo Xeon.** La timeline del candidato PAPER ha mostrato quattro estrazioni `uncertain` valide e un documento in quarantena. Una richiesta Ollama separata con gli stessi parametri ha mostrato `100% GPU`, contesto 2048 e dimensione riportata 1,5 GB. Restano da misurare latenza e risorse della coda PAPER nel tempo.

## Piano storico della fase R2

Il lavoro di completamento parte da `426b311`, verificato nel [run di main](https://github.com/MatCuns/BTC-Trading-OS/actions/runs/47636575141). Aggiunge score condizionali dei factor, copertura ponderata, calendario e dati primari aggiuntivi, raggruppamento conservativo senza link, valutazione priced-in automatica e coorti analytics a partire dagli score disponibili all'ingresso.

1. **Collaudo in blocco sullo Xeon:** controllare feed, fonti, timeline e risorse con Qwen e Storj. La guida unica è in [START_HERE](START_HERE.md).
2. **Validazione quantitativa:** il campione operativo, la validazione fuori campione e la significatività delle coorti rimangono da misurare. Conservare la stessa build in osservazione per accumulare dati. L'attribuzione indipendente delle conferme senza una fonte verificabile resta indeterminata.
3. **Tag stabile e R3:** decidere solo dopo i gate software, Windows e quantitativi del [prompt R2](prompts/02_R2_INTELLIGENCE.md).
