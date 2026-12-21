// Calendario di Outlook classico dentro Plancia: appuntamenti in sola lettura nel Calendario e in Oggi,
// consulenze dagli appuntamenti (con le informazioni del modello), impostazioni.
import { del, get, post, put } from "./api.js";
import { openConsultationEditor } from "./editors.js";
import { badge, card, clear, closePanel, confirmDialog, fmtDate, fmtDateTime, fmtTime, h, icon, openPanel, popMenu, showError, store, toast } from "./ui.js";

const when = (e) => (e.all_day
  ? (e.end && e.end.slice(0, 10) !== e.start.slice(0, 10) ? `${fmtDate(e.start, { weekday: true })} – ${fmtDate(e.end, { weekday: true })}` : `${fmtDate(e.start, { weekday: true })}, tutto il giorno`)
  : `${fmtDate(e.start, { weekday: true })}, ${fmtTime(e.start)}–${fmtTime(e.end)}`);

export const outlookOn = () => !!store.settings?.outlook_enabled;

export async function outlookEvents(from, to) {
  if (!outlookOn()) return [];
  try { return await get(`/api/outlook/events?from=${from}&to=${to}`); } catch { return []; }
}

/** Pannello con i dettagli di un appuntamento di Outlook e le azioni (consulenza, ignora). */
export async function openOutlookEvent(e, onChange = () => {}) {
  const reopen = async () => {
    const list = await outlookEvents(e.start.slice(0, 10), e.start.slice(0, 10));
    const fresh = list.find((x) => x.id === e.id);
    if (fresh) openOutlookEvent(fresh, onChange); else closePanel();
  };
  const makeConsultation = async (anchor) => {
    const tpls = await get("/api/consultation_templates").catch(() => []);
    const blank = () => openConsultationEditor(null, {
      prefill: { date_start: e.start.slice(0, 10), date_end: e.end && e.end.slice(0, 10) > e.start.slice(0, 10) ? e.end.slice(0, 10) : null, title: e.subject, location: e.location },
      onSave: async (c) => { if (c?.id) { await post(`/api/outlook/events/${e.id}/link`, { consultation_id: c.id }).catch(showError); } onChange(); },
    });
    const fromTpl = async (t) => {
      try { const c = await post(`/api/outlook/events/${e.id}/consultation`, { template_id: t.id }); toast("Consulenza creata dal modello", "ok"); closePanel(); onChange(); openConsultationEditor(c, { onSave: onChange }); } catch (err) { showError(err); }
    };
    const usable = tpls.filter((t) => t.consultant_id);
    if (!usable.length) { blank(); return; }
    const first = usable.find((t) => t.id === e.template_id);
    popMenu(anchor, [
      ...(first ? [[`Da modello: ${first.name} (riconosciuto)`, "consulenze", () => fromTpl(first)]] : []),
      ...usable.filter((t) => t !== first).map((t) => [`Da modello: ${t.name}`, "consulenze", () => fromTpl(t)]),
      ["Consulenza vuota", "plus", blank],
    ]);
  };
  const hide = async (series) => {
    const ok = await confirmDialog(series ? "Togliere da Plancia tutta la serie?" : "Togliere questo appuntamento da Plancia?", {
      confirm: "Togli da Plancia",
      detail: "In Outlook resta com'è: sparisce solo da Plancia e non ricompare alle prossime letture. Puoi rimetterlo da Impostazioni → Calendario di Outlook.",
    });
    if (!ok) return;
    try { await post(`/api/outlook/events/${e.id}/hide`, { series }); toast("Tolto da Plancia", "ok"); closePanel(); onChange(); } catch (err) { showError(err); }
  };
  const hideBtn = h("button", { class: "btn btn-ghost", type: "button", onclick: (ev) => {
    if (!e.recurring) { hide(false); return; }
    popMenu(ev.currentTarget, [["Solo questo giorno", "trash", () => hide(false)], ["Tutta la serie", "trash", () => hide(true)]]);
  } }, icon("trash"), "Togli da Plancia");
  const body = h("div", { class: "stack outlook-event" },
    h("div", { class: "row", style: { flexWrap: "wrap" } }, badge("Outlook", "info"), e.cancelled ? badge("annullato", "danger") : null,
      e.recurring ? badge("↻ ricorrente") : null, e.template_name ? badge(`modello: ${e.template_name}`, "accent") : null),
    h("h2", { style: { margin: 0 } }, e.subject),
    h("div", {}, when(e)),
    e.location ? h("div", { class: "small" }, icon("pin"), " ", e.location) : null,
    e.organizer ? h("div", { class: "small muted" }, `Organizzatore: ${e.organizer}`) : null,
    e.attendees ? h("div", { class: "small muted" }, `Partecipanti: ${e.attendees}`) : null,
    e.categories ? h("div", { class: "small muted" }, `Categorie: ${e.categories}`) : null,
    e.calendar ? h("div", { class: "small muted" }, `Calendario: ${e.calendar}`) : null,
    e.body ? h("pre", { class: "small outlook-body" }, e.body) : null,
    h("div", { class: "row", style: { flexWrap: "wrap" } },
      e.consultation_id
        ? h("button", { class: "btn btn-primary", type: "button", onclick: () => { closePanel(); openConsultationEditor({ id: e.consultation_id }, { onSave: onChange }); } }, icon("consulenze"), "Apri la consulenza")
        : h("button", { class: "btn btn-primary", type: "button", onclick: (ev) => makeConsultation(ev.currentTarget) }, icon("consulenze"), "Crea consulenza…"),
      !e.consultation_id ? h("button", { class: "btn btn-ghost", type: "button", onclick: async () => {
        try { await post(`/api/outlook/events/${e.id}/ignore`, { ignored: !e.ignored }); toast(e.ignored ? "Di nuovo considerato per le consulenze" : "Non diventerà una consulenza", "ok"); onChange(); reopen(); } catch (err) { showError(err); }
      } }, e.ignored ? "Considera per le consulenze" : "Non farne una consulenza") : null,
      hideBtn),
    h("p", { class: "hint" }, "Copia in sola lettura dal calendario di Outlook: per modificarlo usa Outlook. Si aggiorna ogni 15 minuti."));
  openPanel("Appuntamento di Outlook", body);
}

/** Riga per la pagina Oggi. */
export function outlookRow(e, onChange) {
  return h("li", { class: "item", onclick: () => openOutlookEvent(e, onChange) },
    h("span", { class: "mono small", style: { width: "48px", color: "var(--muted)" } }, e.all_day ? "giorno" : fmtTime(e.start)),
    h("span", { class: "dot", style: { background: "var(--outlook)", alignSelf: "stretch", width: "3px", height: "auto", borderRadius: "2px" } }),
    h("div", { class: "main-col" }, h("div", { class: "t-title" }, e.subject),
      h("div", { class: "meta" }, badge("Outlook", "info"), e.location ? h("span", {}, e.location) : null,
        e.template_name ? h("span", {}, `consulenza? modello ${e.template_name}`) : null)));
}

/** Scheda in Impostazioni. */
export function outlookCard(s, reload) {
  const status = h("div", { class: "small stack", style: { gap: "4px" } });
  const draw = (st) => clear(status,
    st.outlook_last_sync ? h("div", {}, `Ultima lettura: ${fmtDateTime(st.outlook_last_sync.slice(0, 16))} · ${st.outlook_count} appuntamenti`) : h("div", { class: "muted" }, "Mai letto finora."),
    st.outlook_source ? h("div", { class: "muted" }, st.outlook_source) : null,
    st.outlook_warning ? h("div", { style: { color: "var(--warn-ink)" } }, st.outlook_warning) : null,
    st.outlook_skipped ? h("div", { style: { color: "var(--warn-ink)" } }, st.outlook_skipped) : null,
    st.outlook_reader ? h("div", { class: "muted" }, st.outlook_reader.alive ? "Lettore del calendario: attivo" : "Lettore del calendario: non attivo (parte con «Aggiorna adesso» o al prossimo accesso a Windows)") : null,
    st.outlook_last_error ? h("div", { style: { color: "var(--warn-ink)" } }, st.outlook_last_error) : null);
  draw(s);
  const save = async (data) => {
    try { store.settings = await put("/api/settings", data); toast("Salvato", "ok"); reload(); } catch (err) { showError(err); }
  };
  const syncNow = async (btn) => {
    btn.disabled = true;
    toast("Lettura del calendario in corso… la prima volta può servire un minuto", "info", 6000);
    try {
      const r = await post("/api/outlook/sync");
      if (r.ok) {
        const bits = [`${r.events} appuntamenti letti`];
        if (r.created) bits.push(`${r.created} consulenze create dai modelli`);
        if (r.linked) bits.push(`${r.linked} consulenze collegate`);
        if (r.moved) bits.push(`${r.moved} spostate`);
        if (r.vanished) bits.push(`${r.vanished} non più in Outlook`);
        toast(bits.join(" · "), "ok", 6000);
      } else toast(r.error, "warn", 6000);
      store.settings = await get("/api/settings");
      draw(store.settings);
    } catch (err) { showError(err); } finally { btn.disabled = false; }
  };
  const days = h("input", { type: "number", min: 7, max: 365, value: s.outlook_days_ahead, style: { width: "90px" }, "aria-label": "Giorni in avanti" });
  return card("Calendario di Outlook", h("div", { class: "card-body stack" },
    h("p", { class: "hint", style: { marginTop: 0 } }, "Gli appuntamenti di Outlook classico compaiono nel Calendario e in Oggi (in sola lettura). "
      + "Gli appuntamenti riconosciuti da un modello di consulenza (Consulenze → Modelli → «Riconosci in Outlook») diventano consulenze "
      + "con le informazioni del modello; se li sposti in Outlook la consulenza li segue."),
    !s.outlook_available ? h("p", { class: "hint" }, "Funziona solo su Windows con Outlook classico installato (anche se di solito usi il nuovo Outlook).") : null,
    h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!s.outlook_enabled, onchange: (e) => save({ outlook_enabled: e.target.checked }) }),
      "Mostra il calendario di Outlook in Plancia"),
    s.outlook_enabled ? [
      h("div", { class: "row", style: { alignItems: "flex-end", flexWrap: "wrap" } },
        h("label", { class: "field", style: { maxWidth: "220px" } }, "Giorni in avanti da leggere", days),
        h("button", { class: "btn btn-sm", type: "button", onclick: () => save({ outlook_days_ahead: Number(days.value) }) }, "Salva"),
        h("span", { class: "spacer" }),
        h("button", { class: "btn btn-sm", type: "button", onclick: (e) => syncNow(e.currentTarget) }, icon("refresh"), "Aggiorna adesso")),
      status,
      calendarsBox(s, save, syncNow),
      hiddenBox(),
      h("p", { class: "hint" }, "Il calendario lo legge un piccolo «lettore» che parte con Windows (avvio automatico) e tiene aperto Outlook classico in background, "
        + "anche se usi il nuovo Outlook: legge ogni 15 minuti, oppure subito con «Aggiorna adesso». Disattivando la funzione il lettore si ferma. "
        + "Le consulenze nascono solo dagli appuntamenti da oggi in avanti, dal giorno in cui hai attivato questa funzione."),
    ] : null));
}

/** Quali calendari di Outlook leggere (quelli trovati dal lettore). */
function calendarsBox(s, save, syncNow) {
  const cals = s.outlook_calendars || [];
  if (cals.length < 2) return null;
  const chosen = new Set((s.outlook_folders || []).length ? s.outlook_folders : cals.filter((c) => c.default).map((c) => c.id));
  const btn = h("button", { class: "btn btn-sm", type: "button", onclick: async () => {
    const ids = [...chosen];
    if (!ids.length) { toast("Scegli almeno un calendario", "warn"); return; }
    await save({ outlook_folders: ids });
    syncNow(btn);
  } }, "Usa questi calendari");
  return h("div", { class: "stack", style: { gap: "4px" } },
    h("div", { class: "small", style: { fontWeight: 600 } }, "Calendari da leggere"),
    ...cals.map((c) => h("label", { class: "check small" },
      h("input", { type: "checkbox", checked: chosen.has(c.id), onchange: (e) => { if (e.target.checked) chosen.add(c.id); else chosen.delete(c.id); } }),
      `${c.name}${c.default ? " (predefinito)" : ""}`,
      h("span", { class: "muted" }, ` · ${(c.path || "").replace(/^\\\\/, "")}${c.count != null ? ` · ${c.count} elementi` : ""}`))),
    h("div", {}, btn));
}

/** Appuntamenti tolti da Plancia, da rimettere. */
function hiddenBox() {
  const box = h("div", { class: "stack", style: { gap: "4px" } });
  const load = async () => {
    const list = await get("/api/outlook/hidden").catch(() => []);
    clear(box, list.length ? [
      h("div", { class: "small", style: { fontWeight: 600 } }, `Tolti da Plancia (${list.length})`),
      ...list.slice(0, 30).map((x) => h("div", { class: "row small", style: { gap: "8px" } },
        h("span", {}, x.subject || "(senza oggetto)"),
        h("span", { class: "muted" }, x.key ? fmtDate(x.key.split("|").pop()) : "tutta la serie"),
        h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: async () => { await del(`/api/outlook/hidden/${x.id}`).catch(showError); load(); } }, "Rimetti"))),
      list.length > 1 ? h("div", {}, h("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: async () => { await del("/api/outlook/hidden").catch(showError); load(); } }, "Rimetti tutti")) : null,
    ] : null);
  };
  load();
  return box;
}
