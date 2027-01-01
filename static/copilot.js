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
  const SIGNATURE = "\n\nCordialement,\nVirginia Léothicia Ralantoarison\nSmartLead AI Pro";

  function isEmailDraft(text = "", kind = "") {
    if (kind === "draft") return true;
    if (!text || /^Erreur\s*:/i.test(text.trim())) return false;
    const hasEmailMarkers = /(^|\n)\s*(objet\s*:|bonjour\s+[a-zà-ÿ]+|madame,?\s*monsieur|cordialement)/i.test(text);
    const isAnalytics = /(meilleurs prospects|pipeline|score\s*:|source:\s*ollama)/i.test(text);
    return hasEmailMarkers && !isAnalytics;
  }

  function formatEmailWithSignature(text = "") {
    const cleaned = text
      .replace(/(?:\n\s*)?(?:\[Votre Nom\]|Cordialement,)[\s\S]*$/i, "")
      .trimEnd();
    return cleaned.includes("Virginia Léothicia Ralantoarison") ? text : `${cleaned}${SIGNATURE}`;
  }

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

  async function copyText(text, label = "Copié") {
    try {
      await navigator.clipboard.writeText(text);
      if (typeof toast === "function") toast(`${label} dans le presse-papiers.`);
    } catch {
      if (typeof toast === "function") toast("Copie impossible", "error");
    }
  }

  function showTypingIndicator() {
    removeTypingIndicator();
    const typing = document.createElement("div");
    typing.id = "copilotTyping";
    typing.className = "copilot-msg assistant copilot-typing";
    typing.textContent = "Copilot rédige la réponse…";
    messagesEl.appendChild(typing);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function removeTypingIndicator() {
    const typing = document.getElementById("copilotTyping");
    if (typing) typing.remove();
  }

  function appendMessage(role, text, meta = null, refs = [], kind = "") {
    const wrap = document.createElement("div");
    wrap.className = `copilot-msg ${role}`;

    const attachSig = role === "assistant" && isEmailDraft(text, kind);
    const finalText = attachSig ? formatEmailWithSignature(text) : text;

    const body = document.createElement("div");
    body.textContent = finalText;
    wrap.appendChild(body);

    if (role === "assistant") {
      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "copilot-mini-btn";
      copyBtn.style.marginTop = "8px";
      copyBtn.textContent = "Copier la réponse";
      copyBtn.addEventListener("click", () => copyText(finalText, "Réponse copiée"));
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
        const draftLabel = lead.sales_status === "gagne" ? "Suivi post-signature" : "Brouillon relance";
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
            <button type="button" class="copilot-mini-btn" data-draft="1">${escapeHTML(draftLabel)}</button>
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
            const prompt =
              lead.sales_status === "gagne"
                ? `Rédige un email de suivi post-signature court et professionnel pour le prospect #${lead.request_id} (${lead.name}, ${lead.company}) avec un appel à l'action clair.`
                : `Rédige un email de relance court, professionnel et personnalisé pour le prospect #${lead.request_id} (${lead.name}, ${lead.company}) avec un appel à l'action clair.`;
            askCopilot(prompt, "draft");
          });
        }
        refsWrap.appendChild(card);
      });
      wrap.appendChild(refsWrap);
    }

    messagesEl.appendChild(wrap);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  async function askCopilot(question, forcedKind = "") {
    const q = question.trim();
    if (!q) return;

    const kind = forcedKind || (/email de relance|suivi post-signature|brouillon|relance/i.test(q) ? "draft" : "chat");

    appendMessage("user", q);
    if (input) input.value = "";
    if (sendBtn) sendBtn.disabled = true;
    if (statusEl) statusEl.textContent = "Analyse en cours...";
    showTypingIndicator();

    try {
      const res = await fetch("/copilot/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: q,
          request_id: (typeof selectedRequestId !== "undefined" && selectedRequestId) ? selectedRequestId : null,
          kind,
          history: history.slice(-8),
          limit: 15,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Erreur Copilot");

      removeTypingIndicator();
      const answer = data.answer || "Aucune réponse générée.";
      const meta = `Source: ${data.provider || "fallback"} · ${data.latency_ms ?? 0} ms`;
      appendMessage("assistant", answer, meta, data.referenced_leads || [], kind);

      history.push({ role: "user", content: q });
      history.push({ role: "assistant", content: answer });
      refreshHealth();
      refreshContext();
      if (statusEl) statusEl.textContent = "Connecté au CRM SQLite";
    } catch (err) {
      removeTypingIndicator();
      appendMessage("assistant", `Erreur : ${err.message}`, null, [], "error");
      if (statusEl) statusEl.textContent = "Erreur de connexion";
    } finally {
      if (sendBtn) sendBtn.disabled = false;
      if (input) input.focus();
    }
  }

  function closeDrawer() {
    drawer.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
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
    closeBtn.addEventListener("click", closeDrawer);
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && drawer.classList.contains("open")) {
      closeDrawer();
    }
  });

  if (analyzeLeadBtn) {
    analyzeLeadBtn.addEventListener("click", () => {
      if (typeof selectedRequestId === "undefined" || !selectedRequestId) return;
      askCopilot(`Analyse le prospect #${selectedRequestId} : risques, objections probables et prochaine action concrète.`, "chat");
    });
  }

  document.querySelectorAll(".copilot-chip").forEach((chip) => {
    chip.addEventListener("click", () => askCopilot(chip.dataset.q || ""));
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    askCopilot(input ? input.value : "");

  async function loadLeadCopilotHistory(requestId) {
    const listEl = document.getElementById("copilot-history-list");
    if (!listEl || !requestId) return;
    listEl.textContent = "Chargement de l'historique...";
    try {
      const res = await fetch(`/copilot/history/${requestId}?limit=20`);
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      const msgs = Array.isArray(data.messages) ? data.messages : [];
      listEl.replaceChildren();
      if (!msgs.length) {
        const empty = document.createElement("p");
        empty.textContent = "Aucun échange enregistré pour ce prospect.";
        listEl.appendChild(empty);
        return;
      }

      // Regroupe en paires (demande -> réponse) dans l'ordre chronologique : récent en bas
      const turns = [];
      let pendingUser = null;
      for (const m of msgs) {
        if (m.role === "user") {
          pendingUser = m;
        } else if (m.role === "assistant") {
          turns.push({ user: pendingUser, assistant: m });
          pendingUser = null;
        }
      }
      if (pendingUser) turns.push({ user: pendingUser, assistant: null });

      for (const t of turns) {
        const card = document.createElement("div");
        card.className = "copilot-turn";

        const refMsg = t.assistant || t.user;
        const meta = document.createElement("div");
        meta.className = "copilot-turn-meta";
        const kindLabel = refMsg.kind === "draft" ? "Brouillon / relance" : "Analyse";
        const providerLabel = refMsg.provider ? ` · ${refMsg.provider}` : "";
        meta.textContent = `${kindLabel}${providerLabel} · ${refMsg.created_at || ""}`;
        card.appendChild(meta);

        if (t.user) {
          const qEl = document.createElement("div");
          qEl.className = "copilot-turn-q";
          qEl.textContent = `Demande : ${t.user.content || ""}`;
          card.appendChild(qEl);
        }

        if (t.assistant) {
          const aEl = document.createElement("div");
          aEl.className = "copilot-turn-a email";
          const isDraft = t.assistant.kind === "draft" || (typeof isEmailDraft === "function" && isEmailDraft(t.assistant.content || "", t.assistant.kind || ""));
          const payload = (isDraft && typeof formatEmailWithSignature === "function")
            ? formatEmailWithSignature(t.assistant.content || "")
            : (t.assistant.content || "");
          aEl.textContent = payload;
          card.appendChild(aEl);

          const actions = document.createElement("div");
          actions.className = "copilot-turn-actions";
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "copilot-mini-btn";
          btn.textContent = "Copier";
          btn.addEventListener("click", () => {
            if (typeof copyText === "function") copyText(payload, "Réponse copiée");
          });
          actions.appendChild(btn);
          card.appendChild(actions);
        }

        listEl.appendChild(card);
      }

      listEl.scrollTop = listEl.scrollHeight;
    } catch {
      listEl.textContent = "Impossible de charger l'historique Copilot.";
    }
  }

  const detailsSection = document.getElementById("details");
  const refreshHistBtn = document.getElementById("copilot-history-refresh");
  if (refreshHistBtn) {
    refreshHistBtn.addEventListener("click", () => {
      if (typeof selectedRequestId !== "undefined" && selectedRequestId) {
        loadLeadCopilotHistory(selectedRequestId);
      }
    });
  }
  if (detailsSection) {
    let lastLoadedId = null;
    const obs = new MutationObserver(() => {
      const visible = getComputedStyle(detailsSection).display !== "none";
      const curId = (typeof selectedRequestId !== "undefined") ? selectedRequestId : null;
      if (visible && curId && curId !== lastLoadedId) {
        lastLoadedId = curId;
        loadLeadCopilotHistory(curId);
      } else if (!visible) {
        lastLoadedId = null;
      }
    });
    obs.observe(detailsSection, { attributes: true, attributeFilter: ["style", "class"] });
  }
});
})();

