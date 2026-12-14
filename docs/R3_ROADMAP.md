# R3 Operations

## R3.3 • Un collaudo continuo sul conto DEMO

Seguire [START_HERE](START_HERE.md). Dopo 30 ore verificare copertura e anomalie. Con PASS la stessa sessione prosegue per sette giorni di ingressi DEMO. Confrontare decisioni, eseguiti, uscite, differenze di prezzo, drawdown e costi. Separare i minuti in cui News contribuisce da quelli in cui cambia il target. Una prova con pochi episodi resta inconclusiva per la strategia. L'eventuale lavoro su LIVE richiede una decisione distinta di Matteo, verifiche del prodotto e un percorso di esecuzione separato.

## R3.2 • Collaudo appaiato

Eseguire una finestra combinata con feed e Intelligence attivi. Controllare motivi di astensione, contributi News, dati mancanti, disconnessioni, costi e differenze fra target sugli stessi minuti. Un campione senza posizioni o con troppe interruzioni è inconclusivo per la strategia. Ripetere fuori campione prima di giudicare i parametri. Il ciclo di ordini OKX DEMO resta separato. [Avvio](START_HERE.md).

## Verifiche per R3.1

- Distinguere flat per soglia, volatilità, warm-up e protezioni. Confrontare decisioni, ordini, costi, rientri entro 120 secondi e intervalli mancanti su finestre omogenee. Conservare la strategia di riferimento per il confronto.
- Verificare su Windows i feed BLS alternativi, le serie FRED e le esclusioni News. Confrontare dichiarazioni idonee ed esiti a 30 minuti dopo i costi. Controllare separatamente i casi contraddittori e le estrazioni troncate.
- Ripetere i controlli di riconnessione e di persistenza. Resta necessaria una verifica separata del prodotto DEMO e del ripristino. Un periodo PAPER stabile da solo non abilita LIVE.

Specifiche complete nel [master prompt R3](prompts/03_R3_OPERATIONS.md). Questa roadmap registra le evidenze e le condizioni per un'unica build finale da provare sullo Xeon.

## Baseline verificata sul server

Il candidato R2 `v0.2.0-r2-final-rc1` (`a85731d5efbea52221d5b349c2a12533dabf0d9a`, schema `0002`) ha coperto 26 ore dal 6 dicembre 2026 alle 16:50 al 7 dicembre alle 18:50 CET. 312 campioni nella sessione, PostgreSQL e riconciliazione disponibili in tutti, nessun riavvio rilevato, zero riconnessioni o eccezioni OKX e 42 estrazioni Ollama validate. Picco VRAM campionato 1.902 MiB, RAM libera minima 7,21 GiB. La dimensione PostgreSQL ha raggiunto 1,84 GB partendo da 0,85 GB. RSS e calendario BLS hanno risposto 403, l'API BLS è rimasta disponibile. La finestra ha coperto l'avvio USA e parte della sessione. La calibrazione R2 aveva zero osservazioni.

## News anticipatorie

Il composito di ricerca usa il giudizio disponibile al prossimo ciclo di scoring anche a prezzo fermo. Ammette articoli originali ancora validi con date coerenti, estrazione validata, direzione e rilevanza per BTC. La fonte primaria ha moltiplicatore 1, CoinDesk e Decrypt hanno moltiplicatore 0,5 sui loro domini RSS autorizzati. Per la stampa basta una fonte idonea. `bullish` vale `+relevance × moltiplicatore` e `bearish` vale `-relevance × moltiplicatore`. Lo score è la media degli impatti con segno e la qualità è metà della media delle affidabilità moltiplicate per il coefficiente della fonte. Il peso base News è 20%. `uncertain` e `neutral` non producono spinta. Indicazioni opposte si compensano e un pareggio non aggiunge copertura.

Lo score conta una volta gli articoli identici e preferisce una primaria idonea alle riprese riconosciute tramite link esplicito o concordanza di fatti. Fatti ulteriori richiedono un documento originale distinto. Le evidenze News riportano i conteggi delle fonti primarie e della stampa.

Lo storico R2 mantiene il suo significato. R3 mostra il movimento osservato separatamente e registra la prima quotazione eleggibile presente al momento dello score per valutare l'esito dopo 30 minuti, inclusi spread, fee e slippage. Gli esiti direzionali non sono probabilità calibrate. Il peso News agisce sul composito di ricerca. La protezione PAPER sperimentale di R2 usa la conferma di prezzo delle fonti primarie.

## Dati e operatività

Il profilo storico usa tick di fino a 12 settimane. Le verifiche a breve usano 24 ore più i riferimenti precedenti, oppure fino a sette giorni per recuperare esiti pendenti. La manutenzione di R3 conserva almeno un anno di `market.event` e lascia lo schema `0002` al suo posto. Anteprima come predefinito e cancellazione solo su invocazione esplicita dal server. Ledger, audit, news e score restano fuori da questa manutenzione.

Overview 1H legge fino a 60 chiusure al minuto osservate in PostgreSQL e le completa con i tick recenti in memoria. Questa vista non dipende dal tempo di apertura del browser. Modello di equity e ordini restano sui percorsi PAPER esistenti.

| Area | Stato in R3 | Condizione di chiusura |
| --- | --- | --- |
| News e composito | Implementati | Test prima del prezzo, cronologia immutabile e controllo in UI. Campione reale da raccogliere in shadow. |
| Retention tick | Implementata | Test su PostgreSQL isolato, nessuna cancellazione sullo Xeon nel collaudo. |
| Watchdog Windows | Implementato | CI Windows, avvio senza login e ripresa controllata sullo Xeon. |
| OKX EEA DEMO | Implementato in un percorso separato | Verifica automatica con trasporto OKX simulato e PostgreSQL isolato. Eseguire probe e ciclo sul conto DEMO effettivo. |
| LIVE e rischio | LIVE disabilitato | Checklist [LIVE readiness](LIVE_READINESS.md), evidenza account e forward test. |

Gli opt-in FRED, X, macro strutturata e filtro PAPER sperimentale restano da valutare separatamente. Le rilevazioni R2 non autorizzano ordini LIVE. Dopo chiusura dei punti software applicabili e CI sullo SHA esatto, integrare la PR e usare `python scripts/build_release.py --r3-final` dalla revisione verificata con frontend compilato. La build `v0.3.1-live-gated` aggiorna R3.0 con manifest e checksum separati. Le prove hardware e quelle su conto DEMO vanno dichiarate a parte.
