// Consulenti: scheda del consulente (ore fisse, ordini con residuo, consulenze con le ore), ordini/contratti,
// modelli di consulenza e ripetizione «ogni N settimane».
import { get, post, put } from "./api.js";
import { openEditor } from "./form.js";
import {
  badge, card, clear, customerChip, fmtDate, h, icon, kpi, loadContacts, pageHead, popMenu, showError, store, toast, todayISO,
} from "./ui.js";

const num = (n, d = 1) => (n === null || n === undefined ? "—" : Number(n).toLocaleString("it-IT", { maximumFractionDigits: d }));
const hours = (n) => `${num(n)} h`;
const euro = (n) => (n === null || n === undefined ? "—" : Number(n).toLocaleString("it-IT", { style: "currency", currency: "EUR" }));

// ------------------------------------------------------------------ ripetizione
/** Valore della scelta «Si ripete» a partire da next_mode e next_weeks. */
export const repeatValue = (v) => (v.next_mode === "settimana" ? `w${v.next_weeks || 1}` : v.next_mode || "nessuna");
export function repeatOptions(withDate = true) {
  return [["nessuna", "No"], ["w1", "Ogni settimana"], ["w2", "Ogni 2 settimane (settimane alterne)"], ["w3", "Ogni 3 settimane"],
    ["w4", "Ogni 4 settimane"], ["mese", "Una volta al mese"], ...(withDate ? [["data", "In una data precisa"]] : [])];
}
/** "w2" → { next_mode: "settimana", next_weeks: 2 } */
export function readRepeat(value) {
  const m = /^w(\d)$/.exec(value || "");
  return m ? { next_mode: "settimana", next_weeks: Number(m[1]) } : { next_mode: value || "nessuna", next_weeks: 1 };
}
export function repeatText(v) {
  if (v.next_mode === "settimana") return Number(v.next_weeks) > 1 ? `ogni ${v.next_weeks} settimane` : "ogni settimana";
  if (v.next_mode === "mese") return "una volta al mese";
  if (v.next_mode === "data") return v.next_date ? `il ${fmtDate(v.next_date)}` : "in una data precisa";
  return "";
}

// ------------------------------------------------------------------ ordini
/** Barra con ore (o euro) usate, pianificate e residuo di un ordine. */
export function orderBar(o) {
  const u = o.usage || {};
  const total = u.hours_total;
  const pct = (x) => (total ? `${Math.min(100, (100 * x) / total)}%` : "0%");
  const over = total !== null && total !== undefined && u.hours_residual < 0;
  const euroMode = o.budget_kind === "euro";
  return h("div", { class: "stack", style: { gap: "4px" } },
    h("div", { class: "bar", title: "Fatte · pianificate" },
      h("span", { class: over ? "over" : "", style: { width: pct(u.hours_done || 0) } }),
      h("span", { class: "b2", style: { width: pct(u.hours_planned || 0) } })),
    h("div", { class: "row small", style: { flexWrap: "wrap", gap: "4px 12px" } },
      h("span", {}, h("b", {}, hours(u.hours_done)), total ? ` fatte su ${hours(total)}` : " fatte"),
      u.hours_planned ? h("span", { class: "muted" }, `${hours(u.hours_planned)} pianificate`) : null,
      euroMode ? h("span", {}, "Residuo ", h("b", { style: { color: over ? "var(--danger)" : "" } }, euro(u.amount_residual)),
        u.hours_residual !== null ? ` (≈ ${hours(u.hours_residual)})` : "")
        : total ? h("span", {}, "Residuo ", h("b", { style: { color: over ? "var(--danger)" : "" } }, hours(u.hours_residual))) : null,
      u.hours_planned && total ? h("span", { class: "muted" }, `dopo le pianificate: ${hours(u.hours_residual_after_planned)}`) : null));
}

/** Un contratto con periodo, budget, barra e (se è della società) le ore di ogni consulente. */
export function orderBlock(o, reload, { me = null } = {}) {
  const u = o.usage || {};
  return h("div", { class: "order-row", onclick: () => openOrderEditor(o, { onSave: reload }) },
    h("div", { class: "row", style: { flexWrap: "wrap" } }, h("b", { style: { flex: 1 } }, o.title),
      o.shared ? badge(`contratto unico ${o.company_name || "della società"}`, "accent") : o.consultant_name && !me ? badge(o.consultant_name) : null,
      u.state === "scaduto" ? badge("concluso") : u.state === "futuro" ? badge("non ancora iniziato", "info") : badge("attivo", "ok"),
      o.attachments_count ? badge(`${o.attachments_count} allegati`, "accent") : badge("contratto da allegare", "warn")),
    h("div", { class: "row small muted", style: { flexWrap: "wrap" } },
      h("span", {}, o.date_from || o.date_to ? `${o.date_from ? fmtDate(o.date_from, { year: true }) : "…"} – ${o.date_to ? fmtDate(o.date_to, { year: true }) : "…"}` : "senza periodo"),
      o.budget_kind === "euro" ? h("span", {}, `${euro(o.amount_total)}${o.hourly_rate ? ` · ${euro(o.hourly_rate)}/h` : " · manca la tariffa oraria"}`)
        : h("span", {}, `${hours(o.hours_total)}${o.hourly_rate ? ` · ${euro(o.hourly_rate)}/h` : ""}`),
      customerChip(o), h("span", {}, `${u.consultations || 0} consulenze`),
      me && o.shared ? h("span", {}, `di cui sue: ${hours(u.mine_done)}`) : null),
    orderBar(o),
    o.shared && (u.by_consultant || []).length && !me ? h("div", { class: "row small", style: { flexWrap: "wrap", gap: "4px 14px" } },
      u.by_consultant.map((p) => h("span", {}, h("a", { href: `#/consulenze/consulente/${p.id}`, onclick: (e) => e.stopPropagation() }, p.name), ": ",
        h("b", {}, hours(p.hours_done)), p.hours_planned ? h("span", { class: "muted" }, ` + ${hours(p.hours_planned)} pianificate`) : null))) : null);
}

export function openOrderEditor(order, { prefill = {}, onSave } = {}) {
  return openEditor("consultant_orders", order, {
    prefill, onSave, wide: false,
    title: order?.id ? "Ordine / contratto" : "Nuovo ordine / contratto",
    extra: (v, form) => {
      const kind = form.elements.namedItem("budget_kind");
      const sync = () => {
        const eu = kind.value === "euro";
        form.elements.namedItem("hours_total").closest(".field").hidden = eu;
        form.elements.namedItem("amount_total").closest(".field").hidden = !eu;
      };
      kind.addEventListener("change", sync);
      sync();
      return h("p", { class: "hint" }, "Contratto di un consulente: scegli il consulente. Contratto unico della società, su cui girano "
        + "più consulenti: scegli la società e lascia vuoto il consulente. Le ore di ogni consulenza contano sul contratto che ne copre "
        + "la data (prima quello del consulente, poi quello della sua società) o su quello scelto nella consulenza. "
        + "Con il budget in euro serve la tariffa oraria per calcolare il residuo. Il contratto firmato si allega qui sotto, dopo averlo creato.");
    },
  });
}

// ------------------------------------------------------------------ ferie
const ABS_LABEL = { ferie: "Ferie", malattia: "Malattia", permesso: "Permesso", altro: "Assenza" };
const absRange = (a) => (a.date_to && a.date_to !== a.date_from
  ? `${fmtDate(a.date_from, { weekday: true })} – ${fmtDate(a.date_to, { weekday: true, year: true })}` : fmtDate(a.date_from, { weekday: true, year: true }));

export function openAbsenceEditor(a, { prefill = {}, onSave } = {}) {
  return openEditor("consultant_absences", a, {
    prefill, onSave, wide: false, title: a?.id ? "Ferie / assenza" : "Segna ferie o assenza",
    extra: () => h("p", { class: "hint" }, "I giorni di ferie o assenza non contano nelle ore delle consulenze del consulente; "
      + "se una consulenza cade in quei giorni compare un avviso. Per un giorno solo lascia vuoto «Al»."),
  });
}

/** Elenco delle ferie (prossime in alto, passate sotto) con modifica al clic. */
export function absencesList(list, reload, { showName = false } = {}) {
  const today = todayISO();
  const next = list.filter((a) => (a.date_to || a.date_from) >= today).sort((a, b) => a.date_from.localeCompare(b.date_from));
  const past = list.filter((a) => !next.includes(a)).slice(0, 5);
  const item = (a) => h("li", { class: "item", onclick: () => openAbsenceEditor(a, { onSave: reload }), style: { cursor: "pointer" } },
    h("div", { class: "main-col" },
      h("div", { class: "t-title" }, showName ? `${a.consultant_name} · ` : "", absRange(a)),
      h("div", { class: "meta" }, badge(ABS_LABEL[a.kind] || a.kind, a.kind === "ferie" ? "info" : "warn"),
        h("span", {}, `${a.workdays} giorn${a.workdays === 1 ? "o" : "i"} lavorativ${a.workdays === 1 ? "o" : "i"}`), a.notes ? h("span", {}, a.notes) : null)));
  return [
    next.length ? h("ul", { class: "list compact-list" }, next.map(item)) : h("p", { class: "hint" }, "Nessuna ferie in programma."),
    past.length ? [h("div", { class: "group-title" }, "Passate"), h("ul", { class: "list compact-list" }, past.map(item))] : null,
  ];
}

// ------------------------------------------------------------------ modelli
export function openTemplateEditor(tpl, { prefill = {}, onSave } = {}) {
  return openEditor("consultation_templates", tpl, {
    prefill, onSave,
    title: tpl?.id ? "Modello di consulenza" : "Nuovo modello di consulenza",
    layout: [["name"], ["consultant_id", "customer_id"], ["title"], ["location", "project_id"], ["activities"], ["notes"], ["outlook_match"]],
    extra: (v) => {
      const sel = h("select", { name: "_repeat", id: "f-_repeat" }, repeatOptions(false).map(([k, l]) => h("option", { value: k, selected: k === repeatValue(v) }, l)));
      return [h("p", { class: "hint", style: { marginTop: "-8px" } }, "Riconosci in Outlook: parole (separate da virgola) che si trovano nell'oggetto o nei partecipanti "
        + "degli appuntamenti di Outlook di questa consulenza, es. «Consulenza Sara, sara.bianchi@». Con il calendario di Outlook attivo "
        + "(Impostazioni) quegli appuntamenti diventano consulenze con i dati di questo modello."),
        h("label", { class: "field", for: "f-_repeat" }, "Si ripete", sel),
        h("p", { class: "hint" }, "Con «Nuova consulenza → da modello» la consulenza nasce già con consulente, cliente, luogo, attività e ripetizione. "
          + "Chiudendo la giornata nasce la successiva (es. dopo 2 settimane).")];
    },
    transform: (data, form) => readRepeat(form.elements.namedItem("_repeat").value),
  });
}

/** Chiede la data e crea la consulenza dal modello. */
export async function newFromTemplate(tpl, onSave) {
  const date = h("input", { type: "date", value: todayISO(), "aria-label": "Data" });
  const end = h("input", { type: "date", "aria-label": "Fino al" });
  const ok = await new Promise((resolve) => {
    const dlg = h("dialog", { "aria-label": "Consulenza da modello" },
      h("form", { method: "dialog" },
        h("div", { class: "dialog-body stack" }, h("p", { style: { fontWeight: 600 } }, `Nuova consulenza: ${tpl.name}`),
          h("p", { class: "muted small" }, [tpl.consultant_name, tpl.customer_code || tpl.customer_name, tpl.location, repeatText(tpl)].filter(Boolean).join(" · ")),
          h("div", { class: "form-row" }, h("label", { class: "field" }, "Data", date), h("label", { class: "field" }, "Fino al (se più giorni)", end))),
        h("div", { class: "dialog-foot" },
          h("button", { class: "btn", type: "button", onclick: () => dlg.close("") }, "Annulla"),
          h("button", { class: "btn btn-primary", type: "submit", value: "ok" }, "Crea"))));
    dlg.addEventListener("close", () => { resolve(dlg.returnValue === "ok"); dlg.remove(); });
    document.body.append(dlg);
    dlg.showModal();
  });
  if (!ok) return null;
  try {
    const c = await post("/api/consultations/from_template", { template_id: tpl.id, date_start: date.value, date_end: end.value || null });
    toast(`Consulenza creata per il ${fmtDate(c.date_start, { weekday: true })}`, "ok");
    onSave?.(c);
    return c;
  } catch (err) { showError(err); return null; }
}

/** Menu «Nuova consulenza»: vuota o da uno dei modelli. */
export async function newConsultationMenu(anchor, { openBlank, onSave }) {
  const tpls = await get("/api/consultation_templates").catch(() => []);
  if (!tpls.length) { openBlank(); return; }
  popMenu(anchor, [
    ["Consulenza vuota", "plus", openBlank],
    ...tpls.map((t) => [`Da modello: ${t.name}`, "consulenze", () => newFromTemplate(t, onSave)]),
  ]);
}

export function templatesView(tpls, reload) {
  const add = h("button", { class: "btn", type: "button", onclick: () => openTemplateEditor(null, { onSave: reload }) }, icon("plus"), "Nuovo modello");
  if (!tpls.length) {
    return h("div", { class: "card card-pad stack" },
      h("p", {}, "Nessun modello. Un modello ricorda consulente, cliente, luogo, attività e ripetizione di una consulenza che si ripete "
        + "(es. la stessa consulenza a settimane alterne): crei la consulenza in un clic, senza ricopiare niente."),
      h("p", { class: "hint" }, "Puoi anche aprire una consulenza e scegliere «Salva come modello» dal menu ⋯."), h("div", {}, add));
  }
  return [h("div", { class: "row", style: { marginBottom: "10px" } }, add),
    h("ul", { class: "list card" }, tpls.map((t) => h("li", { class: "item", onclick: () => openTemplateEditor(t, { onSave: reload }) },
      h("div", { class: "main-col" }, h("div", { class: "t-title" }, t.name),
        h("div", { class: "meta" }, t.consultant_name ? h("span", {}, t.consultant_name) : badge("senza consulente", "warn"), customerChip(t),
          t.location ? h("span", {}, t.location) : null, repeatText(t) ? h("span", {}, `↻ ${repeatText(t)}`) : null,
          t.outlook_match ? h("span", { title: "Riconosce gli appuntamenti di Outlook con queste parole" }, `Outlook: «${t.outlook_match}»`) : null,
          h("span", {}, `${(t.activities || []).length} attività`))),
      h("button", { class: "btn btn-sm", type: "button", onclick: (e) => { e.stopPropagation(); newFromTemplate(t, reload); } }, icon("plus"), "Crea consulenza"))))];
}

// ------------------------------------------------------------------ società e consulenti
function consultantTile(s) {
  const active = s.orders.filter((o) => o.usage.state === "attivo");
  return h("a", { class: "card card-pad consultant-tile", href: `#/consulenze/consulente/${s.contact.id}` },
    h("div", { class: "row" }, h("b", { style: { flex: 1 } }, s.contact.name)),
    h("div", { class: "row small muted", style: { flexWrap: "wrap" } },
      h("span", {}, `${hours(s.totals.hours_done_year)} quest'anno`), h("span", {}, `${num(s.hours_per_day)} h/giornata`),
      s.totals.next_date ? h("span", {}, `prossima: ${fmtDate(s.totals.next_date, { weekday: true })}`) : null),
    active.length ? active.map((o) => h("div", { class: "stack", style: { gap: "4px" } }, h("div", { class: "small", style: { fontWeight: 600 } }, o.title), orderBar(o)))
      : h("div", { class: "small muted" }, s.orders.length ? "Nessun ordine attivo oggi" : "Nessun ordine registrato"));
}

function companyTile(s) {
  const active = s.orders.filter((o) => o.usage.state === "attivo");
  return h("a", { class: "card card-pad consultant-tile", href: `#/consulenze/societa/${s.company.id}` },
    h("div", { class: "row" }, icon("contatti"), h("b", { style: { flex: 1 } }, s.company.name),
      h("span", { class: "small muted" }, `${s.consultants.length} consulent${s.consultants.length === 1 ? "e" : "i"}`)),
    h("div", { class: "small muted" }, s.consultants.map((c) => c.name).join(", ") || "Nessun consulente"),
    h("div", { class: "row small muted", style: { flexWrap: "wrap" } },
      h("span", {}, `${hours(s.totals.hours_done_year)} quest'anno`),
      s.totals.next_date ? h("span", {}, `prossima: ${fmtDate(s.totals.next_date, { weekday: true })}`) : null),
    active.length ? active.map((o) => h("div", { class: "stack", style: { gap: "4px" } },
      h("div", { class: "small", style: { fontWeight: 600 } }, o.title, o.shared ? " · unico" : o.consultant_name ? ` · ${o.consultant_name}` : ""), orderBar(o)))
      : h("div", { class: "small muted" }, s.orders.length ? "Nessun contratto attivo oggi" : "Nessun contratto registrato"));
}

/** Pagina Consulenze → «Società e consulenti»: una scheda per società (con i suoi contratti) e i consulenti senza società. */
export async function consultantsOverview() {
  const d = await get("/api/consulting");
  if (!d.companies.length && !d.without_company.length) {
    return h("div", { class: "card" }, h("div", { class: "empty" }, "Nessun consulente. Sono i contatti con la casella «Consulente»; la società è la loro azienda."));
  }
  const grid = (nodes) => h("div", { class: "grid", style: { gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))" } }, nodes);
  return [
    d.companies.length ? [h("div", { class: "group-title" }, `Società · ${d.companies.length}`), grid(d.companies.map(companyTile))] : null,
    d.without_company.length ? [h("div", { class: "group-title" }, `Consulenti senza società · ${d.without_company.length}`),
      h("p", { class: "hint" }, "Per raggrupparli scrivi l'azienda nel contatto del consulente."), grid(d.without_company.map(consultantTile))] : null,
  ];
}

// ------------------------------------------------------------------ pagina della società
export async function renderCompany(root, ctx, id, { openConsultation }) {
  const s = await get(`/api/consulting/companies/${id}`);
  if (!ctx.isCurrent()) return;
  const reload = () => renderCompany(root, { ...ctx, refresh: true }, id, { openConsultation });
  const today = todayISO();
  const shared = s.orders.filter((o) => o.shared);
  const own = s.orders.filter((o) => !o.shared);
  const contracts = card("Contratti", h("div", { class: "card-body stack" },
    shared.length ? [h("div", { class: "group-title" }, "Unici per la società (più consulenti)"), ...shared.map((o) => orderBlock(o, reload))] : null,
    own.length ? [h("div", { class: "group-title" }, "Dei singoli consulenti"), ...own.map((o) => orderBlock(o, reload))] : null,
    !s.orders.length ? h("div", { class: "empty" }, "Nessun contratto. Con «Nuovo contratto» scegli se è unico per la società o di un consulente.") : null,
    s.totals.without_order ? h("p", { class: "hint" }, `${s.totals.without_order} consulenze non sono coperte da nessun contratto (data fuori dai periodi).`) : null),
  { actions: h("button", { class: "btn btn-sm", type: "button", onclick: (e) => popMenu(e.currentTarget, [
    ["Contratto unico per la società", "plus", () => openOrderEditor(null, { prefill: { company_id: s.company.id }, onSave: reload })],
    ...s.consultants.map((c) => [`Contratto di ${c.name}`, "plus", () => openOrderEditor(null, { prefill: { company_id: s.company.id, consultant_id: c.id }, onSave: reload })]),
  ]) }, icon("plus"), "Nuovo contratto") });

  const people = card("Consulenti", h("div", { class: "card-body" },
    s.consultants.length ? h("div", { class: "table-wrap" }, h("table", { class: "t" },
      h("thead", {}, h("tr", {}, ["Consulente", "Ore anno", "Pianif.", "Prossima"].map((t) => h("th", {}, t)))),
      h("tbody", {}, s.consultants.map((c) => h("tr", { onclick: () => { location.hash = `#/consulenze/consulente/${c.id}`; } },
        h("td", {}, h("b", {}, c.name), h("div", { class: "small muted" }, `${num(c.hours_per_day)} h/giornata`)),
        h("td", { class: "num" }, num(c.totals.hours_done_year)), h("td", { class: "num" }, num(c.totals.hours_planned)),
        h("td", { style: { whiteSpace: "nowrap" } }, c.totals.next_date ? fmtDate(c.totals.next_date) : "—"))))))
      : h("p", { class: "hint" }, "Nessun consulente: sono i contatti con la casella «Consulente» e questa azienda.")));

  const past = s.consultations.filter((x) => x.status === "chiusa" || x.date_start <= today);
  const future = s.consultations.filter((x) => !past.includes(x)).reverse();
  const row = (x) => h("tr", { onclick: () => openConsultation(x, reload) },
    h("td", {}, fmtDate(x.date_start, { weekday: true, year: true })), h("td", {}, x.consultant_name || ""),
    h("td", {}, x.customer_code || x.customer_name || ""), h("td", { class: "num" }, num(x.hours_effective)),
    h("td", {}, x.order_title || h("span", { class: "muted" }, "—")),
    h("td", {}, x.status === "chiusa" ? badge("chiusa", "ok") : x.status === "in_corso" ? badge("in corso", "info") : badge("pianificata"),
      x.consultant_absence ? [" ", badge(`in ${x.consultant_absence}`, "warn")] : null));
  const table = (list) => h("div", { class: "table-wrap" }, h("table", { class: "t cons-hours" },
    h("thead", {}, h("tr", {}, ["Data", "Consulente", "Cliente", "Ore", "Contratto", "Stato"].map((t) => h("th", {}, t)))),
    h("tbody", {}, list.map(row))));

  clear(root,
    pageHead(s.company.name, { eyebrow: "Società" },
      h("a", { class: "btn", href: "#/consulenze" }, icon("left"), "Consulenze"),
      h("button", { class: "btn btn-primary", type: "button", onclick: () => openConsultation(null, reload, s.consultants.length === 1 ? { consultant_id: s.consultants[0].id } : {}) }, icon("plus"), "Nuova consulenza")),
    h("div", { class: "kpis" },
      kpi("Ore fatte quest'anno", num(s.totals.hours_done_year), `${s.totals.days_done_year} giornate`),
      kpi("Ore pianificate", num(s.totals.hours_planned)),
      ...s.orders.filter((o) => o.usage.state === "attivo").map((o) => kpi(`Residuo · ${o.title}`,
        o.budget_kind === "euro" ? euro(o.usage.amount_residual) : num(o.usage.hours_residual),
        o.budget_kind === "euro" ? `≈ ${hours(o.usage.hours_residual)}` : "ore", (o.usage.hours_residual ?? 1) < 0 ? "warn" : ""))),
    h("div", { class: "cols" },
      h("div", { class: "col-main" }, contracts,
        card("Consulenze", h("div", { class: "card-body stack" },
          future.length ? [h("div", { class: "group-title" }, `Prossime · ${future.length}`), table(future)] : null,
          past.length ? [h("div", { class: "group-title" }, `Fatte · ${past.length}`), table(past)] : null,
          !s.consultations.length ? h("div", { class: "empty" }, "Nessuna consulenza.") : null))),
      h("div", { class: "col-side" }, people,
        card("Ferie in programma", h("div", { class: "card-body" }, absencesList(s.absences || [], reload, { showName: true })),
          { actions: s.consultants.length ? h("button", { class: "btn btn-sm", type: "button", onclick: (e) => popMenu(e.currentTarget,
            s.consultants.map((c) => [`Ferie di ${c.name}`, "plus", () => openAbsenceEditor(null, { prefill: { consultant_id: c.id }, onSave: reload })])) }, icon("plus"), "Segna ferie") : null }))));
}

// ------------------------------------------------------------------ scheda del consulente
export async function renderConsultant(root, ctx, id, { openConsultation }) {
  const s = await get(`/api/consultants/${id}`);
  if (!ctx.isCurrent()) return;
  const reload = () => renderConsultant(root, { ...ctx, refresh: true }, id, { openConsultation });
  const c = s.contact;
  const today = todayISO();

  const hpd = h("input", { type: "number", step: "0.5", min: "0.5", max: "24", value: c.hours_per_day ?? "", placeholder: "8", style: { width: "90px" }, "aria-label": "Ore per giornata" });
  const dati = card("Consulente", h("div", { class: "card-body stack" },
    h("div", { class: "row small", style: { flexWrap: "wrap" } },
      c.company ? (s.company_id ? h("a", { href: `#/consulenze/societa/${s.company_id}` }, c.company) : h("span", {}, c.company)) : null,
      c.email ? h("a", { href: `mailto:${c.email}` }, c.email) : null, c.phone ? h("span", {}, c.phone) : null),
    h("form", { class: "row", style: { alignItems: "flex-end" }, onsubmit: async (e) => {
      e.preventDefault();
      try { await put(`/api/contacts/${c.id}`, { hours_per_day: hpd.value === "" ? null : Number(hpd.value) }); store.contacts = null; toast("Ore per giornata salvate", "ok"); reload(); } catch (err) { showError(err); }
    } },
      h("label", { class: "field", style: { maxWidth: "200px" } }, "Ore per giornata", hpd),
      h("button", { class: "btn btn-sm", type: "submit" }, "Salva")),
    h("p", { class: "hint" }, "Le ore di ogni consulenza sono le giornate (lun-ven, senza festività, chiusure e ferie) × queste ore. Per una mezza giornata o una giornata non completa scrivi le ore nella consulenza.")));

  const orders = card("Ordini e contratti", h("div", { class: "card-body stack" },
    s.orders.length ? s.orders.map((o) => orderBlock(o, reload, { me: c.id }))
      : h("div", { class: "empty" }, "Nessun ordine. Aggiungi l'ordine o il contratto con le ore o l'importo: vedrai quante ore restano."),
    s.totals.without_order ? h("p", { class: "hint" }, `${s.totals.without_order} consulenze non sono coperte da nessun ordine (data fuori dai periodi).`) : null),
  { actions: h("button", { class: "btn btn-sm", type: "button", onclick: () => openOrderEditor(null, { prefill: { consultant_id: c.id, company_id: s.company_id }, onSave: reload }) }, icon("plus"), "Nuovo ordine") });

  const tpls = card("Modelli", h("div", { class: "card-body" },
    s.templates.length ? h("ul", { class: "list compact-list" }, s.templates.map((t) => h("li", { class: "item" },
      h("div", { class: "main-col", onclick: () => openTemplateEditor(t, { onSave: reload }), style: { cursor: "pointer" } },
        h("div", { class: "t-title" }, t.name), h("div", { class: "meta" }, customerChip(t), repeatText(t) ? h("span", {}, `↻ ${repeatText(t)}`) : null)),
      h("button", { class: "btn btn-sm", type: "button", onclick: () => newFromTemplate(t, reload) }, icon("plus"), "Crea consulenza"))))
      : h("p", { class: "hint" }, "Nessun modello per questo consulente.")),
  { actions: h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: () => openTemplateEditor(null, { prefill: { consultant_id: c.id }, onSave: reload }) }, icon("plus"), "Nuovo modello") });

  const past = s.consultations.filter((x) => x.status === "chiusa" || x.date_start <= today);
  const future = s.consultations.filter((x) => !past.includes(x)).reverse();
  const row = (x) => h("tr", { onclick: () => openConsultation(x, reload) },
    h("td", {}, fmtDate(x.date_start, { weekday: true, year: true }), x.date_end && x.date_end !== x.date_start ? ` – ${fmtDate(x.date_end)}` : ""),
    h("td", {}, x.title || ""), h("td", {}, x.customer_code || x.customer_name || ""),
    h("td", { class: "num" }, num(x.days, 0)),
    h("td", { class: "num", title: x.hours !== null ? "Ore scritte a mano" : `${x.days} giornate × ${num(x.consultant_hours_per_day)} h` }, x.hours !== null ? h("b", {}, num(x.hours)) : num(x.hours_effective)),
    h("td", {}, x.order_title || h("span", { class: "muted" }, "—")),
    h("td", {}, x.status === "chiusa" ? badge("chiusa", "ok") : x.status === "in_corso" ? badge("in corso", "info") : badge("pianificata"),
      x.consultant_absence ? [" ", badge(`in ${x.consultant_absence}`, "warn")] : null));
  const table = (list) => h("div", { class: "table-wrap" }, h("table", { class: "t cons-hours" },
    h("thead", {}, h("tr", {}, ["Data", "Titolo", "Cliente", "Gg", "Ore", "Ordine", "Stato"].map((t) => h("th", {}, t)))),
    h("tbody", {}, list.map(row))));

  clear(root,
    pageHead(c.name, { eyebrow: "Consulente" },
      h("a", { class: "btn", href: "#/consulenze" }, icon("left"), "Consulenze"),
      h("button", { class: "btn btn-primary", type: "button", onclick: () => openConsultation(null, reload, { consultant_id: c.id }) }, icon("plus"), "Nuova consulenza")),
    h("div", { class: "kpis" },
      kpi("Ore fatte quest'anno", num(s.totals.hours_done_year), `${s.totals.days_done_year} giornate`),
      kpi("Ore pianificate", num(s.totals.hours_planned)),
      ...s.orders.filter((o) => o.usage.state === "attivo").map((o) => kpi(`Residuo · ${o.title}`,
        o.budget_kind === "euro" ? euro(o.usage.amount_residual) : num(o.usage.hours_residual),
        o.budget_kind === "euro" ? `≈ ${hours(o.usage.hours_residual)}` : "ore", (o.usage.hours_residual ?? 1) < 0 ? "warn" : ""))),
    h("div", { class: "cols" },
      h("div", { class: "col-main" }, orders,
        card("Consulenze", h("div", { class: "card-body stack" },
          future.length ? [h("div", { class: "group-title" }, `Prossime · ${future.length}`), table(future)] : null,
          past.length ? [h("div", { class: "group-title" }, `Fatte · ${past.length}`), table(past)] : null,
          !s.consultations.length ? h("div", { class: "empty" }, "Nessuna consulenza.") : null))),
      h("div", { class: "col-side" }, dati,
        card("Ferie e assenze", h("div", { class: "card-body" }, absencesList(s.absences || [], reload)),
          { actions: h("button", { class: "btn btn-sm", type: "button", onclick: () => openAbsenceEditor(null, { prefill: { consultant_id: c.id }, onSave: reload }) }, icon("plus"), "Segna ferie") }),
        tpls)));
}
