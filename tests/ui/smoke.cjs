// Prove dell'interfaccia nel browser (Chromium via Playwright).
// Si avviano da `python -m unittest tests.test_ui`, che prepara un server con un database vuoto.
// Uso diretto: node tests/ui/smoke.cjs http://127.0.0.1:PORTA
const { chromium } = require("playwright");

const BASE = process.argv[2];
const results = [];
async function check(name, fn) {
  try { await fn(); results.push({ name, ok: true }); } catch (err) { results.push({ name, ok: false, error: String(err && err.message || err).split("\n")[0] }); }
}
function assert(cond, msg) { if (!cond) throw new Error(msg); }

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const api = (method, url, body) => page.evaluate(async ([m, u, b]) => {
    const r = await fetch(u, { method: m, headers: { "X-Plancia": "1", "Content-Type": "application/json" }, body: b ? JSON.stringify(b) : undefined });
    return r.status === 204 ? null : r.json();
  }, [method, url, body]);
  const go = async (hash) => { await page.goto(`${BASE}/${hash}`); await page.waitForSelector(".page-head", { timeout: 10000 }); await page.waitForTimeout(300); };
  const visibleCreate = ".combo-list:not([hidden]) .combo-opt.create";
  const click = async (sel) => { await page.click(sel); await page.waitForTimeout(400); };
  const toasts = () => page.$$eval(".toast", (t) => t.map((x) => x.textContent));

  await go("#/oggi");
  const acme = await api("POST", "/api/customers", { name: "Acme", code: "ACM" });
  for (const [f, l, co] of [["Paolo", "Rossi", "Acme Srl"], ["Laura", "Bianchi", "Würth"], ["Marco", "Conti", "Acme Srl"]]) {
    await api("POST", "/api/contacts", { first_name: f, last_name: l, company: co, customer_id: acme.id, is_consultant: l === "Bianchi" });
  }

  await check("contatti ordinati per cognome e per colonna", async () => {
    await go("#/contatti");
    if (await page.$(".view-toggle button.on >> text=Schede")) await click(".view-toggle >> text=Lista");
    const names = () => page.$$eval("tbody tr td:first-child", (t) => t.map((x) => x.textContent));
    assert(JSON.stringify(await names()) === JSON.stringify(["Bianchi", "Conti", "Rossi"]), `ordine: ${await names()}`);
    await click("th.sortable >> text=Cognome");
    assert((await names())[0] === "Rossi", "il secondo clic non inverte l'ordine");
    await click("th.sortable >> text=Nome");
    assert((await page.$$eval("tbody tr td:nth-child(2)", (t) => t.map((x) => x.textContent)))[0] === "Laura", "ordine per nome");
  });

  await check("vista a schede dei contatti", async () => {
    await click(".view-toggle >> text=Schede");
    assert((await page.$$(".contact-card")).length === 3, "schede mancanti");
    await click(".view-toggle >> text=Lista");
  });

  await check("nuovo contatto con azienda e cliente creati al volo", async () => {
    await page.click("text=Nuovo contatto"); await page.waitForSelector("#panel.open");
    await page.fill("#f-first_name", "Elena"); await page.fill("#f-last_name", "Galli");
    await page.click("#f-company"); await page.fill("#f-company", "Delta Spa"); await page.click(visibleCreate);
    await page.click("#f-customer_id"); await page.fill("#f-customer_id", "Beta"); await page.click(visibleCreate);
    await page.click("#panel button[type=submit]"); await page.waitForTimeout(600);
    const [c] = await api("GET", "/api/contacts?q=Galli");
    assert(c && c.company === "Delta Spa" && c.customer_name === "Beta", JSON.stringify(c));
    const companies = (await api("GET", "/api/companies")).map((x) => x.name);
    assert(companies.includes("Delta Spa"), "azienda non salvata");
  });

  await check("avviso contatto doppio", async () => {
    await go("#/contatti");
    await page.click("text=Nuovo contatto"); await page.waitForSelector("#panel.open");
    await page.fill("#f-first_name", "Paolo"); await page.fill("#f-last_name", "Rossi");
    await page.click("#panel button[type=submit]");
    await page.waitForSelector("dialog[open]", { timeout: 3000 });
    assert((await page.textContent("dialog[open]")).includes("Rossi Paolo"), "il messaggio non nomina il doppione");
    await page.click("dialog[open] >> text=Annulla");
    await page.click("#panel .btn >> text=Annulla");
    assert((await api("GET", "/api/contacts?q=Rossi")).length === 1, "il doppione è stato salvato");
  });

  await check("consulenza: consulente nuovo, campi che crescono, immagine incollata", async () => {
    await go("#/consulenze");
    await page.click("text=Nuova consulenza"); await page.waitForSelector("#panel.open");
    await page.click("#f-consultant_id"); await page.fill("#f-consultant_id", "Sara Neri"); await page.click(visibleCreate);
    await page.click(".subtasks .btn");
    const long = "Verifica dei servizi di monitoraggio e revisione delle soglie di allarme sugli host di produzione. ".repeat(3);
    await page.fill(".subtask textarea.outcome", long);
    await page.fill("#f-notes", `${long}\n${long}\nfine`);
    const [h1, h2] = await page.$$eval(".subtask textarea.outcome, #f-notes", (t) => t.map((x) => x.offsetHeight));
    assert(h1 > 50 && h2 > 120, `altezze ${h1}, ${h2}`);
    await page.evaluate(async () => {
      const c = document.createElement("canvas"); c.width = 40; c.height = 30; c.getContext("2d").fillRect(0, 0, 40, 30);
      const blob = await new Promise((r) => c.toBlob(r, "image/png"));
      const dt = new DataTransfer(); dt.items.add(new File([blob], "image.png", { type: "image/png" }));
      const ta = document.getElementById("f-notes"); ta.focus();
      ta.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
    });
    await page.waitForSelector(".paste-strip:not([hidden]) img");
    await page.click("#panel button[type=submit]"); await page.waitForTimeout(800);
    const [cons] = await api("GET", "/api/consultations");
    assert(cons && cons.consultant_name === "Sara Neri", "consulente non creato");
    const att = await api("GET", `/api/attachments?entity_type=consultations&entity_id=${cons.id}`);
    assert(att.length === 1 && cons.notes.includes(`[immagine: ${att[0].name}]`), "immagine non allegata");
    const sara = (await api("GET", "/api/contacts?q=Neri"))[0];
    assert(sara.is_consultant === 1 && sara.last_name === "Neri", "consulente senza spunta o cognome");
  });

  await check("task con progetto creato al volo collegato al cliente", async () => {
    await go("#/task");
    await page.keyboard.press("n");
    await page.waitForSelector("#panel.open #f-title");
    await page.fill("#f-title", "Verificare backup");
    await page.click("#f-customer_id"); await page.fill("#f-customer_id", "ACM");
    await page.keyboard.press("Enter");
    await page.click("#f-project_id"); await page.fill("#f-project_id", "Migrazione NetEye"); await page.click(visibleCreate);
    await page.click("#panel button[type=submit]"); await page.waitForTimeout(600);
    const [p] = await api("GET", "/api/projects?q=Migrazione");
    assert(p && p.customer_code === "ACM", JSON.stringify(p));
  });

  await check("cliente da completare", async () => {
    await go("#/clienti");
    assert((await page.textContent(".banner.warn")).includes("da completare"), "manca l'avviso");
  });

  await check("aziende: rinomina e unisci", async () => {
    await go("#/impostazioni");
    const all = await api("GET", "/api/companies");
    const delta = all.find((x) => x.name === "Delta Spa"), acme2 = all.find((x) => x.name === "Acme Srl");
    await api("POST", `/api/companies/${delta.id}/merge`, { into_id: acme2.id });
    assert((await api("GET", "/api/contacts?q=Galli"))[0].company === "Acme Srl", "unione non riuscita");
    await go("#/impostazioni");
    assert((await page.textContent(".card >> text=Aziende")) !== null, "manca la scheda Aziende");
  });

  await check("anteprima del tema al passaggio del mouse", async () => {
    await go("#/impostazioni");
    await page.hover(".theme-opt >> text=Cobalto");
    assert(await page.evaluate(() => document.documentElement.dataset.theme) === "cobalto", "anteprima non applicata");
    await page.mouse.move(5, 5);
    assert(await page.evaluate(() => document.documentElement.dataset.theme) !== "cobalto", "anteprima non tolta");
    await page.click(".theme-opt >> text=Corallo"); await page.waitForTimeout(400);
    assert((await api("GET", "/api/settings")).theme === "corallo", "tema non salvato");
    await api("PUT", "/api/settings", { theme: "auto" });
  });

  await check("viste a schede nelle sezioni", async () => {
    for (const s of ["clienti", "progetti", "consulenze", "note", "modifiche", "scadenze", "attese", "riunioni"]) {
      await go(`#/${s}`);
      assert(await page.$(".view-toggle"), `manca il pulsante in ${s}`);
      await page.click(".view-toggle button:not(.on)"); await page.waitForTimeout(200);
      await page.click(".view-toggle button:not(.on)"); await page.waitForTimeout(200);
    }
  });

  await check("archivio e ore in tabella ordinabile", async () => {
    const t = await api("POST", "/api/tasks", { title: "Zeta chiuso", status: "chiuso" });
    await api("POST", "/api/tasks", { title: "Alfa chiuso", status: "chiuso" });
    await go("#/archivio");
    await click(".segmented >> text=Tabella");
    await click("th.sortable >> text=Task");
    assert((await page.textContent("tbody tr td:nth-child(2)")) === "Alfa chiuso", "ordine per titolo");
    await api("POST", "/api/time_entries", { date: new Date().toISOString().slice(0, 10), minutes: 90, task_id: t.id });
    await api("POST", "/api/time_entries", { date: new Date().toISOString().slice(0, 10), minutes: 15 });
    await go("#/ore");
    await click("th.sortable >> text=Tempo");
    assert((await page.textContent("tbody tr td.num")).includes("15"), "ordine per tempo");
  });

  await check("rubrica: export vCard e import senza doppioni", async () => {
    const vcf = await page.evaluate(async () => (await fetch("/api/contacts/export.vcf")).text());
    assert(vcf.includes("N:Rossi;Paolo"), "export vCard");
    const r = await api("POST", "/api/contacts/import_vcf", { content: `${vcf}BEGIN:VCARD\r\nVERSION:3.0\r\nN:Nuovi;Ada\r\nEND:VCARD\r\n` });
    assert(r.created === 1 && r.skipped.length >= 4, JSON.stringify(r));
  });

  await check("verbali: chiusi nascosti, filtro e riapertura", async () => {
    const m1 = await api("POST", "/api/meetings", { title: "SAL ottobre", series: "SAL CVM" });
    await api("POST", "/api/meetings", { title: "SAL novembre", series: "SAL CVM" });
    await go("#/riunioni");
    const titles = () => page.$$eval(".item .t-title", (t) => t.map((x) => x.textContent));
    assert((await titles()).length === 2, "attese 2 riunioni attive");
    await click(`.item:has-text("SAL ottobre") >> text=Chiudi`);
    assert(JSON.stringify(await titles()) === JSON.stringify(["SAL novembre"]), `attive: ${await titles()}`);
    await click(".segmented >> text=Chiuse");
    assert(JSON.stringify(await titles()) === JSON.stringify(["SAL ottobre"]), `chiuse: ${await titles()}`);
    await go(`#/riunioni/${m1.id}`);
    assert((await page.textContent(".banner")).includes("Verbale chiuso"), "manca l'avviso nel verbale chiuso");
    await click("button >> text=Riapri");
    assert((await api("GET", `/api/meetings/${m1.id}`)).status === "attiva", "non riaperto");
    await go("#/riunioni");
    await click(".segmented >> text=Attive");
    await page.click("text=Chiudi la serie");
    await page.click("dialog[open] >> text=Chiudi la serie"); await page.waitForTimeout(600);
    assert((await titles()).length === 0, "la serie non è stata chiusa");
  });

  await check("appuntamento ricorrente: crea, modifica i successivi, elimina", async () => {
    await go("#/calendario");
    await page.click(".page-head >> text=Appuntamento"); await page.waitForSelector("#panel.open #f-title");
    await page.fill("#f-title", "SAL Delta");
    await page.fill("#f-start", "2027-02-01T10:00"); await page.fill("#f-end", "2027-02-01T11:00");
    await page.selectOption("#f-recurrence_unit", "settimane");
    await page.fill("#f-recurrence_every", "1"); await page.fill("#f-recurrence_until", "2027-02-22");
    await page.fill("#f-series", "SAL Delta");
    await page.click("#panel button[type=submit]"); await page.waitForTimeout(700);
    let evs = (await api("GET", "/api/events?q=Delta")).sort((a, b) => a.start.localeCompare(b.start));
    assert(evs.length === 4 && evs.every((e) => e.series === "SAL Delta"), `ripetizioni: ${evs.length}`);
    // dalla terza in poi: nuovo luogo
    await page.evaluate(async (e) => (await import("/js/editors.js")).openEventEditor(e), evs[2]);
    await page.waitForSelector("#panel.open .banner");
    await page.fill("#f-location", "Sala A");
    await page.click("#panel button[type=submit]");
    await page.click("dialog[open] >> text=Questo e i successivi"); await page.waitForTimeout(600);
    evs = (await api("GET", "/api/events?q=Delta")).sort((a, b) => a.start.localeCompare(b.start));
    assert(JSON.stringify(evs.map((e) => e.location)) === JSON.stringify(["", "", "Sala A", "Sala A"]), `luoghi: ${evs.map((e) => e.location)}`);
    // verbale dall'appuntamento: nasce nella serie
    await go(`#/riunioni/new?event_id=${evs[0].id}`);
    assert(await page.inputValue("#f-series") === "SAL Delta", "il verbale non eredita la serie");
    // elimina questo e i successivi dalla seconda
    await page.evaluate(async (e) => (await import("/js/editors.js")).openEventEditor(e), evs[1]);
    await page.waitForSelector("#panel.open .banner");
    await page.click("#panel .btn-danger");
    await page.click("dialog[open] >> text=Questo e i successivi"); await page.waitForTimeout(600);
    assert((await api("GET", "/api/events?q=Delta")).length === 1, "non eliminati i successivi");
  });

  await check("raggruppa verbali esistenti in una serie", async () => {
    for (const t of ["Riunione A", "Riunione B", "Riunione C"]) await api("POST", "/api/meetings", { title: t });
    await go("#/riunioni");
    await page.click("text=Raggruppa in una serie…"); await page.waitForSelector("#panel.open #group-series");
    await page.fill("#group-series", "Progetto Gamma");
    for (const t of ["Riunione A", "Riunione B", "Riunione C"]) await page.check(`.series-pick:has-text("${t}") input`);
    await click("#panel button[type=submit]");
    const ms = (await api("GET", "/api/meetings")).filter((m) => m.title.startsWith("Riunione "));
    assert(ms.length === 3 && ms.every((m) => m.series === "Progetto Gamma"), JSON.stringify(ms.map((m) => m.series)));
  });

  await check("procedure: testo con i simboli, cerca, codice copiabile, editor formattato", async () => {
    // una procedura scritta con i simboli (come prima): si legge formattata
    const p = await api("POST", "/api/procedures", { title: "Riavvio servizio NetEye", category: "NetEye", tags: "linux, servizi",
      body: "# Passi\n1. Collegati al server\n2. Riavvia:\n```bash\nsystemctl restart neteye\n```\nControlla **sempre** i log con `journalctl -u neteye`." });
    await go(`#/procedure/${p.id}`);
    await page.waitForSelector(".proc-body .code-block");
    assert((await page.textContent(".proc-body ol")).includes("Collegati al server"), "elenco non mostrato");
    assert((await page.textContent(".proc-body strong")) === "sempre", "grassetto");
    await go("#/procedure");
    await page.fill(".filters input[type=search]", "journalctl"); await page.keyboard.press("Enter"); await page.waitForTimeout(500);
    assert((await page.$$(".proc-card")).length === 1, "la ricerca nel testo non trova la procedura");
    const res = await api("GET", "/api/search?q=systemctl");
    assert(res.procedures && res.procedures.length === 1, "non compare nella ricerca generale");
    // nell'editor il testo con i simboli diventa formattato; si aggiunge un blocco di codice dalla barra
    await go(`#/procedure/${p.id}`);
    await click(".page-head >> text=Modifica"); await page.waitForSelector("#panel.open #f-body");
    assert(await page.$("#f-body h2") && await page.$("#f-body pre"), "il testo vecchio non è stato convertito");
    await page.click("#f-body p:last-child"); await page.keyboard.press("End"); await page.keyboard.press("Enter");
    await page.keyboard.type("tail -f /var/log/neteye.log");
    await page.click('#panel .rt-btn[title^="Blocco di codice"]');
    await click("#panel button[type=submit]");
    const saved = await api("GET", `/api/procedures/${p.id}`);
    assert(saved.body.startsWith("<h2>Passi</h2>") && saved.body.includes("<pre>tail -f /var/log/neteye.log</pre>"), saved.body);
    assert((await page.$$(".proc-body .code-block")).length === 2, "il nuovo blocco non ha il pulsante Copia");
  });

  await check("verbale: grassetto, sottolineato e dimensione su singole parole", async () => {
    const m = await api("POST", "/api/meetings", { title: "SAL formattato", discussion: "Testo scritto prima\nseconda riga" });
    await go(`#/riunioni/${m.id}`);
    await page.waitForSelector("#f-discussion");
    assert((await page.innerHTML("#f-discussion")) === "<p>Testo scritto prima<br>seconda riga</p>", "testo vecchio non convertito");
    await page.click("#f-discussion"); await page.keyboard.press("Control+End"); await page.keyboard.press("Enter");
    await page.keyboard.type("Decisione importante ");
    await page.keyboard.press("Control+b"); await page.keyboard.type("urgente"); await page.keyboard.press("Control+b");
    await page.keyboard.type(" e ");
    await page.keyboard.press("Control+u"); await page.keyboard.type("sottolineata"); await page.keyboard.press("Control+u");
    // la parola «importante» più grande
    await page.evaluate(() => {
      const t = [...document.querySelectorAll("#f-discussion p")].pop().firstChild;
      const r = document.createRange(); r.setStart(t, 10); r.setEnd(t, 20);
      const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
    });
    await page.waitForTimeout(150);
    await page.selectOption(".rich[data-rich=discussion] .rt-size", "4");
    await page.keyboard.press("Control+s"); await page.waitForTimeout(700);
    const d = (await api("GET", `/api/meetings/${m.id}`)).discussion;
    assert(d.includes("<b>urgente</b>") && d.includes("<u>sottolineata</u>") && d.includes('<span class="fs-l">importante</span>'), d);
  });

  await check("carattere dei documenti dal pulsante Aa", async () => {
    const [p] = await api("GET", "/api/procedures");
    await go(`#/procedure/${p.id}`);
    await page.click(".font-btn > .btn");
    await page.selectOption(".font-pop select", "georgia");
    await page.click(".font-pop >> text=A+"); await page.click(".font-pop >> text=A+");
    const st = await page.$eval(".proc-body", (el) => [getComputedStyle(el.querySelector("p")).fontFamily, el.style.getPropertyValue("--doc-size")]);
    assert(st[0].includes("Georgia") && st[1] === "16px", `stile: ${st}`);
    await page.click(".font-pop >> text=Ripristina");
  });

  await check("consulenza: riordino attività e prossima consulenza con attività riportate", async () => {
    const [sara] = await api("GET", "/api/contacts?q=Neri");
    const c = await api("POST", "/api/consultations", { consultant_id: sara.id, date_start: "2027-04-06",
      activities: [{ title: "Primo" }, { title: "Secondo", done: true }, { title: "Terzo" }] });
    await go("#/consulenze");
    await page.evaluate(async (id) => (await import("/js/editors.js")).openConsultationEditor({ id }), c.id);
    await page.waitForSelector("#panel.open .subtask");
    const third = page.locator(".subtask textarea.line:not(.outcome)").nth(2);
    await third.focus(); await page.keyboard.press("Alt+ArrowUp"); await page.keyboard.press("Alt+ArrowUp");
    await page.selectOption("#f-_repeat", "w1");
    await page.click("#panel button:has-text(\"Chiudi giornata\")"); await page.waitForTimeout(900);
    const all = await api("GET", "/api/consultations");
    const next = all.find((x) => x.date_start === "2027-04-13");
    assert(next && next.consultant_id === sara.id && next.next_mode === "settimana", `prossima consulenza non creata: ${await toasts()} ${JSON.stringify(all.map((x) => [x.date_start, x.status, x.next_mode]))}`);
    const full = await api("GET", `/api/consultations/${next.id}`);
    assert(JSON.stringify(full.activities.map((a) => a.title)) === JSON.stringify(["Terzo", "Primo"]), `attività riportate: ${full.activities.map((a) => a.title)}`);
    assert((await toasts()).some((t) => t.includes("2 attività riportate")), "manca l'avviso");
  });

  await check("task collegato a una consulenza dall'elenco dei task", async () => {
    const [sara] = await api("GET", "/api/contacts?q=Neri");
    const c = await api("POST", "/api/consultations", { consultant_id: sara.id, date_start: "2027-09-07", next_mode: "settimana", title: "Giornata settembre" });
    const t = await api("POST", "/api/tasks", { title: "Controllare licenze", due_date: "2027-09-30" });
    await go("#/task");
    const row = page.locator(".item", { hasText: "Controllare licenze" });
    await row.hover();
    await row.locator(".hover-btn").click();
    await page.waitForSelector("#panel.open");
    await click(`#panel .item:has-text("Giornata settembre")`);
    assert((await api("GET", `/api/tasks/${t.id}`)).linked_consultation_id === c.id, "non collegato");
    assert((await row.textContent()).includes("Consulenza"), "manca il badge nella riga del task");
    // nella consulenza compare tra i task collegati e si chiude la giornata: il task passa alla successiva
    await page.evaluate(async (id) => (await import("/js/editors.js")).openConsultationEditor({ id }), c.id);
    await page.waitForSelector("#panel.open .linked-tasks");
    assert((await page.textContent(".linked-tasks")).includes("Controllare licenze"), "non compare nella consulenza");
    await page.click("#panel button:has-text(\"Chiudi giornata\")"); await page.waitForTimeout(900);
    const moved = await api("GET", `/api/tasks/${t.id}`);
    assert(moved.linked_consultation_id !== c.id && moved.linked_consultation_date === "2027-09-14", JSON.stringify(moved.linked_consultation_date));
  });

  await check("Oggi: meteo e notizie dagli interessi", async () => {
    await go("#/impostazioni");
    await page.fill('input[aria-label="Città del meteo"]', "Trento"); await page.keyboard.press("Enter");
    await click('.card:has-text("Meteo e notizie") .item:has-text("Trento")');
    await page.fill('input[aria-label="Nuovo interesse"]', "cybersecurity"); await page.keyboard.press("Enter"); await page.waitForTimeout(400);
    const st = await api("GET", "/api/settings");
    assert(st.weather_place && st.weather_place.name === "Trento" && st.news_topics.includes("cybersecurity"), JSON.stringify([st.weather_place, st.news_topics]));
    await go("#/oggi");
    await page.waitForSelector(".weather-chip-wrap:not([hidden]) .weather-chip b");
    assert((await page.textContent(".weather-chip b")) === "6°", "temperatura nell'icona compatta");
    assert((await page.textContent(".weather-chip .w-chip-place")) === "Trento", "città nell'icona compatta");
    await page.click(".weather-chip"); await page.waitForSelector(".weather-pop .w-temp");
    assert((await page.textContent(".weather-pop .weather")).includes("pioggia 70%"), "previsione di oggi nel dettaglio");
    await page.mouse.click(5, 300);
    await page.waitForSelector(".news-link");
    const a = await page.$eval(".news-link", (el) => [el.getAttribute("href"), el.target, el.rel, el.textContent]);
    assert(a[0].startsWith("https://news.google.com/") && a[1] === "_blank" && a[2].includes("noopener") && a[3].includes("vulnerabilità"), JSON.stringify(a));
  });

  await check("Oggi personalizzabile: aggiungi, allarga, trascina, togli", async () => {
    await api("DELETE", "/api/prefs/home");
    await go("#/oggi");
    await click(".page-head >> text=Personalizza");
    await page.waitForSelector(".home.editing");
    // aggiungi i post-it fissati
    await page.click(".home-edit-bar >> text=Aggiungi pannello");
    await click('.menu >> text=Post-it fissati');
    let lay = await api("GET", "/api/prefs/home");
    assert(lay.panels.some((p) => p.id === "notes" && p.zone === "side"), "post-it non aggiunti");
    // l'agenda: stretta → larga → intera → stretta
    await click('.home-panel[data-id="agenda"] >> text=↔ Stretta');
    assert(await page.$('.col-main .home-panel[data-id="agenda"]'), "l'agenda non è nella colonna larga");
    await click('.home-panel[data-id="agenda"] >> text=↔ Larga');
    assert(await page.$('.home-top .home-panel[data-id="agenda"]'), "l'agenda non è a tutta larghezza");
    await click('.home-panel[data-id="agenda"] >> text=↔ Intera');
    lay = await api("GET", "/api/prefs/home");
    assert(lay.panels.find((p) => p.id === "agenda").zone === "side", "il giro delle larghezze non torna a stretta");
    // altezza compatta
    await click('.home-panel[data-id="plan"] >> text=↕ Automatica');
    lay = await api("GET", "/api/prefs/home");
    assert(lay.panels.find((p) => p.id === "plan").height === "compatta", "altezza");
    // trascina i post-it in cima alla colonna larga
    await page.waitForSelector('.home-panel[data-id="notes"] .empty, .home-panel[data-id="notes"] .mini-notes');
    await page.waitForSelector('.home-panel[data-id="news"] .news-link, .home-panel[data-id="news"] .card-body > .small');
    await page.waitForTimeout(300);
    await page.setViewportSize({ width: 1360, height: 2400 }); // tutto visibile: niente scorrimento durante il trascinamento
    await page.dragAndDrop('.home-panel[data-id="notes"] .home-tools b', '.col-main .home-panel[data-id="plan"] .home-tools', { targetPosition: { x: 40, y: 2 } });
    await page.waitForTimeout(700);
    await page.setViewportSize({ width: 1360, height: 900 });
    lay = await api("GET", "/api/prefs/home");
    const main = lay.panels.filter((p) => p.zone === "main").map((p) => p.id);
    assert(main[0] === "notes", `ordine della colonna larga: ${main}`);
    // togli le notizie e chiudi
    await click('.home-panel[data-id="news"] .home-tools .icon-btn');
    lay = await api("GET", "/api/prefs/home");
    assert(!lay.panels.some((p) => p.id === "news"), "notizie non tolte");
    await click(".page-head >> text=Fine");
    assert(await page.$(".home.editing") === null && await page.$('.home-panel[data-id="notes"]'), "uscita dalla personalizzazione");
    // anche da Impostazioni
    await go("#/impostazioni");
    await page.waitForSelector(".home-pick");
    await page.uncheck('.home-pick input[aria-label="Mostra Post-it fissati"]'); await page.waitForTimeout(500);
    lay = await api("GET", "/api/prefs/home");
    assert(!lay.panels.some((p) => p.id === "notes"), "non tolto dalle impostazioni");
    await api("DELETE", "/api/prefs/home");
  });

  await check("attività passate da un consulente a un altro", async () => {
    const [sara] = await api("GET", "/api/contacts?q=Neri");
    const luca = await api("POST", "/api/contacts", { first_name: "Luca", last_name: "Verdi", is_consultant: true });
    await api("POST", "/api/consultations", { consultant_id: sara.id, date_start: "2027-10-12", title: "Tra 8 giorni" });
    const c = await api("POST", "/api/consultations", { consultant_id: sara.id, date_start: "2027-10-04", title: "Ottobre",
      activities: [{ title: "Alfa", outcome: "metà" }, { title: "Beta", done: true }, { title: "Gamma" }, { title: "Delta" }] });
    const open = async () => {
      await go("#/consulenze");
      await page.evaluate(async (id) => (await import("/js/editors.js")).openConsultationEditor({ id }), c.id);
      await page.waitForSelector("#panel.open .subtask");
    };
    // una sola attività, in una consulenza nuova di Luca
    await open();
    const i = await page.$$eval(".subtask textarea.line:not(.outcome)", (els) => els.findIndex((e) => e.value === "Alfa"));
    await page.locator('.subtask button[title="Passa a un altro consulente"]').nth(i).click();
    await page.waitForSelector("dialog[open]");
    // la consulenza dello stesso consulente (tra 8 giorni) compare tra quelle già pianificate
    assert((await page.textContent("dialog[open]")).includes("stesso consulente"), "mancano le consulenze dello stesso consulente");
    await page.click("#handover-consultant"); await page.fill("#handover-consultant", "Luca V"); await page.keyboard.press("Enter");
    await page.fill('dialog[open] input[aria-label="Data"]', "2027-10-06");
    await click("dialog[open] >> text=Crea e passa");
    let all = await api("GET", "/api/consultations");
    const lc = all.find((x) => x.consultant_id === luca.id && x.date_start === "2027-10-06");
    assert(lc, "consulenza di Luca non creata");
    let lf = await api("GET", `/api/consultations/${lc.id}`);
    assert(JSON.stringify(lf.activities.map((a) => [a.title, a.outcome])) === JSON.stringify([["Alfa", "metà"]]), JSON.stringify(lf.activities));
    // tutte le non chiuse nella stessa consulenza di Luca
    await page.waitForSelector("#panel.open .subtask");
    await page.click("#panel >> text=Passa le attività non chiuse a un altro consulente…");
    await page.waitForSelector("dialog[open]");
    await click(`dialog[open] .item:has-text("Luca Verdi")`);
    lf = await api("GET", `/api/consultations/${lc.id}`);
    assert(JSON.stringify(lf.activities.map((a) => a.title)) === JSON.stringify(["Alfa", "Gamma", "Delta"]), JSON.stringify(lf.activities.map((a) => a.title)));
    const src = await api("GET", `/api/consultations/${c.id}`);
    assert(JSON.stringify(src.activities.map((a) => a.title)) === JSON.stringify(["Beta"]), "nella consulenza di Sara resta solo l'attività fatta");
    // alla chiusura: le non chiuse vanno a Luca
    const d = await api("POST", "/api/consultations", { consultant_id: sara.id, date_start: "2027-11-08", activities: [{ title: "Epsilon" }] });
    await go("#/consulenze");
    await page.evaluate(async (id) => (await import("/js/editors.js")).openConsultationEditor({ id }), d.id);
    await page.waitForSelector("#panel.open #f-carry_to_id");
    await page.click("#f-carry_to_id"); await page.fill("#f-carry_to_id", "Luca"); await page.keyboard.press("Enter");
    await page.click('#panel button:has-text("Chiudi giornata")'); await page.waitForTimeout(900);
    all = await api("GET", "/api/consultations");
    const next = all.filter((x) => x.consultant_id === luca.id && x.date_start > "2027-11-08");
    assert(next.length === 1, `consulenze di Luca dopo l'8 novembre: ${next.length}`);
    const nf = await api("GET", `/api/consultations/${next[0].id}`);
    assert(nf.activities.some((a) => a.title === "Epsilon"), "l'attività non è passata a Luca alla chiusura");
    assert((await toasts()).some((t) => t.includes("attività non chiuse a Luca Verdi")), "manca l'avviso");
  });

  await check("Timeline come vista del Calendario; niente team e niente Activity Desk", async () => {
    await go("#/calendario");
    await click(".page-head .segmented >> text=Timeline");
    assert(await page.$(".tl"), "la vista Timeline non si apre dal Calendario");
    await click(".page-head .segmented >> text=Mese");
    assert(!(await page.$(".tl")), "non si torna alla vista Mese");
    await page.goto(`${BASE}/#/timeline`); await page.waitForSelector(".tl", { timeout: 10000 });
    assert(!(await page.$('nav a[data-section="timeline"]')), "la Timeline è ancora nel menu");
    await go("#/impostazioni");
    const txt = await page.textContent("main");
    assert(!/Activity Desk|Team|colleghi/.test(txt), "in Impostazioni restano team o Activity Desk");
    const sess = await api("GET", "/api/session");
    assert(sess.mode === "personale" && !("needs_setup" in sess), JSON.stringify(sess));
  });

  await check("Impostazioni: versione, backup verificato e ripristinato, cifratura", async () => {
    await go("#/impostazioni");
    await page.waitForSelector('text=È disponibile un aggiornamento', { timeout: 10000 });
    assert(await page.$('nav a[data-section="impostazioni"].has-update'), "manca il pallino dell'aggiornamento nel menu");
    const keep = await api("POST", "/api/tasks", { title: "Prima del backup" });
    await click('button:has-text("Fai un backup adesso")');
    await page.waitForSelector(".backup-list .item", { timeout: 10000 });
    await click('.backup-list .item >> nth=0 >> button:has-text("Verifica")');
    await page.waitForSelector('.backup-list :text("integro")', { timeout: 10000 });
    const lost = await api("POST", "/api/tasks", { title: "Dopo il backup" });
    await click('.backup-list .item >> nth=0 >> button:has-text("Ripristina")');
    await click('dialog[open] button:has-text("Ripristina")');
    await page.waitForTimeout(2500); await page.waitForSelector("main", { timeout: 10000 });
    const tasks = await api("GET", "/api/tasks");
    assert(tasks.some((t) => t.id === keep.id) && !tasks.some((t) => t.id === lost.id), "il ripristino non ha riportato i dati al backup");
    const names = (await api("GET", "/api/backups")).map((b) => b.name);
    assert(names.some((n) => n.includes("prima-del-ripristino")), "manca la copia di sicurezza prima del ripristino");
    const st = await api("GET", "/api/settings");
    if (st.encryption_available) {
      await go("#/impostazioni");
      await click('button:has-text("Cifra i backup con una password")');
      await page.fill('dialog[open] input[aria-label="Password"]', "una-password-lunga");
      await page.fill('dialog[open] input[aria-label="Ripeti la password"]', "una-password-lunga");
      await click('dialog[open] button:has-text("Cifra i backup")');
      await click('dialog[open] button:has-text("Togli quelli in chiaro")');
      await page.waitForTimeout(800);
      const after = await api("GET", "/api/backups");
      assert(after.length && after.every((b) => b.encrypted), JSON.stringify(after.map((b) => b.name)));
      const s2 = await api("GET", "/api/settings");
      assert(s2.backup_encrypted && !("backup_key" in s2), "la chiave dei backup esce dalle impostazioni");
    }
  });

  await check("Cerca: parole in qualsiasi ordine, evidenziate, filtro per tipo", async () => {
    await api("POST", "/api/tasks", { title: "Sostituire nastro libreria", notes: "<p>chiedere a <b>Mario</b> il codice</p>" });
    await page.goto(`${BASE}/#/cerca?q=${encodeURIComponent("mario nastro")}`);
    await page.waitForSelector(".search-results mark", { timeout: 10000 });
    const marks = await page.$$eval(".search-results mark", (els) => els.map((e) => e.textContent.toLowerCase()));
    assert(marks.includes("nastro") && marks.includes("mario"), JSON.stringify(marks));
    assert(!(await page.textContent("main")).includes("\u0002"), "restano i marcatori nel testo");
  });

  await check("Consulenti: ordine con residuo, ore a mano, modello e settimane alterne", async () => {
    const anna = await api("POST", "/api/contacts", { name: "Anna Neri", is_consultant: true, hours_per_day: 7 });
    const y = new Date().getFullYear();
    await api("POST", "/api/consultant_orders", { consultant_id: anna.id, title: "Ordine Anna", date_from: `${y - 1}-01-01`, date_to: `${y + 1}-12-31`, hours_total: 70 });
    const c = await api("POST", "/api/consultations", { consultant_id: anna.id, date_start: "2020-03-02", date_end: "2020-03-03" });
    // fuori dal periodo dell'ordine: nessun ordine
    assert(c.hours_effective === 14 && !c.order_effective_id, JSON.stringify([c.hours_effective, c.order_effective_id]));
    const d = new Date(); d.setDate(d.getDate() - 1); const ieri = d.toISOString().slice(0, 10);
    const c2 = await api("POST", "/api/consultations", { consultant_id: anna.id, date_start: ieri });
    await page.evaluate(async (id) => (await import("/js/editors.js")).openConsultationEditor({ id }), c2.id);
    await page.waitForSelector("#panel.open #f-hours");
    const ph = await page.getAttribute("#f-hours", "placeholder");
    assert(ph.startsWith("7"), `ore automatiche: ${ph}`);
    await page.fill("#f-hours", "3.5");
    await page.selectOption("#f-_repeat", "w2");
    await click('#panel button[type="submit"]'); await page.waitForTimeout(700);
    const saved = await api("GET", `/api/consultations/${c2.id}`);
    assert(saved.hours === 3.5 && saved.next_mode === "settimana" && saved.next_weeks === 2, JSON.stringify([saved.hours, saved.next_mode, saved.next_weeks]));
    await page.goto(`${BASE}/#/consulenze/consulente/${anna.id}`);
    await page.waitForSelector(".order-row", { timeout: 10000 });
    const txt = await page.textContent(".order-row");
    assert(txt.includes("3,5 h") && txt.includes("66,5 h"), txt);
    // salva come modello e crea una consulenza dal modello
    await page.evaluate(async (id) => (await import("/js/editors.js")).openConsultationEditor({ id }), c2.id);
    await page.waitForSelector("#panel.open #f-hours");
    await click('#panel button[aria-label="Altre azioni"]');
    await click('.menu[role=menu] >> text=Salva come modello');
    await page.waitForTimeout(600);
    const tpls = await api("GET", "/api/consultation_templates");
    assert(tpls.some((t) => t.consultant_id === anna.id && t.next_weeks === 2), JSON.stringify(tpls));
    await page.goto(`${BASE}/#/consulenze`); await page.waitForSelector(".page-head");
    await click('.page-head button:has-text("Nuova consulenza")');
    await click('.menu[role=menu] >> text=Da modello');
    await page.fill('dialog[open] input[aria-label="Data"]', `${y + 1}-02-02`);
    await click('dialog[open] button:has-text("Crea")'); await page.waitForTimeout(600);
    const all = await api("GET", `/api/consultations?consultant_id=${anna.id}`);
    assert(all.some((x) => x.date_start === `${y + 1}-02-02` && x.template_id), JSON.stringify(all.map((x) => x.date_start)));
  });

  await check("Società: contratto unico con più consulenti", async () => {
    const y = new Date().getFullYear();
    const p1 = await api("POST", "/api/contacts", { name: "Piero Gialli", company: "Gamma Consulting", is_consultant: true, hours_per_day: 8 });
    const p2 = await api("POST", "/api/contacts", { name: "Lucia Verdi", company: "Gamma Consulting", is_consultant: true, hours_per_day: 4 });
    const gamma = (await api("GET", "/api/companies")).find((x) => x.name === "Gamma Consulting");
    await api("POST", "/api/consultant_orders", { company_id: gamma.id, title: "Contratto Gamma", date_from: `${y - 1}-01-01`, date_to: `${y + 1}-12-31`, hours_total: 200 });
    const d = new Date(); d.setDate(d.getDate() - 2); const prima = d.toISOString().slice(0, 10);
    await api("POST", "/api/consultations", { consultant_id: p1.id, date_start: prima });
    await api("POST", "/api/consultations", { consultant_id: p2.id, date_start: prima });
    await page.goto(`${BASE}/#/consulenze`); await page.waitForSelector(".page-head");
    await click('.page-head ~ .filters .segmented >> text=Società e consulenti');
    await page.waitForSelector('a.consultant-tile:has-text("Gamma Consulting")', { timeout: 10000 });
    await click('a.consultant-tile:has-text("Gamma Consulting")');
    await page.waitForSelector('.order-row:has-text("Contratto Gamma")', { timeout: 10000 });
    const txt = await page.textContent('.order-row:has-text("Contratto Gamma")');
    assert(txt.includes("12 h") && txt.includes("Piero Gialli") && txt.includes("Lucia Verdi") && txt.includes("188 h"), txt);
    assert((await page.textContent("main")).includes("Unici per la società"), "manca il gruppo dei contratti unici");
    await page.goto(`${BASE}/#/consulenze/consulente/${p2.id}`);
    await page.waitForSelector('.order-row:has-text("Contratto Gamma")', { timeout: 10000 });
    assert((await page.textContent('.order-row:has-text("Contratto Gamma")')).includes("di cui sue: 4 h"), "manca la parte del consulente");
  });

  await check("checklist: nuovo modello dal modulo (nome, passi) e avvio", async () => {
    await go("#/checklist");
    await click('button:has-text("Nuovo modello")');
    await page.waitForSelector("#panel.open #f-name");
    await page.fill("#f-name", "Rilascio patch");
    await page.fill("#f-steps", "Backup\nPatch\nVerifica");
    await click('#panel button[type="submit"]'); await page.waitForTimeout(700);
    const t = (await api("GET", "/api/checklist_templates")).find((x) => x.name === "Rilascio patch");
    assert(t && t.steps.length === 3, JSON.stringify(t));
    await page.waitForSelector('main :text("Rilascio patch")');
  });

  await check("Ferie, festività e colore delle procedure", async () => {
    const y = new Date().getFullYear() + 1;
    const ugo = await api("POST", "/api/contacts", { name: "Ugo Grigi", is_consultant: true, hours_per_day: 8 });
    const c = await api("POST", "/api/consultations", { consultant_id: ugo.id, date_start: `${y}-12-21`, date_end: `${y}-12-27` });
    const natale = new Date(`${y}-12-25T12:00`).getDay(), stefano = new Date(`${y}-12-26T12:00`).getDay();
    const feste = [natale, stefano].filter((d) => d > 0 && d < 6).length;
    assert(c.days === 5 - feste, `giornate con Natale: ${c.days}`);
    await page.goto(`${BASE}/#/consulenze/consulente/${ugo.id}`);
    await page.waitForSelector('button:has-text("Segna ferie")', { timeout: 10000 });
    await click('button:has-text("Segna ferie")');
    await page.waitForSelector("#panel.open #f-date_from");
    await page.fill("#f-date_from", `${y}-12-21`); await page.fill("#f-date_to", `${y}-12-22`);
    await click('#panel button[type="submit"]'); await page.waitForTimeout(700);
    const after = await api("GET", `/api/consultations/${c.id}`);
    assert(after.days === 3 - feste && after.consultant_absence === "ferie", JSON.stringify([after.days, after.consultant_absence]));
    await page.waitForSelector('main :text("in ferie")', { timeout: 10000 });
    // festività e chiusure in Impostazioni
    await go("#/impostazioni");
    await page.waitForSelector('main :text("Festività e chiusure")');
    await page.fill('textarea[aria-label="Chiusure in più"]', "21/05 San Zeno");
    await click('button:has-text("Salva le chiusure")'); await page.waitForTimeout(600);
    assert(JSON.stringify((await api("GET", "/api/settings")).closure_days) === '[{"date":"05-21","name":"San Zeno"}]', "chiusura non salvata");
    // colore di una procedura
    await go("#/procedure");
    await click('.page-head button:has-text("Nuova procedura")');
    await page.waitForSelector("#panel.open #f-title");
    await page.fill("#f-title", "Procedura rossa");
    await click('#panel button[aria-label="Rosso"]');
    await click('#panel button[type="submit"]'); await page.waitForTimeout(800);
    const pr = (await api("GET", "/api/procedures")).find((x) => x.title === "Procedura rossa");
    assert(pr && pr.color === "rosso", JSON.stringify(pr && pr.color));
    await go("#/procedure");
    await page.waitForSelector('.chips-filter[aria-label="Colore"]');
  });

  await check("Outlook: appuntamenti nel Calendario e in Oggi, consulenza dal modello", async () => {
    await api("PUT", "/api/settings", { outlook_enabled: true });
    const marco = await api("POST", "/api/contacts", { name: "Marco Gialli", is_consultant: true });
    await api("POST", "/api/consultation_templates", { name: "Marco infrastruttura", consultant_id: marco.id, location: "Sala server",
      activities: ["Aggiornamenti"], outlook_match: "Consulenza Marco" });
    const t = new Date(); const pad = (n) => String(n).padStart(2, "0");
    const oggi = `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`;
    const r = await api("POST", "/api/outlook/import", { ok: true, from: oggi, to: oggi, items: [
      { id: "OL1", subject: "Call con il fornitore", start: `${oggi}T11:00`, end: `${oggi}T11:30` },
      { id: "OL2", subject: "Consulenza Marco", start: `${oggi}T09:00`, end: `${oggi}T13:00` },
    ] });
    assert(r.events === 2 && r.created === 1, JSON.stringify(r));
    const cons = (await api("GET", `/api/consultations?consultant_id=${marco.id}`))[0];
    assert(cons && cons.location === "Sala server" && cons.hours === 4 && cons.outlook_key, JSON.stringify(cons));
    await page.evaluate(async () => { (await import("/js/ui.js")).store.settings = await (await fetch("/api/settings")).json(); });
    await go("#/oggi");
    await page.waitForSelector('main :text("Call con il fornitore")', { timeout: 10000 });
    await page.goto(`${BASE}/#/calendario`); await page.waitForSelector(".page-head");
    await click('.page-head .segmented >> text=Mese');
    await page.waitForSelector(".cal-item.outlook", { timeout: 10000 });
    const chips = await page.$$eval(".cal-item.outlook", (els) => els.map((e) => e.textContent));
    assert(chips.some((c) => c.includes("Call con il fornitore")) && !chips.some((c) => c.includes("Consulenza Marco")), JSON.stringify(chips));
    await click('.cal-item.outlook:has-text("Call con il fornitore")');
    await page.waitForSelector('#panel.open :text("Appuntamento di Outlook")');
    await click('#panel button:has-text("Non farne una consulenza")'); await page.waitForTimeout(500);
    const evs = await api("GET", `/api/outlook/events?from=${oggi}&to=${oggi}`);
    assert(evs.find((e) => e.subject === "Call con il fornitore").ignored === 1, "non segnato come da ignorare");
    await page.waitForSelector('#panel.open button:has-text("Togli da Plancia")');
    await click('#panel.open button:has-text("Togli da Plancia")');
    await click('dialog[open] button:has-text("Togli da Plancia")'); await page.waitForTimeout(500);
    const left = await api("GET", `/api/outlook/events?from=${oggi}&to=${oggi}`);
    assert(!left.some((e) => e.subject === "Call con il fornitore"), "appuntamento non tolto");
    await go("#/impostazioni");
    await page.waitForSelector('main :text("Calendario di Outlook")');
    assert((await page.textContent("main")).includes("2 appuntamenti"), "manca lo stato della lettura");
    await page.waitForSelector('main :text("Tolti da Plancia (1)")');
    await api("POST", "/api/outlook/import", { ok: true, from: oggi, to: oggi, items: [], calendars: [
      { id: "A1", name: "Calendario", path: "\\\\me@x.it\\Calendario", count: 5, default: true },
      { id: "B2", name: "Progetti", path: "\\\\me@x.it\\Calendario\\Progetti", count: 2 }] });
    await page.reload(); await page.waitForSelector(".page-head");
    await page.waitForSelector('main :text("Calendari da leggere")');
    await click('main label:has-text("Progetti") input');
    await click('main button:has-text("Usa questi calendari")'); await page.waitForTimeout(800);
    assert(JSON.stringify((await api("GET", "/api/settings")).outlook_folders) === '["A1","B2"]', "calendari non salvati");
    await api("POST", "/api/outlook/import", { ok: true, from: oggi, to: oggi, items: [
      { id: "OL1", subject: "Call con il fornitore", start: `${oggi}T11:00`, end: `${oggi}T11:30` }] });
    await page.reload(); await page.waitForSelector(".page-head");
    await page.waitForSelector('main :text("Tolti da Plancia (1)")');
    await click('main button:has-text("Rimetti")'); await page.waitForTimeout(500);
    assert((await api("GET", `/api/outlook/events?from=${oggi}&to=${oggi}`)).some((e) => e.subject === "Call con il fornitore"), "non rimesso");
  });

  await check("nessun errore JavaScript", async () => { assert(!errors.length, errors.join(" | ")); });
  await browser.close();
  console.log(JSON.stringify(results));
  process.exit(results.every((r) => r.ok) ? 0 : 1);
})().catch((err) => { console.log(JSON.stringify([...results, { name: "avvio", ok: false, error: String(err) }])); process.exit(1); });
