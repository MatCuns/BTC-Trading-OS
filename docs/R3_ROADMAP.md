# R3 Operations

Specifiche complete nel [master prompt R3](prompts/03_R3_OPERATIONS.md). Questa roadmap registra le evidenze e le condizioni per un'unica build finale da provare sullo Xeon.

## Baseline verificata sul server

Il candidato R2 `v0.2.0-r2-final-rc1` (`a85731d5efbea52221d5b349c2a12533dabf0d9a`, schema `0002`) ha coperto 26 ore dal 6 dicembre 2026 alle 16:50 al 7 dicembre alle 18:50 CET. 312 campioni nella sessione, PostgreSQL e riconciliazione disponibili in tutti, nessun riavvio rilevato, zero riconnessioni o eccezioni OKX e 42 estrazioni Ollama validate. Picco VRAM campionato 1.902 MiB, RAM libera minima 7,21 GiB. La dimensione PostgreSQL ha raggiunto 1,84 GB partendo da 0,85 GB. RSS e calendario BLS hanno risposto 403, l'API BLS è rimasta disponibile. La finestra ha coperto l'avvio USA e parte della sessione. La calibrazione R2 aveva zero osservazioni.

## News anticipatorie

Il composito di ricerca usa il giudizio disponibile al prossimo ciclo di scoring anche a prezzo fermo. Ammette fatti nuovi con fonte verificata, date coerenti, estrazione validata, direzione e rilevanza per BTC. `bullish` vale `+relevance`, `bearish` vale `-relevance`. Ogni fatto qualificato entra una volta. Si fa la media degli impatti con segno e la qualità è metà della media dell'affidabilità delle estrazioni ammesse. Il peso base News è 20%. `uncertain`, `neutral`, fonti non corroborate e riprese prive di fatti nuovi non producono spinta. Indicazioni opposte si compensano e un pareggio non aggiunge copertura.

Lo storico R2 mantiene il suo significato. R3 mostra il movimento osservato separatamente e registra la prima quotazione eleggibile presente al momento dello score per valutare l'esito dopo 30 minuti, inclusi spread, fee e slippage. Gli esiti direzionali non sono probabilità calibrate. Il peso News agisce sul composito di ricerca e la conferma di prezzo resta disponibile per la protezione PAPER sperimentale già prevista da R2.

## Dati e operatività

Il profilo storico usa tick di fino a 12 settimane. Le verifiche a breve usano 24 ore più i riferimenti precedenti, oppure fino a sette giorni per recuperare esiti pendenti. La manutenzione di R3 conserva almeno un anno di `market.event` e lascia lo schema `0002` al suo posto. Anteprima come predefinito e cancellazione solo su invocazione esplicita dal server. Ledger, audit, news e score restano fuori da questa manutenzione.

Overview 1H legge fino a 60 chiusure al minuto osservate in PostgreSQL e le completa con i tick recenti in memoria. Questa vista non dipende dal tempo di apertura del browser. Modello di equity e ordini restano sui percorsi PAPER esistenti.

| Area | Stato in R3 | Condizione di chiusura |
| --- | --- | --- |
| News e composito | Implementati in branch | Test prima del prezzo, cronologia immutabile e controllo in UI. Campione reale da raccogliere in shadow. |
| Retention tick | Implementata in branch | Test su PostgreSQL isolato, nessuna cancellazione sullo Xeon nel collaudo. |
| Watchdog Windows | Implementato in branch | CI Windows, avvio senza login e ripresa controllata sullo Xeon. |
| OKX EEA DEMO | Verifica read-only in branch | Verificare sul conto lo strumento. Completare adapter privato, test ordini DEMO, stato ordini e riconciliazione separata. |
| LIVE e rischio | Gate di rilascio | Checklist [LIVE readiness](LIVE_READINESS.md), evidenza account e forward test, transizioni e protezioni esplicite. |

Gli opt-in FRED, X, macro strutturata e filtro PAPER sperimentale restano da valutare separatamente. Le rilevazioni R2 non autorizzano ordini LIVE. Dopo chiusura dei punti software applicabili e CI sullo SHA esatto, integrare la PR e usare `python scripts/build_release.py --r3-final` dalla revisione verificata con frontend compilato. La build `v0.3.0-live-gated` va consegnata una sola volta allo Xeon con manifest e checksum. Le prove hardware e quelle su conto DEMO vanno dichiarate a parte.
