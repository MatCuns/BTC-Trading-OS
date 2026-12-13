# Matteo: inizia da qui

## Da R3.0 a R3.1 su Windows

1. Scarica la [build compilata con checksum](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.3.1-live-gated). Estrai in una cartella nuova. Il pacchetto contiene già la UI.
2. Sulla vecchia istanza disattiva la strategia e blocca gli ingressi. Verifica posizioni e ordini simulati prima dello stop. Ferma il precedente watchdog o eventuali avvii pianificati e usa `STOP_PAPER.bat` con lo stesso account e livello di privilegi dell'avvio. Conserva la vecchia cartella e un backup verificato.
3. Dalla nuova cartella fai doppio clic su `UPGRADE_R3.bat`. Importa la configurazione da `C:\BTC-Quant-OS-R3`, permette di incollare la chiave FRED nel campo nascosto e avvia i controlli PAPER. Invio conserva la configurazione. Il percorso è riprendibile. Vedi [operazioni](OPERATIONS.md).
4. Controlla versione 0.3.1, DB riconciliato, kill inserito, strategia spenta e LIVE disabilitato. In System scegli una fine locale e togli Hide HOLD per esaminare le decisioni. In Analytics confronta gli intervalli effettivi. Verifica Intelligence e stato delle fonti. La configurazione dell'esecuzione resta manuale.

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
