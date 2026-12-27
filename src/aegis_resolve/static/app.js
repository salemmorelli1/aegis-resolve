"use strict";
const pages = document.documentElement.dataset.pages === "true";
const $ = (selector) => document.querySelector(selector);
const icon = (d) =>
  `<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
const icons = {
  search: icon("M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6"),
  table: icon("M3 4h18v16H3zM3 10h18M10 4v16"),
  graph: icon("M9 3h6v6H9zM2 15h6v6H2zM16 15h6v6h-6zM12 9v3M5 15v-3h14v3"),
  check: icon("m4 12 5 5L20 6"),
  x: icon("M6 6l12 12M6 18 18 6"),
  next: icon("M4 12h15m-6-6 6 6-6 6"),
  reset: icon("M4 10a8 8 0 1 1 2 7M4 4v6h6"),
};
const esc = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const percent = (p) => (100 * p).toFixed(1) + "%";
const signed = (n) => (n > 0 ? "+" : "") + n.toFixed(2);
const names = {
  part_no: "Part no.",
  maker: "Maker",
  series: "Series",
  material: "Material",
  size_mm: "Size",
  pack_qty: "Pack qty",
};
const value = (row, key) =>
  row[key] == null
    ? '<span class="emptyval">Missing</span>'
    : esc(row[key]) + (key === "size_mm" ? " mm" : "");
const id = (item) => item.link_id || item.part_id;
const records = (item) =>
  (item.pair || item.row_ids).map((key) => ws.rows[key]);
const rev = () => ({ run_id: ws.run_id, revision: ws.revision });
let ws,
  tab = "review",
  selected = null,
  query = "",
  graphMode = false,
  action = null;
let membership = new Map();

async function api(path, payload) {
  if (pages) {
    if (!window.aegisDemo)
      throw Error("The demo could not load. Refresh the page.");
    return window.aegisDemo.request(path, payload);
  }
  const response = await fetch(
    path,
    payload
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }
      : { cache: "no-store" },
  );
  if (!response.ok) {
    let data = await response.json().catch(() => ({}));
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Could not save or load this catalog. Check the fields and try again.",
    );
  }
  return response.json();
}

function notify(message, error = false) {
  const node = $("#notice");
  node.hidden = false;
  node.className = error ? "error" : "";
  node.textContent = message;
  if (error) {
    let button = document.createElement("button");
    button.textContent = "Refresh";
    button.onclick = () => location.reload();
    node.append(button);
  }
}

async function refresh(snapshot) {
  ws = snapshot || (await api("/workspace"));
  membership = new Map(
    ws.parts.flatMap((part) => part.row_ids.map((k) => [k, part])),
  );
  render();
}

function render() {
  for (const button of document.querySelectorAll("[data-tab]")) {
    if (button.dataset.tab === tab) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  $("#count").textContent = ws.queue.length;
  $("#title").textContent = {
    review: "Compare records",
    catalog: "Resolved catalog",
    log: "Decision log",
    bench: "Benchmark results",
  }[tab];
  const report = pages && tab === "bench" ? window.aegisDemo.benchmark : null;
  $("#stats").innerHTML = Object.entries(
    report
      ? {
          Products: report.products_per_catalog,
          Rows: report.rows_per_catalog,
          "True pairs": report.before.true_pairs,
          Reviews: report.reviewed,
        }
      : {
          "Source rows": Object.keys(ws.rows).length,
          Candidates: ws.model.candidates,
          Groups: ws.parts.length,
          Reviewed: ws.revision,
        },
  )
    .map(
      ([k, v]) =>
        `<div class="stat"><span>${k}</span><b>${v.toLocaleString()}</b></div>`,
    )
    .join("");
  $("#model").textContent =
    `${ws.model.version}  ·  ${ws.model.iterations} EM steps${ws.model.converged ? "" : " (limit reached)"}  ·  Seed ${ws.scenario.seed}  ·  ${Math.round(100 * ws.scenario.noise)}% noise`;
  if (report) {
    $("#screen").innerHTML = window.aegisDemo.benchmarkView();
    $("#model").textContent =
      "Training seed " +
      report.train_seed +
      " · Test seed " +
      report.test_seed +
      " · " +
      Math.round(report.noise * 100) +
      "% noise";
    return;
  }
  if (tab === "log") {
    $("#screen").innerHTML = historyView();
    return;
  }
  const review = tab === "review";
  $("#screen").innerHTML = `<div class="grid"><aside class="card list-card">
 <div class="list-head"><div class="split"><h3>${review ? "Pending pairs" : "Part groups"}</h3><span class="counter"></span></div>
 <label class="search">${icons.search}<input type="search" id="query" aria-label="Search records" placeholder="Search records" value="${esc(query)}"></label>
 <div class="list-caption">${review ? "Most uncertain first" : "By part family"}<span>${review ? "Match" : "Rows"}</span></div></div>
 <div class="list" id="list"></div></aside><article class="card" id="detail"></article></div>`;
  $("#query").oninput = (e) => {
    query = e.target.value;
    listView();
  };
  listView();
}

function visible() {
  return (tab === "review" ? ws.queue : ws.parts).filter((item) =>
    [
      id(item),
      item.display_name,
      ...records(item).flatMap((row) => Object.values(row)),
    ]
      .join(" ")
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );
}
function listView() {
  let entries = visible();
  if (!entries.some((item) => id(item) === selected))
    selected = entries.length ? id(entries[0]) : null;
  $(".counter").textContent = entries.length;
  $("#list").innerHTML =
    entries
      .map((item) => {
        const rows = records(item),
          p = item.score?.probability;
        const subtitle = item.pair
          ? item.pair.join("  /  ")
          : item.display_name.split(" · ")[1];
        return `<button class="item" data-select="${id(item)}" aria-pressed="${id(item) === selected}">
    <span class="itemtop">${rows[0].family}<span class="pct">${item.pair ? percent(p) : rows.length}</span></span>
    <span class="itemsub mono">${esc(subtitle)}</span>
    ${item.pair ? `<span class="track"><i style="width:${percent(p)}"></i></span>` : ""}</button>`;
      })
      .join("") || '<div class="empty">No records</div>';
  detail();
}

function detail() {
  const item = visible().find((item) => id(item) === selected);
  for (const b of document.querySelectorAll("[data-select]"))
    b.setAttribute("aria-pressed", String(b.dataset.select === selected));
  if (!item) {
    $("#detail").innerHTML = query.trim()
      ? '<div class="empty"><h3>No matches</h3><p>Try a part family, row ID or maker.</p></div>'
      : '<div class="empty"><h3>Review complete</h3><p>Explore the catalog or start a new demo.</p></div>';
    return;
  }
  if (tab === "catalog") {
    $("#detail").innerHTML =
      `<div class="record-heading"><div><h2>${esc(item.display_name)}</h2><div class="pair-label">${item.part_id}</div></div><span class="counter">${item.row_ids.length} / 5 sources</span></div>${graphView([item], [])}`;
    return;
  }
  const [a, b] = records(item),
    p = percent(item.score.probability);
  $("#detail").innerHTML =
    `<div class="record-heading"><div><h2>${a.family}</h2><div class="pair-label">${a.row_id} ↔ ${b.row_id}</div></div>
   <div class="confidence"><div class="ring" style="--p:${p}"></div><div><strong>${p}</strong><span>Match probability</span></div></div></div>
   <div class="group"><div class="toggle"><button data-mode="compare" aria-pressed="${!graphMode}">${icons.table}Compare</button>
   <button data-mode="graph" aria-pressed="${graphMode}">${icons.graph}Link graph</button></div><span class="reviewLabel">Needs review</span></div>
   ${
     graphMode
       ? graphView(
           item.pair.map((k) => membership.get(k)),
           item.pair,
         )
       : table(item, a, b)
   }
   <div class="actions"><button data-next class="quiet">Next pair ${icons.next}</button>
   <button data-act="REJECT">${icons.x}Keep separate</button>
   <button data-act="CONFIRM" class="primary">${icons.check}Confirm match</button></div>`;
}

function table(item, a, b) {
  const score = item.score;
  const rows = Object.entries(names)
    .map(([key, label]) => {
      const field = score.evidence.find((x) => x.field === key);
      const grade =
        field?.comparison || (a[key] && b[key] ? "Exact" : "Missing");
      const delta = field?.log_odds;
      const graph = field
        ? `<div class="impact"><span class="meter"><i class="${delta < 0 ? "minus" : ""}" style="${delta < 0 ? "right" : "left"}:50%;width:${Math.min(50, Math.abs(delta) * 18)}%"></i></span><b class="${delta > 0 ? "good" : delta < 0 ? "bad" : ""}">${signed(delta)}</b></div>`
        : '<div class="impact sub">Rule</div>';
      return `<tr><td>${label}</td><td>${value(a, key)}</td><td>${value(b, key)}</td>
    <td><span class="grade ${grade}">${grade}</span></td><td>${graph}</td></tr>`;
    })
    .join("");
  return `<div class="tablebox"><table class="compare"><thead><tr><th>Field</th>
 <th><div class="colhead"><span class="letter">A</span>${a.source}</div></th><th><div class="colhead"><span class="letter b">B</span>${b.source}</div></th>
 <th>Agreement</th><th style="text-align:right">Log odds</th></tr></thead><tbody>${rows}</tbody></table></div>
 <div class="explain"><strong>Score breakdown</strong> &nbsp; Prior <code>${signed(score.prior_log_odds)}</code> + evidence <code>${signed(score.total_log_odds - score.prior_log_odds)}</code> = <code>${signed(score.total_log_odds)}</code> log odds
 <details><summary>Why this pair?</summary><p>Both sources list a ${a.family.toLowerCase()}. They share these index keys — ${item.blocking_keys.map((k) => ({ unit: "size and pack", stem: "part number stem", maker: "maker", series: "series" })[k]).join(", ")}. Positive weights favor a match. Missing fields add zero. Conflicting known sizes or pack quantities prevent a merge.</p>
 <p>The fitted model converts total log odds to a probability. Pairs from 45% to under 85% go to review when their groups can still be combined.</p></details></div>`;
}

function graphView(groups, highlighted) {
  const start = highlighted[0] || groups[0].row_ids[0];
  return `<div class="graph"><div class="${groups.length === 1 ? "single" : "graphcols"}">${groups
    .map(
      (part, index) =>
        `<section><h3>${groups.length === 1 ? "Supporting records" : "Group " + (index ? "B" : "A")}</h3><small class="mono">${part.part_id}</small>
   <div class="connector">${part.row_ids
     .map((k) => {
       const r = ws.rows[k];
       return `<button class="graphnode ${highlighted.includes(k) ? "chosen" : ""}" data-node="${k}"><span class="letter ${index ? "b" : ""}">${r.source[0]}</span>
     <span>${r.source}<small>${k} · ${esc(r.part_no || "No part no.")}</small></span></button>`;
     })
     .join("")}</div></section>`,
    )
    .join("")}</div>
 <div class="graphdetail" id="node-detail" aria-live="polite">${nodeDetail(start)}</div></div>
 <p class="explain">Select a row to inspect the links that formed its group. ${groups.length === 2 ? "The highlighted records are awaiting your decision." : ""}</p>`;
}
function nodeDetail(k) {
  const record = ws.rows[k];
  const edges = ws.edges.filter((edge) => edge.pair.includes(k));
  return `<strong>${record.source} · ${k}</strong><p class="sub">${Object.entries(
    names,
  )
    .map(([key, name]) => name + " " + value(record, key))
    .join(" &nbsp; / &nbsp; ")}</p>
 ${edges.map((edge) => `<div class="sub">↳ ${edge.pair.find((other) => other !== k)} · ${edge.status} · ${percent(edge.probability)}</div>`).join("") || "<small>Single record. No links yet.</small>"}`;
}

function historyView() {
  const history = [...ws.history]
    .reverse()
    .map(
      (event) => `<div class="event">
   <div class="split"><h3>${ws.rows[event.pair[0]].family} · <span class="${event.decision === "CONFIRM" ? "good" : "bad"}">${event.decision === "CONFIRM" ? "Match confirmed" : "Kept separate"}</span></h3>
   <small>${new Date(event.timestamp).toLocaleString()}</small></div>
   <div class="pair-label">${event.pair.join(" ↔ ")} · ${percent(event.before.probability)} before review</div>
   <p>${esc(event.reason)}</p><small>${esc(event.reviewer)} · Revision ${event.revision + 1} · ${event.parts_before} → ${event.parts_after} groups</small>
   <details><summary>Original evidence</summary>
   <div class="sub">${event.before.model_version} → ${event.next_model}</div>
   <div class="sub">Prior ${signed(event.before.prior_log_odds)} · ${event.before.evidence.map((e) => names[e.field] + " " + signed(e.log_odds)).join(" · ")} · Total ${signed(event.before.total_log_odds)}</div></details></div>`,
    )
    .join("");
  return `<div class="card"><div class="cardtop"><div><h3>Review history</h3><div class="sub">Current demo · ${ws.history.length} decisions</div></div><button id="export">Export JSON ↓</button></div>
 ${history || '<div class="empty"><h3>No decisions yet</h3><p>Decisions and their original evidence appear here after review.</p></div>'}</div>`;
}

function openDialog(kind) {
  if (!ws) return;
  action = kind;
  const reset = kind === "reset",
    yes = kind === "CONFIRM";
  $("#dialog-title").textContent = reset
    ? "Start a new demo?"
    : yes
      ? "Confirm this match?"
      : "Keep these records separate?";
  $("#submit").textContent = reset ? "Start demo" : "Save decision";
  $("#formbody").innerHTML = reset
    ? pages
      ? window.aegisDemo.resetForm()
      : `<p>This creates a new synthetic catalog. Export your current decision log first if you want to keep it handy.</p>
 <label>Products (10–150)<input name="products" type="number" required min="10" max="150" value="${ws.scenario.products}"></label>
 <label>Noise rate (%)<input name="noise" type="number" required min="0" max="75" step="any" value="${Math.round(ws.scenario.noise * 100)}"></label>
 <label>Random seed<input name="seed" type="number" min="0" max="2147483647" required value="${ws.scenario.seed}"></label>`
    : `<p>${selected} · ${yes ? "These two records will stay in the same group." : "These two records cannot be grouped, even through a third row."} Saving recalculates all probabilities. Decisions are final in this demo.</p>
 <label>Review note<textarea autofocus required name="reason" placeholder="What evidence supports your decision?" minlength="4" maxlength="320" rows="4"></textarea></label><small>Use 4–320 characters. Enter only fictional details.${pages ? " Your note stays in this tab." : ""}</small>`;
  $("#dialog").showModal();
}

$("#form").onsubmit = async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const reset = action === "reset";
  const body = reset
    ? pages
      ? { preset: Number(form.get("preset")) }
      : {
          scenario: {
            seed: Number(form.get("seed")),
            noise: Number(form.get("noise")) / 100,
            products: Number(form.get("products")),
          },
        }
    : { decision: action, reason: String(form.get("reason")).trim() };
  if (!reset && body.reason.length < 4) {
    const box = $("textarea");
    box.setCustomValidity("Enter at least four non-space characters.");
    box.oninput = () => box.setCustomValidity("");
    box.reportValidity();
    return;
  }
  $("#submit").disabled = true;
  try {
    const result = await api(reset ? "/scenario/seed" : "/triage/" + selected, {
      ...rev(),
      ...body,
    });
    tab = "review";
    query = "";
    selected = null;
    graphMode = false;
    await refresh(reset ? result : null);
    notify(
      reset
        ? "New catalog ready."
        : (action === "CONFIRM"
            ? "Match confirmed."
            : "Records kept separate.") +
            " Saved to the decision log. " +
            ws.queue.length +
            " pairs remain.",
    );
  } catch (error) {
    notify(error.message, true);
  } finally {
    $("#dialog").close();
    $("#submit").disabled = false;
    window.scrollTo(0, 0);
  }
};

$("#cancel").onclick = () => $("#dialog").close();
$("#new").innerHTML = icons.reset + "New demo";
$("#new").onclick = () => openDialog("reset");
document.addEventListener("click", (event) => {
  const btn = event.target.closest("button");
  if (!btn || !ws) return;
  const d = btn.dataset;
  if (d.tab) {
    tab = d.tab;
    query = "";
    selected = null;
    graphMode = false;
    $("#notice").hidden = true;
    render();
  } else if (d.select) {
    selected = d.select;
    detail();
  } else if (d.mode) {
    graphMode = d.mode === "graph";
    detail();
  } else if (d.node) {
    $("#node-detail").innerHTML = nodeDetail(d.node);
  } else if (d.next !== undefined) {
    const items = visible();
    selected = id(
      items[(items.findIndex((i) => id(i) === selected) + 1) % items.length],
    );
    detail();
    $('.item[aria-pressed="true"]').scrollIntoView({
      block: "nearest",
      inline: "nearest",
    });
  } else if (d.act) {
    openDialog(d.act);
  } else if (btn.id === "export") {
    const blob = new Blob(
      [
        JSON.stringify(
          { run_id: ws.run_id, scenario: ws.scenario, events: ws.history },
          null,
          2,
        ),
      ],
      { type: "application/json" },
    );
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "aegis-log-" + ws.run_id + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
});
refresh().catch((error) => {
  notify(error.message, true);
  $("#screen").textContent = "Catalog unavailable.";
});
