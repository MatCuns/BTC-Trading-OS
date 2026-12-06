# Matteo: inizia da qui

**Sei al collaudo di R2 Intelligence in PAPER.** Hai già provato il core di R1 sullo Xeon, incluso il ripristino isolato di un backup. Sul candidato R2 hai visto quotazioni OKX e i primi eventi RSS. Ollama è installato e hai scelto Qwen3 1.7B Q4_K_M.

- **Prossimo collaudo in blocco sullo Xeon:** con Qwen già provato, usa un solo candidato per verificare OpenAI, CoinDesk e Decrypt, i dettagli degli errori RSS e la timeline delle riprese. La diagnostica è in [OPERATIONS](OPERATIONS.md).
- **Fonti e replay:** i replay sintetici verificano gli ingressi tardivi. Il collaudo sui feed e la calibrazione su dati storici sono tracciati in [STATUS](STATUS.md) e [NEWS_SOURCES](NEWS_SOURCES.md).
- **Prima di chiudere R2:** restano il replay puntuale, la verifica dei segnali in PAPER e la calibrazione dello score di movimento già prezzato. I criteri sono nel [prompt R2](prompts/02_R2_INTELLIGENCE.md).

## Prima installazione su un altro PC

**Sul server Windows: scarica ed estrai [lo ZIP della release PAPER](https://github.com/MatCuns/BTC-Trading-OS/releases/tag/v0.1.0-paper), poi fai doppio clic su `START_PAPER.bat`.**

Il wizard rileva Python/PostgreSQL e, se mancano, ti indica il link ufficiale e il singolo passo da completare. Riapri lo stesso BAT dopo l'installazione. Scegli localmente le cartelle dati/backup e inserisci la password PostgreSQL nascosta. Nessuna password va inviata qui.

Con lo ZIP pronto non serve Node.js; è necessario solo per compilare un checkout del codice sorgente. Non servono Docker, WSL, Ollama o un nuovo PC.

La UI si apre su http://127.0.0.1:8765 con **PAPER**, **LIVE DISABLED**, kill switch inserito e strategia OFF. Puoi vedere il mercato prima di abilitare le simulazioni. Se scegli fixture, i dati sono sintetici e indicati come tali.

I dettagli su prerequisiti, cartelle, errori, avvio/stop, update e backup sono in [OPERATIONS](OPERATIONS.md). Per collaudare una nuova macchina usa [ACCEPTANCE](ACCEPTANCE.md).

Per lo sviluppo, leggi [STATUS](STATUS.md) e [AGENTS](../AGENTS.md). Le prove DEMO e i gate operativi LIVE sono nella fase [R3](prompts/03_R3_OPERATIONS.md).
