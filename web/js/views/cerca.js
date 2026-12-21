// Ricerca in tutto: task, verbali, appuntamenti, progetti, modifiche, scadenze, attese, clienti, contatti, note, allegati.
import { get } from "../api.js";
import {
  openChangeEditor, openConsultationEditor, openContactEditor, openDeadlineEditor, openEventEditor, openNoteEditor, openTaskEditor, openWaitingEditor,
} from "../editors.js";
import { card, clear, customerChip, fmtDate, h, marked, pageHead } from "../ui.js";

const GROUPS = [
  ["tasks", "Task", openTaskEditor], ["meetings", "Verbali", (x) => { location.hash = `#/riunioni/${x.id}`; }],
  ["events", "Appuntamenti", openEventEditor], ["projects", "Progetti", (x) => { location.hash = `#/progetti/${x.id}`; }],
  ["customers", "Clienti", (x) => { location.hash = `#/clienti/${x.id}`; }], ["contacts", "Contatti", openContactEditor],
  ["changes", "Modifiche", openChangeEditor], ["deadlines", "Scadenze", openDeadlineEditor], ["waiting_items", "Attese", openWaitingEditor],
  ["consultations", "Consulenze", openConsultationEditor], ["sticky_notes", "Post-it", openNoteEditor],
  ["procedures", "Procedure", (x) => { location.hash = `#/procedure/${x.id}`; }],
  ["consultant_orders", "Ordini dei consulenti", (x) => { location.hash = `#/consulenze/consulente/${x.consultant_id}`; }],
  ["consultation_templates", "Modelli di consulenza", (x) => import("../consulenti.js").then((m) => m.openTemplateEditor(x))],
  ["inbox_items", "Inbox", () => { location.hash = "#/inbox"; }], ["checklist_templates", "Checklist", () => { location.hash = "#/checklist"; }],
  ["change_freezes", "Periodi di blocco", () => { location.hash = "#/modifiche?tab=blocchi"; }],
  ["attachments", "Allegati", (x) => window.open(x.kind === "file" ? `/api/attachments/${x.id}/file` : x.url, "_blank", "noopener")],
];

const LABELS = Object.fromEntries(GROUPS.map(([k, title, open]) => [k, [title, open]]));
const titleOf = (x) => x.title || x.name || x.text || x.location || x.note || "(senza titolo)";

export async function render(root, ctx) {
  const q = ctx.query.q || "";
  const only = ctx.query.tipo || "";
  const input = h("input", { type: "search", value: q, placeholder: "Cerca in tutto…", "aria-label": "Cerca", style: { maxWidth: "520px" } });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") location.hash = `#/cerca?q=${encodeURIComponent(input.value.trim())}`; });
  const res = q.length >= 2 ? await get(`/api/search?q=${encodeURIComponent(q)}&limit=20`) : {};
  if (!ctx.isCurrent()) return;
  // l'ordine dei gruppi è quello del server: prima il tipo col risultato più pertinente
  const found = Object.entries(res).filter(([k, rows]) => LABELS[k] && rows.length);
  const total = found.reduce((n, [, rows]) => n + rows.length, 0);
  const link = (tipo) => `#/cerca?q=${encodeURIComponent(q)}${tipo ? `&tipo=${tipo}` : ""}`;
  const chips = found.length > 1 ? h("div", { class: "segmented search-kinds", role: "tablist" },
    h("button", { type: "button", class: only ? "" : "on", onclick: () => { location.hash = link(""); } }, `Tutti · ${total}`),
    found.map(([k, rows]) => h("button", { type: "button", class: only === k ? "on" : "", onclick: () => { location.hash = link(k); } }, `${LABELS[k][0]} · ${rows.length}`))) : null;
  const shown = only ? found.filter(([k]) => k === only) : found;
  clear(root,
    pageHead("Cerca", q ? `Risultati per «${q}»` : "Scrivi almeno due lettere"),
    h("div", { class: "filters" }, input, chips),
    shown.length ? h("div", { class: "stack", style: { gap: "16px" } }, shown.map(([k, rows]) => card(`${LABELS[k][0]} · ${rows.length}`,
      h("ul", { class: "list search-results" }, rows.map((x) => h("li", { class: "item", onclick: () => LABELS[k][1](x) },
        h("div", { class: "main-col" },
          h("div", { class: "t-title" }, x._hit?.title?.includes("\u0002") ? marked(x._hit.title) : titleOf(x)),
          x._hit?.snippet ? h("div", { class: "snippet small" }, marked(x._hit.snippet)) : null,
          h("div", { class: "meta" }, customerChip(x), x.due_date ? h("span", {}, `scad. ${fmtDate(x.due_date)}`) : null,
            x.date_start ? h("span", {}, fmtDate(x.date_start)) : null, x.status ? h("span", {}, x.status) : null))))))))
      : q ? h("div", { class: "card" }, h("div", { class: "empty" }, "Nessun risultato.")) : null);
  if (!q) input.focus();
}
