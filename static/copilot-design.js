(() => {
  const css = document.createElement("style");
  css.textContent = `
  .md{white-space:normal;line-height:1.6}
  .md p{margin:0 0 8px}
  .md h4{margin:12px 0 6px;font-size:13px;color:#4f46e5}
  .md ul,.md ol{margin:4px 0 10px;padding-left:20px}
  .md li{margin-bottom:5px}
  .md .subject{background:#eeecff;border-left:3px solid #6558e8;border-radius:6px;padding:8px 10px;font-weight:700}

  .sql-card{background:#f8fafc;border:1px solid #cbd5e1;border-left:4px solid #0f766e;border-radius:12px;padding:12px;display:flex;flex-direction:column;gap:10px}
  .sql-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
  .sql-kpi{background:#fff;border:1px solid #e2e8f0;border-radius:9px;padding:8px 10px}
  .sql-kpi-lbl{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:#64748b}
  .sql-kpi-val{font-size:13px;font-weight:700;color:#0f172a;margin-top:2px;white-space:nowrap}
  .sql-list{display:flex;flex-direction:column;gap:7px}
  .sql-row{display:grid;grid-template-columns:26px minmax(0,1fr) auto;gap:10px;align-items:center;background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:9px 11px}
  .sql-rank{width:26px;height:26px;border-radius:7px;background:#171a35;color:#fff;font-size:12px;font-weight:700;display:flex;align-items:center;justify-content:center}
  .sql-title{font-size:12.5px;font-weight:700;color:#0f172a;display:flex;align-items:center;gap:6px;flex-wrap:wrap}
  .sql-id{font-size:10.5px;background:#f1f5f9;color:#475569;padding:1px 6px;border-radius:6px;font-weight:600}
  .sql-sub{font-size:11px;color:#64748b;margin-top:2px}
  .sql-meta{text-align:right;display:flex;flex-direction:column;align-items:flex-end;gap:3px;white-space:nowrap}
  .sql-amt{font-size:12.5px;font-weight:700;color:#0f766e}
  .sql-score{font-size:10.5px;font-weight:700;background:#eef2ff;color:#4338ca;padding:1px 7px;border-radius:999px}
  .sql-st{font-size:10px;font-weight:700;padding:1px 7px;border-radius:999px;background:#f1f5f9;color:#334155}
  .sql-st-contacte{background:#e0f2fe;color:#0369a1}
  .sql-st-negociation{background:#fef3c7;color:#92400e}
  .sql-st-gagne{background:#dcfce7;color:#166534}
  .sql-st-perdu{background:#fee2e2;color:#991b1b}

  .copilot-mini-btn.is-loading{opacity:.65;pointer-events:none}
  .copilot-mini-btn.is-done,.copilot-mini-btn.is-done:hover{background:#159b72;border-color:#159b72;color:#fff}
  .copilot-mini-btn.is-asked,.copilot-mini-btn.is-asked:hover{background:#6558e8;border-color:#6558e8;color:#fff}
  @media(max-width:640px){.sql-kpis{grid-template-columns:repeat(2,1fr)}.sql-row{grid-template-columns:26px minmax(0,1fr)}.sql-meta{grid-column:1/-1;flex-direction:row;justify-content:space-between;align-items:center}}`;
  document.head.appendChild(css);

  const safe = (t) => String(t ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const inline = (t) => safe(t).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  const slug = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");

  const SQL_LINE_RE =
    /^(\d+)\.\s*#(\d+)\s*·\s*(.+?)\s+—\s+(.+?)\s+\((.+?)\)\s+\[([^\]]+)\]\s*·\s*Score\s+([^\s·]+)\s*·\s*(.+)$/;

  function tryRenderSqliteCards(text) {
    const lines = String(text || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    const header = lines[0] || "";
    if (!/synth[èe]se\s+sqlite/i.test(header)) return null;

    const leads = [];
    for (const line of lines.slice(1)) {
      const m = line.match(SQL_LINE_RE);
      if (!m) continue;
      leads.push({
        rank: m[1],
        id: m[2],
        name: m[3].trim(),
        company: m[4].trim(),
        industry: m[5].trim(),
        statusLabel: m[6].trim(),
        statusKey: slug(m[6]),
        score: m[7].trim(),
        amount: m[8].trim(),
      });
    }
    if (!leads.length) return null;

    const count = (header.match(/(\d+)\s+prospects/i) || [])[1] || String(leads.length);
    const pipeline = (header.match(/Pipeline\s*:\s*([^·]+)/i) || [])[1]?.trim() || "—";
    const won = (header.match(/Gagn[ée]\s*:\s*([^·]+)/i) || [])[1]?.trim() || "—";
    const avg = (header.match(/Score moyen\s*:\s*([^\)]+)/i) || [])[1]?.trim() || "—";

    const kpis = [
      ["Prospects", count],
      ["Pipeline", pipeline],
      ["Gagné", won],
      ["Score moyen", avg],
    ]
      .map(([l, v]) => `<div class="sql-kpi"><div class="sql-kpi-lbl">${safe(l)}</div><div class="sql-kpi-val">${safe(v)}</div></div>`)
      .join("");

    const rows = leads
      .map(
        (x) => `<div class="sql-row">
          <div class="sql-rank">${safe(x.rank)}</div>
          <div>
            <div class="sql-title">
              <span>${safe(x.name)}</span>
              <span class="sql-id">#${safe(x.id)}</span>
              <span class="sql-st sql-st-${safe(x.statusKey)}">${safe(x.statusLabel)}</span>
            </div>
            <div class="sql-sub">${safe(x.company)} · ${safe(x.industry)}</div>
          </div>
          <div class="sql-meta">
            <div class="sql-amt">${safe(x.amount)}</div>
            <span class="sql-score">Score ${safe(x.score)}</span>
          </div>
        </div>`
      )
      .join("");

    return `<div class="sql-card"><div class="sql-kpis">${kpis}</div><div class="sql-list">${rows}</div></div>`;
  }

  function toHTML(text) {
    const sqlHtml = tryRenderSqliteCards(text);
    if (sqlHtml) return sqlHtml;

    let html = "";
    let list = "";
    const close = () => {
      if (list) html += `</${list}>`;
      list = "";
    };
    for (const raw of String(text || "").split("\n")) {
      const line = raw.trim();
      const bullet = line.match(/^[-*•]\s+(.*)/);
      const number = line.match(/^(\d+)[.)]\s+(.*)/);
      const title = line.match(/^#{1,6}\s+(.*)/);
      if (bullet || number) {
        const type = bullet ? "ul" : "ol";
        if (list !== type) {
          close();
          html += number ? `<ol start="${number[1]}">` : "<ul>";
          list = type;
        }
        html += `<li>${inline(bullet ? bullet[1] : number[2])}</li>`;
        continue;
      }
      close();
      if (!line) continue;
      if (title) html += `<h4>${inline(title[1])}</h4>`;
      else if (/^\**objet\s*:/i.test(line)) html += `<p class="subject">${inline(line)}</p>`;
      else html += `<p>${inline(line)}</p>`;
    }
    close();
    return html;
  }

  function formatAll() {
    document.querySelectorAll(
      ".copilot-msg.assistant > div:first-child:not(.copilot-refs), .copilot-bubble-ai > .email"
    ).forEach((el) => {
      if (el.querySelector(":scope > .md, :scope > .sql-card")) return;
      const box = document.createElement("div");
      const raw = el.textContent || "";
      const sqlHtml = tryRenderSqliteCards(raw);
      if (sqlHtml) {
        box.className = "sql-card";
        box.outerHTML = sqlHtml;
        el.style.whiteSpace = "normal";
        el.innerHTML = sqlHtml;
        return;
      }
      box.className = "md";
      box.innerHTML = toHTML(raw);
      el.style.whiteSpace = "normal";
      el.replaceChildren(box);
    });
  }

  // Marquage des boutons (avec persistance sessionStorage par lead)
  const STORAGE_KEY = "smartlead_copilot_asked_v1";
  const loadAsked = () => {
    try {
      return new Set(JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "[]"));
    } catch {
      return new Set();
    }
  };
  const asked = loadAsked();
  const saveAsked = () => {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify([...asked]));
    } catch {}
  };

  const labels = {
    contacte: ["Marquer contacté", "✓ Contacté"],
    negociation: ["Passer négociation", "✓ En négociation"],
    gagne: ["Marquer gagné", "✓ Gagné"],
    perdu: ["Marquer perdu", "✕ Perdu"],
  };
  const leadId = (card) => Number(card.querySelector("strong")?.textContent.match(/#(\d+)/)?.[1]);

  function markButtons() {
    document.querySelectorAll(".copilot-ref-card").forEach((card) => {
      const id = leadId(card);
      const status = typeof getRecord === "function" ? getRecord(id)?.sales_status : null;
      card.querySelectorAll("[data-act]").forEach((btn) => {
        const act = btn.dataset.act;
        const pair = labels[act];
        if (!pair) return;
        const done = act === status;
        btn.classList.toggle("is-done", done);
        const text = pair[done ? 1 : 0];
        if (btn.textContent !== text) btn.textContent = text;
      });
      const draft = card.querySelector("[data-draft]");
      if (draft && id && asked.has(`${id}:${draft.dataset.draft}`) && !draft.classList.contains("is-asked")) {
        draft.classList.add("is-asked");
        draft.textContent = "✓ " + draft.textContent + " demandé";
      }
    });
  }

  document.addEventListener("click", (e) => {
    const draft = e.target.closest?.(".copilot-ref-card [data-draft]");
    if (draft) {
      const id = leadId(draft.closest(".copilot-ref-card"));
      if (id) {
        asked.add(`${id}:${draft.dataset.draft}`);
        saveAsked();
      }
    }
    const actBtn = e.target.closest?.(".copilot-ref-card [data-act]");
    if (actBtn) {
      actBtn.classList.add("is-loading");
      setTimeout(() => {
        actBtn.classList.remove("is-loading");
        markButtons();
      }, 650);
    }
  }, true);

  const observer = new MutationObserver(() => {
    formatAll();
    markButtons();
  });
  ["copilotMessages", "copilot-history-list"].forEach((id) => {
    const zone = document.getElementById(id);
    if (zone) observer.observe(zone, { childList: true, subtree: true, characterData: true });
  });
  formatAll();
  markButtons();
  setInterval(markButtons, 700);
})();