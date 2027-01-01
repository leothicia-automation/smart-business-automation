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

  const historyByLead = new Map();
  let lastHistoryLeadKey = "__global__";
  const SIGNATURE = "\n\nCordialement,\nVirginia Léothicia Ralantoarison\nSmartLead AI Pro";

  function getLeadHistory(reqId) {
    const key = reqId ? String(reqId) : "__global__";
    if (!historyByLead.has(key)) historyByLead.set(key, []);
    return historyByLead.get(key);
  }

  function isEmailDraft(text = "", kind = "") {
    if (kind !== "draft") return false;
    return Boolean(text && !/^Erreur\s*:/i.test(text.trim()));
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

  async function quickCopilotStatus(requestId, newStatus, sourceBtn = null) {
    if (sourceBtn) {
      sourceBtn.classList.add("is-loading");
      sourceBtn.disabled = true;
    }
    try {
      const res = await fetch(`/qualifications/${requestId}/sales-status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sales_status: newStatus }),
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(payload.detail || payload.message || `Erreur API ${res.status}`);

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
    } finally {
      if (sourceBtn) {
        sourceBtn.classList.remove("is-loading");
        sourceBtn.disabled = false;
      }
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

  function appendMessage(role, text, meta = null, refs = [], kind = "", telemetry = null) {
    const wrap = document.createElement("div");
    wrap.className = `copilot-msg ${role}`;

    if (role === "assistant" && telemetry) {
      if (telemetry.provider) wrap.dataset.provider = String(telemetry.provider);
      if (telemetry.latencyMs !== undefined && telemetry.latencyMs !== null) {
        wrap.dataset.latencyMs = String(telemetry.latencyMs);
      }
    }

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
          if (btn.dataset.act === lead.sales_status) btn.classList.add("is-done");
          btn.addEventListener("click", (ev) => {
            ev.stopPropagation();
            quickCopilotStatus(Number(lead.request_id), btn.dataset.act, btn);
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

    const curReqId = (typeof selectedRequestId !== "undefined" && selectedRequestId) ? selectedRequestId : null;
    const curKey = curReqId ? String(curReqId) : "__global__";
    if (curKey !== lastHistoryLeadKey) {
      lastHistoryLeadKey = curKey;
    }
    const leadHist = getLeadHistory(curReqId);

    try {
      const res = await fetch("/copilot/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: q,
          request_id: curReqId,
          kind,
          history: leadHist.slice(-8),
          limit: 15,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Erreur Copilot");

      removeTypingIndicator();
      const answer = data.answer || "Aucune réponse générée.";
      const provider = data.provider || "fallback";
      const latencyMs = data.latency_ms ?? 0;
      const meta = `Source: ${provider} · ${latencyMs} ms`;
      appendMessage("assistant", answer, meta, data.referenced_leads || [], kind, { provider, latencyMs });

      leadHist.push({ role: "user", content: q });
      leadHist.push({ role: "assistant", content: answer });
      if (curReqId) {
        loadLeadCopilotHistory(curReqId);
      }
      refreshHealth();
      refreshContext();
      if (statusEl) statusEl.textContent = "Connecté au CRM SQLite";
    } catch (err) {
      removeTypingIndicator();
      appendMessage("assistant", `Erreur : ${err.message}`, null, [], "error", { provider: "error", latencyMs: 0 });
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
  });

  let activeHistoryFilter = "all";

  function ensureHistoryFilterBar(blockEl, listEl, requestId) {
    if (!blockEl || !listEl) return;
    let bar = blockEl.querySelector(".copilot-filter-bar");
    if (!bar) {
      bar = document.createElement("div");
      bar.className = "copilot-filter-bar";
      const defs = [
        ["all", "Tout"],
        ["draft", "Brouillons"],
        ["analysis", "Analyses"],
        ["sqlite", "SQLite"],
      ];
      for (const [key, label] of defs) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "copilot-filter-btn" + (key === activeHistoryFilter ? " is-active" : "");
        btn.dataset.filter = key;
        btn.textContent = label;
        btn.addEventListener("click", () => {
          activeHistoryFilter = key;
          bar.querySelectorAll(".copilot-filter-btn").forEach((b) => {
            b.classList.toggle("is-active", b.dataset.filter === key);
          });
          loadLeadCopilotHistory(requestId);
        });
        bar.appendChild(btn);
      }
      listEl.parentNode.insertBefore(bar, listEl);
    } else {
      bar.querySelectorAll(".copilot-filter-btn").forEach((b) => {
        b.classList.toggle("is-active", b.dataset.filter === activeHistoryFilter);
      });
    }
  }

  async function loadLeadCopilotHistory(requestId) {
    const listEl = document.getElementById("copilot-history-list");
    const blockEl = document.getElementById("copilot-history-block");
    if (!listEl || !requestId) return;
    ensureHistoryFilterBar(blockEl, listEl, requestId);

    listEl.innerHTML = '<p class="copilot-empty">Chargement de l\'historique…</p>';
    try {
      const res = await fetch(`/copilot/history/${requestId}?limit=30`);
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      const msgs = Array.isArray(data.messages) ? data.messages : [];

      const titleEl = blockEl ? (blockEl.querySelector("#copilot-history-title") || blockEl.querySelector("h3")) : null;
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

      if (titleEl) {
        titleEl.textContent = `HISTORIQUE AI SALES COPILOT (${turns.length})`;
      }

      listEl.replaceChildren();
      if (!turns.length) {
        const empty = document.createElement("p");
        empty.className = "copilot-empty";
        empty.textContent = "Aucun échange enregistré pour ce prospect.";
        listEl.appendChild(empty);
        return;
      }

      const filteredTurns = turns.filter((t) => {
        const ref = t.assistant || t.user;
        if (!ref) return false;
        if (activeHistoryFilter === "draft") return ref.kind === "draft";
        if (activeHistoryFilter === "analysis") return ref.kind !== "draft";
        if (activeHistoryFilter === "sqlite") return (ref.provider || "").toLowerCase() === "sqlite";
        return true;
      });
      if (titleEl) {
        titleEl.textContent = `HISTORIQUE AI SALES COPILOT (${filteredTurns.length}/${turns.length})`;
      }
      if (!filteredTurns.length) {
        const empty = document.createElement("p");
        empty.className = "copilot-empty";
        empty.textContent = "Aucun échange pour ce filtre.";
        listEl.appendChild(empty);
        return;
      }

      for (let idx = 0; idx < filteredTurns.length; idx++) {
        const t = filteredTurns[idx];
        const isLastTurn = idx === filteredTurns.length - 1;
        const refMsg = t.assistant || t.user;
        const turnEl = document.createElement("article");
        turnEl.className = "copilot-turn";

        const metaRow = document.createElement("div");
        metaRow.className = "copilot-meta-row";

        const badges = document.createElement("div");
        badges.className = "copilot-badges";

        const kindBadge = document.createElement("span");
        const isDraft = refMsg.kind === "draft";
        kindBadge.className = `copilot-badge${isDraft ? " copilot-badge--draft" : ""}`;
        kindBadge.textContent = isDraft ? "Brouillon" : "Analyse";
        badges.appendChild(kindBadge);

        if (refMsg.provider) {
          const provBadge = document.createElement("span");
          const isSqlite = refMsg.provider === "sqlite";
          provBadge.className = `copilot-badge${isSqlite ? " copilot-badge--sqlite" : ""}`;
          provBadge.textContent = isSqlite ? "SQLite" : refMsg.provider.toUpperCase();
          badges.appendChild(provBadge);
        }

        const timeEl = document.createElement("span");
        timeEl.textContent = refMsg.created_at || "";

        metaRow.append(badges, timeEl);
        turnEl.appendChild(metaRow);

        if (t.user) {
          const userBubble = document.createElement("div");
          userBubble.className = "copilot-bubble-user";
          const qLbl = document.createElement("div");
          qLbl.className = "copilot-q-label";
          qLbl.textContent = "Demande";
          const qTxt = document.createElement("div");
          qTxt.textContent = t.user.content || "";
          userBubble.append(qLbl, qTxt);
          turnEl.appendChild(userBubble);
        }

        if (t.assistant) {
          const aiBubble = document.createElement("div");
          aiBubble.className = "copilot-bubble-ai";

          const aLbl = document.createElement("div");
          aLbl.className = "copilot-a-label";
          aLbl.textContent = isDraft ? "Brouillon email" : "Réponse";
          aiBubble.appendChild(aLbl);

          const textEl = document.createElement("div");
          textEl.className = "email";
          const draftCheck = isDraft || (typeof isEmailDraft === "function" && isEmailDraft(t.assistant.content || "", t.assistant.kind || ""));
          const payload = (draftCheck && typeof formatEmailWithSignature === "function")
            ? formatEmailWithSignature(t.assistant.content || "")
            : (t.assistant.content || "");
          const shouldCollapse = !isLastTurn && payload.length > 260;
          const shortPayload = shouldCollapse ? payload.slice(0, 260).trimEnd() + "…" : payload;
          textEl.textContent = shortPayload;
          aiBubble.appendChild(textEl);

          if (shouldCollapse) {
            let expanded = false;
            const toggleBtn = document.createElement("button");
            toggleBtn.type = "button";
            toggleBtn.className = "copilot-toggle-btn";
            toggleBtn.textContent = "Voir tout";
            toggleBtn.addEventListener("click", () => {
              expanded = !expanded;
              textEl.textContent = expanded ? payload : shortPayload;
              toggleBtn.textContent = expanded ? "Réduire" : "Voir tout";
            });
            aiBubble.appendChild(toggleBtn);
          }

          const footer = document.createElement("div");
          footer.className = "copilot-turn-footer";

          const modelInfo = document.createElement("span");
          modelInfo.className = "copilot-meta-row";
          modelInfo.textContent = `ID #${t.assistant.id}`;

          const actionsRow = document.createElement("div");
          actionsRow.className = "copilot-turn-actions";

          if (t.user && t.user.content) {
            const regenBtn = document.createElement("button");
            regenBtn.type = "button";
            regenBtn.className = "copilot-copy-btn";
            regenBtn.textContent = "Régénérer";
            regenBtn.addEventListener("click", () => {
              drawer.classList.add("open");
              drawer.setAttribute("aria-hidden", "false");
              askCopilot(t.user.content, refMsg.kind || "chat");
            });
            actionsRow.appendChild(regenBtn);
          }

          const copyBtn = document.createElement("button");
          copyBtn.type = "button";
          copyBtn.className = "copilot-copy-btn";
          copyBtn.textContent = "Copier";
          copyBtn.addEventListener("click", async () => {
            if (typeof copyText === "function") {
              await copyText(payload, "Réponse copiée");
            } else if (navigator.clipboard) {
              await navigator.clipboard.writeText(payload);
            }
            copyBtn.textContent = "Copié ✓";
            copyBtn.classList.add("is-copied");
            setTimeout(() => {
              copyBtn.textContent = "Copier";
              copyBtn.classList.remove("is-copied");
            }, 1600);
          });
          actionsRow.appendChild(copyBtn);

          footer.append(modelInfo, actionsRow);
          aiBubble.appendChild(footer);
          turnEl.appendChild(aiBubble);
        }

        listEl.appendChild(turnEl);
      }

      requestAnimationFrame(() => {
        listEl.scrollTop = listEl.scrollHeight;
      });
    } catch {
      listEl.innerHTML = '<p class="copilot-empty">Impossible de charger l\'historique Copilot.</p>';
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
})();