// The worked examples, in the order of DATA.examples (tools/similarity_example.py). The remarks were written from their lists.
const EX = [
  ["Payroll codes", "The best match by meaning, Salary Ranges by Job Title, comes 54th by shared words. The word list opens with safety codes and zoning."],
  ["Weeds", "The two herbicide datasets share none of the words that count with this description, so matching on words can't find them."],
  ["Bike counters", "Four of the five are the same either way. When descriptions use the same words, the methods agree."],
  ["Building permits", "Meaning brings in property information and assessments. Words bring in processing times and road construction."],
  ["Spray parks", "A weak result. Police stations rank above outdoor pools, most likely because both have the same short description, apart from the name."],
];
const $ = (i) => document.getElementById(i),
  esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";"),
  { dots: DOTS, check: CHECK, examples } = DATA;

const grid = (name, at) => {
  const good = CHECK.reduce((n, r) => n + r[at], 0),
    all = CHECK.reduce((n, r) => n + r[at + 1], 0),
    dot = (r, k) => `<i class="${k < r[at] ? "good" : k < r[at + 1] ? "" : "none"}"></i>`,
    column = (r) => `<span title="${esc(r[0])}: ${r[at]} of ${r[at + 1]}">${[4, 3, 2, 1, 0].map((k) => dot(r, k)).join("")}</span>`;
  return `<div class="g"><b><span>${name}</span><span>${good} of ${all} good</span></b><div class="dots" role="img" aria-label="${name}: ${good} of ${all} matches judged good">${CHECK.map(column).join("")}</div></div>`;
};
$("check").innerHTML = grid("By meaning", 1) + grid("By shared words", 3) + grid("By shared column names", 5);
$("pick").innerHTML = EX.map((e, i) => `<button id="ex${i}" data-i="${i}">${e[0]}</button>`).join("");

const xs = DOTS.map((d) => d[1]),
  ys = DOTS.map((d) => d[2]),
  x0 = Math.min(...xs),
  x1 = Math.max(...xs),
  y0 = Math.min(...ys),
  y1 = Math.max(...ys),
  W = 1000,
  H = ((W * (y1 - y0)) / (x1 - x0)) * 1.15,
  P = 24,
  at = (i) => [P + ((DOTS[i][1] - x0) / (x1 - x0)) * (W - 2 * P), P + ((DOTS[i][2] - y0) / (y1 - y0)) * (H - 2 * P)],
  circle = (i, r, style) => {
    const [x, y] = at(i);
    return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}" style="fill:var(--k${DOTS[i][3]});${style}"/>`;
  };
$("map").setAttribute("viewBox", `0 0 ${W} ${H}`);
const everyDot = DOTS.map((_, i) => circle(i, 5, "opacity:.4")).join("");

// Titles in `list`, bold when `other` doesn't have them.
const rows = (list, other) => {
  const both = new Set(other.map((r) => r[0]));
  return list.map(([i, score]) => `<li class="${both.has(i) ? "" : "only"}">${esc(DOTS[i][0])}<span>${score.toFixed(3)}</span></li>`).join("");
};
const show = (n) => {
  const e = examples[n],
    five = e.meaning.map((r) => r[0]),
    fifth = e.meaning[4][1],
    most = Math.max(...e.bars),
    big = Math.max(...e.vector.map(Math.abs)),
    percent = (score) => ((score - 0.3) / 0.7) * 100,
    [x, y] = at(e.at);
  $("pick")
    .querySelectorAll("button")
    .forEach((b, i) => b.setAttribute("aria-pressed", i === n));
  $("text").innerHTML =
    `<dt>Title</dt><dd>${esc(DOTS[e.at][0])}</dd><dt>Tags</dt><dd>${esc(e.tags.join(", "))}</dd>` +
    `<dt>Description</dt><dd><a href="https://data.edmonton.ca/d/${esc(e.id)}" target="_blank" rel="noopener">Read it on the City's page</a></dd><dt>In all</dt><dd>${e.words} words</dd>`;
  $("reason").textContent = EX[n][1];
  $("bars").innerHTML = e.vector
    .map((v, i) => `<rect x="${i}" width="1.05" height="44" style="fill:var(--k${v < 0 ? 1 : 0});opacity:${Math.min(1, (Math.abs(v) / big) * 1.8).toFixed(2)}"/>`)
    .join("");
  $("meaning").innerHTML = rows(e.meaning, e.shared);
  $("shared").innerHTML = rows(e.shared, e.meaning);
  $("hist").innerHTML =
    e.bars.map((b, i) => `<i class="${0.3 + 0.02 * (i + 1) > fifth ? "top" : ""}" style="height:${b ? Math.max(2, (b / most) * 100) : 0}%"></i>`).join("") +
    `<b style="left:${percent(e.middle)}%">middle ${e.middle.toFixed(2)}</b><b style="left:${percent(fifth)}%">top five</b>`;
  $("hist").setAttribute("aria-label", `Scores against the ${DOTS.length - 1} other datasets: the middle one is ${e.middle}, the top five start at ${fifth}`);
  $("map").innerHTML =
    everyDot +
    five
      .map((i) => {
        const [a, b] = at(i);
        return `<line x1="${x}" y1="${y}" x2="${a}" y2="${b}"/>`;
      })
      .join("") +
    five.map((i) => circle(i, 11, "stroke:var(--ink);stroke-width:2.5")).join("") +
    `<circle cx="${x}" cy="${y}" r="15" style="fill:var(--ink);stroke:var(--bg);stroke-width:3"/>`;
};
$("pick").onclick = (ev) => {
  const b = ev.target.closest("button");
  if (b) show(+b.dataset.i);
};
show(0);
