// This adapter only exists in the Pages artifact. Review notes never leave the tab.
const key = "aegis-resolve:pages:v1";
const source = "https://github.com/salemmorelli1/aegis-resolve";
let workspace,
  session,
  storage = true;
const presets = data.catalogs;
const presetNames = ["Standard", "Lower noise", "Higher noise"];

function save() {
  try {
    sessionStorage.setItem(key, JSON.stringify(session));
  } catch {
    storage = false;
  }
  document.querySelector("#persistence").textContent = storage
    ? "Reviews stay in this tab. Export before closing."
    : "Storage unavailable. Export before refreshing.";
}
async function fresh(preset, run_id = crypto.randomUUID()) {
  if (!Number.isInteger(preset) || !presets[preset])
    throw Error("Select a demo catalog.");
  const state = await resolve(presets[preset], []);
  session = { run_id, preset, actions: [] };
  workspace = { ...state, run_id };
}

async function decide({ link_id, decision, reason, timestamp }) {
  const item = workspace.queue.find((link) => link.link_id === link_id);
  if (
    !item ||
    !["CONFIRM", "REJECT"].includes(decision) ||
    typeof reason !== "string" ||
    reason.trim().length < 4 ||
    reason.length > 320 ||
    typeof timestamp !== "string" ||
    !Number.isFinite(Date.parse(timestamp))
  ) {
    throw Error("Invalid review. Refresh the queue before trying again.");
  }
  const event = {
    link_id,
    decision,
    reason,
    timestamp,
    pair: item.pair,
    before: item.score,
    reviewer: "Browser reviewer",
    run_id: session.run_id,
    revision: workspace.revision,
    parts_before: workspace.parts.length,
  };
  const state = await resolve(presets[session.preset], [
    ...workspace.history,
    event,
  ]);
  event.next_model = state.model.version;
  event.parts_after = state.parts.length;
  workspace = { ...state, run_id: session.run_id };
  session.actions.push({ link_id, decision, reason, timestamp });
  return event;
}

async function start() {
  let cached;
  try {
    cached = sessionStorage.getItem(key);
  } catch {
    storage = false;
  }
  if (cached) {
    try {
      const stored = JSON.parse(cached);
      if (
        !/^[a-f0-9-]{36}$/.test(stored.run_id) ||
        !Array.isArray(stored.actions)
      )
        throw Error("Invalid session");
      await fresh(stored.preset, stored.run_id);
      for (const a of stored.actions) await decide(a);
    } catch {
      await fresh(0);
      const notice = document.querySelector("#notice");
      notice.textContent =
        "The previous demo could not be restored. A new catalog is ready.";
      notice.hidden = false;
    }
  } else await fresh(0);
  save();
}

async function request(path, body) {
  if (!workspace) await start();
  if (path === "/workspace" && !body) return workspace;
  if (
    body?.run_id !== workspace.run_id ||
    body?.revision !== workspace.revision
  )
    throw Error("Refresh the catalog to see current scores.");
  if (path === "/scenario/seed") {
    await fresh(body.preset);
    save();
    return workspace;
  }
  if (!path.startsWith("/triage/")) throw Error("Unsupported demo action.");
  const event = await decide({
    link_id: path.slice(8),
    decision: body.decision,
    reason: body.reason,
    timestamp: new Date().toISOString(),
  });
  save();
  return event;
}

function resetForm() {
  const options = presets
    .map(
      ({ scenario: s }, i) =>
        `<option value="${i}" ${session.preset === i ? "selected" : ""}>${presetNames[i]} · ${s.products} products · ${Math.round(s.noise * 100)}% noise</option>`,
    )
    .join("");
  return `<p>Starting a demo clears this tab’s current reviews. Export the decision log first if you want to keep it.</p>
    <label>Sample catalog<select name="preset">${options}</select></label>
    <p>All five sources are synthetic. For a custom seed or product count, <a href="${source}#run-the-demo" target="_blank" rel="noopener">run the Python version</a>.</p>`;
}

function benchmarkView() {
  const b = data.benchmark,
    a = b.before,
    c = b.after;
  const pct = (v) => (100 * v).toFixed(2) + "%";
  const n = (v) => v.toLocaleString("en-US");
  const metric = (label, x, y, display = pct) =>
    `<tr><td>${label}</td><td>${display(x)}</td><td>${display(y)}</td></tr>`;
  const bar = (label, count, className) =>
    `<div class="result-row"><div class="split"><span>${label}</span><b>${n(count)}</b></div><div class="result-track"><div class="${className}" style="width:${(100 * count) / a.true_pairs}%"></div></div></div>`;
  return `<div class="results">
    <section class="card"><div class="result-heading"><div class="eyebrow">Held-out catalog</div>
    <h2>How many matches did the model recover?</h2>
    <p>Every product appears in five sources. That gives ${n(a.true_pairs)} true pairs across ${n(b.rows_per_catalog)} rows. The bars show how many true matches each step recovered.</p></div>
    <div class="result-bars">
    ${bar("All true pairs", a.true_pairs, "baseline")}
    ${bar("Selected for scoring", a.true_candidates, "blocked")}
    ${bar("Direct matches at 85% or higher", a.threshold_pairs.tp, "direct")}
    ${bar("Matches in final groups", a.group_pairs.tp, "grouped")}
    </div>
    <div class="result-note">Grouping recovered ${n(a.group_pairs.tp - a.threshold_pairs.tp)} more true pairs overall. The final groups still contained <strong>${n(a.group_pairs.fp)} false joins</strong> and missed <strong>${n(a.group_pairs.fn)} true pairs</strong>.</div>
    </section>
    <section class="card"><div class="result-heading"><div class="eyebrow">Feedback experiment</div>
    <h2>Did ${b.reviewed} reviews help?</h2>
    <p>We labeled uncertain pairs in a separate training catalog and measured both models on the same unseen records.</p></div>
    <table><thead><tr><th>Measure</th><th>Before</th><th>After</th></tr></thead><tbody>
    ${metric("Candidate reduction", a.reduction, c.reduction)}
    ${metric("Blocking recall", a.blocking_recall, c.blocking_recall)}
    ${metric("Group precision", a.group_pairs.precision, c.group_pairs.precision)}
    ${metric("Group recall", a.group_pairs.recall, c.group_pairs.recall)}
    ${metric("Group F1", a.group_pairs.f1, c.group_pairs.f1)}
    ${metric("Candidate Brier score", a.candidate_brier, c.candidate_brier, (x) => x.toFixed(6))}
    </tbody></table>
    <div class="result-note">Group F1 stayed the same. The Brier score rose slightly, indicating worse probability estimates on this sample. A single run cannot establish a general benefit.</div>
    </section></div>
    <div class="research"><a href="${source}/blob/main/docs/ADR-002-linkage.md" target="_blank" rel="noopener">Math &amp; evaluation</a><a href="${source}/blob/main/docs/ADR-001-catalog.md" target="_blank" rel="noopener">Architecture</a><a href="${source}/blob/main/docs/benchmark.json" target="_blank" rel="noopener">Benchmark JSON</a></div>`;
}

const nav = document.querySelector("nav");
nav.insertAdjacentHTML(
  "beforeend",
  '<button data-tab="bench">Benchmarks</button>',
);
document
  .querySelector("footer")
  .insertAdjacentHTML("afterbegin", '<span id="persistence"></span>');
document.querySelector(".tag").textContent = "Browser demo";
window.aegisDemo = Object.freeze({
  request,
  resetForm,
  benchmarkView,
  benchmark: data.benchmark,
});
