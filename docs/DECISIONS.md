# Decisioni R1

1. INTERNAL_PAPER è l'unico ambiente applicativo selezionabile. Demo è una utility separata testata con mock; LIVE è uno stub non abilitabile.
2. Un processo FastAPI + PostgreSQL; frontend compilato senza server Node persistente. Nessun Ollama prima di R2.
3. Decimal e contratti lineari BTC-valued; contratti inversi o metadata incerti sono bloccati. Nessuna scelta silenziosa di un altro prodotto.
4. Persistenza prima di pubblicare mutazioni: rollback memoria e blocco su commit ambiguo, riconciliazione esplicita al riavvio. PAPER senza exchange non ha fill esterni da riconciliare.
5. Il ruolo runtime non possiede schemi, non può DELETE né accedere a LIVE. La password amministrativa non è salvata; la password app è solo nella configurazione locale con ACL utente/SYSTEM.
6. Installer di prerequisiti attraverso fonti ufficiali e passi riprendibili, senza installazioni opache o accettazione silenziosa di contratti. Un PostgreSQL esistente non viene spostato, sostituito o duplicato.
7. data_root applicativo e data_directory del cluster PostgreSQL sono distinti ed espliciti. Un eventuale trasferimento di un cluster esistente richiede un intervento amministrativo separato dopo backup.
8. Kill switch reinserito e strategia OFF a ogni riavvio. Il task Windows R1 è al logon utente, con privilegi limitati; recovery veramente unattended e boot senza sessione restano R3.
9. Solo export/backup automatici, nessuna retention distruttiva implicita. Lo storico SQL rimane disponibile oltre le finestre limitate della UI.
10. Release software dopo CI verificata; collaudo sullo Xeon Windows, durata del feed e forward performance restano gate distinti e non vengono dichiarati superati dal merge.

## Decisioni R2

1. I sei pesi di base restano invariati. La pressione rinormalizzata si legge insieme alla copertura e al netto ponderato per copertura. Mercati chiusi e score scaduti restano esclusi. Spread ampio e disaccordo tra flusso e book riducono la qualità.
2. Nel macro, la sorpresa su inflazione e tassi ha una convenzione di segno dichiarata. Il calendario e le osservazioni BLS senza consenso restano informazioni di contesto. Le relazioni cross-asset richiedono cambiamenti giornalieri appaiati a BTC, venti coppie precedenti e segno coerente nel sottocampione recente. Le snapshot FRED usano la vintage del giorno precedente a New York.
3. I derivati richiedono un movimento di prezzo con OI crescente come evidenza di partecipazione. Funding indicativo, last/mark, stablecoin ratio e correlazioni restano indicatori di contesto. La direzione news richiede una fonte primaria, estrazione rilevante e movimento osservato concorde oltre il costo stimato. L'associazione editoriale da testo e orari mantiene il carattere non confermato della ripresa.
4. L'esito priced-in è fissato a 30 minuti dalla decisione. Usa bid/ask osservabili a entrata e uscita, sottrae due fee taker e slippage configurato, ed etichetta come assorbito un movimento residuo netto non positivo. Aggiunge un esito per evento e scarta in valutazione finestre sovrapposte. La divisione cronologica 70/30 con purge, minimi 70/30 separati e almeno 10 esempi train per bin valutato resta la base. Il report Brier e l'affidabilità restano ricerca.
5. Il filtro R2 opt-in può soltanto limitare l'aumento della posizione da Reference Strategy PAPER. Fonte indisponibile o snapshot oltre 90 secondi produce un cap zero. Riduzioni, ordini manuali e protezioni passano per il percorso R1.
