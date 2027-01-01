(() => {
  const $ = (id) => document.getElementById(id);
  const fab = $("copilotFab");
  const drawer = $("copilotDrawer");
  const closeBtn = $("copilotClose");
  const form = $("copilotForm");
  const input = $("copilotInput");
  const sendBtn = $("copilotSend");
  const messagesEl = $("copilotMessages");
  const statusEl = $("copilotStatus");
  const badgeEl = $("copilotBadge");
  const focusLabelEl = $("copilotFocusLabel");
  const analyzeLeadBtn = $("copilotAnalyzeLead");
  if (!fab || !drawer || !form) return;

  const history = [];

  function syncFocusButton() {
    if (typeof selectedRequestId !== "undefined" && selectedRequestId) {
      const rec = typeof getRecord === "function" ? getRecord(selectedRequestId) : null;
      const label = rec ? `#${selectedRequestId} ${rec.name || "Prospect"}` : `#${selectedRequestId}`;
      if (focusLabelEl) focusLabelEl.textContent = `Focus : ${label}`;
      if (analyzeLeadBtn) analyzeLeadBtn.disabled = false;
    } else {
      if (focusLabelEl) focusLabelEl.textContent = "Aucun prospect sélectionné";
      if (analyzeLeadBtn) analyzeLeadBtn.disabled = true;
    }
  }

  async function refreshHealth() {
    if (!badgeEl) return;
    try {
      const res = await fetch("/copilot/health");
      if (!res.ok) return;
      const h = await res.json();
      if (h.online) {
        badgeEl.textContent = `Ollama · ${h.model}`;
        badgeEl.className = "copilot-badge online";
      } else {
        badgeEl.textContent = "Secours";
        badgeEl.className = "copilot-badge fallback";
      }
    } catch {
      badgeEl.textContent = "Secours";
      badgeEl.className = "copilot-badge fallback";
    }
  }

  async function refreshContext() {
    try {
      const res = await fetch("/copilot/context?limit=15");
      if (!res.ok) return;
      const data = await res.json();
      const s = data.summary || {};
      if ($("cpTotal")) $("cpTotal").textContent = s.total_leads ?? 0;
      if ($("cpPipeline")) $("cpPipeline").textContent = `${Number(s.pipeline_open_value || 0).toLocaleString("fr-FR")} €`;
      if ($("cpWon")) $("cpWon").textContent = `${Number(s.won_revenue || 0).toLocaleString("fr-FR")} €`;
    } catch {
      if (statusEl) statusEl.textContent = "Contexte indisponible";
    }
  }

  async function quickCopilotStatus(requestId, newStatus) {
    try {
      await api(`/qualifications/${requestId}/sales-status`, {
        method: "PATCH",
        body: JSON.stringify({ sales_status: newStatus }),
      });
      if (typeof getRecord === "function") {
        const rec = getRecord(requestId);
        if (rec) rec.sales_status = newStatus;
      }
      if (typeof updateCommercialPerformance === "function") updateCommercialPerformance();
      if (typeof applyFilters === "function") applyFilters();
      await refreshContext();
      if (typeof toast === "function") {
        const lbl = typeof salesStatusLabel === "function" ? salesStatusLabel(newStatus) : newStatus;
        toast(`Prospect #${requestId} passé en "${lbl}".`);
      }
    } catch (err) {
      if (typeof toast === "function") toast(err.message, "error");
    }
  }

  const SIGNATURE = "\n\nCordialement,\nVirginia Léothicia Ralantoarison\nSmartLead AI Pro";

  async function copyText(text, label = "Copié") {
    try {
      await navigator.clipboard.writeText(text);
      if (typeof toast === "function") toast(`${label} dans le presse-papiers.`);
    } catch {
      if (typeof toast === "function") toast("Copie impossible", "error");
    }
  }

  function appendMessage(role, text, meta = null, refs = []) {
    const wrap = document.createElement("div");
    wrap.className = `copilot-msg ${role}`;
    const body = document.createElement("div");
    body.textContent = text;
    wrap.appendChild(body);

    if (role === "assistant") {
      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "copilot-mini-btn";
      copyBtn.style.marginTop = "8px";
      copyBtn.textContent = "Copier la réponse";
      copyBtn.addEventListener("click", () => copyText(text.replace(/\[Votre Nom\][\s\S]*$/m, "").trimEnd() + SIGNATURE, "Réponse copiée"));
      wrap.appendChild(copyBtn);
    }

    if (meta) {
      const metaEl = document.createElement("div");
      metaEl.className = "copilot-meta";
      metaEl.textContent = meta;
      wrap.appendChild(metaEl);
    }

    if (Array.isArray(refs) && refs.length) {
      const refsWrap = document.createElement("div");
      refsWrap.className = "copilot-refs";
      refs.forEach((lead) => {
        const card = document.createElement("div");
        card.className = "copilot-ref-card";
        card.style.flexDirection = "column";
        card.style.alignItems = "stretch";
        const money = typeof formatEUR === "function" ? formatEUR(lead.deal_value) : `${lead.deal_value ?? 0} €`;
        card.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;cursor:pointer">
            <div>
              <strong>#${escapeHTML(lead.request_id)} ${escapeHTML(lead.name)}</strong><br />
              <span>${escapeHTML(lead.company)} · ${escapeHTML(lead.sales_status)}</span>
            </div>
            <div style="text-align:right">
              <strong>${escapeHTML(lead.score)}/100</strong><br />
              <span>${money}</span>
            </div>
          </div>
          <div class="copilot-ref-actions">
            <button type="button" class="copilot-mini-btn" data-act="contacte">Marquer contacté</button>
            <button type="button" class="copilot-mini-btn" data-act="negociation">Passer négociation</button>
            <button type="button" class="copilot-mini-btn" data-draft="1">Brouillon relance</button>
          </div>
        `;
        card.firstElementChild.addEventListener("click", () => {
          drawer.classList.remove("open");
          drawer.setAttribute("aria-hidden", "true");
          if (typeof showDetailsById === "function") showDetailsById(Number(lead.request_id), true);
          syncFocusButton();
        });
        card.querySelectorAll("[data-act]").forEach((btn) => {
          btn.addEventListener("click", (ev) => {
            ev.stopPropagation();
            quickCopilotStatus(Number(lead.request_id), btn.dataset.act);
          });
        });
        const draftBtn = card.querySelector("[data-draft]");
        if (draftBtn) {
          draftBtn.addEventListener("click", (ev) => {
            ev.stopPropagation();
            askCopilot(
              `Rédige un email de relance court, professionnel et personnalisé pour le prospect #${lead.request_id} (${lead.name}, ${lead.company}) avec un appel à l'action clair.`
            );
          });
        }
        refsWrap.appendChild(card);
      });
      wrap.appendChild(refsWrap);
    }

    messagesEl.appendChild(wrap);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  async function askCopilot(question) {
    const q = question.trim();
    if (!q) return;

    appendMessage("user", q);
    if (input) input.value = "";
    if (sendBtn) sendBtn.disabled = true;
    if (statusEl) statusEl.textContent = "Analyse en cours...";

    try {
      const res = await fetch("/copilot/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: q,
          request_id: (typeof selectedRequestId !== "undefined" && selectedRequestId) ? selectedRequestId : null,
          history: history.slice(-8),
          limit: 15,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Erreur Copilot");

      const answer = data.answer || "Aucune réponse générée.";
      const meta = `Source: ${data.provider || "fallback"} · ${data.latency_ms ?? 0} ms`;
      appendMessage("assistant", answer, meta, data.referenced_leads || []);

      history.push({ role: "user", content: q });
      history.push({ role: "assistant", content: answer });
      refreshHealth();
      refreshContext();
      if (statusEl) statusEl.textContent = "Connecté au CRM SQLite";
    } catch (err) {
      appendMessage("assistant", `Erreur : ${err.message}`);
      if (statusEl) statusEl.textContent = "Erreur de connexion";
    } finally {
      if (sendBtn) sendBtn.disabled = false;
      if (input) input.focus();
    }
  }

  fab.addEventListener("click", () => {
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    syncFocusButton();
    refreshHealth();
    refreshContext();
    setTimeout(() => input && input.focus(), 200);
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", () => {
      drawer.classList.remove("open");
      drawer.setAttribute("aria-hidden", "true");
    });
  }

  if (analyzeLeadBtn) {
    analyzeLeadBtn.addEventListener("click", () => {
      if (typeof selectedRequestId === "undefined" || !selectedRequestId) return;
      askCopilot(`Analyse le prospect #${selectedRequestId} : risques, objections probables et prochaine action concrète.`);
    });
  }

  document.querySelectorAll(".copilot-chip").forEach((chip) => {
    chip.addEventListener("click", () => askCopilot(chip.dataset.q || ""));
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    askCopilot(input ? input.value : "");
  });
})();



