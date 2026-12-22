# Plancia

Il cruscotto del lavoro quotidiano su più clienti: pianificazione della giornata, task, calendario, verbali, consulenze, modifiche al monitoraggio, scadenze, attese, ore lavorate e una pagina per ogni cliente.

È nata come nuova versione di Activity Desk, riscritta da zero; Activity Desk resta un programma separato.

- I dati stanno **su questo PC**, in un database SQLite (`data/plancia.db`), con backup automatico ogni giorno.
- Un piccolo server Python risponde solo a questo computer (`127.0.0.1:8770`). Solo libreria standard: non serve installare altro.
- L'interfaccia si installa come app (PWA) da Chrome o Edge.

## Installazione (Windows)

Requisiti: Windows 10/11, [Python 3.11 o successivo](https://www.python.org/downloads/) (durante l'installazione spunta *Add python.exe to PATH*), Chrome o Edge.

1. Apri PowerShell nella cartella di Plancia ed esegui:

   ```powershell
   powershell -ExecutionPolicy Bypass -File install.ps1
   ```

   Lo script controlla Python, crea la cartella `data`, aggiunge Plancia all'avvio automatico di Windows, avvia il server e apre il browser.
2. In Chrome o Edge clicca **Installa** nella barra degli indirizzi: Plancia compare nel menu Start.

Se hai ancora Activity Desk, toglila dall'avvio automatico con `install.ps1 -Uninstall` nella sua cartella.

## Le sezioni

| Area | Sezione | A cosa serve |
|---|---|---|
| Pianifica | **Oggi** | Numeri della giornata (in ritardo, piano, solleciti, scadenze, ore), piano di oggi, agenda, attese da sollecitare, scadenze e modifiche in arrivo. **Meteo** della tua città (ora, oggi, prossime ore, domani) e **notizie** sui tuoi interessi o da feed RSS: un clic apre la notizia nel browser. Si configurano in *Impostazioni → Meteo e notizie* (servono internet; Open-Meteo e Google News, gratuiti e senza registrazione). **La pagina è componibile**: con *Personalizza* (o in *Impostazioni → Pagina Oggi*) scegli i pannelli (anche post-it fissati, procedure in evidenza, consulenze della settimana, meteo grande), li trascini, scegli larghezza (stretta, larga, intera) e altezza; il meteo compatto (icona e temperatura) sta accanto a «Pianifica la giornata». La disposizione è di ogni utente |
| | **Pianifica** | Tre colonne: *da pianificare* (in ritardo, entro 7 giorni, in corso, senza data, Inbox) → *il piano* del giorno (trascina, ordina, stima) → *la giornata* a blocchi orari con riunioni, consulenze e modifiche. La barra di capacità confronta le stime con le ore libere. **Chiudi la giornata** sposta al giorno dopo ciò che resta e prepara il riepilogo da copiare |
| | **Calendario** | Mese, settimana o **Timeline** (i task su un calendario orizzontale, per progetto o per cliente): appuntamenti, task in scadenza, consulenze, modifiche, scadenze. Gli appuntamenti possono **ripetersi** (ogni N giorni, settimane, mesi o anni, fino a una data; ↻ in calendario): modificando o eliminando scegli *solo questo* o *questo e i successivi*. Con la **serie di riunioni** il verbale aperto dall'appuntamento nasce già nella serie |
| Lavoro | **Task** | Lista per scadenza o **Kanban** per stato (trascina tra le colonne). Ogni task ha cliente (anche senza progetto), progetto, priorità, inizio, scadenza, stima, sotto-task con esito, **ricorrenza** (chiudendolo si crea il successivo), allegati e storico delle modifiche |
| | **Progetti** | Avanzamento, task, verbali, appuntamenti e documenti |
| | **Riunioni** | Verbali da modello. Le **azioni diventano task**. Le riunioni con la stessa **serie** (es. "SAL CVM") mostrano le azioni ancora aperte delle precedenti. Con **Raggruppa in una serie…** metti in una serie anche verbali già scritti; **Prossima della serie** apre il verbale sul prossimo appuntamento della serie. I verbali si **chiudono** (uno alla volta o tutta la serie) e spariscono dall'elenco, che mostra di base solo quelli *Attivi*; con il filtro *Chiuse* o *Tutte* li ritrovi e li riapri. Stampa / PDF, Ctrl+S |
| | **Consulenze** | Giornate con i consulenti: attività con esito (si riordinano trascinando la maniglia ⠿ o con Alt+↑/↓), rapportino con le firme, riepilogo per la mail. **Prossima consulenza**: ogni settimana, ogni 2 settimane (settimane alterne), 3 o 4, una volta al mese o in una data precisa; con *Chiudi giornata* nasce la successiva e le attività non chiuse vengono copiate nella prossima consulenza del consulente. **Passare attività a un altro consulente**: l'icona con le due persone su un'attività la sposta (con il suo esito) nella consulenza di un altro consulente, già pianificata o nuova; «Passa le attività non chiuse a un altro consulente…» le sposta tutte insieme, anche con i task collegati aperti; alla chiusura, «Le attività non chiuse vanno a» le manda alla prossima consulenza del consulente scelto (se non ne ha, viene creata). **Task collegati**: dall'elenco dei task (icona della valigetta sulla riga) o dal modulo del task colleghi un task esistente a una consulenza; compare nella consulenza e nel rapportino, e se resta aperto passa alla consulenza successiva. **Ore**: giornate lavorative (lun-ven, senza le festività nazionali, le chiusure scritte in *Impostazioni → Festività e chiusure* e le **ferie** segnate nella scheda del consulente) × le ore per giornata del consulente; una consulenza che cade tutta in un giorno festivo conta lo stesso, una che cade nelle ferie del consulente mostra l'avviso «in ferie»; per una mezza giornata o una giornata non completa scrivi le ore nella consulenza. **Consulenti e ordini**: la scheda di ogni consulente mostra ore fatte e pianificate, gli **ordini/contratti** (periodo, ore oppure importo in euro con tariffa oraria, contratto allegato) con le ore usate e il **residuo**; le ore contano sull'ordine che copre la data (o su quello scelto nella consulenza). **Società**: i consulenti si raggruppano per la loro azienda (*Consulenze → Società e consulenti*); la pagina della società mostra consulenti, consulenze e contratti. Un contratto può essere di un consulente oppure **unico per la società** (lasci vuoto il consulente): vale per tutti i suoi consulenti, con le ore di ciascuno e il residuo comune; se un consulente ha anche un contratto suo, le sue ore contano prima su quello. **Modelli**: consulente, cliente, luogo, attività e ripetizione di una consulenza che si ripete; *Nuova consulenza → Da modello* la crea in un clic, *⋯ → Salva come modello* ne fa uno da una consulenza |
| | **Procedure** | Piccola documentazione da cercare e copiare: come si fa una cosa, come funziona uno script, i comandi da ricordare. Categorie, etichette, cliente, **colore** (bordo della scheda e filtro per colore); testo formattato con titoli, elenchi, grassetto, comandi e blocchi di codice con il pulsante *Copia* (le procedure scritte prima con i simboli `#`, ``` si leggono ancora formattate). *Copia tutto* copia il testo pulito. Si trovano anche con Ctrl K |
| | **Note** | Post-it colorati per gli appunti veloci (i comandi da copiare stanno nelle **Procedure**, categoria «Comandi») |
| | **Inbox** | Note veloci (casella in alto) da smistare con un clic in task, modifica, attesa, post-it o appuntamento |
| Operazioni | **Modifiche** | Registro con piano di rollback ed esito (anche *rollback*), **calendario delle modifiche** e **periodi di blocco** (avviso se pianifichi una modifica dentro un blocco) |
| | **Scadenze** | Certificati, licenze, contratti con preavviso; "Fatta" crea subito la successiva se ricorrente |
| | **In attesa di** | Ticket e risposte attese; "Sollecita" registra il sollecito, apre la mail al contatto e sposta il prossimo di 3 giorni lavorativi |
| | **Checklist** | Procedure ripetibili (es. "Upgrade NetEye"), avviabili anche da una modifica |
| Clienti | **Clienti** | Il **cockpit** del cliente: numeri di sintesi, calendario modifiche di due settimane, attività recente, scadenze, attese, ore del mese rispetto alle ore a contratto, e schede con task, modifiche, riunioni, consulenze, progetti, contatti e note |
| | **Contatti** | Rubrica con nome e cognome separati, ordinata per cognome (clic sull'intestazione per ordinare per un'altra colonna). L'*Azienda* si sceglie da un menu che ricorda le aziende già inserite; *Consulente* e *Service manager* (con i clienti seguiti) |
| Resoconti | **Ore** | Timer (▶ su ogni task, il timer resta visibile in alto) o inserimento a mano; totali per cliente, progetto, task e giorno; export CSV per Excel |
| | **Riepilogo** | Settimana per settimana, anche per cliente: testo pronto per la mail o stampa |
| | **Archivio** | Task chiusi per mese |

### Comodità in tutte le sezioni

- **Lista o schede**: in Contatti, Clienti, Progetti, Consulenze, Note, Modifiche, Scadenze, Attese e Riunioni il pulsante in alto a destra cambia la vista; la scelta resta su questo PC.
- **Cliente, Azienda, Progetto, Consulente e Contatto** si scelgono da un elenco filtrabile: se scrivi un nome che non c'è, «+ Aggiungi» lo crea al volo (il progetto nuovo nasce collegato al cliente del modulo, il consulente nuovo entra in rubrica con la spunta «Consulente»). I clienti creati così sono segnati «da completare» finché non hanno la sigla.
- **Aziende** (*Impostazioni → Aziende*): rinomina (si aggiornano anche i contatti), unisci i doppioni, togli quelle non usate.
- **Contatti doppi**: se salvi una persona con lo stesso nome e cognome (o la stessa email) di una già in rubrica, Plancia chiede conferma.
- **Rubrica ↔ Outlook**: in Contatti, *Esporta / importa* scarica la rubrica in CSV (Excel) o vCard; trascinando un file `.vcf` nella finestra i contatti nuovi entrano in rubrica e quelli già presenti si saltano.
- **Tabelle ordinabili**: clic sull'intestazione in Contatti, Ore e Archivio (vista *Tabella*).
- **Incolla immagini** (Ctrl+V) nelle note, nelle consulenze, nei verbali e nel riquadro allegati: l'immagine diventa un allegato con anteprima e nel testo resta il segnaposto `[immagine: …]`, che nei post-it, nel rapportino e nel verbale stampati diventa l'immagine.
- Le note e gli esiti delle attività **si allungano** man mano che scrivi (Maiusc+Invio va a capo nel titolo di un'attività).
- **Testo formattato** nei verbali (partecipanti, ordine del giorno, discussione, decisioni), nelle note delle consulenze e nelle procedure: barra con **G**rassetto, **C**orsivo, **S**ottolineato, evidenziato, dimensione (piccolo, normale, grande, molto grande) ed elenchi; nelle procedure anche titoli, blocchi di codice e link. Ctrl+B / Ctrl+I / Ctrl+U funzionano come in Word; incollando da Word o Outlook resta la formattazione ammessa. Il testo scritto prima resta com'è e si converte quando lo modifichi.
- **Carattere dei documenti**: con il pulsante **Aa** (o in *Impostazioni*) scegli tipo e dimensione del testo per Verbali, Consulenze e Procedure; vale anche per la stampa.
- **Temi**: oltre a chiaro e scuro, tre tenui (Salvia, Lavanda, Sabbia, con versione scura automatica quando Windows è in modalità scura) e tre decisi (Cobalto, Corallo, Smeraldo scuro). In *Impostazioni → Aspetto* passando col mouse su un tema lo vedi subito, con un clic lo scegli.

### Comandi rapidi

- **Ctrl K** (o `/`) apre la palette: cerca in tutto, vai a una sezione, crea qualunque cosa.
- **Ricerca:** trova le schede che contengono tutte le parole scritte, in qualsiasi ordine e anche solo l'inizio (`nastr` trova *nastro*), senza badare ad accenti e maiuscole; conta anche il cliente (`cvm backup`). I risultati sono in ordine di pertinenza (le cose chiuse in fondo), con le parole evidenziate e un estratto del testo; nella pagina *Cerca* puoi filtrare per tipo.
  Scrivendo `task @CVM verificare backup ven` si crea subito un task per il cliente CVM con scadenza venerdì (accetta `oggi`, `domani`, i giorni della settimana e `gg/mm`; `!` = priorità alta). `nota …` salva nell'Inbox.
- **N** nuovo task · **Ctrl Invio** salva il modulo aperto · **Esc** chiude il pannello.
- **Importa** (o trascina un `.eml` / `.ics` nella finestra): mail e inviti di Outlook diventano appuntamenti, task, attese o note.
- **Calendario di Outlook in Plancia** (*Impostazioni → Calendario di Outlook*, solo Outlook classico su Windows): gli appuntamenti di Outlook compaiono nel Calendario (bordo tratteggiato) e nell'agenda di Oggi, in sola lettura. Li legge un piccolo **lettore** (`outlook.ps1 -Ciclo`, legge soltanto) che Plancia mette nell'avvio automatico di Windows (`Plancia Outlook.vbs` nella cartella Esecuzione automatica) e avvia attraverso il desktop: tiene aperto Outlook classico in background, anche se di solito usi il nuovo Outlook, e rilegge il calendario ogni 15 minuti o subito con *Aggiorna adesso* (la prima volta può servire un minuto). Disattivando la funzione, o con `install.ps1 -Uninstall`, il lettore si ferma e sparisce dall'avvio automatico. Cliccando un appuntamento: *Crea consulenza…* (vuota o da un modello), *Non farne una consulenza* oppure *Togli da Plancia* (solo quel giorno o tutta la serie): sparisce da Plancia ma resta in Outlook, e lo rimetti da Impostazioni → Calendario di Outlook. Se la casella ha più calendari (secondari, di gruppo), in Impostazioni scegli quali leggere; lì compaiono anche la casella da cui legge e gli eventuali appuntamenti che Outlook non ha lasciato leggere.
- **Calendario di Outlook: errore 80080005** («Esecuzione del server non riuscita»): Windows non lascia aprire Outlook dal server di Plancia (che parte come attività pianificata); per questo il calendario lo legge il lettore che parte con il desktop: premi *Aggiorna adesso*. Se l'errore resta, Outlook e Plancia girano con utenti o permessi diversi, di solito perché `install.ps1` è stato lanciato da un PowerShell «come amministratore» con un altro account. Il messaggio in Impostazioni dice quale dei casi è. Rimedio: da quella finestra di amministratore `install.ps1 -Uninstall`, poi da un PowerShell **normale** `install.ps1`. Se invece era solo «come amministratore» con il tuo stesso utente, basta uscire da Windows e rientrare.
- **Consulenze dagli appuntamenti di Outlook**: nel modello di consulenza scrivi in *Riconosci in Outlook* delle parole dell'oggetto o dei partecipanti (es. `Consulenza Sara, sara.bianchi@`): gli appuntamenti che le contengono diventano consulenze con consulente, cliente, luogo e attività del modello (per un appuntamento più corto di una giornata le ore sono la sua durata). Se in Plancia c'è già la consulenza di quel giorno (es. nata chiudendo la precedente) viene collegata, senza doppioni. Se sposti l'appuntamento in Outlook la consulenza lo segue; se lo togli o lo annulli, la consulenza resta con l'avviso «non più in Outlook» / «annullata in Outlook». Una consulenza eliminata non viene ricreata.
- Le **notifiche del browser** (Impostazioni) avvisano di solleciti, scadenze in preavviso, task in ritardo e appuntamenti tra 15 minuti.

## Backup e spostamento dei dati

Ogni giorno, alla prima accensione, Plancia salva nella cartella dei backup `plancia_AAAA-MM-GG.db` (copia completa) e `plancia_AAAA-MM-GG.json` (export leggibile), più la copia della cartella `allegati`. I backup più vecchi di 30 giorni vengono tolti (configurabile).
**Consiglio:** in *Impostazioni → Backup* indica una cartella dentro OneDrive (es. `C:\Users\<nome>\OneDrive\Plancia-backup`).

Ogni backup viene **controllato** appena fatto (si apre e si contano i dati): se qualcosa non va, lo vedi in *Oggi*.
In *Impostazioni → Backup* trovi l'elenco dei backup: **Verifica** ne controlla uno, **Ripristina** riporta tutti i dati a quel giorno (prima salva lo stato attuale come «Prima del ripristino», così puoi tornare indietro; anche gli allegati vengono rimessi a posto).

**Backup cifrati:** in *Impostazioni → Backup → Cifratura* scegli una password; da lì in poi database, export e copie degli allegati nella cartella dei backup si aprono solo con quella password (utile con OneDrive). Su questo PC i backup si fanno da soli; la password serve per ripristinarli su un altro PC: custodiscila, senza non si possono aprire. Serve il componente `cryptography`, che `install.ps1` installa da solo.

Per spostare i dati: *Esporta JSON* sul vecchio PC → *Importa JSON* sul nuovo, e copia la cartella `data/allegati`. In alternativa, a server fermo, copia `data/plancia.db` e `data/allegati`.

## Avvio automatico, fermare, riavviare, disinstallare

`install.ps1` crea un'**attività pianificata di Windows** chiamata *Plancia*: il server parte quando entri in Windows e viene ricontrollato ogni 5 minuti, così se si ferma (errore, chiusura per sbaglio) riparte da solo. Non servono diritti di amministratore; se l'attività non si può creare (alcuni PC aziendali lo impediscono) si usa il collegamento nella cartella *Esecuzione automatica*, come prima, ma senza il controllo ogni 5 minuti.

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1              # installa, riavvia (anche dopo un aggiornamento) e apre il browser
powershell -ExecutionPolicy Bypass -File install.ps1 -Stop        # ferma il server fino al prossimo riavvio del PC
powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall   # ferma e toglie l'avvio automatico
```

- **Aggiornare dall'app:** *Impostazioni → Versione e aggiornamenti* mostra la versione installata e, se su GitHub ce n'è una nuova, il pulsante **Aggiorna ora** (accanto a *Impostazioni* nel menu compare un pallino). Plancia si ferma, si aggiorna e riparte da sola in circa un minuto; il registro è in `data/aggiornamento.log`.
- **Aggiornare** all'ultima versione: `powershell -ExecutionPolicy Bypass -File aggiorna.ps1`. Scarica il codice nuovo da GitHub (o fa `git pull` se la cartella è un clone), lo copia sopra quello vecchio senza toccare `data` e `backups` e riavvia. Se hai aggiornato i file a mano, basta rilanciare `install.ps1`: ferma il server in esecuzione e avvia la versione nuova.
- `install.ps1` mette sul **Desktop** l'icona **Plancia**, che apre l'app nel browser predefinito (anche Firefox); `-Uninstall` la toglie.
- Con **-Stop** il controllo automatico non lo riaccende finché non riavvii il PC; per riaccenderlo prima usa `install.ps1` o il collegamento *Avvia Plancia* nella cartella.
- L'attività si vede in *Utilità di pianificazione* → *Libreria Utilità di pianificazione* → *Plancia*.

Il log del server è in `data/server.log`. I dati e i backup non vengono mai cancellati dagli script.

## Sicurezza

Il server risponde solo a `127.0.0.1` (questo PC) e non chiede login: Plancia ha un solo utente. Ogni modifica deve arrivare dall'app stessa: sono rifiutate le richieste di altri siti (controllo di `Host` e `Origin`, intestazione `X-Plancia` obbligatoria, solo JSON), le pagine hanno una Content-Security-Policy restrittiva e gli allegati scaricati non possono eseguire script.

## Sviluppo

```powershell
python -m server.app --port 8770                 # avvio in primo piano
python -m unittest discover -s tests -v          # test
```

Struttura:

- `server/schema.py` – **una scheda per ogni sezione** (campi, query, ordinamento, ricerca, cliente, visibilità, layout del modulo). Aggiungere una sezione = aggiungere una scheda.
- `server/crud.py` – lettura/scrittura generica, validazione, storico; `server/ops.py` – pianificazione, ore, ricorrenze, verbali, consulenze, cockpit, riepiloghi; `server/auth.py` – l'utente unico; `server/app.py` – HTTP e rotte.
- `web/` – interfaccia senza framework: `js/form.js` costruisce i moduli dalla descrizione delle sezioni, `js/views/` una vista per sezione, `css/app.css` lo stile (font Figtree e IBM Plex Mono, inclusi).
- `server/migrations/` – lo schema del database, aggiornato da solo all'avvio.
"# plancia"

## Test

```powershell
python -m unittest discover -s tests
```

Le prove dell'interfaccia nel browser (`tests/test_ui.py`) partono solo se sono installati Node.js e Playwright (`npm install -g playwright`, poi `npx playwright install chromium`); altrimenti vengono saltate.
