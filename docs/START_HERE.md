# Matteo: inizia da qui

## R3.4 • Ordini automatici su OKX DEMO

1. Prepara un conto **Trading demo EEA dedicato** con saldo USD simulato, modalità Futures, posizioni nette, margine isolato e leva 1× sul contratto DEMO **BTC-USD_UM_XPERP-310328**. Parti senza altre posizioni, ordini o stop. Usa una chiave DEMO nuova con Leggi e Trading, senza prelievi. Revoca le credenziali esposte. Il programma lascia invariate le impostazioni del conto.
2. Se aggiorni da R3.3, termina la sessione con STOP_DEMO.bat se attiva, attendi STOPPED_FLAT e controlla su OKX DEMO che non restino posizioni o ordini. Se hai solo avviato il servizio dati, lascia PAPER bloccato e flat. Ferma watchdog e servizio con STOP_PAPER.bat. Conserva la vecchia cartella e il backup. Lascia PostgreSQL e Ollama con qwen3:1.7b disponibili.
3. Estrai lo [ZIP compilato R3.4](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.3.4-live-gated) in una cartella nuova, ad esempio `C:\BTC-Quant-OS-R34`. Apri **START.bat** come utente normale. Il vecchio START_DEMO_30H.bat richiama lo stesso avvio. Il servizio dati resta bloccato in PAPER.
4. Su Windows x64 servono Python 3.12 con Tcl/Tk, PostgreSQL locale e Internet. Alla prima installazione segui la procedura per dati e backup. In aggiornamento il launcher importa la configurazione precedente e riutilizza la chiave locale del database DEMO se presente. Inserisci FRED se richiesto e facoltativamente premi Invio per saltarlo. La password postgres serve per creare i database mancanti. Nella finestra incolla i tre valori OKX DEMO separatamente. Verifica i contatori e, se serve, seleziona **Mostra tutto in chiaro**. **Avvia DEMO** autorizza ordini simulati automatici dopo i controlli. Con uno stop pendente compare **Gestisci stop**. Annulla lascia attivo il servizio dati. Non sbloccare PAPER.
5. Segui [il conto DEMO](http://127.0.0.1:8765/demo) e confrontalo con Trading demo in OKX. Il terminale principale conserva le sue cifre PAPER separate. Il primo segnale richiede 60 campioni validi, circa un'ora da un avvio a freddo. La strategia può restare flat. Non forzare operazioni per superare la prova.
6. Lascia il PC acceso, senza sospensione e con la console aperta. I report sono nella cartella della release sotto `.runtime\demo\<sessione>`. A 30 ore leggi `30h.zip`. Solo PASS consente altri sette giorni di ingressi automatici. A 198 ore trovi `30h_plus_7d.zip`. Con FAIL o INCOMPLETE e alla fine dei sette giorni restano monitoraggio e gestione delle uscite. LIVE resta escluso.
7. Per terminare usa **STOP_DEMO.bat** e aspetta **STOPPED_FLAT**. Controlla il conto DEMO, poi ferma il servizio dati con STOP_PAPER.bat. Se la console è caduta verifica subito le protezioni su OKX DEMO e segui [recupero e criteri](OPERATIONS.md). Condividi solo lo ZIP dei risultati dopo aver verificato i dati simulati.

Le istruzioni da R3.2 in giù riguardano le versioni storiche.

## R3.2 • Un solo collaudo PAPER da R3.0 o R3.1

1. Scarica lo [ZIP compilato e il checksum](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.3.2-live-gated). Estrai in una cartella nuova, per esempio `C:\BTC-Quant-OS-R32`. Node non serve.
2. Sulla vecchia istanza disattiva la strategia e blocca gli ingressi. Verifica le posizioni e gli ordini PAPER. Ferma il vecchio watchdog e gli avvii pianificati. Esegui `STOP_PAPER.bat` con lo stesso account e livello di privilegi dell'avvio. Conserva la cartella e un backup verificato.
3. Lascia PostgreSQL e Ollama attivi con `qwen3:1.7b` disponibile. Nella nuova cartella usa `UPGRADE_R3.bat`. Importa il file di configurazione di R31, se presente nel percorso standard, altrimenti di R3. Inserisci una chiave FRED personale nel campo nascosto oppure premi Invio per conservare quella già presente. La procedura è riprendibile. Vedi [operazioni](OPERATIONS.md).
4. Controlla versione 0.3.2, INTERNAL PAPER, DB riconciliato, feed pubblico OKX fresco, strategia Multifactor spenta, kill inserito e LIVE disabilitato. Verifica in Intelligence Ollama e le fonti. Per il test parti senza ordini o posizioni. Seleziona Multifactor strategy e poi Unlock PAPER execution. I campi di ordine manuale vanno lasciati stare.
5. Avvia `TEST_PAPER_30H.bat`. Lascia bot e monitor accesi. Dopo 60 campioni validi iniziano i confronti. In System puoi visualizzare le decisioni e la stima sui target. In Analytics trovi i risultati degli eseguiti. Il monitor scrive `PAPER_trial_…Z.zip` accanto al BAT. Condividi solo lo ZIP del report. Contiene anche equity e costi simulati. Se il monitor si interrompe resta il file dei campioni nella sottocartella.
6. Il monitor opera in sola lettura. Alla scadenza la strategia resta nello stato corrente. Se vuoi terminare la prova, disattivala, blocca gli ingressi e verifica le eventuali posizioni e gli ordini ancora aperti. Il kill switch da solo non liquida la posizione.

Le sezioni sottostanti descrivono i collaudi precedenti e le procedure separate. Per il test R3.2 basta la sequenza sopra.

## Collaudo della build R3 sullo Xeon

1. Scarica ZIP e checksum `v0.3.1-live-gated` dalla [release R3](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.3.1-live-gated). Confronta `Get-FileHash .\BTC-Quant-OS-v0.3.1-live-gated.zip -Algorithm SHA256` con il `.sha256`.
2. Nella cartella R2, esegui `STOP_PAPER.bat`, `scripts\backup.ps1` e `scripts\restore_check.ps1`. Conserva la cartella e il dump. Estrai la build R3 in una cartella nuova, ad esempio `C:\BTC-Quant-OS-R3`, e copia solo `.env` da R2. PAPER riusa lo schema `0002`.
3. Lascia Ollama e Storj operativi. Avvia `START_PAPER.bat` con kill switch inserito e Reference Strategy OFF. Esegui `scripts\verify_release.ps1` e controlla `LIVE DISABLED`, riconciliazione DB, feed, Intelligence e grafico 1H dopo aver riaperto il browser.
4. Prova il watchdog Windows su una finestra di manutenzione e il percorso DEMO solo quando disponi di chiavi DEMO. Segui i [passi e il rollback R3](OPERATIONS.md#collaudo-r3-windows-e-okx-demo). L'istanza PostgreSQL PAPER conserva la revisione R2. La prova DEMO usa un database locale separato predisposto esplicitamente.

Se R3 non parte, fermalo con `STOP_PAPER.bat` e avvia dalla cartella R2 conservata. Avvia una sola istanza PAPER per database.

## Riferimento storico da R2-Replay

1. Scarica lo ZIP e il file `.sha256` dalla [prerelease R2 Final RC](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.2.0-r2-final-rc1). Confronta `Get-FileHash .\BTC-Quant-OS-v0.2.0-r2-final-rc1.zip -Algorithm SHA256` con il valore del file `.sha256`.
2. Nella cartella di **R2-Replay**, ferma l'app con `STOP_PAPER.bat`. Esegui il backup e controlla che sia leggibile. Conserva la cartella e annota il percorso del dump che il comando restituisce.
3. Estrai la cartella interna dello ZIP come `C:\BTC-Quant-OS-R2-FinalRC`. Copia solo `.env` da R2-Replay. Con Ollama avviato, fai doppio clic su `START_PAPER.bat`. Per PostgreSQL R2 a revisione 0002 il wizard riusa lo schema. Lascia kill switch inserito, Reference Strategy OFF e filtro sperimentale disattivato.
4. Verifica una volta Overview, Markets, Intelligence e System. Segui i [risultati attesi](ACCEPTANCE.md#collaudo-finale-sullo-xeon). Il feed deve essere OKX pubblico, LIVE spento e PostgreSQL riconciliato. Guarda motivi della diagnostica, timeline, valore dello score e contributi disponibili.
5. In PowerShell, esegui il report dalla nuova cartella con Storj attivo. Osserva un ciclo completo Asia/EU/US, almeno 24 ore durante una giornata feriale. Se inizi nel weekend, estendi la durata per attraversare il prossimo ciclo feriale.

Comandi per il punto 2, dalla cartella R2-Replay:

```powershell
.\STOP_PAPER.bat
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\restore_check.ps1
```

Continua solo se il dump è leggibile e il launcher conferma l'arresto. Comandi per il punto 5:

```powershell
Set-Location 'C:\BTC-Quant-OS-R2-FinalRC'
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\doctor.ps1 -ObserveHours 24
```

Il report scrive un campione ogni cinque minuti in `.runtime/r2-observations-redacted.jsonl`. Il file `.runtime/doctor-redacted.json` contiene l'ultima fotografia. Al prossimo messaggio allega questi due file e riporta stato PASS/FAIL/SKIP/NOT TESTED dei gate, conferma dello storico, eventuali errori e se il test sperimentale PAPER è stato eseguito. Tieni `.env`, backup e log grezzi in locale.

Se l'avvio fallisce, ferma il candidato con `STOP_PAPER.bat` e leggi la diagnostica. Per tornare a R2-Replay, usa il dump pre-aggiornamento e segui la [procedura di rollback su un database isolato](OPERATIONS.md#rollback-da-r2-final-rc-a-r2-replay).

## Prima installazione stabile R1 su un altro PC

**Sul server Windows: scarica ed estrai [lo ZIP della release PAPER](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.1.0-paper), poi fai doppio clic su `START_PAPER.bat`.**

Il wizard rileva Python/PostgreSQL e, se mancano, ti indica il link ufficiale e il singolo passo da completare. Riapri lo stesso BAT dopo l'installazione. Scegli localmente le cartelle dati/backup e inserisci la password PostgreSQL nascosta. Nessuna password va inviata qui.

Con lo ZIP pronto non serve Node.js; è necessario solo per compilare un checkout del codice sorgente. Non servono Docker, WSL, Ollama o un nuovo PC.

La UI si apre su http://127.0.0.1:8765 con **PAPER**, **LIVE DISABLED**, kill switch inserito e strategia OFF. Puoi vedere il mercato prima di abilitare le simulazioni. Se scegli fixture, i dati sono sintetici e indicati come tali.

I dettagli su prerequisiti, cartelle, errori, avvio/stop, update e backup sono in [OPERATIONS](OPERATIONS.md). Per collaudare una nuova macchina usa [ACCEPTANCE](ACCEPTANCE.md).

Per lo sviluppo, leggi [STATUS](STATUS.md) e [AGENTS](../AGENTS.md). Le prove DEMO e i gate operativi LIVE sono nella fase [R3](prompts/03_R3_OPERATIONS.md).
