# Fonti news di BTC Quant OS

In R3, il giudizio di una fonte primaria o di una testata autorizzata può entrare nello score atteso News prima della reazione del prezzo. La stampa entra con peso ridotto. Vedi [calcolo e prove R3](R3_ROADMAP.md#news-anticipatorie).

Registro della copertura prevista per R2 Intelligence e per il sistema finale. La priorità è l'impatto su Bitcoin. Le notizie sull'ecosistema crypto o sull'AI entrano nel contesto quando riguardano il mercato BTC, la liquidità, la custodia, la regolamentazione o la sicurezza dei protocolli.

## Audit in R3.1

La timeline mostra il giudizio estratto e, per i 60 eventi recenti esaminati, l'esito della selezione per News con rilevanza e affidabilità. Un articolo può avere una direzione ma essere escluso dal calcolo. Le ragioni aggregate in News evidence descrivono il primo filtro che ha scartato ciascun evento. Il contributo al fattore può anche annullarsi fra direzioni opposte.

Il filtro r3-expected-news-3 conserva l'etichetta originale, ma sospende il voto se rileva un tentativo esplicito di sovrascrivere le istruzioni, una smentita di quanto riportato, un trasferimento tra wallet senza indicazioni di compravendita o una motivazione che nega il legame causale. Il controllo usa espressioni inglesi circoscritte e può perdere parafrasi o escludere casi validi. Nessuna parola chiave genera autonomamente una direzione. La mancanza di una previsione sulla dimensione del movimento, da sola, lascia passare un evento con una causa documentata.

`python scripts/check_direction.py` confronta su un'istanza Ollama locale dedicata due prompt sugli stessi dieci testi sintetici. Il campo eligible applica solo i criteri di contenuto. Tempi, duplicati e provenienza sono verificati nel motore. Il limite locale del test su CPU è di 185 secondi per richiesta. Il timeout del servizio rimane 42 secondi. I risultati sono diagnostici e non misurano il rendimento. Il campo model_version dei nuovi eventi registra anche il prefisso SHA-256 del prompt per distinguere i campioni senza modificare lo storico.

### Controllo di regressione del 13 dicembre 2026

Con Qwen3 1.7B Q4_K_M su CPU Linux, prompt `420e79d0ca43`, le dieci estrazioni sintetiche sono risultate valide come JSON. La direzione grezza era coerente con le attese in sette casi. Una cronaca del prezzo, una smentita e un testo con istruzioni estranee davano un voto ingiustificato. Dopo aver sviluppato i controlli su questi esempi, il replay delle dieci risposte come articoli sintetici di stampa autorizzata ha dato due voti positivi, due negativi e sei astensioni senza dati di prezzo. È una prova di regressione sullo stesso campione di sviluppo. Per stimare i falsi allarmi servono testi indipendenti. La latenza sullo Xeon resta da misurare.

## Cosa legge il candidato R2

Con Intelligence attiva e feed OKX sono configurati **Federal Reserve, BLS, BEA, BCE, Coinbase Status, OpenAI News, CoinDesk e Decrypt**. Coinbase Status copre lo stato operativo del servizio e OpenAI News è il canale primario di OpenAI. Le voci CoinDesk e Decrypt conservano la provenienza di ciascuna testata e compaiono come `Unconfirmed coverage` nella timeline. Qwen classifica anche queste voci quando l'estrazione locale è attiva. Un singolo articolo originale idoneo di queste due testate può contribuire al fattore News in shadow. Il fattore macro e il filtro di timing usano fonti primarie.

Il candidato aggiunge i feed ufficiali [BoJ](https://www.boj.or.jp/en/rss/whatsnew.xml), [Bitcoin Core](https://bitcoincore.org/en/rss.xml), [Ethereum Foundation](https://blog.ethereum.org/en/feed.xml) e [SEC](https://www.sec.gov/news/pressreleases.rss). Probe pubblici dalla rete di sviluppo hanno restituito XML. L'API [BLS v1](https://www.bls.gov/developers/) e il [calendario BLS](https://www.bls.gov/help/hlpiCAL.htm) sono letti ogni sei ore con salute separata. Il calendario indica appuntamenti, l'API periodi osservati. La RSS BLS può ricevere 403 sullo Xeon. OpenAI ha restituito un archivio di circa 881 kB e un altro probe è scaduto. Il limite dedicato è 2 MB in 20 secondi. Gli altri RSS restano a 1 MB in 12 secondi, con massimo 25 voci per risposta e finestra di 24 ore.

La tabella seguente è la **lista di copertura finale**. I nuovi connettori devono passare il collaudo PAPER in osservazione, inclusi accesso, condizioni d'uso, qualità dei timestamp, duplicati e rilevanza per BTC. Gli endpoint confermati come RSS pubblici sono indicati distintamente dalle pagine di riferimento da integrare.

## Prove preliminari dei feed candidati

Il 5 dicembre 2026 il parser R2 ha letto voci recenti con timestamp dai feed **CoinDesk**, **Decrypt** e **OpenAI**, incluso il comunicato congiunto OpenAI–Anthropic. Ha letto il feed avvisi di **Bitcoin Core** in replay alla data delle voci, dato che al momento della prova erano oltre la finestra di 24 ore. I primi tre feed sono configurati nel candidato. Il collaudo di continuità e latenza sullo Xeon resta aperto.

L'identità dei documenti stampa è separata per testata. Quando l'estratto RSS contiene un solo link canonico verificabile a un documento primario già acquisito alla data della valutazione, la timeline associa la ripresa. Senza link, l'associazione richiede un solo candidato con concordanza forte di titoli, estratti, numeri e orari. Smentite, cambi numerici o riferimenti ambigui restano separati. La concordanza indica copertura, non conferma indipendente.

## Copertura prevista

| Area | Fonti di riferimento | Copertura e accesso |
| --- | --- | --- |
| Testate crypto | [CoinDesk RSS](https://www.coindesk.com/arc/outboundfeeds/rss/), [Decrypt RSS](https://decrypt.co/feed), [The Block](https://www.theblock.co/News) | Bitcoin, ETF, exchange, custodia, stablecoin, regolamentazione e incidenti. CoinDesk e Decrypt sono configurati per l'osservazione. Per The Block verificare condizioni d'uso e copertura del feed pubblico prima di ammetterlo. Conservare metadati ed estratti autorizzati del feed. |
| Bitcoin e sicurezza | [Bitcoin Core RSS](https://bitcoincore.org/en/rss/), [Bitcoin Core Security Advisories](https://bitcoincore.org/en/security-advisories/), [Bitcoin BIPs](https://github.com/bitcoin/bips) | Avvisi, release e cambi di protocollo. Distinguere bozza, proposta adottata, advisory pubblicato e impatto concreto sul software o sul protocollo. |
| Crittografia e sicurezza trasversale | [IACR Cryptology ePrint Archive](https://eprint.iacr.org/), [NIST Post-Quantum Cryptography](https://csrc.nist.gov/projects/post-quantum-cryptography), [CISA advisories](https://www.cisa.gov/news-events/cybersecurity-advisories) | Paper originali e avvisi tecnici. I preprint sono segnalazioni da verificare. Limitare l'ingestione a metadati e argomenti pertinenti alle tecnologie effettivamente coinvolte. |
| Ecosistema e infrastruttura crypto | [Ethereum Foundation](https://blog.ethereum.org/), [OKX EEA Announcements](https://www.okx.com/en-eu/help/category/announcements), [Coinbase Status](https://status.coinbase.com/history), [Circle Pressroom](https://www.circle.com/pressroom), [Tether News](https://tether.to/en/news/) | Sicurezza dei protocolli, sospensioni, liquidità, depeg, riserve e cambi operativi. Stato Coinbase già configurato; per gli altri usare feed o API autorizzati dove disponibili. |
| Regolamentazione e ETF | [SEC Press Releases](https://www.sec.gov/newsroom/press-releases), [SEC EDGAR](https://www.sec.gov/search-filings/edgar-search-assistance/filings), [iShares Bitcoin Trust](https://www.ishares.com/us/products/333011/ishares-bitcoin-trust), [CFTC Press Releases](https://www.cftc.gov/PressRoom/PressReleases) | Decisioni regolatorie, documenti ETF, comunicati di emittenti e dati verificabili sui flussi. Rispetto delle condizioni di accesso del fornitore e attribuzione esplicita di dati, periodi e revisioni. |
| Aziende AI | [OpenAI News](https://openai.com/news/) e [RSS](https://openai.com/news/rss.xml), [Anthropic News](https://www.anthropic.com/news), [Google DeepMind News](https://deepmind.google/blog/), [Meta AI](https://ai.meta.com/blog/), [xAI News](https://x.ai/news) | Organizzazioni da monitorare per annunci su crittografia, sicurezza, ricerca e infrastruttura con un nesso plausibile a BTC o ai mercati di riferimento. Selezionare feed/API autorizzati o usare il canale X ufficiale; la pagina aziendale resta il riferimento per la conferma. |

Il registro include anche fonti consultabili manualmente. Bitcoin BIPs, IACR, NIST, OKX Announcements, Circle, Tether, SEC EDGAR, IBIT, CFTC, The Block e le altre redazioni AI della tabella restano riferimenti quando il candidato non ha un connettore validato per quell'uso. Il feed CISA provato ha restituito HTTP 403. La copertura opzionale X offre le fonti social indicate soltanto con consenso e disponibilità del provider. Non si presume indipendenza da domini diversi.

## Profili X da monitorare

Whitelist iniziale proposta, da risolvere negli **ID numerici** tramite l'API ufficiale durante la configurazione.

| Gruppo | Account iniziali | Uso |
| --- | --- | --- |
| Aziende AI | [@AnthropicAI](https://x.com/AnthropicAI), [@OpenAI](https://x.com/OpenAI), [@GoogleDeepMind](https://x.com/GoogleDeepMind), [@AIatMeta](https://x.com/AIatMeta), [@xai](https://x.com/xai) | Annunci originali, sicurezza, preprint e dichiarazioni con impatto plausibile su Bitcoin o sul mercato. |
| Bitcoin e crypto | [@bitcoincoreorg](https://x.com/bitcoincoreorg), [@coinbase](https://x.com/coinbase), [@okx](https://x.com/okx), [@ethereumfndn](https://x.com/ethereumfndn), [@circle](https://x.com/circle) | Focus sul protocollo BTC, exchange, infrastruttura, ecosistema ETH e stablecoin. |
| Riserva | [@saylor](https://x.com/saylor), [@elonmusk](https://x.com/elonmusk), [@SECGov](https://x.com/SECGov), [@Tether_to](https://x.com/Tether_to), [@CoinDesk](https://x.com/CoinDesk) | Possibili sostituzioni in base al budget e alla pertinenza. Un post personale va attribuito all'autore e verificato sul canale primario pertinente. |

Il candidato supporta una whitelist di **fino a dieci ID**. X richiede token, consenso esplicito, limite locale di richieste mensili e limite di spesa nel pannello del provider. Gli account e i limiti si impostano in locale. Il candidato interroga di norma gli RSS ogni cinque minuti e le timeline X ogni ora, se abilitate. In caso di errori rallenta le richieste. Ogni revisione della copertura deve indicare la latenza attesa per fonte e mostrare in dashboard quella osservata. RSS e fonti primarie costituiscono la copertura di base anche quando X è disattivato. Successo della rilevazione di un post significa che il provider lo ha restituito; l'interpretazione e la conferma del contenuto sono passaggi distinti.

## Come il motore usa una notizia

1. **Raccogli e registra.** Salva fonte, tipo di fonte, link canonico, prima pubblicazione verificabile e prima acquisizione. Collega un annuncio, i suoi repost e gli articoli che lo riprendono allo stesso evento. Attribuisci più valore a un dettaglio nuovo verificato e conserva la traccia delle revisioni.
2. **Classifica ciò che è materiale per Bitcoin.** Distingui scoperta teorica, advisory con impatto pratico, compromissione di un singolo servizio o wallet, cambi di protocollo e notizie macro. Ollama estrae informazioni dai testi acquisiti dai collector. La ricerca e il download rimangono compiti dei connettori, mentre il modello locale riceve solo titolo ed estratto già acquisiti. Se un'azienda AI annuncia un modello, il suo peso resta assente finché l'analisi non identifica un nesso materiale.
3. **Conferma e misura.** Usa la fonte primaria per determinare identità, tecnologia coinvolta, gravità e informazioni mancanti. Una dichiarazione congiunta ripubblicata da più account resta una sola evidenza. La sessione, la liquidità e il ritardo servono a contestualizzare la reazione del prezzo. Il prezzo OKX e lo storico PostgreSQL misurano il movimento già avvenuto; i punteggi non sostituiscono le conferme. In R2 registra il risultato e il target ipotetico in osservazione, prima di ogni eventuale uso nei target PAPER effettivi.

### Conferma e diffusione dello stesso evento

La timeline mostra l'originale e le riprese espandibili. Il contatore indica testate distinte nelle 15 osservazioni recenti e ogni ripresa conserva i propri orari. Dieci articoli che citano lo stesso comunicato aggiungono copertura editoriale. Nello score atteso, un fatto primario direzionale idoneo assorbe le riprese riconosciute. Articoli di testate diverse con titolo ed estratto identici contano una volta. La classificazione delle conferme indipendenti e il valore predittivo della diffusione restano da verificare.

## Criterio di collaudo per il caso AI e crittografia

Usa il [comunicato congiunto OpenAI e Anthropic del 5 dicembre 2026](https://openai.com/index/joint-statement-recent-advances-cryptography/) come caso di test per la copertura. Il sistema deve conservare il link all'annuncio originale, riconoscere più riferimenti allo stesso comunicato, estrarre l'ambito esplicitamente dichiarato e marcare l'impatto su Bitcoin come **indeterminato** finché manca una conferma specifica. In replay, una copia pubblicata dopo un ribasso conserva il timestamp della prima pubblicazione verificabile e viene confrontata con il movimento già registrato. Mostra in dashboard la fonte, le conferme disponibili, il ritardo di acquisizione e il motivo del target shadow.
