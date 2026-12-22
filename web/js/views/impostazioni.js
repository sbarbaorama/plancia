// Impostazioni: aspetto, pagina Oggi, carattere, giornata, notifiche, aziende, backup, dati, meteo e notizie.
import { del, get, post, put } from "../api.js";
import { BASE_THEMES, THEMES, applyTheme, previewTheme } from "../app.js";
import { extrasSettings } from "../esterni.js";
import { homeSettingsCard } from "../home.js";
import { backupCard, versionCard } from "../manutenzione.js";
import { outlookCard } from "../outlook.js";
import { FONT_AREAS, fontControls } from "../fonts.js";
import { openEditor } from "../form.js";
import {
  badge, card, clear, closePanel, combo, confirmDialog, fmtDate, h, icon, invalidate,
  onSubmitOnce, openPanel, pageHead, select, showError, store, toast,
} from "../ui.js";

export async function render(root, ctx) {
  const s = await get("/api/settings");
  store.settings = s;
  if (!ctx.isCurrent()) return;
  const reload = () => render(root, ctx);
  const save = async (data, msg = "Impostazioni salvate") => {
    try { store.settings = await put("/api/settings", data); applyTheme(store.settings); toast(msg, "ok"); } catch (err) { showError(err); }
  };

  // tema: passando col mouse (o con Tab) si vede l'anteprima, il clic lo sceglie
  const restore = () => applyTheme(store.settings, false);
  const themeBtn = ([v, l, , sw]) => h("button", {
    type: "button", class: `theme-opt${v === s.theme ? " on" : ""}`, "aria-pressed": String(v === s.theme),
    onmouseenter: () => previewTheme(v), onfocus: () => previewTheme(v), onmouseleave: restore, onblur: restore,
    onclick: () => save({ theme: v }, `Tema: ${l}`).then(reload),
  }, h("span", { class: "theme-sw", style: { "--a": sw[0], "--b": sw[1], "--c": sw[2] } }), h("span", {}, l));
  const look = card("Aspetto", h("div", { class: "card-body form" },
    h("div", { class: "field" }, h("span", {}, "Tema ", h("span", { class: "hint" }, "— passa sopra un tema per vederlo, fai clic per sceglierlo")),
      ["Base", "Tenui", "Decisi"].map((g) => h("div", { class: "theme-group" }, h("div", { class: "small muted" }, g),
        h("div", { class: "theme-grid" }, [...BASE_THEMES, ...THEMES].filter((t) => t[2] === g).map(themeBtn))))),
    h("p", { class: "hint" }, "I temi tenui hanno anche una versione scura, usata quando Windows è in modalità scura."),
    h("div", { class: "form-row" },
      h("label", { class: "field" }, "Densità degli elenchi", select("density", [["comoda", "Comoda"], ["compatta", "Compatta"]], s.density, { onchange: (e) => save({ density: e.target.value }) })))));

  const dayForm = h("form", { class: "card-body form" },
    h("div", { class: "form-row" },
      h("label", { class: "field" }, "Ore disponibili al giorno", h("input", { name: "work_hours", type: "number", step: "0.5", min: "0.5", max: "16", value: s.work_hours })),
      h("label", { class: "field" }, "Inizio giornata", h("input", { name: "day_start", type: "time", value: s.day_start })),
      h("label", { class: "field" }, "Fine giornata", h("input", { name: "day_end", type: "time", value: s.day_end }))),
    h("p", { class: "hint" }, "Servono alla pagina Pianifica: la capacità del giorno è data da queste ore meno le riunioni."),
    h("div", {}, h("button", { class: "btn btn-primary", type: "submit" }, "Salva")));
  dayForm.addEventListener("submit", (e) => { e.preventDefault(); save(Object.fromEntries(new FormData(dayForm))); });

  const notif = card("Notifiche del browser", h("div", { class: "card-body stack" },
    h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!s.notifications, onchange: (e) => save({ notifications: e.target.checked ? 1 : 0 }) }),
      "Avvisami di solleciti, scadenze in preavviso, task in ritardo e appuntamenti tra 15 minuti"),
    h("div", { class: "row" },
      h("span", { class: "small muted" }, "Permesso del browser: ", h("b", {}, "Notification" in window ? ({ granted: "concesso", denied: "negato", default: "da chiedere" }[Notification.permission]) : "non supportato")),
      "Notification" in window && Notification.permission !== "granted" ? h("button", { class: "btn btn-sm", type: "button", onclick: async () => {
        const p = await Notification.requestPermission(); toast(p === "granted" ? "Notifiche attive" : "Permesso non concesso", p === "granted" ? "ok" : "warn"); reload();
      } }, "Attiva nel browser") : null),
    h("p", { class: "hint" }, "Le notifiche arrivano mentre Plancia è aperta (anche ridotta a icona).")));

  const fileIn = h("input", { type: "file", accept: ".json", hidden: true, onchange: async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    if (!(await confirmDialog("Importare il file? SOSTITUISCE tutti i dati attuali.", { confirm: "Importa e sostituisci", detail: "Prima dell'import viene fatto un backup dei dati attuali." }))) return;
    try {
      const data = JSON.parse(await f.text());
      const r = await post("/api/import", data);
      toast(`Import completato: ${r.counts.tasks || 0} task, ${r.counts.customers || 0} clienti`, "ok", 5000);
      invalidate("customers", "projects", "contacts");
    } catch (err) { showError(err); }
  } });
  const data = card("Dati", h("div", { class: "card-body stack" },
    h("p", { class: "muted" }, "L'export JSON contiene tutti i dati (non i file allegati, che restano nella cartella «data/allegati» e nella copia dei backup)."),
    h("div", { class: "row" },
      h("a", { class: "btn", href: "/api/export" }, icon("download"), "Esporta JSON"),
      h("button", { class: "btn", type: "button", onclick: () => fileIn.click() }, icon("upload"), "Importa JSON…"), fileIn)));

  clear(root,
    pageHead("Impostazioni", `Plancia ${store.session.version}`),
    h("div", { class: "cols" },
      h("div", { class: "col-main" }, look, homeSettingsCard(),
        card("Carattere dei documenti", h("div", { class: "card-body stack" },
          h("p", { class: "hint" }, "Tipo e dimensione del testo nei campi e nella stampa. La scelta vale su questo PC; si cambia anche dal pulsante «Aa» dentro verbali, consulenze e procedure."),
          FONT_AREAS.map(([k, l]) => h("div", { class: "stack", style: { gap: "4px" } }, h("b", { class: "small" }, l), fontControls(k))))),
        card("Giornata", dayForm), await holidaysCard(s, save, reload), notif, await companiesCard(reload), backupCard(s, reload)),
      h("div", { class: "col-side" }, versionCard(), outlookCard(s, reload), extrasSettings(s, reload), data,
        card("Scorciatoie", h("div", { class: "card-body small stack", style: { gap: "6px" } },
          h("div", {}, h("kbd", {}, "Ctrl K"), " palette: cerca, vai a, crea («task @SIGLA titolo ven»)"),
          h("div", {}, h("kbd", {}, "N"), " nuovo task"), h("div", {}, h("kbd", {}, "/"), " cerca"),
          h("div", {}, h("kbd", {}, "Ctrl Invio"), " salva il modulo aperto"), h("div", {}, h("kbd", {}, "Ctrl S"), " salva il verbale"),
          h("div", {}, h("kbd", {}, "Esc"), " chiude il pannello"))))));
}

// ------------------------------------------------------------------ aziende (menu a tendina dei contatti)
async function companiesCard(reload) {
  const items = await get("/api/companies").catch(() => []);
  const done = () => { invalidate("companies", "contacts"); reload(); };
  const rename = (c) => openEditor("companies", c, { title: "Rinomina azienda", deletable: false, onSave: done,
    extra: () => h("p", { class: "hint" }, c.contacts_count ? `Il nuovo nome passa anche ai ${c.contacts_count} contatti di questa azienda.` : "Nessun contatto usa questa azienda.") });
  const merge = (c) => {
    const target = combo({ name: "into_id", id: "merge-into", options: items.filter((x) => x.id !== c.id).map((x) => [x.id, x.name, x.name]), emptyLabel: "Scegli l'azienda che resta" });
    const form = h("form", { class: "form" },
      h("p", {}, `I contatti di «${c.name}» (${c.contacts_count}) passano all'azienda scelta; «${c.name}» viene tolta dall'elenco.`),
      h("div", { class: "field" }, h("label", { for: "merge-into" }, "Unisci in"), target),
      h("div", { class: "panel-foot" }, h("button", { class: "btn btn-primary", type: "submit" }, "Unisci"),
        h("button", { class: "btn", type: "button", onclick: () => closePanel() }, "Annulla")));
    onSubmitOnce(form, async () => {
      const into = form.elements.namedItem("into_id").value;
      if (!into) { toast("Scegli l'azienda in cui unire", "error"); return; }
      try { await post(`/api/companies/${c.id}/merge`, { into_id: Number(into) }); toast("Aziende unite", "ok"); closePanel(); done(); } catch (err) { showError(err); }
    });
    openPanel("Unisci aziende", form);
  };
  const remove = async (c) => {
    if (!(await confirmDialog(`Togliere «${c.name}» dall'elenco delle aziende?`, { confirm: "Togli" }))) return;
    try { await del(`/api/companies/${c.id}`); toast("Azienda tolta", "ok"); done(); } catch (err) { showError(err); }
  };
  return card("Aziende", h("div", { class: "card-body stack" },
    h("p", { class: "hint" }, "L'elenco del menu «Azienda» dei contatti. Rinominando un'azienda si aggiornano i suoi contatti; i doppioni (es. «Acme» e «Acme Srl») si uniscono."),
    items.length ? h("ul", { class: "list compact-list" }, items.map((c) => h("li", { class: "item" },
      h("span", { class: "main-col" }, h("b", {}, c.name), h("span", { class: "small muted" }, ` · ${c.contacts_count === 1 ? "1 contatto" : `${c.contacts_count} contatti`}`)),
      h("button", { class: "btn btn-sm", type: "button", onclick: () => rename(c) }, "Rinomina"),
      items.length > 1 ? h("button", { class: "btn btn-sm", type: "button", onclick: () => merge(c) }, "Unisci in…") : null,
      !c.contacts_count ? h("button", { class: "icon-btn", type: "button", "aria-label": `Togli ${c.name}`, onclick: () => remove(c) }, icon("trash")) : null)))
      : h("div", { class: "muted small" }, "Nessuna azienda. Si aggiungono dal campo «Azienda» dei contatti."),
    h("div", {}, h("button", { class: "btn btn-sm", type: "button", onclick: () => openEditor("companies", null, { title: "Nuova azienda", onSave: done }) }, icon("plus"), "Azienda"))));
}

/** Festività nazionali (fisse) e chiusure in più: non contano nelle ore delle consulenze. */
async function holidaysCard(s, save, reload) {
  const year = new Date().getFullYear();
  const [cur, next] = await Promise.all([get(`/api/holidays?year=${year}`), get(`/api/holidays?year=${year + 1}`)]).catch(() => [null, null]);
  const asLine = (c) => {
    const p = c.date.split("-");
    return p.length === 3 ? `${p[2]}/${p[1]}/${p[0]} ${c.name}` : `${p[1]}/${p[0]} ${c.name}`;
  };
  const ta = h("textarea", { rows: 4, value: (s.closure_days || []).map(asLine).join("\n"), placeholder: "21/05 San Zeno (patrono)\n24/12/2026 Chiusura aziendale",
    "aria-label": "Chiusure in più", style: { width: "100%" } });
  const list = (d) => d ? h("div", { class: "small", style: { columns: 2, columnGap: "16px" } },
    d.holidays.map((x) => h("div", {}, h("b", {}, `${fmtDate(x.date, { weekday: true })} `), x.name))) : null;
  return card("Festività e chiusure", h("div", { class: "card-body stack" },
    h("p", { class: "hint", style: { marginTop: 0 } }, "Nelle ore delle consulenze non contano sabato, domenica, le festività nazionali "
      + "e le chiusure scritte qui sotto (oltre alle ferie segnate nella scheda di ogni consulente). Se una consulenza cade tutta in un giorno festivo, conta lo stesso."),
    h("details", {}, h("summary", { class: "small" }, `Festività nazionali ${year} e ${year + 1}`),
      h("div", { class: "stack", style: { marginTop: "8px" } }, h("b", { class: "small" }, String(year)), list(cur), h("b", { class: "small" }, String(year + 1)), list(next))),
    h("label", { class: "field" }, "Chiusure in più (una per riga: gg/mm ogni anno, gg/mm/aaaa una volta sola, poi il nome)", ta),
    h("div", {}, h("button", { class: "btn btn-sm", type: "button", onclick: async () => { await save({ closure_days: ta.value }, "Chiusure salvate"); reload(); } }, "Salva le chiusure"))));
}
