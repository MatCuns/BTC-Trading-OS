# Collaudo R1 — evidenze e gate

**Software R1: PASS** sul commit `0992cd48ee719a72b83a79841df03012ee2b9b26`, [CI 40213022097](https://github.com/MatCuns/BTC-Trading-OS/actions/runs/40213022097): 25 pytest su Linux e Windows, restore isolati, wizard con configurazione esistente in PowerShell 5.1, 2 Vitest e 2 browser desktop/mobile. Nessuna di queste prove è il collaudo del server di Matteo.

I test automatici sono definiti nella [CI](../.github/workflows/ci.yml). La colonna del server registra le prove confermate da Matteo il 5 dicembre 2026 per `v0.1.0-paper`.

| Criterio R1 | Verifica software | Sul server Windows di Matteo |
| --- | --- | --- |
| a. Boot Windows | Parsing PowerShell + processo start/health/stop su runner Windows | Avvio e dashboard confermati |
| b. Feed heartbeat/reconnect/stale | Mock ping/pong, timeout, backoff e quote stale | Quote OKX confermate; stabilità prolungata e riconnessione da misurare |
| c. Ordine -> fill -> fee -> PnL -> DB -> UI | pytest contabilità; PostgreSQL reale; Playwright browser | Apertura e chiusura PAPER osservate in dashboard; dettaglio fee/PnL non registrato |
| d. Cap, stop, daily loss, drawdown | Risk checks e gap-stop; rifiuto oltre 5x; budget/margine | NOT TESTED: leggere i parametri locali |
| e. Reverse e timeout | Close durabile prima di open; partial e timeout | Reverse PAPER osservato; timeout non registrato |
| f. Restart mid-order | Residui cancellati, posizione mantenuta, kill ON | Riavvio provato; interruzione a metà ordine non registrata |
| g. Segregazione PAPER/LIVE | API LIVE assente, stub rifiuta, CHECK SQL, privilegi ruolo | Dashboard con adapter LIVE disabilitato |
| h. Feed/DB interrotti | No nuove aperture, commit ambiguo, replay e riconciliazione | NOT TESTED: prova interruzione controllata in fixture |
| i. Nessuna chiave | Suite e browser funzionano senza chiavi OKX | Quotazioni pubbliche e simulazioni PAPER provate senza chiavi OKX |
| j. Desktop/responsive | Playwright 1920x1080 e 390x844 + screenshot | NOT TESTED: leggibilità via Chrome Remote Desktop |
| k. CI | Linux/Windows PostgreSQL + restore + frontend build/browser | Consultare il run finale della PR |
| l. Backup e restore | Restore completo isolato su Linux e Windows | Restore completo in un DB di test separato confermato |

## Sequenza di collaudo per una nuova macchina

1. Avvia wizard e UI; controlla data_directory PostgreSQL, destinazione backup e spazio libero.
2. Leggi `/api/health` o System: database e reconciled true, LIVE false. Attendi quote fresche con sorgente OKX; se rete assente usa fixture esplicita con app ferma.
3. In fixture, sblocca PAPER e invia target 0,25x, stop 0,01. Controlla Orders, Positions, saldo/fee e decision timeline. Le quote size possono produrre fill parziali: attendi o osserva timeout.
4. Invia target 0 per chiudere, quindi prova long -> short. La chiusura deve essere persistita prima della gamba opposta. Non modificare il DB manualmente per simulare fill.
5. Inserisci kill switch. Riavvia con stop/start: deve restare inserito e la strategia OFF. I fill già committati non devono duplicarsi.
6. Esegui backup e restore_check -Full. Conserva il report redatto e verifica il volume corretto. Non cancellare dati operativi.
7. Solo dopo, lascia il feed pubblico PAPER in osservazione e misura CPU/RAM, disco e disconnessioni. Nessuna performance di trading è validata da pochi ordini di prova.

Registra versione, data, esito locale e prove ancora aperte. Per il candidato R2, consulta [STATUS](STATUS.md) e i criteri del [prompt R2](prompts/02_R2_INTELLIGENCE.md).

## Tracciabilità R2

| Criterio del master R2 | Stato iniziale a 426b311 | Percorso e verifica software | Limite o gate target |
| --- | --- | --- | --- |
| Macro e calendario | RSS e snapshot; score assente | `optional.py` elabora sorpresa con consenso osservabile e scala. `service.py` acquisisce calendario BLS e serie ufficiali. Fixture su dati mancanti, revisioni e scadenza. | Consensus e serie commerciali restano opt-in; osservare copertura e 403 sul target. |
| Cross Asset | Snapshot FRED con differenze; score assente | `context.py` usa coppie giornaliere e misura cambio di segno 10/20. Riuso di query storiche limitate. Test su coppie e astensione. | FRED richiede chiave; accesso, licenza e quantità di dati effettivi restano da verificare. |
| Microstructure e profilo | Flusso e confronti storici operativi | `service.py` espone shock di volume relativo, depth e accordo con gli aggressor. `profile.py` mantiene fasce, DST, settimane comparabili e gate. | Le serie storiche precedenti possono avere lacune; accumulo automatico. |
| Derivatives e Breadth | Dati presenti senza score | OI con prezzo corroborato, indice ETH/BTC e campioni ETH-USDC in `service.py`. Test su freshness/strumento. | Basis spot USD, dominance, flow stablecoin e liquidazioni richiedono dati compatibili; nessuna stima sostitutiva. |
| News e diffusione | Riprese con link; score basato sulla direzione estratta | `sources.py` associa solo concordanze univoche; `store.py` conserva la provenienza. Fixture di smentita, dato nuovo e fonte ambigua. `service.py` richiede un movimento concorde per lo score. | La conferma indipendente e il valore della diffusione vanno valutati con evidenze reali. |
| Timing e calibrazione | Shadow e replay sintetico; campioni etichettati esterni | `timing.py`, `research.py` e `store.py` raccolgono esiti a 30 minuti. Replay PostgreSQL controlla latenze e persistenza idempotente. | Accumulare campione cronologico e valutare Brier/reliability. Probabilità `Uncalibrated`. |
| Protezione PAPER | Pipeline shadow; cap sperimentale assente | `engine.py` applica solo su opt-in il limite agli ingressi automatici. Regolazioni, riduzioni e latch R1 mantengono le loro regole. | Provare il cap sul target solo in una sessione PAPER dedicata se si intende abilitarlo. |
| Analytics | Metriche aggregate e coorti di base | `research.py` calcola curve, varianza, turnover, MAE/MFE e coorti per snapshot antecedente all'ingresso. Il frontend conserva la distinzione tra risultati simulati e contesto. | Campioni minimi e qualità dello storico condizionano le metriche. |
| Release, persistenza e risorse | ZIP candidato con UI compilata | Manifest, checksum, suite Linux/Windows, smoke Windows e avvio del motore da un restore isolato. Revisione SQL 0002. `doctor.ps1` raccoglie misure redatte su richiesta. | Uptime, capacità, provider e stabilità del pacchetto richiedono collaudo sullo Xeon. |

### Collaudo finale sullo Xeon

L'osservazione R2 del 6–7 dicembre 2026 ha coperto 26 ore e 312 campioni con database riconciliato, feed stabile, Ollama attivo e margine di risorse. Evidenza riassunta in [roadmap R3](R3_ROADMAP.md#baseline-verificata-sul-server). La fascia USA finale, la calibrazione e i controlli R3 sul server restano aperti.

| Verifica | PASS atteso | Evidenza da riportare |
| --- | --- | --- |
| Avvio e ledger | Checksum uguale, manifest atteso, salute DB e riconciliazione vere, PAPER con LIVE off, kill switch inserito e Reference Strategy OFF. | Manifest, report redatto e conferma che storico e ledger sono disponibili. |
| Feed | Quote OKX EEA fresche entro la soglia configurata, aggiornate anche durante il soak. RSS indicano un esito. | Feed e motivo BLS/OpenAI, eventuali limiti esterni distinti dai guasti del processo. |
| Qwen integrato | Modello scelto e un risultato `Validated Local Extraction` al passaggio di un evento idoneo. | Latenza dell'ultima estrazione, eventuali errori, coda campionata e VRAM osservata. |
| Intelligence | Stati e motivazioni coerenti, target in shadow, fattori con dati coerenti, profilo storico aggiornato quando ci sono settimane sufficienti. | Sessioni, coverage, esiti sintetici da CI per le situazioni assenti e osservazioni live effettive. |
| Soak | A processo e Storj attivi, nessun arresto del bot, fallimento persistente del feed critico o esaurimento risorse. | Report JSONL dall'inizio alla fine, ultimo doctor e differenza spazio/DB. |
| Gate quantitativo | Modello e orizzonte dichiarati, campione minimo e holdout. Evidenza R2 prima di decidere R3. | Sample, Brier, baseline e reliability oppure `insufficient observations`. |

Per una mancata opportunità spontanea usa NOT TESTED. Per un provider non configurato usa SKIP con motivo. Un FAIL su dati/ledger, profilo software o sicurezza blocca il passaggio a R3. Una prova PAPER del cap si fa soltanto con azione esplicita, in una finestra separata, partendo flat. Confronta audit e target della Reference Strategy, poi reinserisci il kill switch, disattiva la strategia e ripristina `BTC_INTEL_PAPER_FILTER_ENABLED=false`. Nessun ordine reale.
