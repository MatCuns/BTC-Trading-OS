# Procedura server — PAPER su Windows

## R3.4 • START.bat

Usa lo ZIP compilato e un account Windows normale con Python 3.12 x64 e Tcl/Tk. La cartella standard è `C:\BTC-Quant-OS-R34`. Se .env è già presente, START usa la configurazione locale. Senza .env cerca R33, R32, R31 e R3 nelle rispettive cartelle standard, in quest'ordine. Per percorsi personalizzati usa prima `scripts\upgrade_r3.ps1 -Previous 'D:\percorso' -NoBrowser -Demo`. Senza configurazione precedente parte il wizard per PostgreSQL locale. Usa due cartelle esistenti distinte per dati e backup.

L'importazione conserva i parametri di rischio e la chiave FRED esistente, applica il profilo di prova e copia la chiave del database DEMO in .runtime con ACL locali. Se la vecchia cartella ha un PID, un lock di sessione o uno stop pendente, completa il recupero lì. Chiavi in conflitto bloccano la copia. I report rimangono nelle cartelle di origine. Un nuovo avvio inizia una nuova finestra di osservazione.

Al riavvio le dipendenze installate e gli asset presenti vengono riutilizzati. Da sorgenti la prima compilazione richiede Node e npm. Con la distribuzione compilata la dashboard è inclusa. Un processo già avviato deve appartenere alla stessa installazione. Se manca Tcl/Tk aggiungilo modificando l'installazione di Python. Usa gli appunti della sessione Windows remota, verifica i conteggi e nascondi i valori prima di condividere lo schermo. Annulla lascia il servizio dati attivo e non annulla uno stop pendente.

Per tornare a R3.3 completa STOP_DEMO e STOP_PAPER, verifica direttamente posizione e ordini DEMO e conserva i backup. Riparti dalla vecchia cartella con la chiave dello stesso database. Lo schema è invariato. Se il database DEMO è stato creato soltanto in R3.4, prima di riutilizzarlo ripristina la chiave corrispondente con accesso limitato al tuo utente e SYSTEM. Non avviare le due versioni insieme.

## R3.3 • Procedura DEMO e recupero

L'avvio dedicato importa la prima configurazione disponibile in `C:\BTC-Quant-OS-R32`, poi R31, poi R3. La copia originale resta intatta. Per percorsi personalizzati usare `scripts\upgrade_r3.ps1 -Previous 'D:\percorso' -NoBrowser` prima di START_DEMO_30H. L'installazione richiede la porta 8765 e PostgreSQL locale. Il ruolo non amministrativo btc_forward_owner possiede il nuovo database btc_demo_forward. Conserva separatamente backup di questo database e `.runtime\demo-db.key` protetta dalle ACL. In caso di conflitto ripristina la chiave locale associata. L'avvio rifiuta di sovrascrivere un ruolo o database esistente. Non condividere mai la cartella di installazione, il file di configurazione o la chiave del database.

La console richiede credenziali OKX a ogni avvio. Il servizio dati avviato dal BAT resta in INTERNAL_PAPER con kill inserito. Il runner acquisisce un lock PostgreSQL e blocca le scritture PAPER tramite `.runtime\demo.lock`. Usa esclusivamente il BAT di stop DEMO per chiedere la chiusura. Un flag `demo.stop` sopravvive alle interruzioni. La chiusura controllata cancella ordini di lavoro riconosciuti, riduce la posizione riconciliata e verifica l'assenza di stop residui. Se il portafoglio non torna o l'ordine è ignoto, controlla direttamente il conto DEMO. Il flag da solo non liquida nulla a processo spento.

Dopo una caduta controlla ordini, stop e posizione in Trading demo. Per il solo rientro flat, esegui STOP_DEMO prima di riaprire START_DEMO_30H nella stessa cartella. Inserisci credenziali dello stesso conto. Un nuovo avvio ricontrolla il journal e avvia una nuova finestra di evidenza. Un POST incerto richiede riscontro con il suo ID originale. Il watchdog interno blocca le nuove entrate su errori, prova a riconnettere il canale privato e dopo 90 secondi di errore continuativo richiede la riduzione della posizione riconciliata quando l'API lo consente. Nessun riavvio autonomo dopo crash di Windows. Non cancellare i file di stato per aggirare blocchi.

### Lettura del report

La pagina si aggiorna ogni tre secondi. Il ciclo REST attende fino a dieci secondi fra le interrogazioni e può svegliarsi sugli eventi privati. Un intervallo oltre 45 secondi fra campioni invalida la continuità. Lo ZIP contiene summary.json ed events.jsonl con posizioni, equity USD, prezzi, ID ordini, decisioni, motivi di astensione e contatori delle fonti. I dati sono sensibili anche in demo. Il browser può essere chiuso. L'arresto normale aggiunge stopped.zip.

- FAIL registra errori di esecuzione o di monitoraggio nella finestra. Controlla errors e l'orario degli eventi.
- INCOMPLETE indica evidenze mancanti, guasti parziali o condizioni ancora irrisolte. Per PASS servono REST, WS privato con ordine proprio, DB, feed, ticker DEMO, leva e commissioni, strategia pronta, estrazione Ollama valida durante la prova, GPU intera osservata senza offload, News con contributo, apertura e chiusura eseguite e stop confermato. Una fonte degradata alla scadenza, una disconnessione WS, un buco nelle decisioni o un invio incerto impediscono PASS. Per FRED abilitata serve anche una lettura riuscita.
- Le voci NOT_OBSERVED per stop scattato, fill parziali, cancellazioni, riconnessioni e cambi di decisione dovuti alle news restano visibili anche in caso di PASS. I fattori opzionali disabilitati sono elencati in inputs. La rilevazione della GPU è periodica. Non certifica ogni inferenza.
- Il checkpoint a 198 ore copre la finestra cumulativa, con gli orari delle due fasi nel registro. La variazione di equity include anche eventuali interventi esterni. Le commissioni riportate per ordine possono essere parziali. Nessun risultato promuove automaticamente la strategia a LIVE.

## Profilo Windows R3.2

In una nuova cartella `UPGRADE_R3.bat` cerca `C:\BTC-Quant-OS-R31\.env` e poi `C:\BTC-Quant-OS-R3\.env`. Per scegliere una fonte diversa specificare `-Previous` come sotto. Conserva connessione, percorsi, feed e limiti di rischio. Modifica solo la copia. Con un file già presente nella nuova cartella riprende la configurazione senza sovrascriverla. Verificare che variabili di processo Windows non prevalgano sui valori locali. Il profilo imposta

```dotenv
BTC_PAPER_STRATEGY=multifactor
BTC_STRATEGY_ENABLED=false
BTC_INTEL_ENABLED=true
BTC_INTEL_OLLAMA_ENABLED=true
BTC_INTEL_OLLAMA_CPU_ONLY=false
BTC_INTEL_PAPER_FILTER_ENABLED=false
BTC_INTEL_X_BUDGET_ACCEPTED=false
```

L'opzione CPU_ONLY disattivata permette l'uso della GPU senza garantirne il caricamento integrale. L'uso di FRED dipende dalla chiave locale e dai dati disponibili. Servono almeno 21 rendimenti giornalieri allineati. Senza consenso con data certa Macro può restare privo di punteggio. Il vecchio filtro di timing è incompatibile con mf1. Un avvio da sorgente senza profilo usa reference.

Il monitor legge le API locali ogni cinque minuti e riepiloga le ultime 30 ore. Il tempo osservato e il numero di campioni attivi sono distinti. Un riavvio del motore non riabilita gli ordini. Un'interruzione del monitor richiede una nuova finestra per ottenere 30 ore complete. Conservare i report in locale e fuori da Git. Nessuna chiave OKX richiesta. [Istruzioni](START_HERE.md).

## Aggiornamento R3.1

Usare la [procedura R3.1](START_HERE.md) a istanza ferma. Il BAT legge solo la configurazione precedente e conserva il database. Per una cartella di partenza diversa usare `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\upgrade_r3.ps1 -Previous 'D:\VecchiaR3'`. Se nella nuova cartella esiste già .env, il wizard la conserva. Impostare eventualmente `BTC_INTEL_FRED_KEY` solo in locale. Serve una chiave personale FRED, senza credenziali OKX. Per il rollback arrestare la nuova istanza, verificare i task di avvio e tornare alla precedente mantenendo un solo processo per DB.

Con FRED attivo controllare in Intelligence le serie mancanti e i rendimenti allineati. Occorrono almeno 21 rendimenti comuni per le stime di correlazione. I fine settimana e l'assenza di dati possono limitare la copertura. In caso di 403 il feed generale BLS rimane visibilmente degradato. I tentativi alternativi usano i feed CPI ed Employment Situation. Senza prossima data ICS la [API FRED release dates](https://fred.stlouisfed.org/docs/api/fred/release_dates.html) fornisce solo il giorno delle release 10 e 50. Per la sorpresa macro servono anche dati strutturati con consenso registrato prima della pubblicazione.

Un errore di persistenza blocca gli ingressi. Controllare last_fault, log applicativo e salute DB prima della riconciliazione al riavvio. Esaminare lo stato del watchdog e .runtime/last-recovery.json. Se Windows nasconde il percorso del processo, usare lo stesso livello di privilegi ed evitare la terminazione manuale di PID non verificati.

## Collaudo R3 Windows e OKX DEMO

- `scripts/watchdog.ps1 -Once` ispeziona il servizio e scrive un esito redatto. Il task `scripts/install_tasks.ps1 -Boot` richiede un account Windows con accesso alla stessa installazione e diritto di eseguire il task all'avvio. Il watchdog controlla ogni 30 secondi e prova a recuperare solo un processo PAPER gestito dopo tre controlli falliti e la verifica dello schema PostgreSQL. `STOP_PAPER.bat` lo mette in pausa. Un avvio manuale riprende la normale operatività. `scripts/install_tasks.ps1 -Boot -Remove` rimuove il task. Il collaudo a boot senza login va registrato sullo Xeon.
- `scripts/prune_market.ps1` mostra l'età del tick più vecchio e il cutoff. `-Apply` richiede credenziali locali di manutenzione e applica un lotto fino a 10.000 righe. `-Batches` imposta fino a 12 lotti per invocazione. Verificare un backup prima di applicare. PostgreSQL normalmente riutilizza lo spazio dopo vacuum. La dimensione fisica del file può rimanere invariata. Vedere la [guida PostgreSQL](https://www.postgresql.org/docs/16/routine-vacuuming.html).
- `scripts/check_okx_demo.ps1 -Instrument <ID>` interroga un conto DEMO regionale con chiavi DEMO Read inserite localmente. Restituisce visibilità dello strumento, possibilità di leggere il conto e conteggio di posizioni e ordini pendenti. Il controllo è read-only e l'esito sul conto effettivo richiede verifica locale.

Il test ordini DEMO è un percorso locale separato. Predisporre esplicitamente un database PostgreSQL locale vuoto con nome che inizia per `btc_demo_`, di proprietà di un ruolo dedicato distinto da quello PAPER. Inserire localmente il suo URL (`postgresql+psycopg://…`) e le credenziali OKX **DEMO** Read/Trade senza permesso Withdraw. Il conto DEMO deve essere in Futures mode, net mode e consentire lo specifico BTC X-Perp in marginazione isolata.

1. `scripts/demo_orders.ps1 -Action Init -Instrument <ID>` crea le tabelle nel database DEMO. Il comando rifiuta il database PAPER e le installazioni con schemi operativi esistenti.
2. `scripts/demo_orders.ps1 -Action Status -Instrument <ID> -CheckStream` verifica saldo/posizioni e iscrizione al WS privato DEMO. Il journal usa REST come riferimento per i fill cumulativi, incluso dopo un riavvio. `-Remember` conserva sul PC le credenziali con DPAPI per l'utente Windows corrente. I segreti passano su stdin e il report esclude chiavi e ID conto.
3. Per un'apertura esplicita, usa `-Action Open` con `-ClientId`, `-Side`, `-Quantity`, `-LimitPrice` e `-Stop`. Digita `OKX DEMO` nella conferma. L'ordine di apertura è FOK e include uno stop allegato. Usa la quantità minima del prodotto e un nuovo ID per ogni intenzione. Un timeout lascia l'ID nel journal. Rieseguire `Status` per riconciliare il comando, senza creare un secondo ID. La disponibilità del prodotto e la verifica dello stop sul conto sono parte del collaudo.
4. `-Action Cancel -ClientId <ID_CANCEL> -TargetId <ID_ORDINE>` annulla un ordine DEMO noto e ancora attivo. `-Action Reduce` con `-ClientId`, `-Side`, `-Quantity` e `-LimitPrice` invia una riduzione IOC reduce-only della posizione osservata. Controlla quantità residua e stop dopo un fill parziale. Se la posizione è flat e resta un algo pendente, rimuovilo consapevolmente nell'interfaccia OKX DEMO prima di una nuova apertura.

Se OKX o il ledger sono incoerenti, conserva il report redatto e gli ID degli ordini. La modalità PAPER continua sul proprio database. Per tornare alla build R2, ferma R3 dal suo BAT e riavvia dalla cartella R2 salvata. Lo schema PAPER è ancora `0002`. Il database DEMO resta separato.

Per passare da R2-Replay al candidato cumulativo usa [START_HERE](START_HERE.md#unico-collaudo-da-r2-replay). Le istruzioni di prima installazione qui sotto si riferiscono alla release stabile R1.

## Prima installazione: ingresso unico

1. Scarica l'asset **BTC-Quant-OS-v0.1.0-paper.zip** dalla [release PAPER](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.1.0-paper). Estrai tutto, per esempio in `C:\BTCQuantOS`; evita cartelle condivise. Non eseguire lo script dentro lo ZIP.
2. Fai doppio clic su **START_PAPER.bat**. Tieni aperta la finestra: se manca un prerequisito, indica un solo passo preciso con il link ufficiale. Eseguilo e riapri lo stesso BAT; i passaggi completati restano disponibili.
3. Indica due cartelle **già esistenti**, data_root e backup_root, preferibilmente su destinazioni fisiche diverse. Inserisci porta e amministratore PostgreSQL esistenti e la password localmente, nascosta. Il wizard crea un ruolo applicativo limitato e un database dedicato senza sovrascrivere omonimi.
4. Scegli **okx** per feed pubblico senza chiavi oppure **fixture** per simulazione sintetica offline. Si apre `http://127.0.0.1:8765`. Attendi il feed: solo dopo, se vuoi effettuare simulazioni, premi **Unlock PAPER execution**. Reference strategy resta OFF finché non attivi il toggle.

Non servono account/API key OKX per PAPER. Non è richiesta installazione preventiva per leggere il repository o sviluppare in cloud. Il wizard non installa Ollama, non espone servizi in rete, non formatta dischi e non rimuove Storj.

## Prerequisiti rilevati dal wizard

| Dipendenza | Fonte ufficiale / scelta |
| --- | --- |
| Windows x64 | Sistema esistente; nessuna modifica alla policy PowerShell globale |
| Python 3.12 x64 + launcher py | https://www.python.org/downloads/windows/ |
| PostgreSQL 16 o 17 | https://www.postgresql.org/download/windows/ ; includere command line tools, conservare password admin localmente |
| Node.js 22 LTS o 24 LTS | https://nodejs.org/en/download ; **solo checkout sorgente**. Lo ZIP release contiene già React compilato |
| Git | Solo per update di un checkout Git; non richiesto per avviare lo ZIP |

Gli installer ufficiali possono richiedere il consenso Windows. Il wizard non lo elude e non accetta contratti al posto tuo. Non assume winget. Se PostgreSQL è già presente, usa quell'istanza; non crearne una seconda. Per un'installazione PostgreSQL nuova seleziona nell'installer il data directory desiderato sul volume HDD.

**Percorsi:** data_root contiene log ed export applicativi. PostgreSQL conserva il `data_directory` della sua istanza, mostrato dal bootstrap; il wizard non trasferisce il cluster su un altro disco. Prima di affidarti allo storage ridondante, controlla che il cluster risieda davvero sul volume desiderato. backup_root non deve coincidere con data_root; due cartelle sullo stesso disco non costituiscono un backup separato.

## Ripresa dopo errore

Riapri START_PAPER.bat. `.runtime/setup-state.json` registra l'ultimo passo, `.env` esistente viene preservato. Un journal temporaneo locale protetto consente di completare un bootstrap interrotto dopo la creazione del ruolo/DB; la password amministrativa deve essere reinserita. Database/ruoli preesistenti senza questo journal sono rifiutati, mai sostituiti.

Non copiare `.env`, journal bootstrap o log grezzi in GitHub/chat. Se hai perso la configurazione di un database esistente, recuperala da un backup locale e verifica con l'amministratore; non cancellare il database per ripetere il wizard.

## Comandi operativi in ordine

Da PowerShell nella cartella estratta; ogni `-ExecutionPolicy Bypass` vale solo per il processo avviato:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\health.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\verify_release.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\doctor.ps1
```

Salute attesa: environment INTERNAL_PAPER, live_enabled false, database true, reconciled true. KILL_SWITCH è normale al primo avvio. STALE_FEED deve sparire dopo la prima quote valida; in caso contrario vedere System/feed message. Nessuna apertura mentre i gate sono bloccati. Se il DB si interrompe, correggi il servizio/configurazione, ferma e riavvia l'app: non esiste un retry cieco di ordini.

Nel candidato R2 fai doppio clic su **STOP_PAPER.bat** nella cartella dell'istanza da fermare. Negli ZIP precedenti, oppure da PowerShell, usa questo comando dalla stessa cartella:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop.ps1
```

Il processo viene identificato tramite PID, percorso Python e command line; nessun kill indiscriminato. Al riavvio, ordini PAPER pendenti vengono cancellati, posizione già persistita mantenuta, kill switch ON e strategia OFF.

## Feed e impostazioni

Modifica localmente `.env` con app ferma. Esempi in `.env.example`. `BTC_FEED_MODE=fixture` è sempre sintetico ed etichettato; nessun fallback nascosto. In caso di più prodotti, usa `BTC_INSTRUMENT_ID` con l'ID indicato dalla discovery; non inserire uno swap come sostituto. Le modifiche a limiti/fee richiedono riavvio. La strategia si abilita dalla UI; il flag di ambiente non è un'autorizzazione a riprendere trading dopo un riavvio.

La quantità in tabella è in contratti, non BTC: nozionale = contratti × contract_btc × prezzo. Il capitale iniziale di 10.000 unità è simulato, senza versamenti. Il target predefinito 0,25x con stop 1% è solo un esempio PAPER. Riduci il target se il rischio rifiuta l'ordine; non allargare i limiti per far sparire l'errore.

## Backup e restore non distruttivo

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\restore_check.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\restore_check.ps1 -Full
```

Il primo crea un dump PostgreSQL nei percorsi scelti. Il secondo verifica che l'archivio sia leggibile, **non** prova un restore completo. `-Full` richiede l'admin locale via stdin e ripristina solo in un **nuovo** DB `btc_restore_check_*`, controllando runtime e fill. Non sostituisce e non elimina database; il DB di prova rimane per revisione locale. La CI prova un restore completo su DB isolati Linux/Windows, distinto dal tuo disco/server.

Il dump applicativo include paper, system e market. Conserva a parte `.env` protetto: il dump non include credenziali, ruoli cluster o schemi LIVE. Restore operativo e riallineamento delle credenziali richiedono un piano separato. Per esportare eventi market oltre 30 giorni senza cancellarli: `.\.venv\Scripts\python.exe -m btc_os.cli archive`. Nessun pruning distruttivo automatico; sorvegliare spazio disco.

## Update e rollback

Su checkout Git: doppio clic UPDATE_PAPER.bat. Accetta solo un tag PAPER pubblicato, verifica origin e working tree pulito, effettua backup/check archivio, ferma app, seleziona il tag esatto, reinstalla dipendenze, ricompila la UI e verifica. Non si aggiorna a ogni push e non avvia LIVE. R1 usa solo migrazione 0001; upgrade di schema futuri richiedono uno step admin dedicato.

Per aggiornare da ZIP, estrai la release in una nuova cartella, conserva la vecchia e copia solo `.env` localmente. Avvia il nuovo `START_PAPER.bat` dopo l'arresto della vecchia app. In Git lo script salva `.runtime/rollback-commit.txt` e ripristina il codice precedente se l'avvio fallisce. Ripeti `START_PAPER.bat` per ricompilare. Il rollback del codice lascia i dati alla revisione corrente.

### Rollback da R2 Final RC a R2-Replay

Ferma R2 Final RC. Dalla cartella del candidato ripristina il dump esatto creato prima di avviarlo. Sostituisci `<dump>` con il nome del file che ha restituito `backup.ps1`.

```powershell
.\STOP_PAPER.bat
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\restore_check.ps1 -Full -PrepareR2 -Archive 'D:\BTC-Backup\<dump>.dump'
```

Il percorso prepara un nuovo database `btc_restore_check_*` con la revisione `0002` e i privilegi dell'utente applicativo esistente. Quando l'output riporta `r2_runtime_prepared: true`, salva una copia locale protetta del `.env` di **R2-Replay**. Nel `.env` di R2-Replay sostituisci solo il nome del database alla fine di `BTC_DATABASE_URL` con il `test_database` restituito. Avvia `START_PAPER.bat` da R2-Replay e controlla riconciliazione e kill switch. Il database operativo originale rimane disponibile con i dati acquisiti dal candidato. R2-Replay riparte dalla fotografia del dump.

## Avvio al logon e diagnosi

`install_tasks.ps1` crea, solo su invocazione esplicita, un task al logon dell'utente con privilegi limitati. Nessuna password amministrativa o task SYSTEM. Rollback: `install_tasks.ps1 -Remove`. Non eseguirlo durante i test. Il boot senza logon e recovery unattended completo appartengono a R3.

`doctor.ps1` produce `.runtime/doctor-redacted.json` con campi ammessi; `verify_release.ps1` esegue smoke DB e health. I log JSON ruotano in `data_root/logs`, massimo 5MB × 6 file; gli output di processo restano in `.runtime`. Non allegare log grezzi: invia solo doctor-redacted.json dopo averne letto il contenuto. Completa [ACCEPTANCE](ACCEPTANCE.md) prima di dichiarare collaudato il server.


## R2 Intelligence sul server PAPER

R2 è in collaudo sullo Xeon. Lo ZIP del candidato con SHA-256 è nell’artifact `r2-windows-candidate` dei run [GitHub Actions](https://github.com/MatCuns/BTC-Trading-OS/actions) che completano il job frontend. Per migrare una macchina ancora su R1, eseguire backup e restore isolato prima di fermare R1. Estrarre il candidato in una nuova cartella, copiare la configurazione locale protetta e, dopo l'installazione dell'ambiente R2, eseguire esplicitamente `scripts/migrate_intelligence.ps1` con la password admin locale. Riavviare `START_PAPER.bat` usando una sola istanza per ledger. Il backup R2 include lo schema `intel` quando presente. Per tornare allo ZIP R1 dopo la migrazione, il suo smoke test richiede un database alla revisione R1. Usare un ripristino isolato del dump pre-migrazione e verificare quanto raccolto dopo il backup prima di riallineare eventuali dati.

Per abilitare la modalità osservazione impostare `BTC_INTEL_ENABLED=true` in `.env` e riavviare. Usare **Intelligence** per vedere fonti, shadow e ritardi. La modalità fixture esclude connessioni di intelligence esterne. Con OKX il candidato include Fed, BLS, BEA, BCE, Coinbase Status, OpenAI, CoinDesk e Decrypt. In **Model quality and source health** la voce RSS indica l'esito del download; un errore distingue codice HTTP, timeout, connessione, formato o persistenza. Dopo il primo errore il feed riprova dopo due intervalli di polling. La [copertura news](NEWS_SOURCES.md) riporta i feed e i profili X candidati.

Ollama è già installato sullo Xeon, dove è stato selezionato Qwen3 1.7B Q4_K_M con i [parametri documentati in STATUS](STATUS.md#modello-locale-scelto). Su una nuova macchina è facoltativo e si può installare da [Ollama per Windows](https://ollama.com/download/windows). Il comando seguente scarica e valuta `qwen3:1.7b` con Ollama avviato su loopback.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_ollama.ps1 -Pull -Benchmark
```

Per impostare il volume modelli prima del download, passare `-ModelsPath` con una cartella esistente e riavviare l'app Ollama. Il report del benchmark indica quantizzazione, digest, validità JSON, accuratezza del tipo, latenze e memoria.

Per il collaudo sullo Xeon con il modello già installato, imposta `BTC_INTEL_ENABLED=true` e `BTC_INTEL_OLLAMA_ENABLED=true` nella configurazione locale del candidato. Lascia `BTC_INTEL_OLLAMA_CPU_ONLY=false` per consentire l'offload sulla GTX 1050 Ti. Riavvia PAPER e verifica lo stato del modello in **Intelligence** e l'offload con `ollama ps` mentre vengono elaborate le notizie. Per provare il fallback CPU usa `-CpuOnly` nel benchmark oppure `BTC_INTEL_OLLAMA_CPU_ONLY=true` nel runtime. Un timeout del modello lascia osservazioni in coda per un tentativo successivo.

Gli input facoltativi sono `BTC_INTEL_FRED_KEY` per dati FRED giornalieri e `BTC_INTEL_MACRO_PATH` per uno snapshot JSON locale da un provider autorizzato. Il formato macro è un array con `release_id`, `series`, `source`, `scheduled_utc` e facoltativi `published_at`, `consensus_asof`, `actual`, `consensus`, `previous`, `revision`, `surprise_scale`. Senza consenso osservabile prima della pubblicazione il campo sorpresa rimane vuoto.

X resta disabilitato finché non sono impostati token locale, `BTC_INTEL_X_BUDGET_ACCEPTED=true`, `BTC_INTEL_X_ACCOUNTS` con ID numerici in un array JSON e `BTC_INTEL_X_MONTHLY_REQUESTS` maggiore di zero. Impostare anche il limite di spesa nel pannello del provider. Il limite locale conta chiamate, non costi: include tentativi falliti e persiste tra riavvii. Post X e quote restano non confermati e non influenzano lo shadow. Nessuna chiave va copiata su GitHub.

La calibrazione offline si esegue con `.venv\Scripts\python.exe scripts\intelligence_calibration.py outcomes.jsonl`. Il JSONL richiede `timestamp`, `outcome_known_at`, `score` e `priced_in` booleano. Gli esiti si costruiscono da un orizzonte esplicito e dal movimento residuo al netto dei costi. Il report cronologico è di ricerca e non abilita automaticamente probabilità nel motore.

In esecuzione R2 registra anche esiti a 30 minuti a partire da osservazioni già salvate. Consultare [DECISIONS](DECISIONS.md#decisioni-r2) per la metodologia. L'opzione `BTC_INTEL_PAPER_FILTER_ENABLED=true` consente di limitare gli ingressi automatici della Reference Strategy in PAPER. Configurarla solo per una prova esplicita con procedura di [acceptance](ACCEPTANCE.md#collaudo-finale-sullo-xeon).

Il candidato con timeline raggruppata usa la revisione SQL 0002. Conserva un dump prima del collaudo in blocco. Per tornare a un candidato precedente dopo aver acquisito riprese con riferimenti, usa il dump pre-aggiornamento ripristinato in un database isolato: il vecchio parser dei documenti potrebbe rifiutare i nuovi metadati.


### Overview e Markets del candidato R2

Con `BTC_INTEL_ENABLED=true`, Overview aggiorna gli score a ogni ciclo di Intelligence, circa ogni minuto. Il cursore condiviso dei due grafici si può spostare anche con le frecce. Gli score mostrano la pressione direzionale e non sono probabilità. Markets mostra il book attuale e il confronto con lo storico SQL. Le settimane con campioni mancanti o con sessioni diverse sono escluse. Se lo storico non copre almeno tre settimane omologhe, la dashboard mostra copertura insufficiente e il profilo non forza FLAT. Per passare da un precedente candidato R2 già a revisione 0002 basta sostituire i file in una nuova cartella con la procedura ZIP; la revisione del database non cambia.
