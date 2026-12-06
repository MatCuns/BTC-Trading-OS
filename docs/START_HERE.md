# Matteo: inizia da qui

**Sei al collaudo di R2 Intelligence in PAPER.** Hai già provato il core di R1 sullo Xeon, incluso il ripristino isolato di un backup. Sul candidato R2 hai visto quotazioni OKX e i primi eventi RSS. Ollama è installato e hai scelto Qwen3 1.7B Q4_K_M.

## Unico collaudo da R2-Replay

1. Scarica l'artefatto `r2-final-rc-windows` del [run verificato su main](https://github.com/MatCuns/BTC-Trading-OS/actions/workflows/ci.yml?query=branch%3Amain). Estrai l'involucro Actions, confronta `Get-FileHash .\BTC-Quant-OS-v0.2.0-r2-final-rc1.zip -Algorithm SHA256` con il valore del file `.sha256` accanto allo ZIP.
2. Nella cartella di **R2-Replay**, esegui il backup e controlla che sia leggibile. Ferma R2-Replay con `STOP_PAPER.bat`. Conserva la cartella e il dump precedente.
3. Estrai la cartella interna dello ZIP come `C:\BTC-Quant-OS-R2-FinalRC`. Copia solo `.env` da R2-Replay. Con Ollama avviato, fai doppio clic su `START_PAPER.bat`. Per PostgreSQL R2 a revisione 0002 il wizard riusa lo schema. Lascia kill switch inserito, Reference Strategy OFF e filtro sperimentale disattivato.
4. Verifica una volta Overview, Markets, Intelligence e System. Segui i [risultati attesi](ACCEPTANCE.md#collaudo-finale-sullo-xeon). Il feed deve essere OKX pubblico, LIVE spento e PostgreSQL riconciliato. Guarda motivi della diagnostica, timeline, valore dello score e contributi disponibili.
5. In PowerShell, esegui il report dalla nuova cartella con Storj attivo. Osserva un ciclo completo Asia/EU/US, almeno 24 ore durante una giornata feriale. Se inizi nel weekend, estendi la durata per attraversare il prossimo ciclo feriale.

Comandi per il punto 2, dalla cartella R2-Replay:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\restore_check.ps1
.\STOP_PAPER.bat
```

Continua solo se il dump è leggibile e il launcher conferma l'arresto. Comandi per il punto 5:

```powershell
Set-Location 'C:\BTC-Quant-OS-R2-FinalRC'
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\doctor.ps1 -ObserveHours 24
```

Il report scrive un campione ogni cinque minuti in `.runtime/r2-observations-redacted.jsonl`. Il file `.runtime/doctor-redacted.json` contiene l'ultima fotografia. Al prossimo messaggio allega questi due file e riporta stato PASS/FAIL/SKIP/NOT TESTED dei gate, conferma dello storico, eventuali errori e se il test sperimentale PAPER è stato eseguito. Tieni `.env`, backup e log grezzi in locale.

Se l'avvio fallisce, ferma il candidato con `STOP_PAPER.bat` e leggi la diagnostica. Per tornare a R2-Replay dopo nuove righe R2, usa il dump pre-aggiornamento in un [database isolato](OPERATIONS.md#backup-e-restore-non-distruttivo). I nuovi metadati possono essere incompatibili con i parser precedenti. Il software, la macchina e la validazione statistica hanno gate separati.

## Prima installazione su un altro PC

**Sul server Windows: scarica ed estrai [lo ZIP della release PAPER](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.1.0-paper), poi fai doppio clic su `START_PAPER.bat`.**

Il wizard rileva Python/PostgreSQL e, se mancano, ti indica il link ufficiale e il singolo passo da completare. Riapri lo stesso BAT dopo l'installazione. Scegli localmente le cartelle dati/backup e inserisci la password PostgreSQL nascosta. Nessuna password va inviata qui.

Con lo ZIP pronto non serve Node.js; è necessario solo per compilare un checkout del codice sorgente. Non servono Docker, WSL, Ollama o un nuovo PC.

La UI si apre su http://127.0.0.1:8765 con **PAPER**, **LIVE DISABLED**, kill switch inserito e strategia OFF. Puoi vedere il mercato prima di abilitare le simulazioni. Se scegli fixture, i dati sono sintetici e indicati come tali.

I dettagli su prerequisiti, cartelle, errori, avvio/stop, update e backup sono in [OPERATIONS](OPERATIONS.md). Per collaudare una nuova macchina usa [ACCEPTANCE](ACCEPTANCE.md).

Per lo sviluppo, leggi [STATUS](STATUS.md) e [AGENTS](../AGENTS.md). Le prove DEMO e i gate operativi LIVE sono nella fase [R3](prompts/03_R3_OPERATIONS.md).
