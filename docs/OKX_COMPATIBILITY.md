# Compatibilità OKX EEA — R1

## R3.3 • Verifica pubblica del 14 dicembre 2026

Le richieste GET regionali allo stesso catalogo FUTURES mostrano due strumenti distinti. La query DEMO sul contratto del feed ha restituito 51001. Il parser ha letto i due strumenti e i rispettivi ticker senza credenziali.

| Uso | ID | BTC per contratto | Lotto | Tick USD |
| --- | --- | ---: | ---: | ---: |
| Segnali pubblici | BTC-USD_UM_XPERP-310404 | 0,0001 | 1 | 0,1 |
| Ordini e stop DEMO | BTC-USD_UM_XPERP-310328 | 1 | 0,0001 | 0,1 |

La coppia di R3.3 è esplicita e limitata agli X-Perps lineari della famiglia BTC-USD_UM_XPERP. Il runner verifica i metadati DEMO. Scadenza, prezzi e liquidità possono differire. Nessun passaggio ad altri prodotti. Il client richiede Futures, modalità netta, leva isolata 1×, Read e Trade senza Withdraw. Controlla account/leverage-info e account/trade-fee. Usa il maggiore tra la stima taker locale e i tassi assoluti rilevati. Il percorso trade/cancel-algos accetta una sola protezione nota dopo la conferma di posizione nulla. Le chiamate REST DEMO, inclusi i dati pubblici di esecuzione, impostano x-simulated-trading a 1. [Documentazione EEA](https://my.okx.com/docs-v5/en/). Le verifiche pubbliche non provano il supporto sul singolo conto.

## Sonda R3.1

La sonda in sola lettura consulta il [catalogo regionale del conto](https://my.okx.com/docs-v5/en/#trading-account-rest-api-get-instruments) con `GET /api/v5/account/instruments?instType=FUTURES`. Confronta esattamente l'ID richiesto prima di interrogare posizioni e ordini. Se manca restituisce errore, elenca fino a otto X-Perps BTC visibili in stato live sul conto simulato e si arresta. Questo rende diagnosticabile la differenza di scadenza associata a 51001. Nessuna autorizzazione al trading è dedotta dal catalogo.

## Verifica DEMO R3

Documentazione EEA ricontrollata il 7 dicembre 2026. La REST DEMO usa `https://eea.okx.com` e l'header `x-simulated-trading: 1`. Il WebSocket privato DEMO documentato è `wss://wseeapap.okx.com/ws/v5/private`. Il probe read-only R3 firma anche la query string e lascia le chiavi sul PC. Il percorso ordini richiede Futures/net mode e visibilità conto del prodotto lineare `FUTURES/xperp` selezionato. Usa aperture FOK con SL allegato, riduzioni IOC reduce-only, revoca di ordini noti, `GET` ordini/posizioni/algo e, su richiesta, iscrizione al canale ordini privato. OKX crea lo stop allegato dopo il fill completo. In caso di timeout, il journal interroga l'ID originale. Compatibilità dello strumento, verifica effettiva dello stop allegato, accesso WS e ciclo sul conto DEMO reale restano NOT TESTED. [Guida ufficiale OKX EEA](https://my.okx.com/docs-v5/en/)

Verifica: **25 ottobre 2026**. Fonti ufficiali: [API EEA](https://my.okx.com/docs-v5/en/), [X-Perps Europe](https://www.okx.com/en-eu/x-perps).

## Evidenza pubblica e limiti

Richieste REST pubbliche dalla sessione cloud hanno risposto HTTP 200/code 0 per `/api/v5/public/time` e `/api/v5/public/instruments?instType=FUTURES`. Lo strumento BTC visibile era:

| Campo | Risposta osservata |
| --- | --- |
| instId | BTC-USD_UM_XPERP-310404 |
| instFamily | BTC-USD_UM_XPERP |
| instType / ruleType | FUTURES / xperp |
| state / ctType | live / linear |
| ctVal × ctMult | 0.0001 × 1 BTC per contratto |
| settleCcy | USD |
| tickSz / lotSz / minSz | 0.1 / 1 / 1 |
| expTime | 1933056000000 ms (4 aprile 2031, 08:00 UTC) |
| minNotional | Non presente: ipotesi PAPER configurata pari a 5 unità di settlement |

L'ID è **evidenza della discovery, non un default hardcoded**. Ogni avvio interroga l'API. Zero candidati: PAPER fermo con motivo esplicito; più candidati: selezione locale BTC_INSTRUMENT_ID. Nessuna sostituzione con BTC-USDT-SWAP. Fixture offline è una scelta esplicita con etichetta visibile.

Un secondo probe REST ha avuto timeout nella rete cloud. Un successivo smoke test del connettore reale ha completato discovery, clock sync e WebSocket con quote valida: offset misurato circa -173ms e lag della singola quote circa 268ms. Nessun ordine inviato; contatore reconnect 0 nel breve campione. Queste misure puntuali non provano affidabilità o latenza di lungo periodo. Funding e stabilità sul server sono da collaudare. Test automatici verificano parsing, ping/pong, timeout, reconnect e blocco stale tramite mock deterministici.

**Disponibilità pubblica non significa abilitazione del conto.** Nessuna autenticazione, verifica di adeguatezza, ordine reale o modifica di account effettuata. Leva restituita dal metadata non sovrascrive i limiti applicativi.

## Endpoint e limiti

| Operazione | Endpoint / parametri | Rate limit documentato / uso R1 |
| --- | --- | --- |
| REST produzione e demo EEA | https://eea.okx.com | Nessun host globale sostitutivo |
| Discovery | GET /api/v5/public/instruments?instType=FUTURES | 20 richieste / 2s, IP + instType; polling solo a connessione |
| Clock | GET /api/v5/public/time | 10 / 2s per IP; differenza >2s blocca feed |
| Primo ticker | GET /api/v5/market/ticker?instId=... | 20 / 2s per IP; una richiesta a connessione |
| Streaming pubblico | wss://wseea.okx.com/ws/v5/public; tickers + trades | 3 connessioni/s per IP; subscribe/unsubscribe/login 480/ora per connessione; due canali per sessione |
| Funding opzionale | GET /api/v5/public/funding-rate-history?instId=... | 10 / 2s, IP + instId; R1 una richiesta/minuto |
| WS demo | wss://wseeapap.okx.com/ws/v5/public | Endpoint documentato; runtime R1 non selezionabile DEMO |
| Demo utility | GET account/instruments, account/balance, trade/order; POST trade/order | Solo su EEA + x-simulated-trading: 1; richieste di test mock, nessun ordine demo inviato |

REST seriale con pausa minima 250ms e timeout 10s; reconnect esponenziale con jitter e massimo 60s. Nessuna apertura di nuove posizioni su feed stale >10s. Il client invia il testo `ping` dopo 20s senza messaggi, attende fino a 5s per risposta e riconnette in caso di errore.

## DEMO / LIVE

OkxDemoAdapter firma richieste con SecretStr, ha allowlist dei percorsi e header demo obbligatorio. La utility place richiede environment OKX_DEMO e attestazione esplicita della verifica dello strumento sull'account; non è connessa alla UI né al ledger PAPER. L'attestazione non è un controllo live del conto: prima di estenderne l'uso va implementata la verifica autenticata end-to-end. Risposte di accettazione demo non sono prova di fill o benchmark di rendimento.

Margine `isolated`, reduceOnly e market order sono parametri dell'utility, verificati tramite mock. Supporto effettivo di stop, riduzione, modalità account e disponibilità del prodotto in demo **NOT TESTED**. Nessun fallback in LIVE. OkxLiveAdapter rifiuta sempre. Le fee conto non sono lette; default PAPER maker 2 bps, taker 5 bps, slippage 2 bps, dichiarati come ipotesi.


## R2 — contesto pubblico

L'intelligence riusa il REST pubblico EEA su `https://eea.okx.com` e il connettore R1. Al massimo una campionatura per minuto, con pausa esistente di 250 ms per richiesta. Controlla identità strumento e timestamp e tratta ogni campo non supportato come mancante.

- `/api/v5/public/open-interest`, `/api/v5/public/funding-rate`, `/api/v5/public/mark-price` interrogano l'ID X-Perp già scoperto da R1. Il differenziale last/mark è separato dalla basis spot.
- `/api/v5/market/books` campiona i primi cinque livelli. L'imbalance di eseguiti usa `side` dal canale trades già sottoscritto.
- `/api/v5/market/ticker` prova ETH-BTC e USDC-USDT come contesto, senza cambiare l'asset eseguito. Il rapporto fra stablecoin non misura il peg in USD.

Riferimento [API EEA v5](https://my.okx.com/docs-v5/en/). Nessuna credenziale, verifica di conto o funzione d'ordine aggiunta. Compatibilità dei campi opzionali sul feed effettivo da verificare individualmente.

Probe pubblico puntuale, 5 dicembre 2026: il prodotto EEA `BTC-USD_UM_XPERP-310404` ha restituito codice 0 e i campi attesi per depth, open interest, funding indicativo e mark. I ticker ETH-BTC e USDC-USDT hanno risposto con codice 0. USDT-USDC ha restituito 51001 e non viene richiesto. È una prova puntuale dalla rete di sviluppo; la stabilità sullo Xeon resta da misurare.

6 dicembre 2026: ticker pubblico verificato per ETH-USDC (code 0). BTC-USD ed ETH-USD hanno restituito 51001. ETH-USDC è contesto per volatilità e correlazione con BTC, con denominazione esplicita. La basis spot in USD rimane indisponibile; il differenziale last/mark ha un nome distinto.
