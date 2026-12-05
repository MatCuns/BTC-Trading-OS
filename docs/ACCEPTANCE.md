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
