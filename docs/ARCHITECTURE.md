# Architettura — INTERNAL_PAPER e R2 Intelligence

## R3.4 • Avvio e accesso locale

START.bat avvia PowerShell, che mantiene un lock esclusivo nella cartella per la durata del runner. La chiusura del processo libera il lock. Il journal mantiene il proprio lock PostgreSQL. Il profilo multifattoriale viene applicato all'albero dei processi di START. Il servizio locale deve essere riconciliato, con PAPER bloccato e LIVE disabilitato. Restano attive le verifiche di esposizione e del feed del runner.

La finestra Tk vive nel processo demo_runner. Restituisce DemoCredentials in memoria solo con conferma esplicita. Annulla restituisce codice 2 senza avviare il client privato. La password dell'amministratore PostgreSQL serve al provisioning locale e resta separata dai tre campi. I file .env e demo-db.key contengono la configurazione dei servizi locali. Le credenziali OKX non vengono scritte in questi file, nel browser o nel report.

## R3.3 • Esecuzione DEMO isolata

Il processo demo_runner acquisisce dal server di loopback la quotazione pubblica e lo snapshot persistito. Verifica versione, sorgente, freschezza, riconciliazione e blocco PAPER. Applica mf1 alla posizione DEMO con il target grezzo della Reference in Intelligence. Registra anche il target ricalcolato senza News sugli stessi input. L'LLM non riceve le chiavi. Il browser legge una proiezione locale del runner in /demo e non dispone di comandi DEMO.

L'ID d'ingresso deriva da strumento DEMO e istante dello score. Il journal PostgreSQL separato registra ogni intento prima dell'invio. REST verifica ordine, posizione e stop anche dopo una disconnessione. Il WebSocket privato accelera la verifica. Nessun incremento a parità di lato e chiusura prima di invertire. Le aperture FOK e le riduzioni IOC non lasciano limiti da riprezzare. Le modifiche di esposizione usano riduzioni e nuovi intenti dopo la riconciliazione. Uno stop mancante blocca gli ingressi e avvia la riduzione della posizione riconciliata. Una rete assente può ritardare la riduzione.

La dimensione usa l'equity USD DEMO e il valore del contratto DEMO. Target massimo 0,25×, stop a circa 1% dal limite arrotondato al tick e ipotesi di vantaggio lordo 30 bp per il controllo costi. Restano i limiti indipendenti di rischio e la soglia settimanale pari al minore fra due limiti giornalieri e il 10%. Una divergenza dei prezzi superiore a 50 bp blocca gli ingressi. I parametri sono ipotesi da collaudare.

## R3.2 • Politica sperimentale mf1

Il motore mantiene il trend a 10/60 campioni della Reference. A ogni decisione rilegge l'ultimo snapshot Intelligence salvato per lo stesso strumento, vecchio al massimo 90 secondi. Ricalcola i pesi con i fattori disponibili, già osservati e ancora validi. Un segnale direzionale deve avere osservazioni e qualità positiva. Un campione incompleto, duplicato, futuro, scaduto o di altro strumento non autorizza ingressi. Il ciclo non attende rete o LLM.

Per entrare al target della Reference, al massimo ±0,25×, occorrono copertura almeno 10%, netto corretto per copertura almeno 0,02 nel verso del trend e almeno due contributi concordi, fra cui microstruttura, derivati o ampiezza crypto. I contributi non sono necessariamente indipendenti. News può cambiare l'esito. Una rilevanza elevata da sola non basta. Parametri di prova senza calibrazione economica.

Con trend flat, cambio di verso, netto contrario di almeno 0,02, copertura insufficiente o perdita dello snapshot l'obiettivo è zero. A conferma debole e dati validi può restare una posizione nello stesso verso senza aumentarla. Gli ingressi parziali perdono il residuo se viene meno la conferma. Un'inversione richiede una nuova decisione dopo la chiusura. Rischio, stop, kill switch e ordini manuali conservano i controlli esistenti.

System calcola la somma dei rendimenti semplici fra due prezzi consecutivi pesati con il target iniziale. Sottrae a ogni variazione assoluta di target la fee taker, lo slippage configurato e metà spread. Conta ingresso e uscita di ogni segmento. I segmenti cambiano con sessione, strumento o intervallo fuori da 58–90 secondi. Le stime includono HOLD indipendentemente dal filtro UI e sono omesse oltre il limite di lettura. Escludono funding, stop intraminuto, lotti, esecuzioni parziali e rifiuti. Analytics resta il riferimento per gli eseguiti PAPER. La voce Shadow decision mostra ancora la proposta separata del filtro storico.

## Traccia PAPER e storico in R3.1

Il motore salva nella decisione JSON l'origine e, per la strategia, i campioni, il trend fra media breve e lunga, la volatilità RMS, le soglie, il target grezzo e quello dopo il filtro. Le decisioni di Intelligence hanno una cadenza propria. Il loro score aggregato rimane in osservazione. Il filtro sperimentale può limitare un ingresso se esplicitamente abilitato.

`GET /api/paper/decisions` accetta hours da 1 a 72, changes_only e until con fuso orario. Restituisce le ultime 500 righe filtrate. Su dati precedenti si stima il segnale solo dopo 60 decisioni compatibili a cadenza di circa un minuto con snapshot coevi. I valori inferiti restano separati e non vengono scritti nel ledger.

`GET /api/research` accetta hours e una fine storica opzionale until. Usa una transazione di sola lettura repeatable read. Gli estremi sono snapshot dei minuti completati disponibili. Il delta dei contatori e i fill nello stesso intervallo determinano costi e turnover. Le posizioni già aperte all'inizio restano nei conti e sono escluse dagli episodi completi. Si campiona il percorso osservato ogni dieci secondi sugli ultimi 100 episodi chiusi. Limite di 10.000 fill e timeout SQL di 4 s per istruzione. Schema 0002 invariato.

Un processo Python 3.12/FastAPI gestisce feed, motore PAPER, rischio e API/WebSocket; PostgreSQL è il secondo servizio. React/TypeScript viene compilato e servito staticamente da FastAPI. Nessun Node persistente, Docker o WSL richiesto sul server. Il candidato R2 aggiunge un task Intelligence facoltativo e può usare Ollama come servizio locale separato.

## Confini e componenti

| File / componente | Responsabilità |
| --- | --- |
| `feed.py` | REST EEA, discovery FUTURES/xperp, ticker bid/ask, trade aggregati, funding pubblico opzionale, ping/pong e reconnect |
| `domain.py` | DTO tipizzati con environment_id, Decimal per quantità/prezzi/contabilità, metadata contratto |
| `engine.py` | Target, FLAT/HOLD/OPEN/REDUCE/REVERSE, riconciliazione, stop, kill switch e strategia di riferimento opt-in |
| `risk.py` | Gate indipendenti: freshness, persistenza, stato noto, cap tecnico 5x, cap configurato 1x, loss budget/costi/margine |
| `brokers.py` | Esecuzione interna parziale, fee, slippage, limiti; utility demo separata; stub LIVE che rifiuta sempre |
| `storage.py` | Transazioni PostgreSQL, versionamento ottimistico + advisory lock, ledger e audit idempotenti |
| `api.py` | Loopback, stato push, controlli PAPER, health, protezione origin/header per scritture locali |
| `scripts/*.ps1` | Setup riprendibile, start/stop con ownership PID, diagnostica redatta, backup e update esplicito |

## Dati

`market.event`: timestamp UTC dell'exchange e ingest_time, source, quality, payload_reference e hash deduplicato. Indice temporale per esportazione bulk. Il feed conserva quote validate; i contatori trade sono aggregati di sessione, non uno storico tick-by-tick completo.

`system.runtime`: checkpoint del motore INTERNAL_PAPER con versione. `paper` e `live` hanno account, orders, fills, positions, balances, snapshots, funding, requests e decisions separati. Vincoli CHECK sull'ambiente impediscono di usare etichette LIVE in tabelle PAPER. Chiavi uniche per client ID, fill e funding; FK fill -> order; snapshots includono conto, ultimo prezzo ed equity.

Il ruolo applicativo ha SELECT/INSERT/UPDATE nei soli schemi market/system/paper e SELECT su alembic_version. Non possiede schemi, non può DELETE/CREATE e non accede a live. L'amministratore viene usato localmente solo per bootstrap/migrazioni/restore separati, con password su stdin, mai nel repository. Nessuna migrazione distruttiva automatica.

Il runtime conserva 500 ordini completati + tutti i pending, 1.000 fill/request/funding e 500 decisioni; il DB conserva lo storico completo. Gli ID usciti dal checkpoint vengono ricercati nel ledger per mantenere l'idempotenza. Le scritture degli eventi immutabili vengono evitate con fingerprint in memoria. Checkpoint, conto, ordini e fill sono salvati nella stessa transazione. Il feed può essere registrato anche se il successivo checkpoint fallisce: nessuna esposizione viene resa disponibile senza commit del ledger.

## Esecuzione e guasti

Il target è esposizione nozionale/equity, firmata in [-5,+5]; default di configurazione 1x. Il budget pianificato 0,5% include stop e costi stimati e può imporre un target molto più basso. Il margine riserva anche i costi: il cap non è una promessa che un ordine a 5x sia ammissibile.

REVERSE: prima close reduce-only -> commit di fill e posizione piatta -> successivo tick e verifica -> open opposto. Timeout annulla il residuo e la seconda gamba. Un riavvio annulla residui PAPER, abbandona reverse pendenti, mantiene posizione/fill già persistiti, reinserisce kill switch e disabilita strategia.

Errori DB o commit ambiguo bloccano ogni nuovo ordine fino a un riavvio con riconciliazione. Feed stale blocca l'esecuzione senza vendite cieche. Stop/loss limit usano quote fresche e possono generare fill parziali o perdite oltre il livello previsto. Non sono stop garantiti. Il kill switch cancella entry e lascia le riduzioni protettive disponibili.

## Realismo e limiti

Solo contratti lineari con ctValCcy BTC e settle USD/USDC/USDT sono accettati; nessun cambio strumento con esposizione aperta. La valuta del ledger è quella di settlement, senza conversioni FX. MinNotional è un'ipotesi locale di 5 unità, dichiarata; non un vincolo OKX verificato. Fee maker/taker sono ipotesi configurate. Quote size limita il fill per tick; non si modella posizione in coda, impatto di mercato, liquidazione o ogni evento intratick. Funding applicato solo per eventi pubblici settled osservati dopo l'avvio; nessun backfill durante downtime. Esempi fixture sono sempre marcati sintetici.

ReferenceStrategy valuta ogni 60 secondi, dopo 60 osservazioni, medie 10/60 e volatilità; fallback FLAT. Nessuna efficacia finanziaria è stata misurata. LLM assente in R1 e nessun componente può abilitare LIVE.

## Storage e accesso

Dashboard solo 127.0.0.1:8765, accessibile attraverso il desktop remoto già scelto. data_root contiene log applicativi/esportazioni; backup_root è una destinazione esistente distinta. PostgreSQL mantiene il data_directory della sua istanza: il wizard lo mostra e non sposta cluster esistenti. Per una nuova installazione selezionare la cartella dati su HDD nell'installer ufficiale PostgreSQL. Ridondanza non sostituisce backup e prova di ripristino.


## R2 Intelligence

### Operazioni R3

Il tool locale OKX DEMO usa un secondo database PostgreSQL con schema `okx_demo`, protetto da un advisory lock. Registra l'intento prima della richiesta, usa ID cliente stabili, riconcilia fill cumulativi e controlla separatamente le evidenze di stop. Il motore PAPER e le API web continuano a usare lo schema `0002` e non ricevono chiavi DEMO. L'adapter LIVE resta disabilitato.

Il fattore News R3 aggrega in shadow i fatti primari idonei e la stampa autorizzata con peso ridotto secondo la [roadmap](R3_ROADMAP.md). Lo scorer legge fino a 60 estrazioni elaborate alla data dello score e recupera dal documento RSS esistente gli eventuali riferimenti a una primaria. Il movimento di mercato è una misura separata. Il buffer di valutazione registra una sola prima decisione disponibile per evento e strumento e conserva a parte l'esito a 30 minuti in `intel.score_events`. Le predizioni e gli esiti hanno chiavi distinte dalle snapshot e dalla calibrazione R2. La manutenzione facoltativa di `market.event` non coinvolge i ledger o i record Intelligence.

Il task asincrono opt-in dell'API legge quote e contatori pubblici, senza accesso alle operazioni del broker. Collector RSS, worker Ollama seriale e scorer separati operano con timeout, backoff e batch limitati. L'intelligence usa un pool SQL dedicato e lo schema `intel` creato dalla migrazione 0002. Le tabelle raw/structured/score sono append-only per il ruolo di applicazione; solo la tabella source_health ammette aggiornamenti per stato e quota X.

Lo scorer valuta una copia della ReferenceStrategy su campioni al minuto e registra target grezzo e target suggerito. Confronta il prezzo con riferimenti storici dello stesso strumento anteriori alla soglia temporale, usando solo dati acquisiti all'istante della valutazione. Tratta l'età della news e l'estensione del mercato separatamente. Il filtro di timing PAPER usa le notizie primarie idonee con reazione del prezzo. La stampa contribuisce al solo composito di ricerca e mantiene identificativi distinti per testata. La deduplica esatta all'acquisizione opera sui testi delle fonti primarie e all'interno di ciascuna testata. Le revisioni con lo stesso URL canonico conservano il timestamp originale finché la novità materiale non è verificata. L'endpoint `/api/intelligence` restituisce una snapshot limitata. Il ledger PAPER e il broker operano separatamente.

Le dashboard Intelligence e Analytics espongono osservazioni, qualità e limiti dei dati. Le metriche di rischio Analytics usano i ritorni del grafico della sessione conservati dal runtime, non lo storico completo. Il benchmark buy-and-hold usa i costi di esecuzione configurati sulla stessa finestra. Assenza di dati, feed stale e calibrazione non disponibile sono stati espliciti.

Il collector salva il riferimento primario esplicito, quando univoco, nel JSONB del documento stampa. La timeline raggruppa al massimo 15 osservazioni, cercando gli originali già acquisiti con l'indice sulla chiave evento. Le riprese mantengono provenienza e propri orari e il riepilogo conta testate distinte nella finestra visualizzata. La prima fonte primaria costituisce l'intestazione del gruppo. Lo scorer continua a usare le sole estrazioni ammissibili. Il campo JSON è facoltativo e i documenti precedenti restano leggibili con revisione SQL 0002.


### Profili storici in esecuzione

Il worker Intelligence confronta una finestra di cinque ritorni al minuto con finestre delle precedenti dodici settimane per lo stesso strumento, giorno e ora locale Europe/Berlin e insieme di sessioni. La query usa l'indice temporale già esistente su `market.event`: passa a Python al massimo una quotazione per minuto, filtrando sia timestamp exchange sia timestamp di acquisizione. Il worker mantiene in cache il riferimento della fascia attuale; al cambio ora rilegge la fascia corrispondente. Non serve una nuova migrazione o una copia dello storico in RAM.

Per ogni finestra usa la mediana dello spread e delle size al miglior bid/ask, e la volatilità realizzata come radice della somma dei rendimenti logaritmici al quadrato in bp. Richiede almeno 20 finestre valide per settimana e tre settimane comparabili. Il profilo registra il target shadow prima e dopo l'applicazione delle soglie sperimentali (spread ≥2×, volatilità ≥2,5×, size bid/ask <40% del tipico). Il ledger conserva lo score e la motivazione senza modificare il percorso di esecuzione.

Il volume di eseguiti usa le osservazioni al minuto già registrate nello score audit. L'aggregazione SQL estrae una mediana per fascia storica con almeno 20 campioni e la cache conserva il riferimento dell'ora attiva. Si espone il rapporto di volume solo con almeno tre fasce comparabili.

Per gli score si normalizza il peso di ciascun fattore per la qualità osservata e il totale dei pesi effettivamente disponibili. LONG e SHORT sono somme dei contributi positivi e negativi in valore assoluto, e la loro differenza è il punteggio netto. In Overview il grafico BTC e la traccia score usano lo stesso asse temporale e cursore. I campioni dello score sono storici dal momento in cui Intelligence è attiva, e le lacune rimangono visibili.

Il netto ponderato conserva la penalità di copertura. I campioni di flusso in memoria sono limitati a 60, i ritorni abbinati ETH/BTC a 30 e la storia di calibrazione a 1.000 esiti per richiesta. Gli esiti vengono registrati separatamente nello stesso archivio append-only dopo il loro orizzonte; la chiave dell'evento rende l'operazione idempotente. Il report di ricerca non viene consumato dal risk engine. Il cap sperimentale PAPER legge una snapshot in memoria, riduce soltanto i nuovi ingressi della Reference Strategy e mantiene i gate del broker e del rischio esistenti.
