"use strict";

/* ÉTAT DE L'APPLICATION */
let records = [];
let displayedRecords = [];
let selectedRequestId = null;
let currentView = "table";
let draggedRequestId = null;
let busy = {validation:false,sales:false,value:false};

/* CONFIGURATION DES STATUTS */
const VALIDATION = {
  pending:{label:"En attente",class:"status-pending"},
  accepted:{label:"Accepté",class:"status-accepted"},
  rejected:{label:"Rejeté",class:"status-rejected"}
};
const SALES = {
  nouveau:{label:"Nouveau",class:"sales-new"},
  contacte:{label:"Contacté",class:"sales-contacted"},
  negociation:{label:"En négociation",class:"sales-negotiation"},
  gagne:{label:"Client gagné",class:"sales-won"},
  perdu:{label:"Client perdu",class:"sales-lost"}
};
const COLUMNS = Object.entries(SALES).map(([id,data])=>({id,...data}));

const $ = id => document.getElementById(id);
const escapeHTML = value => String(value ?? "Non renseigné").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#039;"}[c]));
const normalize = (value,allowed,fallback) => {
  const key=String(value ?? fallback).trim().toLowerCase();
  return allowed[key] ? key : fallback;
};
const normalizeStatus = value => normalize(value,VALIDATION,"pending");
const normalizeSalesStatus = value => normalize(value,SALES,"nouveau");
const statusLabel = value => VALIDATION[normalizeStatus(value)].label;
const statusClass = value => VALIDATION[normalizeStatus(value)].class;
const salesStatusLabel = value => SALES[normalizeSalesStatus(value)].label;
const salesStatusClass = value => SALES[normalizeSalesStatus(value)].class;
const formatEUR = value => new Intl.NumberFormat("fr-FR",{style:"currency",currency:"EUR"}).format(Number(value)||0);
const listItems = items => Array.isArray(items)&&items.length ? items.map(item=>`<li>${escapeHTML(item)}</li>`).join("") : "<li>Aucun élément renseigné</li>";

function toast(message,type="success"){
  const box=$("toast-container");
  const el=document.createElement("div");
  el.className="toast "+type;
  el.textContent=message;
  box.appendChild(el);
  setTimeout(()=>el.remove(),2600);
}

function showMessage(message,type,id="action-message"){
  const box=$(id);
  box.textContent=message;
  box.className="message "+type;
  toast(message,type);
}

function clearDetailMessages(){
  ["action-message","sales-message","value-message"].forEach(id=>{
    const box=$(id);
    box.textContent="";
    box.className="message";
  });
}

function getRecord(id){
  return records.find(record=>Number(record.request_id)===Number(id));
}

function getQualification(record){
  return record?.qualification || {};
}

async function api(url,options={}){
  const response=await fetch(url,{
    ...options,
    headers:{"Content-Type":"application/json",...(options.headers||{})}
  });
  const data=await response.json().catch(()=>({}));
  if(!response.ok) throw new Error(data.detail || data.message || `Erreur API : ${response.status}`);
  return data;
}

function setBusy(action,value){
  busy[action]=value;
  const buttons={
    validation:["accept-button","reject-button"],
    sales:["sales-save-button"],
    value:["value-save-button"]
  };
  (buttons[action]||[]).forEach(id=>$(id).disabled=value);
}

async function copyEmailPart(part,btn){
  const subject=$("email-subject").textContent.trim();
  const body=$("email-body").textContent.trim();
  const text=part==="subject"?subject:[subject && `Objet : ${subject}`,body].filter(Boolean).join("\n\n");
  if(!text){toast("Aucun brouillon à copier.","error");return;}
  try{
    await navigator.clipboard.writeText(text);
    const prev=btn.textContent;
    btn.textContent="✓ Copié !";
    btn.disabled=true;
    toast(part==="subject"?"Objet copié.":"Brouillon d'e-mail copié.");
    setTimeout(()=>{btn.textContent=prev;btn.disabled=false;},1600);
  }catch{
    toast("Copie impossible dans ce navigateur.","error");
  }
}

/* CHARGEMENT ET ACTUALISATION */
async function loadData(){
  $("prospects").innerHTML='<tr><td colspan="9" class="empty">Chargement des données...</td></tr>';
  try{
    const data=await api("/qualifications");
    records=Array.isArray(data.qualifications)?data.qualifications:[];
    updateStatistics();
    updateCommercialPerformance();
    applyFilters();

    if(selectedRequestId!==null){
      const record=getRecord(selectedRequestId);
      if(record) await showDetailsById(selectedRequestId,false);
      else closeDetails();
    }
  }catch(error){
    $("prospects").innerHTML=`<tr><td colspan="9" class="empty">Impossible de charger les données : ${escapeHTML(error.message)}<br><br>Vérifiez que FastAPI fonctionne.</td></tr>`;
    $("count").textContent="Erreur";
    toast("Erreur de chargement API","error");
  }
}

/* STATISTIQUES IA */
function updateStatistics(){
  const scores=records.map(record=>Number(getQualification(record).score)||0);
  const average=scores.length?Math.round(scores.reduce((a,b)=>a+b,0)/scores.length):0;
  const values={
    total:records.length,
    average:average+"/100",
    urgent:records.filter(r=>String(getQualification(r).priority||"").trim().toLowerCase()==="urgente").length,
    pending:records.filter(r=>normalizeStatus(r.validation_status)==="pending").length,
    accepted:records.filter(r=>normalizeStatus(r.validation_status)==="accepted").length,
    rejected:records.filter(r=>normalizeStatus(r.validation_status)==="rejected").length
  };
  Object.entries(values).forEach(([id,value])=>$(id).textContent=value);
}

/* PERFORMANCE COMMERCIALE */
function updateCommercialPerformance(){
  const counts=Object.fromEntries(Object.keys(SALES).map(key=>[key,0]));
  let pipeline=0,wonRevenue=0,won=0,lost=0;

  records.forEach(record=>{
    const status=normalizeSalesStatus(record.sales_status);
    const value=Math.max(0,Number(record.deal_value)||0);
    counts[status]++;
    if(["nouveau","contacte","negociation"].includes(status)) pipeline+=value;
    if(status==="gagne"){wonRevenue+=value;won++;}
    if(status==="perdu") lost++;
  });

  const closed=won+lost;
  $("pipeline-value").textContent=formatEUR(pipeline);
  $("won-revenue").textContent=formatEUR(wonRevenue);
  $("won-count").textContent=won;
  $("lost-count").textContent=lost;
  $("conversion-rate").textContent=(closed?won/closed*100:0).toFixed(1).replace(".",",")+" %";

  const max=Math.max(1,...Object.values(counts));
  Object.entries(counts).forEach(([status,count])=>{
    $("bar-"+status).style.width=(count/max*100)+"%";
    $("count-"+status).textContent=count;
  });
}

/* FILTRES ET TRI */
function applyFilters(){
  const search=$("search").value.trim().toLowerCase();
  const selectedStatus=$("status-filter").value;
  const selectedSales=$("sales-filter").value;
  const sortMode=$("sort-select").value;

  displayedRecords=records
    .filter(record=>{
      const q=getQualification(record);
      const text=[record.name,record.email,record.company,record.industry,q.prospect_name,q.email,q.company,q.industry].filter(Boolean).join(" ").toLowerCase();
      return text.includes(search)
        && (selectedStatus==="all"||normalizeStatus(record.validation_status)===selectedStatus)
        && (selectedSales==="all"||normalizeSalesStatus(record.sales_status)===selectedSales);
    })
    .sort((a,b)=>{
      if(sortMode==="score_desc") return (Number(getQualification(b).score)||0)-(Number(getQualification(a).score)||0);
      if(sortMode==="value_desc") return (Number(b.deal_value)||0)-(Number(a.deal_value)||0);
      return Number(b.request_id||0)-Number(a.request_id||0);
    });

  renderTable(displayedRecords);
  renderKanban(displayedRecords);
  $("count").textContent=`${displayedRecords.length} résultat(s) sur ${records.length}`;
  $("filter-info").textContent=displayedRecords.length===records.length
    ?"Affichage de tous les prospects."
    :`${displayedRecords.length} prospect(s) correspondent à votre recherche et à vos filtres.`;
}

function resetFilters(){
  $("search").value="";
  $("status-filter").value="all";
  $("sales-filter").value="all";
  $("sort-select").value="recent";
  applyFilters();
  toast("Filtres réinitialisés.");
}

/* EXPORT CSV (SOURCE UNIQUE : BACKEND SQLITE) */
async function exportCSV(){
  const selectedSales=$("sales-filter")?.value || "all";
  const url=`/export/csv?sales_status=${encodeURIComponent(selectedSales)}`;
  try{
    const response=await fetch(url);
    if(!response.ok) throw new Error(`Erreur export CSV : ${response.status}`);
    const blob=await response.blob();
    const downloadUrl=URL.createObjectURL(blob);
    const link=document.createElement("a");
    link.href=downloadUrl;
    link.download=`smartlead_pipeline_${selectedSales}_${new Date().toISOString().slice(0,10)}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(downloadUrl);
    toast(`Export CSV téléchargé (statut : ${selectedSales}).`);
  }catch(error){
    toast(error.message,"error");
  }
}

/* TABLEAU */
function renderTable(data){
  const table=$("prospects");
  if(!data.length){
    table.innerHTML='<tr><td colspan="9" class="empty">Aucun prospect ne correspond à votre recherche.</td></tr>';
    return;
  }

  table.innerHTML=data.map(record=>{
    const q=getQualification(record);
    const priority=String(q.priority||"").trim().toLowerCase();
    const potential=String(q.commercial_potential||"").trim().toLowerCase();
    const potentialClass=["élevé","eleve"].includes(potential)?"high":potential==="faible"?"normal":"medium";
    const priorityClass=priority==="urgente"?"urgent":"normal";
    return `
      <tr class="prospect" data-request-id="${Number(record.request_id)}">
        <td><div class="prospect-name">${escapeHTML(record.name||q.prospect_name)}</div><span class="muted">${escapeHTML(record.email||q.email)}</span></td>
        <td>${escapeHTML(record.company||q.company)}</td>
        <td>${escapeHTML(record.industry||q.industry)}</td>
        <td class="score">${escapeHTML(q.score)}/100</td>
        <td><span class="pill ${potentialClass}">${escapeHTML(q.commercial_potential)}</span></td>
        <td><span class="pill ${priorityClass}">${escapeHTML(q.priority)}</span></td>
        <td><span class="pill ${statusClass(record.validation_status)}">${statusLabel(record.validation_status)}</span></td>
        <td><span class="pill ${salesStatusClass(record.sales_status)}">${salesStatusLabel(record.sales_status)}</span></td>
        <td class="money">${formatEUR(record.deal_value)}</td>
      </tr>`;
  }).join("");

  table.querySelectorAll("tr.prospect").forEach(row=>{
    row.addEventListener("click",()=>showDetailsById(Number(row.dataset.requestId),true));
  });
}

/* VUES TABLEAU ET KANBAN */
function switchView(view){
  currentView=view;
  $("table-view").style.display=view==="table"?"block":"none";
  $("kanban-view").style.display=view==="kanban"?"block":"none";
  $("table-view-button").classList.toggle("active",view==="table");
  $("kanban-view-button").classList.toggle("active",view==="kanban");
}

function renderKanban(data){
  $("kanban-board").innerHTML=COLUMNS.map(column=>{
    const items=data.filter(record=>normalizeSalesStatus(record.sales_status)===column.id);
    const cards=items.length?items.map(record=>{
      const q=getQualification(record);
      const id=Number(record.request_id);
      return `
        <div class="kanban-card" draggable="true" data-request-id="${id}"
          onclick="openKanbanDetails(${id})"
          ondragstart="startKanbanDrag(event,${id})"
          ondragend="endKanbanDrag(event)">
          <div class="kanban-card-name">${escapeHTML(record.name||q.prospect_name)}</div>
          <div class="kanban-card-company">${escapeHTML(record.company||q.company)}</div>
          <div class="kanban-card-info">
            <span class="kanban-card-score">${escapeHTML(q.score)}/100</span>
            <span class="pill ${statusClass(record.validation_status)}">${statusLabel(record.validation_status)}</span>
          </div>
          <div class="kanban-card-value">${formatEUR(record.deal_value)}</div>
          <select aria-label="Modifier le statut commercial" onclick="event.stopPropagation()" onchange="changeKanbanStatus(${id},this.value,event)">
            ${COLUMNS.map(option=>`<option value="${option.id}" ${option.id===column.id?"selected":""}>${option.label}</option>`).join("")}
          </select>
        </div>`;
    }).join(""):'<div class="kanban-empty">Déposez un prospect ici</div>';

    return `
      <div class="kanban-column" data-status="${column.id}"
        ondragover="allowKanbanDrop(event)"
        ondragleave="leaveKanbanColumn(event)"
        ondrop="dropKanbanCard(event,'${column.id}')">
        <div class="kanban-column-header"><span>${column.label}</span><span class="kanban-count">${items.length}</span></div>
        <div class="kanban-cards">${cards}</div>
      </div>`;
  }).join("");
}

/* GLISSER-DÉPOSER */
function startKanbanDrag(event,id){
  if(busy.sales){event.preventDefault();return;}
  draggedRequestId=Number(id);
  event.dataTransfer.effectAllowed="move";
  event.dataTransfer.setData("text/plain",String(id));
  event.currentTarget.classList.add("dragging");
}
function endKanbanDrag(event){
  event.currentTarget.classList.remove("dragging");
  document.querySelectorAll(".kanban-column").forEach(col=>col.classList.remove("drag-over"));
  draggedRequestId=null;
}
function allowKanbanDrop(event){
  event.preventDefault();
  event.dataTransfer.dropEffect="move";
  event.currentTarget.classList.add("drag-over");
}
function leaveKanbanColumn(event){
  if(!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.classList.remove("drag-over");
}
function dropKanbanCard(event,newStatus){
  event.preventDefault();
  event.currentTarget.classList.remove("drag-over");
  const id=Number(event.dataTransfer.getData("text/plain")||draggedRequestId);
  if(id) changeKanbanStatus(id,newStatus,event);
}
function openKanbanDetails(id){showDetailsById(id,true);}

/* MODIFICATION DU STATUT DEPUIS LE KANBAN */
async function changeKanbanStatus(id,newStatus){
  if(busy.sales){applyFilters();return;}
  const record=getRecord(id);
  if(!record)return;
  newStatus=normalizeSalesStatus(newStatus);
  if(normalizeSalesStatus(record.sales_status)===newStatus)return;

  if(!confirm(`Changer le statut commercial de ${record.name||"ce prospect"} vers : ${salesStatusLabel(newStatus)} ?`)){
    applyFilters();return;
  }

  setBusy("sales",true);
  try{
    await api(`/qualifications/${id}/sales-status`,{
      method:"PATCH",body:JSON.stringify({sales_status:newStatus})
    });
    await loadData();
    toast(`Statut mis à jour : ${salesStatusLabel(newStatus)}.`);
  }catch(error){
    toast(error.message,"error");
    await loadData();
  }finally{
    setBusy("sales",false);
    if(selectedRequestId!==null&&getRecord(selectedRequestId)) await showDetailsById(selectedRequestId,false);
  }
}

/* FICHE DÉTAILLÉE */
function renderHistoryList(elementId,items,dateKey,labelFn){
  const ul=$(elementId);
  if(!Array.isArray(items)||!items.length){
    ul.innerHTML="<li>Aucun historique enregistré.</li>";
    return;
  }
  ul.innerHTML=items.map(entry=>{
    const statusText=labelFn(entry.new_status);
    const when=entry[dateKey]?` — ${escapeHTML(entry[dateKey])}`:"";
    const comment=entry.comment?` (${escapeHTML(entry.comment)})`:"";
    return `<li><strong>${escapeHTML(statusText)}</strong>${when}${comment}</li>`;
  }).join("");
}

async function showDetailsById(requestId,shouldScroll=true){
  const record=getRecord(requestId);
  if(!record) return;
  selectedRequestId=Number(record.request_id);
  const q=getQualification(record);

  $("detail-title").textContent="Analyse — "+(record.name||q.prospect_name||"Prospect");
  $("need").textContent=q.main_need||"Non renseigné";
  $("justification").textContent=q.score_justification||"Non renseignée";
  $("solutions").innerHTML=listItems(q.recommended_solutions);
  $("missing").innerHTML=listItems(q.missing_information);
  $("next-action").textContent=q.next_action||"Non renseignée";
  $("email-subject").textContent=q.draft_email?.subject||"";
  $("email-body").textContent=q.draft_email?.body||"";
  $("deal-value-input").value=Number(record.deal_value)||0;

  const vStatus=normalizeStatus(record.validation_status);
  $("current-status").textContent=statusLabel(vStatus);
  $("current-status").className="pill "+statusClass(vStatus);

  const sStatus=normalizeSalesStatus(record.sales_status);
  $("current-sales-status").textContent=salesStatusLabel(sStatus);
  $("current-sales-status").className="pill "+salesStatusClass(sStatus);
  $("sales-status-select").value=sStatus;

  $("details").style.display="block";
  if(shouldScroll) $("details").scrollIntoView({behavior:"smooth",block:"start"});

  $("history").innerHTML="<li>Chargement...</li>";
  $("sales-history").innerHTML="<li>Chargement...</li>";

  try{
    const [valHist,salesHist]=await Promise.all([
      api(`/qualifications/${selectedRequestId}/history`),
      api(`/qualifications/${selectedRequestId}/sales-history`)
    ]);
    renderHistoryList("history",valHist.history,"validated_at",statusLabel);
    renderHistoryList("sales-history",salesHist.history,"changed_at",salesStatusLabel);
  }catch(error){
    $("history").innerHTML=`<li>${escapeHTML(error.message)}</li>`;
    $("sales-history").innerHTML=`<li>${escapeHTML(error.message)}</li>`;
  }
}

function closeDetails(){
  selectedRequestId=null;
  $("details").style.display="none";
  clearDetailMessages();
}

async function validateProspect(decision){
  if(selectedRequestId===null||busy.validation) return;
  setBusy("validation",true);
  try{
    const res=await api(`/qualifications/${selectedRequestId}/validation`,{
      method:"PATCH",body:JSON.stringify({validation_status:decision})
    });
    showMessage(res.message||"Décision enregistrée.","success","action-message");
    await loadData();
    await showDetailsById(selectedRequestId,false);
  }catch(error){
    showMessage(error.message,"error","action-message");
  }finally{
    setBusy("validation",false);
  }
}

async function updateSalesStatus(){
  if(selectedRequestId===null||busy.sales) return;
  const salesStatus=normalizeSalesStatus($("sales-status-select").value);
  setBusy("sales",true);
  try{
    const res=await api(`/qualifications/${selectedRequestId}/sales-status`,{
      method:"PATCH",body:JSON.stringify({sales_status:salesStatus})
    });
    showMessage(res.message||"Statut mis à jour.","success","sales-message");
    await loadData();
    await showDetailsById(selectedRequestId,false);
  }catch(error){
    showMessage(error.message,"error","sales-message");
  }finally{
    setBusy("sales",false);
  }
}

async function updateDealValue(){
  if(selectedRequestId===null||busy.value) return;
  const raw=Number($("deal-value-input").value);
  if(!Number.isFinite(raw)||raw<0){
    showMessage("Montant invalide.","error","value-message");
    return;
  }
  setBusy("value",true);
  try{
    const res=await api(`/qualifications/${selectedRequestId}/deal-value`,{
      method:"PATCH",body:JSON.stringify({deal_value:raw})
    });
    showMessage(res.message||"Montant enregistré.","success","value-message");
    await loadData();
    await showDetailsById(selectedRequestId,false);
  }catch(error){
    showMessage(error.message,"error","value-message");
  }finally{
    setBusy("value",false);
  }
}

document.addEventListener("keydown",event=>{
  if(event.key==="Escape"&&selectedRequestId!==null) closeDetails();
});

loadData();
async function sendValidatedDraft() {
  const requestId = (typeof selectedRequestId !== "undefined" && selectedRequestId !== null)
    ? Number(selectedRequestId)
    : null;
  const button = document.getElementById("send-draft-button");
  const statusBox = document.getElementById("send-message");
  const subjectEl = document.getElementById("email-subject");
  const bodyEl = document.getElementById("email-body");

  if (requestId === null || Number.isNaN(requestId)) {
    if (statusBox) statusBox.textContent = "Sélectionne d'abord un prospect.";
    return;
  }

  const payload = {
    subject: subjectEl ? subjectEl.textContent.trim() : "",
    body: bodyEl ? bodyEl.textContent.trim() : "",
    target_sales_status: "contacte"
  };

  if (button) button.disabled = true;
  if (statusBox) statusBox.textContent = "Envoi en cours...";

  try {
    const res = await fetch(`/qualifications/${requestId}/send-draft`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || data.message || "Échec de l'envoi.");
    }
    if (statusBox) {
      statusBox.textContent = data.message || `Envoyé (${data.delivery_mode || "ok"})`;
    }
    if (typeof loadRecords === "function") {
      await loadRecords(false);
    }
    if (typeof showDetailsById === "function") {
      await showDetailsById(requestId, false);
    }
  } catch (err) {
    if (statusBox) statusBox.textContent = `Erreur : ${err.message}`;
  } finally {
    if (button) button.disabled = false;
  }
}
