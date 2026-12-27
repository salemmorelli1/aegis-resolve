// The build injects only precomputed comparisons, rows and model constants.
// Run the same regularized categorical EM fit on every browser review.
const config = data.config;
const compareText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const sum = (values) => values.reduce((a, b) => a + b, 0);
const linkKey = (pair) => pair.join("-");

function scoreFields(grades, prior, m, u) {
  const prior_log_odds = Math.log(prior / (1 - prior));
  const terms = grades.map((grade, j) =>
    grade < 0 ? 0 : Math.log(m[j][grade] / u[j][grade]),
  );
  const total_log_odds = prior_log_odds + sum(terms);
  return {
    prior_log_odds,
    terms,
    total_log_odds,
    probability: 1 / (1 + Math.exp(-total_log_odds)),
  };
}

function fit(catalog, labels) {
  // Use the same ordering as the Python base-four compression. Missing is -1.
  const groups = new Map();
  const groupByPair = catalog.values.map((grades, index) => {
    const code = sum(grades.map((grade, i) => (grade + 1) * 4 ** i));
    if (!groups.has(code))
      groups.set(code, { code, grades, unknown: 0, positive: 0, count: 0 });
    const group = groups.get(code);
    const label = labels.get(linkKey(catalog.pairs[index]));
    group.count++;
    if (label === "CONFIRM") group.positive++;
    if (label === undefined) group.unknown++;
    return group;
  });
  const patterns = [...groups.values()].sort((a, b) => a.code - b.code);
  const s = config.strength;
  const anchored = (anchor) => anchor.map((row) => row.map((v) => v * s));
  const normalize = (counts) =>
    counts.map((row) => {
      const n = sum(row);
      return row.map((value) => value / n);
    });
  let prior = config.start,
    m = config.match,
    u = config.other,
    iterations = 0,
    converged = false;
  while (iterations < 500 && !converged) {
    iterations++;
    const yes = anchored(config.match),
      no = anchored(config.other);
    let expected = 0;
    for (const group of patterns) {
      const { probability } = scoreFields(group.grades, prior, m, u);
      const positive = group.positive + group.unknown * probability;
      expected += positive;
      group.grades.forEach((level, j) => {
        if (level < 0) return;
        yes[j][level] += positive;
        no[j][level] += group.count - positive;
      });
    }
    const next = (s * config.start + expected) / (s + catalog.pairs.length);
    const newM = normalize(yes),
      newU = normalize(no);
    let delta = Math.abs(next - prior);
    m.forEach((row, j) =>
      row.forEach((x, k) => {
        delta = Math.max(
          delta,
          Math.abs(x - newM[j][k]),
          Math.abs(u[j][k] - newU[j][k]),
        );
      }),
    );
    prior = next;
    m = newM;
    u = newU;
    converged = delta < 1e-7;
  }
  for (const group of patterns)
    group.score = scoreFields(group.grades, prior, m, u);
  return {
    prior,
    m,
    u,
    iterations,
    converged,
    scores: groupByPair.map((g) => g.score),
  };
}

async function fingerprint(text, length) {
  const bytes = new TextEncoder().encode(text);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(digest, (x) => x.toString(16).padStart(2, "0"))
    .join("")
    .slice(0, length);
}

async function part(rows, members) {
  const row_ids = [...members].sort();
  const family = rows[row_ids[0]].family;
  const codes = new Map();
  for (const id of row_ids) {
    const code = (rows[id].part_no || "")
      .toUpperCase()
      .replace(/[^A-Z0-9]/g, "");
    if (code) codes.set(code, 1 + (codes.get(code) || 0));
  }
  const canonical =
    [...codes.keys()].sort(
      (a, b) =>
        b.length - a.length || codes.get(b) - codes.get(a) || compareText(b, a),
    )[0] || "Unnumbered";
  return {
    part_id: "P-" + (await fingerprint(row_ids.join("/"), 14)),
    family,
    display_name: family + " · " + canonical,
    row_ids,
  };
}

async function resolve(catalog, history) {
  const { rows, pairs, scenario } = catalog;
  const labels = new Map(
    history.map((event) => [event.link_id, event.decision]),
  );
  const { prior, m, u, iterations, converged, scores } = fit(catalog, labels);
  const modelKey = [prior, ...m.flat(), ...u.flat()]
    .map((x) => x.toFixed(12))
    .join(",");
  const version = "web1-" + (await fingerprint(modelKey, 12));
  const model = {
    version,
    iterations,
    converged,
    prior,
    candidates: pairs.length,
  };
  const members = new Map(Object.keys(rows).map((id) => [id, [id]]));
  const keys = pairs.map(linkKey);

  function compatible([a, b]) {
    const left = members.get(a),
      right = members.get(b);
    if (left === right) return false;
    for (const x of left) {
      for (const y of right) {
        const key = x < y ? x + "-" + y : y + "-" + x;
        if (labels.get(key) === "REJECT") return false;
      }
    }
    const group = [...left, ...right].map((id) => rows[id]);
    const count = (field) =>
      new Set(group.map((r) => r[field]).filter((v) => v != null)).size;
    return (
      count("source") === group.length &&
      count("family") === 1 &&
      count("size_mm") <= 1 &&
      count("pack_qty") <= 1
    );
  }
  const confirmed = [],
    automatic = [];
  for (const [index, key] of keys.entries()) {
    if (labels.get(key) === "CONFIRM") confirmed.push(index);
    else if (!labels.has(key) && scores[index].probability >= config.auto)
      automatic.push(index);
  }
  automatic.sort(
    (a, b) => scores[b].probability - scores[a].probability || a - b,
  );
  const edges = [];
  for (const i of [...confirmed, ...automatic]) {
    const pair = pairs[i];
    const pinned = labels.has(keys[i]);
    if (members.get(pair[0]) === members.get(pair[1])) continue;
    if (!compatible(pair)) {
      if (pinned) throw Error("Review conflicts with an earlier decision.");
      continue;
    }
    const combined = [...members.get(pair[0]), ...members.get(pair[1])];
    for (const id of combined) members.set(id, combined);
    edges.push({
      pair,
      status: pinned ? "Confirmed" : "Automatic",
      probability: pinned ? 1 : scores[i].probability,
    });
  }
  const parts = await Promise.all(
    [...new Set(members.values())].map((group) => part(rows, group)),
  );
  parts.sort(
    (a, b) =>
      compareText(a.display_name, b.display_name) ||
      compareText(a.part_id, b.part_id),
  );
  const queue = [];
  for (const [i, pair] of pairs.entries()) {
    const { probability, prior_log_odds, total_log_odds, terms } = scores[i];
    if (
      labels.has(keys[i]) ||
      probability < config.review ||
      probability >= config.auto ||
      !compatible(pair)
    )
      continue;
    const evidence = config.fields.map((field, j) => ({
      field,
      comparison: config.levels[catalog.values[i][j]] || "Missing",
      log_odds: terms[j],
    }));
    queue.push({
      link_id: keys[i],
      pair,
      status: "Review",
      blocking_keys: catalog.keys[i],
      effective_probability: probability,
      score: {
        probability,
        prior_log_odds,
        total_log_odds,
        evidence,
        model_version: version,
      },
    });
  }
  queue.sort(
    (a, b) =>
      Math.abs(a.score.probability - 0.5) -
        Math.abs(b.score.probability - 0.5) ||
      compareText(a.link_id, b.link_id),
  );
  return {
    scenario,
    rows,
    edges,
    model,
    parts,
    queue,
    history,
    revision: history.length,
  };
}
