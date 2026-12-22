// Manutenzione: versione e aggiornamento dall'app, backup (elenco, verifica, ripristino) e cifratura.
import { get, post, put } from "./api.js";
import { badge, card, clear, confirmDialog, fmtDate, h, icon, showError, store, toast } from "./ui.js";

const short = (sha) => (sha ? sha.slice(0, 7) : "");
const when = (iso) => (iso ? fmtDate(iso.slice(0, 10), { year: true }) : "");

/** Pallino su «Impostazioni» nel menu quando c'è un aggiornamento (controllo leggero, il server lo tiene 6 ore). */
export async function updateBadge() {
  try {
    const r = await get("/api/update/check");
    const link = document.querySelector('nav a[data-section="impostazioni"]');
    if (link) link.classList.toggle("has-update", !!r.update_available);
    if (link && r.update_available) link.title = "Impostazioni · è disponibile un aggiornamento di Plancia";
  } catch { /* senza rete: niente pallino */ }
}

/** Aspetta che il server riparta dopo l'aggiornamento, poi ricarica l'app. */
function waitForRestart(before) {
  const msg = h("p", { class: "muted" }, "Plancia si sta aggiornando: scarica la versione nuova, ferma il server e lo riavvia. Ci vuole circa un minuto; la pagina si ricarica da sola.");
  const log = h("pre", { class: "small", style: { maxHeight: "30vh", overflow: "auto", whiteSpace: "pre-wrap" }, hidden: true });
  const box = h("div", { id: "update-wait", class: "palette-wrap", style: { alignItems: "center", paddingTop: 0 } },
    h("div", { class: "card card-pad", style: { maxWidth: "520px" } }, h("h2", {}, "Aggiornamento in corso…"), msg, log));
  document.body.append(box);
  const started = Date.now();
  let wentDown = false;
  const poll = setInterval(async () => {
    try {
      const r = await fetch("/api/session", { cache: "no-store" });
      if (!r.ok) throw new Error();
      const s = await r.json();
      const changed = (s.installed?.sha || "") !== (before || "");
      if (changed || (wentDown && Date.now() - started > 20000)) {
        clearInterval(poll);
        if (changed) { location.reload(); return; }
        // il server è ripartito ma la versione è la stessa: qualcosa non è andato
        const l = await get("/api/update/log").catch(() => ({ log: "" }));
        clear(msg, "Il server è ripartito ma la versione non è cambiata: l'aggiornamento non è riuscito. Ecco il registro:");
        log.hidden = false;
        log.textContent = l.log || "(registro vuoto)";
        box.querySelector(".card").append(h("button", { class: "btn", type: "button", onclick: () => location.reload() }, "Chiudi"));
      }
    } catch { wentDown = true; }
    if (Date.now() - started > 4 * 60 * 1000) {
      clearInterval(poll);
      clear(msg, "Plancia non è ancora ripartita dopo 4 minuti. Apri la cartella di Plancia e lancia aggiorna.ps1 "
        + "(tasto destro → Esegui con PowerShell): finisce l'aggiornamento e riavvia il server. Poi ricarica questa pagina. "
        + "Il registro dell'ultimo tentativo è in data\\aggiornamento.log.");
      box.querySelector(".card").append(h("button", { class: "btn", type: "button", onclick: () => location.reload() }, "Ricarica la pagina"));
    }
  }, 3000);
}

export function versionCard() {
  const body = h("div", { class: "card-body stack" }, h("div", { class: "muted small" }, "Controllo la versione…"));
  const inst = store.session?.installed || {};
  const draw = (r) => {
    const i = r?.installed || inst;
    clear(body,
      h("div", {}, h("b", {}, `Plancia ${store.session?.version || ""}`),
        h("span", { class: "muted small" }, i.sha ? ` · installata ${short(i.sha)}${i.date ? ` del ${when(i.date)}` : ""}` : " · versione installata non nota (cartella copiata a mano)")),
      !r ? null
        : r.error ? h("div", { class: "small muted" }, `${r.error}. Riprova più tardi.`)
          : r.update_available ? h("div", { class: "banner", style: { marginBottom: 0 } }, icon("download"),
            h("div", { style: { flex: 1 } }, h("b", {}, "È disponibile un aggiornamento"),
              r.latest ? h("div", { class: "small" }, `${r.latest.message} · ${when(r.latest.date)}`) : null),
            h("button", { class: "btn btn-primary", type: "button", onclick: async () => {
              if (!(await confirmDialog("Aggiornare Plancia adesso?", { confirm: "Aggiorna", danger: false,
                detail: "Il server si ferma per circa un minuto, scarica la versione nuova e riparte; l'app si ricarica da sola. I tuoi dati non vengono toccati." }))) return;
              toast("Avvio dell'aggiornamento…", "info", 8000);
              try { await post("/api/update/run"); waitForRestart(i.sha); } catch (err) { showError(err); }
            } }, "Aggiorna ora"))
            : h("div", { class: "small", style: { color: "var(--ok)" } }, icon("check"), " Sei all'ultima versione."),
      h("div", { class: "row" },
        h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: () => load(true) }, "Controlla di nuovo"),
        h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: async () => {
          const l = await get("/api/update/log").catch(() => ({ log: "" }));
          const pre = h("pre", { class: "small", style: { maxHeight: "40vh", overflow: "auto", whiteSpace: "pre-wrap" } }, l.log || "Nessun aggiornamento fatto dall'app finora.");
          body.append(pre);
        } }, "Registro dell'ultimo aggiornamento")));
  };
  const load = async (refresh = false) => {
    try { draw(await get(`/api/update/check${refresh ? "?refresh=1" : ""}`)); } catch (err) { draw(null); showError(err); }
  };
  draw(null);
  load();
  return card("Versione e aggiornamenti", body);
}

// ------------------------------------------------------------------ backup
const fmtSize = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

function passwordDialog(title, detail) {
  return new Promise((resolve) => {
    const pw = h("input", { type: "password", autocomplete: "off", "aria-label": "Password dei backup" });
    const dlg = h("dialog", { "aria-label": title },
      h("form", { method: "dialog" },
        h("div", { class: "dialog-body stack" }, h("p", { style: { fontWeight: 600 } }, title), detail ? h("p", { class: "muted small" }, detail) : null,
          h("label", { class: "field" }, "Password dei backup", pw)),
        h("div", { class: "dialog-foot" },
          h("button", { class: "btn", type: "button", onclick: () => dlg.close("") }, "Annulla"),
          h("button", { class: "btn btn-primary", type: "submit", value: "ok" }, "Continua"))));
    dlg.addEventListener("close", () => { resolve(dlg.returnValue === "ok" ? pw.value : null); dlg.remove(); });
    document.body.append(dlg);
    dlg.showModal();
    pw.focus();
  });
}

/** Esegue una richiesta che può chiedere la password del backup (cifrato altrove o con un'altra password). */
async function withPassword(fn, encrypted) {
  try { return await fn(null); } catch (err) {
    if (!encrypted || !/password/i.test(err.message || "")) throw err;
    const pw = await passwordDialog("Questo backup è cifrato con un'altra password", "Scrivi la password con cui è stato cifrato.");
    if (pw === null) return null;
    return fn(pw);
  }
}

export function backupCard(s, reload) {
  const save = async (data, msg = "Salvato") => {
    try { store.settings = await put("/api/settings", data); toast(msg, "ok"); reload(); } catch (err) { showError(err); }
  };
  const form = h("form", { class: "form" },
    h("label", { class: "field" }, "Cartella dei backup", h("input", { name: "backup_dir", value: s.backup_dir, placeholder: s.backup_dir_effective }),
      h("span", { class: "hint" }, "Consiglio: una cartella dentro OneDrive, così ogni backup va anche online. Ora: ", h("span", { class: "mono" }, s.backup_dir_effective))),
    h("div", { class: "row", style: { alignItems: "flex-end" } },
      h("label", { class: "field", style: { maxWidth: "200px" } }, "Giorni da conservare", h("input", { name: "retention_days", type: "number", min: 1, max: 3650, value: s.retention_days })),
      h("button", { class: "btn", type: "submit" }, "Salva")));
  form.addEventListener("submit", (e) => { e.preventDefault(); save(Object.fromEntries(new FormData(form)), "Impostazioni dei backup salvate"); });

  const status = h("div", { class: "row small", style: { flexWrap: "wrap" } },
    h("span", {}, s.last_backup ? `Ultimo backup: ${fmtDate(s.last_backup, { year: true })}` : "Nessun backup ancora"),
    s.last_backup_error ? badge(`Errore: ${s.last_backup_error}`, "danger")
      : s.last_backup_check === "ok" ? badge("controllato: integro", "ok")
        : s.last_backup_check ? badge(`Controllo: ${s.last_backup_check}`, "danger") : null,
    s.backup_encrypted ? badge("cifrati", "accent") : badge("in chiaro"),
    h("span", { class: "spacer" }),
    h("button", { class: "btn btn-sm", type: "button", onclick: async () => {
      try { await post("/api/backup"); toast("Backup creato e controllato", "ok"); reload(); } catch (err) { showError(err); }
    } }, "Fai un backup adesso"));

  // elenco con verifica e ripristino
  const list = h("div", { class: "stack", style: { gap: "6px" } }, h("div", { class: "small muted" }, "Carico l'elenco…"));
  const result = new Map();
  const drawList = (items, all = false) => {
    const shown = all ? items : items.slice(0, 8);
    clear(list, items.length ? [
      h("ul", { class: "list compact-list backup-list" }, shown.map((b) => h("li", { class: "item" },
        h("div", { class: "main-col" },
          h("div", { class: "t-title" }, b.safety ? `Prima del ripristino · ${fmtDate(b.date, { year: true })}` : fmtDate(b.date, { year: true, weekday: true })),
          h("div", { class: "meta" }, h("span", { class: "mono" }, b.name), h("span", {}, fmtSize(b.size)), b.encrypted ? badge("cifrato", "accent") : null,
            result.get(b.name) || null)),
        h("button", { class: "btn btn-sm", type: "button", onclick: async () => {
          try {
            const r = await withPassword((pw) => post("/api/backups/verify", { name: b.name, password: pw }), b.encrypted);
            if (!r) return;
            result.set(b.name, r.ok ? badge(`integro · ${r.counts.tasks} task, ${r.counts.customers} clienti`, "ok") : badge(r.detail, "danger"));
            drawList(items, all);
          } catch (err) { showError(err); }
        } }, "Verifica"),
        h("button", { class: "btn btn-sm", type: "button", onclick: async () => {
          if (!(await confirmDialog(`Ripristinare il backup del ${fmtDate(b.date, { year: true })}?`, { confirm: "Ripristina",
            detail: "Tutti i dati tornano come erano in quel backup. Prima viene salvata una copia dello stato attuale («Prima del ripristino»), così puoi tornare indietro." }))) return;
          try {
            const r = await withPassword((pw) => post("/api/backups/restore", { name: b.name, password: pw }), b.encrypted);
            if (!r) return;
            toast(`Ripristinato. ${r.attachments ? `${r.attachments} allegati rimessi al loro posto. ` : ""}L'app si ricarica…`, "ok", 4000);
            setTimeout(() => location.reload(), 1500);
          } catch (err) { showError(err); }
        } }, "Ripristina")))),
      !all && items.length > shown.length ? h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: () => drawList(items, true) }, `Mostra tutti (${items.length})`) : null]
      : h("div", { class: "small muted" }, "Nessun backup nella cartella."));
  };
  get("/api/backups").then((items) => drawList(items)).catch((err) => { clear(list, h("div", { class: "small muted" }, "Elenco non disponibile.")); showError(err); });

  // cifratura
  let crypt;
  if (!s.encryption_available) {
    crypt = h("p", { class: "hint" }, "Backup cifrati non disponibili: manca il componente «cryptography». Rilancia install.ps1 (o aggiorna Plancia), lo installa da solo.");
  } else if (s.backup_encrypted) {
    crypt = h("div", { class: "stack", style: { gap: "6px" } },
      h("p", { class: "hint" }, "I backup sono cifrati: senza la password nessuno può leggerli, neanche da OneDrive. Su questo PC si fanno da soli; la password serve per ripristinarli su un altro PC. Custodiscila: se la perdi, quei backup non si possono aprire."),
      h("div", { class: "row" },
        h("button", { class: "btn btn-sm", type: "button", onclick: () => enable(true) }, "Cambia password"),
        h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: async () => {
          if (!(await confirmDialog("Disattivare la cifratura dei backup?", { confirm: "Disattiva", detail: "I prossimi backup saranno in chiaro. Quelli già cifrati restano cifrati e serve la password per aprirli." }))) return;
          try { await post("/api/backups/encryption", { enabled: false }); toast("Cifratura disattivata", "ok"); reload(); } catch (err) { showError(err); }
        } }, "Disattiva cifratura")));
  } else {
    crypt = h("div", { class: "stack", style: { gap: "6px" } },
      h("p", { class: "hint" }, "Con la cifratura i backup (database, export e copie degli allegati) si aprono solo con la password: utile se la cartella è dentro OneDrive."),
      h("div", {}, h("button", { class: "btn btn-sm", type: "button", onclick: () => enable(false) }, icon("pin"), "Cifra i backup con una password…")));
  }
  async function enable(change) {
    const p1 = h("input", { type: "password", autocomplete: "new-password", "aria-label": "Password" });
    const p2 = h("input", { type: "password", autocomplete: "new-password", "aria-label": "Ripeti la password" });
    const dlg = h("dialog", { "aria-label": "Password dei backup" },
      h("form", { method: "dialog" },
        h("div", { class: "dialog-body stack" },
          h("p", { style: { fontWeight: 600 } }, change ? "Nuova password dei backup" : "Password dei backup"),
          h("p", { class: "muted small" }, "Almeno 8 caratteri. Senza questa password i backup non si possono ripristinare su un altro PC: scrivila in un posto sicuro."
            + (change ? " I backup già fatti restano con la password vecchia." : "")),
          h("label", { class: "field" }, "Password", p1), h("label", { class: "field" }, "Ripeti la password", p2)),
        h("div", { class: "dialog-foot" },
          h("button", { class: "btn", type: "button", onclick: () => dlg.close("") }, "Annulla"),
          h("button", { class: "btn btn-primary", type: "submit", value: "ok" }, "Cifra i backup"))));
    dlg.addEventListener("close", async () => {
      const ok = dlg.returnValue === "ok";
      const [a, b] = [p1.value, p2.value];
      dlg.remove();
      if (!ok) return;
      if (a !== b) { toast("Le due password non coincidono", "error"); return; }
      try {
        await post("/api/backups/encryption", { password: a, enabled: true });
        await post("/api/backup");
        toast("Cifratura attiva: fatto un backup cifrato", "ok");
        if (!change && await confirmDialog("Togliere i backup vecchi non cifrati?", { confirm: "Togli quelli in chiaro",
          detail: "Restano solo i backup cifrati. Altrimenti i vecchi backup in chiaro restano leggibili da chi ha accesso alla cartella (es. OneDrive)." })) {
          const r = await post("/api/backups/delete_plain");
          toast(`Tolti ${r.deleted} backup in chiaro`, "ok");
        }
        reload();
      } catch (err) { showError(err); }
    });
    document.body.append(dlg);
    dlg.showModal();
    p1.focus();
  }

  return card("Backup", h("div", { class: "card-body stack" }, status, form,
    h("div", { class: "group-title", style: { margin: "6px 0 0" } }, "Backup nella cartella"), list,
    h("div", { class: "group-title", style: { margin: "6px 0 0" } }, "Cifratura"), crypt));
}
