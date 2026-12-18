# Changelog

## R3.4 · v0.3.4-live-gated

- START.bat unifica prima installazione, importazione e riavvio DEMO. START_DEMO_30H.bat resta un collegamento compatibile.
- Tre campi locali con incolla, conteggio, visibilità a richiesta e annullamento prima di contattare OKX DEMO.
- Riutilizzo dipendenze, UI e accesso al database DEMO. Blocco del doppio avvio e di importazioni con stop pendente. Nessuna modifica alla strategia, allo schema o agli ordini.

## R3.3 · v0.3.3-live-gated

- Avvio Windows di un forward test multifattoriale con ordini OKX DEMO, journal PostgreSQL dedicato, canale privato, stop e riconciliazione. Nessun invio LIVE.
- Contratti distinti per feed e simulatore EEA, quantità normalizzate in BTC, controllo di divergenza prezzi.
- Dashboard /demo, attribuzione News, monitor di 30 ore, prosecuzione condizionata e arresto controllato.

## R3.2 · v0.3.2-live-gated

- Profilo di aggiornamento automatico e strategia multifattoriale PAPER attivabile nella dashboard. Ordini automatici spenti all'avvio.
- Confronto fra target, controlli di validità a ogni decisione, report locale di 30 ore in sola lettura. Schema PostgreSQL invariato.

## R3.1 · v0.3.1-live-gated

- Prompt Qwen con esempi di domanda e offerta, negazioni e movimenti già avvenuti. Ogni nuova estrazione registra la versione del prompt. La timeline spiega l’esito di selezione per News. Il filtro trattiene i voti contraddittori e quelli associati a smentite, trasferimenti semplici o istruzioni riconosciute nella fonte.
- La creazione dello ZIP controlla integrità, manifest, launcher e asset compilati prima della pubblicazione.

- Diagnostica della strategia PAPER, valori e soglie per decisione, archivio con replay indicativo delle vecchie decisioni, analisi su intervalli coerenti e conteggi dei rientri. Lo spegnimento della strategia cancella anche eventuali aperture automatiche pendenti. Le riduzioni e gli ordini manuali restano separati.
- Scarto delle quotazioni fuori sequenza, riconnessioni osservabili, errori di persistenza con fase e SQLSTATE, identificazione del processo Windows e del worker prima dello stop.
- Installazione affiancata con configurazione FRED facoltativa. Date di rilascio FRED, feed BLS CPI e occupazione alternativi, motivi di esclusione News e diagnostica estrazioni. Il parser legge anche il contenuto Atom dei comunicati BLS. La curva Analytics mostra le interruzioni tra minuti mancanti.
- Sonda DEMO in lettura con elenco delle scadenze BTC visibili se manca lo strumento richiesto. Nessuna sostituzione automatica.

## R3 — aggiornamenti dopo v0.3.0-live-gated

- CoinDesk e Decrypt possono contribuire allo score News in shadow da una singola notizia idonea. Impatto direzionale e qualità della stampa ricevono ciascuno un moltiplicatore di 0,5. Le riprese riconosciute di una primaria idonea contano una volta e la reazione del prezzo si misura separatamente.
- L'audit distingue i fatti provenienti da fonti primarie e da testate. I riferimenti originali dei feed vengono letti dallo storico esistente con lo schema `0002`.

## R3 Operations — v0.3.0-live-gated

- Il fattore News di ricerca usa direzione, rilevanza e affidabilità prima della conferma del prezzo. La reazione osservata e gli esiti a 30 minuti dopo i costi sono visibili separatamente. La protezione PAPER sperimentale resta soggetta ai controlli R2 esistenti.
- Anteprima read-only e manutenzione esplicita, limitata ai tick grezzi più vecchi di un anno. Nessuna migrazione di schema.
- Watchdog PAPER su Windows con pausa dopo stop manuale, e verifica read-only di conto e prodotto OKX DEMO regionale.
- Ciclo ordini OKX DEMO avviabile localmente, con conferma esplicita, ledger PostgreSQL separato, chiavi opzionalmente protette da DPAPI, stop allegato FOK, riconciliazione REST e prova del canale ordini privato.
- Overview 1H combina osservazioni al minuto già salvate in PostgreSQL e tick recenti. I vuoti reali nel feed restano visibili nel grafico.

## R2 Intelligence — candidato
- Completati percorsi direzionali condizionali per i sei factor, con score netto ponderato per copertura e astensione esplicita. Aggiunti BLS API e calendario, BoJ, Bitcoin Core, Ethereum Foundation e SEC.
- Timeline con associazione prudente per concordanza di fatti, testo e tempi. L'incertezza dell'estrazione è visibile e la diffusione resta fuori dallo score.
- Esiti a 30 minuti da prezzi point-in-time, report di affidabilità, benchmark netto, varianza, turnover, MAE/MFE campionati e coorti per regime e factor. Filtro R2 sugli ingressi automatici PAPER disponibile solo con opt-in.
- Verifica ZIP con manifest e checksum, percorso cumulativo da R2-Replay e osservazione read-only con report redatto.
- Rollback da un dump R2-Replay selezionato esplicitamente, con avvio su un nuovo database che ripristina la revisione Alembic e i privilegi minimi.
- Raggruppate le riprese con riferimento esplicito a una fonte primaria acquisita. La timeline mostra l'orario originale e mantiene la copertura per testata. Aggiunti replay sintetici e controlli PostgreSQL point-in-time per l'ingresso tardivo.
- Attivati i feed RSS OpenAI, CoinDesk e Decrypt. La copertura stampa resta visibile per testata in osservazione. La diagnostica RSS distingue errori HTTP, timeout, connessione, formato e persistenza.
- Aggiunto `STOP_PAPER.bat` per arrestare con doppio clic l'istanza PAPER della cartella corrente.
- Selezionato Qwen3 1.7B Q4_K_M con i parametri della baseline. Il prompt distingue la rilevanza per Bitcoin dalla centralità del fatto e dall'affidabilità dell'estrazione, anche per i collegamenti macro indiretti.
- Allineati README e guide al collaudo PAPER già avviato sullo Xeon. Registrate le prove preliminari dei feed candidati e le verifiche di replay ancora aperte.
- Overview mostra segnali e storico allineato al grafico BTC; Markets mostra book, spread e confronto per fascia settimanale.
- I riferimenti storici sono letti da PostgreSQL durante la sessione e il loro impatto è registrato nel target shadow.
- Intelligence opt-in con fonti news/RSS, indicatori di contesto, estrazione Ollama, schema di audit PostgreSQL e pannello di osservazione.
- Aggiunti test per ritardo delle news, movimenti estesi, rifiuto di estrazioni non validate, dati macro mancanti e calibrazione fuori campione.
- CI Linux vincolata al runner Ubuntu 24.04 con client PostgreSQL 16 corrispondente al servizio di test.

## 0.1.0-paper — 2026-10-25
- Gate software verificati: 25 pytest su Linux e Windows, restore isolati, wizard PowerShell 5.1 con configurazione esistente, 2 Vitest e 2 browser desktop/mobile. Evidenze e limiti in STATUS/ACCEPTANCE.
- Implementato core PAPER, ledger PostgreSQL separati, rischio indipendente, feed OKX EEA con discovery e fixture esplicita.
- Aggiunti partial fills, fee/slippage, stop simulati, reverse durabile, idempotenza e riconciliazione al riavvio.
- Realizzata UI React con sette sezioni, grafici osservati, controlli PAPER, stato feed e diagnostica.
- Implementati wizard Windows riprendibile, launcher, script operativi, backup/restore isolato e aggiornamenti a tag PAPER espliciti.
- Aggiunti test Python/PostgreSQL, frontend/browser e CI Linux/Windows; release ZIP generata dopo i gate su main.
- Verificata una connessione WebSocket pubblica reale al prodotto EEA; aggiunto percorso CI Windows del wizard con configurazione esistente, senza apertura browser.
- Corretti header accessibili delle tabelle e fixture temporali monotone per Windows; aggiunte regressioni per drawdown, stop parziali e idempotenza oltre la finestra runtime.
- Supportati percorsi Windows Unicode, normalizzati dal wizard; bootstrap rifiuta server PostgreSQL precedenti alla versione 16.
- KPI sconosciuti esplicitamente vuoti quando il ledger non è riconciliato; cambio valuta settlement bloccato senza database PAPER separato.
- LIVE disabilitato; AI e recovery unattended rimandati alle rispettive fasi. Prove successive sullo Xeon registrate in [ACCEPTANCE](ACCEPTANCE.md).

## Preparazione del progetto — 2026-10-25
- PR #1 già integrata in main; rimosse le istruzioni obsolete che chiedevano di approvarla.
- Nuova identità visiva BTC Quant OS, README di prodotto e concept del terminale chiaramente etichettato.
- START_HERE e tre prompt autosufficienti: nessun contratto comune da incollare separatamente.
- Mandato operativo autonomo: branch, test, PR e merge gestiti dall'agente dopo le verifiche.
- Requisito first_run/update per ridurre le operazioni manuali sul server; script ancora da implementare in R1.

### Preparazione precedente
- Aggiunti AGENTS.md e documenti STATUS, ARCHITECTURE, DEVELOPMENT e OPERATIONS.
- Documentato stato iniziale reale: nessuna applicazione o CI implementata.
- Definito flusso per aggiunta, modifica, rimozione e rilascio delle funzioni.
- README aggiornato con il punto di ingresso e le responsabilità.
- Nessun cambiamento a LICENSE. Nessun codice trading o accesso a fondi reali.

## Base iniziale
- main: fb7f89e46057f035c35e48a180264451ef0ce6f8.
- README minimo e licenza MIT.
