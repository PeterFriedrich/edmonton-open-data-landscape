// Loads the data, draws the map, searches, and builds the dataset panel. js/app.js wires it to the page.
const $ = (id) => document.getElementById(id);
const esc = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const num = (n) => (n == null ? "unknown" : n.toLocaleString("en-CA"));
// Canvas can't read light-dark(), so the colour is read from the page's own settings and the light or dark half is picked here.
// Not through a hidden helper element: in the owner's browser that gave the text colour every time, and the whole map turned white (2026-12-28).
const css = (v) => {
  if (v === "--font") return getComputedStyle(document.body).fontFamily;
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  let c = getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  while (c.startsWith("light-dark(")) {
    const s = c.slice(11, -1);
    let deep = 0,
      i = 0;
    for (; i < s.length; i++) {
      if (s[i] === "(") deep++;
      else if (s[i] === ")") deep--;
      else if (s[i] === "," && !deep) break;
    }
    c = (dark ? s.slice(i + 1) : s.slice(0, i)).trim();
  }
  return c;
};
// Said in the footer once the weekly update has been missing for more than 3 weeks.
const staleNote = (date, now = Date.now()) => {
  const days = Math.floor((now - Date.parse(date)) / 864e5);
  return days > 21 ? `This copy hasn’t been updated for ${Math.floor(days / 7)} weeks.` : "";
};
const kind = (u) => (u.category === "Surveys" ? 1 : u.category === "Census" ? 2 : 0);
const KINDS = ["Everything else", "Surveys", "Census"];

// "no-cache" checks for a newer copy on every load; the data files carry no version in their address (src/stamp_site.py).
const getJSON = async (path) => {
  const r = await fetch(path, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
};

// How a dataset answers a search: 0 by its title, 1 with a tag, 2 with a column name, or null.
// Words missing from the title must all be in one tag or one column, which `why` names.
// A word counts from its start, so "tree" finds "Trees" but "ree" doesn't.
// A plural also finds the singular as a whole word: "trees" finds "Tree Permit", but "parks" doesn't find "Parking".
const plain = (s) => s.toLowerCase().replaceAll("’", "'");
const hasWord = (text, x, whole) => {
  const t = plain(text),
    edge = (c) => !c || !/[\p{L}\p{N}]/u.test(c);
  for (let i = t.indexOf(x); i >= 0; i = t.indexOf(x, i + 1)) if (edge(t[i - 1]) && (!whole || edge(t[i + x.length]))) return true;
  return !whole && /^.{3,}[^s]s$/.test(x) && hasWord(text, x.slice(0, -1), true);
};
function match(u, q, columns) {
  const missing = plain(q)
    .split(/\s+/)
    .filter((x) => x && !hasWord(u.title, x));
  if (!missing.length) return { rank: 0, why: "" };
  const all = (text) => missing.every((x) => hasWord(text, x));
  const tag = u.tags?.find(all);
  if (tag) return { rank: 1, why: "Tag: " + tag };
  const column = columns?.[u.key]?.find(all);
  return column ? { rank: 2, why: "Column: " + column } : null;
}

const phone = matchMedia("(max-width:800px)");
// Phone only: a dataset's title and City button slide up in a card just tall enough for them, and the map stays in view.
// Swipe up (or tap the handle) for the rest, swipe down to shrink or close.
function makeSheet(el, onClose) {
  let grab = null,
    dragged = false,
    short = 0; // the short card's height; offsetHeight lags behind it while the card grows or shrinks
  const fit = () => {
    if (!el.classList.contains("sheet") || el.matches(".full, .drag")) return;
    short = Math.ceil(el.querySelector(".go").getBoundingClientRect().bottom - el.getBoundingClientRect().top + 10);
    document.body.style.setProperty("--card", short + "px");
  };
  addEventListener("resize", fit);
  document.fonts.addEventListener("loadingdone", fit); // the title can take a line more or less in the real font
  const full = (on) => {
    el.classList.toggle("full", on);
    const b = el.querySelector(".handle");
    b.setAttribute("aria-expanded", on);
    b.textContent = on ? "Show less" : "Drag up for more";
    if (!on) el.querySelector(".body").scrollTop = 0;
    fit();
  };
  const close = () => {
    if (!el.classList.contains("sheet")) return;
    el.classList.remove("sheet", "full", "drag");
    el.style.height = "";
    el.innerHTML = "";
    el.hidden = true;
    document.body.classList.remove("sheeted");
  };
  const open = (html) => {
    el.innerHTML = `<div class="grip"><button class="handle"></button><button class="shut">Close</button></div><div class="body">${html}</div>`;
    el.classList.add("sheet");
    el.hidden = false;
    document.body.classList.add("sheeted");
    full(false);
    el.querySelector(".handle").onclick = () => full(!el.classList.contains("full"));
    el.querySelector(".shut").onclick = onClose;
  };
  el.addEventListener("pointerdown", (e) => {
    dragged = false;
    if (!el.classList.contains("sheet") || !e.isPrimary) return;
    if (el.classList.contains("full") && !e.target.closest(".grip")) return;
    grab = { y: e.clientY, h: el.offsetHeight };
  });
  el.addEventListener("pointermove", (e) => {
    if (!grab || !e.isPrimary) return;
    const d = grab.y - e.clientY;
    if (!dragged) {
      if (Math.abs(d) < 8) return;
      dragged = true;
      el.setPointerCapture(e.pointerId);
      el.classList.add("drag");
    }
    el.style.height = Math.max(40, Math.min(innerHeight * 0.9, grab.h + d)) + "px";
  });
  const drop = (e) => {
    if (!grab) return;
    const d = grab.y - e.clientY,
      was = el.classList.contains("full");
    grab = null;
    if (!dragged) return;
    setTimeout(() => {
      dragged = false;
    }, 60);
    el.classList.remove("drag");
    el.style.height = "";
    if (e.type === "pointercancel") return;
    if (d > 30) full(true);
    else if (d < -30) {
      if (was && -d < innerHeight * 0.6) full(false);
      else onClose();
    }
  };
  el.addEventListener("pointerup", drop);
  el.addEventListener("pointercancel", drop);
  el.addEventListener(
    "click",
    (e) => {
      if (dragged) {
        e.stopPropagation();
        e.preventDefault();
        dragged = false;
      }
    },
    true,
  );
  el.addEventListener("focusin", (e) => {
    if (el.classList.contains("sheet") && e.target.closest(".body") && e.target.matches(":focus-visible")) full(true);
  });
  return { open, close, height: () => short };
}

async function landscape({ canvas, tip, onSelect, onFail, extra, over, onOpen }) {
  const [{ units, families, ...meta }, names] = await Promise.all(["map.json", "names.json"].map(getJSON));
  const byKey = new Map(units.map((u) => [u.key, u])),
    shards = new Map();
  const days = (d) => Math.round((Date.parse(meta.date) - Date.parse(d)) / 864e5);
  const isNew = (u) => u.first_listed != null && u.first_listed > meta.downloads_from;
  // In all but the first, the sixth value means "not known": a hollow dot, so it can't pass for a dot that is filtered out.
  const MODES = {
    kind: { names: KINDS, vars: ["--k0", "--k1", "--k2"], of: kind },
    downloads: {
      names: ["under 25", "25–49", "50–99", "100–249", "250 or more", "too new or unknown"],
      vars: ["--b0", "--b1", "--b2", "--b3", "--b4", "--map"],
      of: (u) => (u.downloads == null || isNew(u) ? 5 : [25, 50, 100, 250].filter((b) => u.downloads >= b).length),
    },
    refreshed: {
      names: ["over 3 years ago", "1–3 years", "within a year", "within a month", "within a week", "unknown"],
      vars: ["--b0", "--b1", "--b2", "--b3", "--b4", "--map"],
      of: (u) => (u.refreshed == null ? 5 : [1095, 365, 31, 7].filter((d) => days(u.refreshed) <= d).length),
    },
    // A series counts its largest member. An empty dataset has 0 rows, which is a count.
    rows: {
      names: ["under 100", "100–999", "1,000–9,999", "10,000–99,999", "100,000 or more", "unknown"],
      vars: ["--b0", "--b1", "--b2", "--b3", "--b4", "--map"],
      of: (u) => (u.rows == null ? 5 : [100, 1e3, 1e4, 1e5].filter((b) => u.rows >= b).length),
    },
  };
  const ext = (k) => [Math.min(...units.map((u) => u[k])), Math.max(...units.map((u) => u[k]))];
  const [x0, x1] = ext("x"),
    [y0, y1] = ext("y"),
    ctx = canvas.getContext("2d");
  let W = 1,
    H = 1,
    z = 1,
    ox = 0,
    oy = 0,
    mode = "kind",
    test = null,
    selected = null,
    rel = [],
    hover = null,
    look = null, // on a phone, the dot whose name a tap is showing
    cover = 0; // cover: height of the map hidden behind the phone sheet

  // --- Families: datasets that are versions or parts of one thing, drawn as one ringed dot until opened (docs/PLAN_family_dots.md).
  const famOf = new Map();
  for (const f of families) {
    f.us = f.dots.map((k) => byKey.get(k)); // the first one's place on the map is the family's
    for (const u of f.us) famOf.set(u, f);
  }
  let openFam = null, // the family of the chosen dataset
    openedAt = 0,
    pickedAt = 0,
    left = null; // the family member you went on from, to go back to
  const closed = (u) => {
    const f = famOf.get(u);
    return f && f !== openFam ? f : null;
  };
  const rep = (u) => closed(u)?.us[0] ?? u;
  const on = (u) => !test || (closed(u)?.us ?? [u]).some(test);
  // The dataset a click on a dot opens: for a closed family, its first member that the filter lets through.
  const opens = (u) => (test && closed(u)?.us.find(test)) || u;
  // A closed family has the colour of its largest member, or for the type of its first. With a filter on, only members that pass count.
  const band = (u) => {
    const of = MODES[mode].of,
      f = closed(u);
    if (!f) return of(u);
    const pass = test ? f.us.filter(test) : f.us,
      bands = (pass.length ? pass : f.us).map(of);
    if (mode === "kind") return bands[0];
    const known = bands.filter((b) => b !== 5);
    return known.length ? Math.max(...known) : 5;
  };

  // The layout is about twice as tall as wide. On a wide box it is turned on its side:
  // turning keeps distances, stretching would not.
  function base(u) {
    const wide = innerWidth > 800,
      a = (u.x - x0) / (x1 - x0),
      b = (u.y - y0) / (y1 - y0),
      G = wide ? H - 84 : H, // 84: the key below the map
      turned = wide || W > G,
      pad = 22;
    const long = (turned ? W : G) - 2 * pad,
      short = (turned ? G : W) - 2 * pad,
      ratio = (y1 - y0) / (x1 - x0);
    const l = Math.min(long, short * ratio * 1.25),
      s = Math.min(short, (l / ratio) * 1.25);
    return turned ? [(W - l) / 2 + b * l, (G - s) / 2 + a * s] : [(W - s) / 2 + a * s, (G - l) / 2 + (1 - b) * l];
  }
  const flat = (u) => {
    const [x, y] = base(u);
    return [x * z + ox, y * z + oy];
  };
  // An open family's dots are nudged apart where they would overlap: `spots` says where each ends up. They move there from the family's dot.
  const spots = new Map();
  let grown = 1;
  // A phone has no hover, so a tap is the only look at a dot. While a dataset is open there, only its family and the dots its lines lead to take taps.
  const locked = () => phone.matches && !!selected;
  // The dots that keep the others at a distance: the open family, or on a phone the chosen dataset alone.
  const held = () => (openFam ? [...spots.keys()] : locked() ? [selected] : []);
  // The dots the thin lines lead to make room too, from their own places: under the family, or in a pile, they couldn't be clicked.
  const aside = new Map();
  let relAt = 0, // when they were known
    parted = 1;
  const px = (u) => {
    const to = spots.get(u) ?? aside.get(u),
      done = spots.has(u) ? grown : parted;
    if (!to || done === 1) return to ?? flat(u);
    const [x, y] = flat(spots.has(u) ? openFam.us[0] : u),
      e = 1 - (1 - done) ** 3;
    return [x + (to[0] - x) * e, y + (to[1] - y) * e];
  };
  // Each linked dot, the most similar first, takes the free place nearest its own. It keeps further from the family: a click between the two stays in it.
  function part(gap) {
    aside.clear();
    const still = held().map((u) => spots.get(u) ?? flat(u)); // where they end up
    if (!still.length) return;
    const seen = (x, y, by) => x >= by && x <= W - by && y >= by && y <= H - cover - by, // in view: not past the edge, nor under the phone's sheet
      free = (x, y) =>
        still.every((p) => Math.hypot(p[0] - x, p[1] - y) >= gap + 8) && [...aside.values()].every((p) => Math.hypot(p[0] - x, p[1] - y) >= gap);
    for (const u of relDots()) {
      const [x, y] = flat(u),
        stay = z === 1 || seen(x, y, 0); // a dot in view isn't moved out of it, and with the whole map in view none is left under the sheet
      let to = [x, y];
      search: for (let far = 0; far < 200; far += 3)
        for (let a = 0; a < (far ? 24 : 1); a++) {
          const at = [x + far * Math.cos((a * Math.PI) / 12), y + far * Math.sin((a * Math.PI) / 12)];
          if ((far && `${inside(at)}` !== `${at}`) || (stay && !seen(...at, far || z === 1 ? 12 : 0)) || !free(...at)) continue;
          to = at;
          break search;
        }
      aside.set(u, to);
    }
  }
  // The map's edge, or with the whole map in view the sheet's.
  const inside = ([x, y]) => [Math.min(ox + W * z - 12, Math.max(ox + 12, x)), Math.min(z === 1 ? H - cover - 12 : oy + H * z - 12, Math.max(oy + 12, y))];
  function spread(gap) {
    spots.clear();
    if (!openFam) return;
    const us = openFam.us,
      to = us.map((u, i) => (i && z === 1 ? inside(flat(u)) : flat(u)));
    for (let turn = 0, moving = true; moving && turn < 80; turn++) {
      moving = false;
      for (let i = 0; i < us.length; i++)
        for (let j = i + 1; j < us.length; j++) {
          let dx = to[j][0] - to[i][0],
            dy = to[j][1] - to[i][1],
            d = Math.hypot(dx, dy);
          if (d >= gap) continue;
          moving = true;
          if (d < 0.5) [dx, dy, d] = [Math.cos(j * 2.4), Math.sin(j * 2.4), 1]; // on one spot: each leaves in its own direction
          // The first dot is where the family was clicked. It stays put, so a second click in the same place closes the family.
          const push = (gap - d) / d + 0.001,
            a = i ? push / 2 : 0,
            b = push - a;
          to[i] = inside([to[i][0] - dx * a, to[i][1] - dy * a]);
          to[j] = inside([to[j][0] + dx * b, to[j][1] + dy * b]);
        }
    }
    us.forEach((u, i) => spots.set(u, to[i]));
  }
  const clamp = () => {
    ox = Math.min(0, Math.max(W - W * z, ox));
    oy = Math.min(0, Math.max(H - cover - H * z, oy));
  };
  function zoom(f, cx = W / 2, cy = H / 2) {
    const n = Math.min(12, Math.max(1, z * f));
    ox = cx - ((cx - ox) * n) / z;
    oy = cy - ((cy - oy) * n) / z;
    z = n;
    clamp();
    draw();
  }

  let frame = 0;
  function draw() {
    const r = canvas.getBoundingClientRect(),
      d = devicePixelRatio || 1;
    if (!r.width) return;
    if (W !== r.width || H !== r.height) {
      W = r.width;
      H = r.height;
      clamp();
    }
    canvas.style.touchAction = z > 1 || !phone.matches ? "none" : "pan-y"; // unzoomed on a phone, a swipe scrolls the page
    canvas.width = W * d;
    canvas.height = H * d;
    ctx.setTransform(d, 0, 0, d, 0, 0);
    const M = MODES[mode],
      fills = M.vars.map(css),
      dim = css("--dim"),
      surf = css("--map"),
      ink = css("--ink"),
      size = 3.4 + Math.min(4, (z - 1) * 0.8);
    spread(size + (phone.matches ? 22 : 17));
    part(size + (phone.matches ? 22 : 17));
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    grown = openFam && !still ? Math.min(1, (performance.now() - openedAt) / 350) : 1;
    parted = aside.size && !still ? Math.min(1, (performance.now() - relAt) / 350) : 1;
    cancelAnimationFrame(frame);
    if (grown < 1 || parted < 1) frame = requestAnimationFrame(draw);
    const dot = (u, rad, fill) => {
      const [x, y] = px(u);
      ctx.beginPath();
      ctx.arc(x, y, rad, 0, 7);
      ctx.fillStyle = fill;
      ctx.fill();
    };
    const coloured = (u, rad) => {
      const b = band(u);
      if (closed(u)) {
        dot(u, rad + 4.4, surf);
        ctx.beginPath();
        ctx.arc(...px(u), rad + 3.2, 0, 7);
        ctx.strokeStyle = b === 5 ? css("--muted") : fills[b];
        ctx.lineWidth = 1.8;
        ctx.stroke();
      }
      dot(u, rad, fills[b]);
      if (b !== 5) return;
      ctx.strokeStyle = css("--muted");
      ctx.lineWidth = 1.5;
      ctx.stroke();
    };
    const drawn = units.filter((u) => rep(u) === u && !spots.has(u));
    if (openFam || locked()) ctx.globalAlpha = 0.35; // the rest steps back
    for (const u of drawn) if (!on(u)) dot(u, size * 0.7, dim);
    // Families go on top, so a neighbour never hides a ring.
    for (const u of drawn.filter(on).sort((a, b) => !!closed(a) - !!closed(b) || (band(a) % 5) - (band(b) % 5))) coloured(u, size);
    ctx.globalAlpha = 1;
    if (selected) {
      const [sx, sy] = px(selected);
      for (const u of relDots()) {
        const [x, y] = px(u);
        ctx.strokeStyle = ink;
        ctx.lineWidth = u === look ? 2.6 : 1.2;
        ctx.globalAlpha = u === look ? 1 : 0.6;
        ctx.beginPath();
        ctx.moveTo(sx, sy);
        ctx.lineTo(x, y);
        ctx.stroke();
        ctx.globalAlpha = 1;
        ctx.lineWidth = 1.2;
        if (closed(u)) {
          coloured(u, size + 1);
          continue;
        }
        dot(u, size + 1.5, fills[M.of(u)]);
        ctx.strokeStyle = ink;
        ctx.stroke();
      }
      ctx.strokeStyle = css("--fam");
      ctx.lineWidth = 3;
      for (const u of spots.keys()) {
        ctx.beginPath();
        ctx.moveTo(sx, sy);
        ctx.lineTo(...px(u));
        ctx.stroke();
      }
      ctx.lineWidth = 2.5;
      for (const u of spots.keys()) {
        dot(u, size + 2.5, on(u) ? fills[M.of(u)] : dim);
        ctx.stroke();
      }
      dot(selected, 8, css("--mark"));
      ctx.strokeStyle = surf;
      ctx.lineWidth = 2;
      ctx.stroke();
    }
    over({ ctx, px, size, z, rep, closed });
    const ring = look ?? hover;
    if (ring) {
      const [x, y] = px(ring);
      ctx.beginPath();
      ctx.arc(x, y, size + (closed(ring) ? 6.5 : spots.has(ring) ? 5 : 3) + (look ? 2 : 0), 0, 7);
      ctx.strokeStyle = ink;
      ctx.lineWidth = look ? 2.5 : 1.5;
      ctx.stroke();
    }
    if (look) nameIt();
    // Category names give way to the chosen dataset and its matches.
    const taken = selected
      ? [selected, ...relDots(), ...spots.keys()].map((u) => {
          const [x, y] = px(u);
          return [x - 9, y - 9, x + 9, y + 9];
        })
      : [];
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    // names.json lists the City's categories first, so a topic never pushes one out; topics wait until the reader zooms in.
    for (const l of names) {
      const topic = l.kind === "topic";
      if (topic && z < 2) continue;
      const [x, y] = px(l),
        f = topic ? 14 : l.n > 80 ? 19 : 13;
      ctx.font = `${topic ? "italic " : ""}600 ${f}px ${css("--font")}`;
      const w = ctx.measureText(l.name).width / 2 + 6,
        X = Math.min(W - w, Math.max(w, x)),
        box = [X - w, y - f * 0.8, X + w, y + f * 0.8];
      if (
        y < 8 ||
        y > H - 8 ||
        x < 0 ||
        x > W ||
        taken.some((t) => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1])
      )
        continue;
      taken.push(box);
      ctx.globalAlpha = test || openFam || locked() ? 0.45 : 1;
      ctx.strokeStyle = surf;
      ctx.lineWidth = 5;
      ctx.strokeText(l.name, X, y);
      ctx.fillStyle = topic ? css("--topic") : ink;
      ctx.fillText(l.name, X, y);
      ctx.globalAlpha = 1;
    }
  }

  const name = (u) => {
    const more = closed(u) && closed(u).us.length - 1;
    return opens(u).title + (more ? `, and ${more} more ${more === 1 ? closed(u).kind.slice(0, -1) : closed(u).kind}` : "");
  };
  // The name of the dot you tapped goes beside it, where it hides the fewest dots you could tap next.
  function nameIt() {
    const [x, y] = px(look),
      r = canvas.getBoundingClientRect(),
      top = Math.max(0, -r.top) + 4,
      low = Math.min(H, innerHeight - sheet.height() - r.top) - 4,
      rest = [...held(), ...relDots()].filter((u) => u !== look).map(px),
      tools = canvas.parentNode.querySelector(".zoom");
    tip.textContent = name(look);
    tip.append(Object.assign(document.createElement("small"), { textContent: "Tap again to open" }));
    tip.hidden = x < 0 || x > W || y < 0 || y > H;
    const w = tip.offsetWidth,
      h = tip.offsetHeight;
    let best = [4, top],
      least = Infinity;
    for (let t = top; t <= low - h; t += 8)
      for (let l = 4; l <= W - w - 4; l += 8) {
        const off = ([a, b]) => Math.hypot(Math.max(l - a, 0, a - l - w), Math.max(t - b, 0, b - t - h)),
          far = off([x, y]);
        if (far < 14) continue;
        const cost =
          far / 40 + // it moves up to 40 px further off to uncover one more
          rest.filter((p) => off(p) < 9).length +
          (l + w > tools.offsetLeft && t < tools.offsetTop + tools.offsetHeight ? 3 : 0) +
          Math.hypot(l + w / 2 - x, t + h / 2 - y) / 1e4; // of equal places, the one most in line with it
        if (cost < least) [best, least] = [[l, t], cost];
      }
    tip.style.left = best[0] + "px";
    tip.style.top = best[1] + "px";
  }
  function lookAt(u) {
    look = u;
    tip.hidden = !u;
    tip.classList.toggle("tap", !!u);
  }
  const at = (ev) => {
    const r = canvas.getBoundingClientRect();
    return [ev.clientX - r.left, ev.clientY - r.top];
  };
  // The dots the thin lines lead to. Two similar datasets of one closed family share a dot.
  const relDots = () => new Set(rel.map((k) => byKey.get(k)).filter(Boolean).map(rep));
  const closest = (us, mx, my, within) => {
    let best = null;
    for (const u of us) {
      const [x, y] = px(u),
        d = Math.hypot(x - mx, y - my);
      if (d < within) [best, within] = [u, d];
    }
    return best;
  };
  // The dots that close what is open: the chosen one, and a family's first, where it was clicked, when the filter leaves it out.
  // Where a tap shows a dot's name, only the chosen one does.
  const shuts = (u) => (locked() && (!hovers || !openFam) ? u === selected : !!openFam && (u === selected || (u === openFam.us[0] && !!test && !test(u))));
  // An open family's dots take any click within 22 px, unless it is right on a dot that a line leads to.
  // Up to 45 px is a near miss and does nothing.
  const missed = (mx, my) => !!closest(held(), mx, my, 45);
  const others = (mx, my, which) => closest(units.filter((u) => rep(u) === u && !spots.has(u) && which(u)), mx, my, 20);
  function nearest(mx, my) {
    // While the linked dots are still moving they pass under the pointer, so they don't count yet.
    const near = closest([...held(), ...(parted < 1 ? [] : aside.keys())], mx, my, 22);
    if (locked() && !openFam) return near;
    if (spots.has(near) || (near && closest([near], mx, my, 13))) return near;
    if (missed(mx, my)) return closest(spots.keys(), mx, my, 22);
    return locked() ? near : others(mx, my, on);
  }
  const down = new Map();
  let moved = 0,
    pinch = 0,
    hovers = false; // a mouse, or a pen seen moving over the map without touching it
  for (const t of ["touchstart", "touchmove"])
    canvas.addEventListener(
      t,
      (ev) => {
        if (ev.touches.length > 1 && ev.cancelable) ev.preventDefault();
      },
      { passive: false },
    );
  canvas.addEventListener("pointerdown", (ev) => {
    down.set(ev.pointerId, at(ev));
    if (ev.pointerType !== "pen") hovers = ev.pointerType === "mouse";
    if (down.size === 1) moved = 0;
  });
  addEventListener("pointerup", (ev) => {
    down.delete(ev.pointerId);
    pinch = 0;
  });
  addEventListener("pointercancel", (ev) => {
    down.delete(ev.pointerId);
    pinch = 0;
  });
  canvas.addEventListener("pointermove", (ev) => {
    const [mx, my] = at(ev),
      was = down.get(ev.pointerId);
    if (was) {
      down.set(ev.pointerId, [mx, my]);
      if (down.size === 2) {
        const [a, b] = [...down.values()],
          d = Math.hypot(a[0] - b[0], a[1] - b[1]);
        if (pinch) zoom(d / pinch, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
        pinch = d;
        moved = 99;
        return;
      }
      moved += Math.hypot(mx - was[0], my - was[1]);
      if (z > 1) {
        ox += mx - was[0];
        oy += my - was[1];
        clamp();
        draw();
      }
      return;
    }
    hovers = true;
    const u = nearest(mx, my);
    if (look) lookAt(null), draw();
    if (u !== hover) {
      hover = u;
      draw();
    }
    canvas.style.cursor = u ? "pointer" : z > 1 ? "grab" : "default";
    tip.hidden = !u;
    if (!u) return;
    tip.textContent = name(u) + (!closed(u) && shuts(u) ? " (click again to close)" : "");
    tip.style.left = Math.max(4, Math.min(mx + 14, W - 250)) + "px";
    tip.style.top = Math.min(my + 14, H - 50) + "px";
  });
  canvas.addEventListener("pointerleave", () => {
    hover = null;
    tip.hidden = true;
    draw();
  });
  canvas.addEventListener("click", (ev) => {
    // Just after a dataset opens, the dots and the map may still be moving: a click then is the second half of a double-click.
    if (moved > 6 || (selected && performance.now() - pickedAt < 500)) return;
    const u = nearest(...at(ev)),
      shut = () => ($("back") && !$("panel").hidden ? $("back").click() : select(null));
    // It closes by a click on empty map, or a direct hit on a dot that closes it.
    // On a phone a tap by a dot that takes none, greyed out by a filter or not, does nothing: it isn't empty map.
    if (u && shuts(u)) {
      if (closest([u], ...at(ev), 13)) shut();
    } else if (u && locked() && !hovers && u !== look) {
      lookAt(u); // with no hover, the first tap shows a dot's name and the second opens it
      draw();
    } else if (u) select(opens(u));
    else if ((openFam || locked()) && !missed(...at(ev)) && !(locked() && others(...at(ev), () => true))) {
      if (!look || tip.hidden) return shut(); // hidden: its dot is out of view
      lookAt(null);
      draw();
    }
  });
  tip.addEventListener("click", () => look && select(opens(look)));
  canvas.addEventListener(
    "wheel",
    (ev) => {
      ev.preventDefault();
      zoom(Math.exp(-ev.deltaY * 0.0016), ...at(ev));
    },
    { passive: false },
  );

  const sheet = makeSheet($("panel"), () => select(null));
  // Bring the chosen dot into the part of the map that is not covered. On a phone the page slides, no further than that takes.
  function reveal() {
    const pad = 24,
      free = innerHeight - (phone.matches ? sheet.height() : 0),
      r = canvas.getBoundingClientRect(),
      place = () => spots.get(selected) ?? flat(selected), // where it ends up, not where it is while a family opens
      y = r.top + place()[1];
    cover = 0;
    if (phone.matches) {
      const by = Math.max(0, Math.min(r.top, r.bottom - free, Math.ceil(y - free + pad)));
      if (by) scrollBy({ top: by, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
      cover = Math.max(0, r.bottom - by - free);
    }
    const [sx, sy] = place(),
      low = H - cover;
    if (sx < pad || sx > W - pad) ox += W / 2 - sx;
    if (sy < pad || sy > low - pad) oy += low / 2 - sy;
    clamp();
    draw();
  }
  phone.addEventListener("change", () => {
    sheet.close();
    cover = 0;
    clamp();
    if (selected) select(selected);
    else draw();
  });
  $("q").addEventListener("focus", () => {
    if (phone.matches && selected) select(null);
  });

  async function select(u) {
    const f = famOf.get(u) ?? null;
    if (!u || (f && f === famOf.get(left))) left = null;
    else if (openFam && openFam !== f) left = selected;
    if (look) lookAt(null);
    selected = u;
    pickedAt = performance.now();
    if (f !== openFam) {
      openFam = f;
      openedAt = pickedAt;
      hover = null; // its dot may be gone
      tip.hidden = true;
    }
    rel = [];
    if (!u) {
      sheet.close();
      cover = 0;
      clamp();
    }
    draw();
    onOpen(u);
    if (!u) return;
    const h = u.key[0];
    try {
      if (!shards.has(h)) shards.set(h, await getJSON(`panels/${h}.json`));
    } catch (e) {
      console.error(e);
      if (selected !== u) return;
      select(null);
      return onFail();
    }
    if (selected !== u) return;
    const p = shards.get(h)[u.key];
    rel = p.neighbours.map((n) => n.key);
    relAt = performance.now();
    if (phone.matches) {
      $("list").hidden = false;
      tip.hidden = true;
      sheet.open(panel(u, p));
    } else onSelect(u, p);
    reveal();
  }
  const link = (k) => {
    const u = byKey.get(k);
    return `<li><button data-key="${esc(k)}">${esc(u.title)}</button></li>`;
  };
  const block = (html) => `<section class="block">${html}</section>`;
  const famLine = (u) => {
    const f = famOf.get(u);
    return f ? `<p class="famline">One of ${f.us.length} ${f.kind} of ${f.kind === "parts" ? "one set" : "this data"}</p>` : "";
  };
  const backTo = () => {
    const f = famOf.get(left);
    return f ? `<button class="backto" data-key="${esc(left.key)}">Back to the ${f.us.length} ${f.kind} of ${esc(f.us[0].title)}</button>` : "";
  };
  const famList = (u) => {
    const f = famOf.get(u);
    if (!f) return "";
    const row = (x) =>
      `<li><button data-key="${esc(x.key)}"${x === u ? ' aria-current="true"' : ""}>${esc(x.title)}<small>${x === u ? "Open now. " : ""}${x.n_members > 1 ? `Series of ${num(x.n_members)}. ` : ""}Refreshed ${esc(x.refreshed ?? "unknown")}, downloads: ${num(x.downloads)}</small></button></li>`;
    return block(`<h3>${f.kind === "parts" ? `The ${f.us.length} parts of this set` : `${f.us.length} versions of this data`}</h3>
      <p class="hint">${f.kind === "parts" ? "You probably want all of them." : "One is usually enough. Pick the years and areas you need."} The thick lines on the map lead to them.</p>
      <ol class="rel fam">${f.us.map(row).join("")}</ol>`);
  };
  const list = (rows) => `<ol class="rel">${rows.map((n) => link(n.key)).join("")}</ol>`;
  const fact = (name, value) => `<dt>${name}</dt><dd>${esc(value)}</dd>`;
  const moreBtn = (id, n) => `<button class="more" data-more="${n}" aria-expanded="false" aria-controls="${id}">+${n} more</button>`;
  // About two lines of tags; the rest wait behind a button, unless only one would.
  const tagList = (tags) => {
    let n = 1;
    while (n < tags.length && tags.slice(0, n + 1).join(", ").length <= 60) n++;
    if (tags.length - n < 2) return fact("Tags", tags.join(", "));
    return `<dt>Tags</dt><dd>${esc(tags.slice(0, n).join(", "))}<span id="moretags" hidden>, ${esc(tags.slice(n).join(", "))}</span> ${moreBtn("moretags", tags.length - n)}</dd>`;
  };
  // The portal's own maps and charts of the data. Five show; the rest wait behind a button, unless only one would.
  const views = (vs) => {
    if (!vs.length) return "";
    const maps = vs.filter((v) => v.kind === "map").length,
      count = [[maps, "map"], [vs.length - maps, "chart"]].filter(([n]) => n).map(([n, kind]) => `${num(n)} ${kind}${n === 1 ? "" : "s"}`),
      cut = vs.length > 6 ? 5 : vs.length,
      rows = (part) => part.map((v) => `<li><a href="https://data.edmonton.ca/d/${encodeURIComponent(v.id)}" target="_blank" rel="noopener">${esc(v.title)}</a>${count.length > 1 ? ` <small>${v.kind}</small>` : ""}</li>`).join("");
    return block(`<h3>The City has ${count.join(" and ")} of this</h3>
      <ul class="views">${rows(vs.slice(0, cut))}</ul>${cut < vs.length ? `<ul class="views" id="moreviews" hidden>${rows(vs.slice(cut))}</ul>${moreBtn("moreviews", vs.length - cut)}` : ""}`);
  };
  // Same subject, collected by someone else (data/families/counterparts.csv).
  const counterpart = (c) =>
    block(`<h3>Also counted by ${c.source === "City of Edmonton" ? "the " : ""}${esc(c.source)}</h3>
      ${c.look_for ? `<p class="hint">In that dataset, look for: ${esc(c.look_for)}</p>` : ""}${list([c])}`);
  // A series gives its smallest and largest member, since the columns listed are those of all of them together.
  const size = (u, p) => {
    if (!p.rows) return "";
    const { low, high, uncounted } = p.rows,
      count = `${low === high ? "" : `${num(low)} to `}${num(high)} ${high === 1 ? "row" : "rows"}`,
      n = p.columns.length;
    if (u.n_members > 1) return fact("Size", `${count} each${uncounted ? ` (${num(uncounted)} of the ${num(u.n_members)} not counted)` : ""}`);
    return fact("Size", count + (n ? `, ${num(n)} ${n === 1 ? "column" : "columns"}` : ""));
  };
  const panel = (u, p) =>
    block(`${backTo()}<h2 class="title">${esc(u.title)}</h2>${famLine(u)}
      <p><a class="go" href="https://data.edmonton.ca/d/${encodeURIComponent(asked(u))}" target="_blank" rel="noopener">Open on data.edmonton.ca</a></p>${extra(u)}
      <dl>${fact("Category", u.category || "none")}${u.source ? fact("Source", u.source) : ""}${u.n_members > 1 ? fact("Series", `${num(u.n_members)} datasets shown as one${asked(u) === u.id ? "" : ". You followed a link to one of them, and the buttons above lead to it"}`) : ""}
      ${fact("Last refreshed", u.refreshed ?? "unknown")}
      ${fact("Downloads", num(u.downloads) + (u.downloads == null ? "" : ` since ${isNew(u) ? u.first_listed : meta.downloads_from}${u.n_members > 1 ? ` (highest of the ${num(u.n_members)})` : ""}`))}
      ${size(u, p)}
      ${u.geo ? fact("Has locations", u.geo.join(", ").replace(/, (?=\w+$)/, " and ")) : ""}
      ${u.tags ? tagList(u.tags) : ""}</dl>`) +
    famList(u) +
    views(p.views) +
    p.counterparts.map(counterpart).join("") +
    block(`<h3>Most similar datasets</h3>
      <p class="hint">The lines on the map lead to these. Some are far away: <a href="how.html#exceptions">flat maps like this have exceptions</a>.</p>${
        u.programme === "Edmonton Insight Community"
          ? `<p class="hint" id="surveylist">For these surveys the list <a href="similarity.html#surveys">is made another way</a> and leaves out other surveys. Where the City has little on the subject, the matches are loose.</p>`
          : ""
      }${list(p.neighbours)}`) +
    (p.columns.length
      ? block(`<details><summary>${num(p.columns.length)} ${p.columns.length === 1 ? "column" : "columns"}</summary>
          <ul class="columns">${p.columns.map((c) => `<li>${esc(c)}</li>`).join("")}</ul></details>`)
      : "") +
    (p.n_siblings
      ? block(
          `<details><summary>${num(p.n_siblings)} more from the same programme</summary>${p.n_siblings > p.siblings.length ? `<p class="hint">The ${num(p.siblings.length)} most similar are listed.</p>` : ""}${list(p.siblings)}</details>`,
        )
      : "");
  // Column names load when someone first searches. Until then, or if they fail, titles and tags are searched.
  let columns = null,
    loading = null;
  // One download however often this is called; after a failure the next call tries again. Resolves to true once, when they arrive.
  const loadColumns = () => {
    if (loading) return loading.then(() => false);
    loading = getJSON("columns.json").then((c) => {
      columns = c;
      return true;
    });
    loading.catch(() => (loading = null));
    return loading;
  };
  const legend = () =>
    MODES[mode].names
      .map((n, i) => {
        return units.some((u) => MODES[mode].of(u) === i)
          ? `<li><i ${i === 5 ? 'class="hollow"' : `style="background:var(${MODES[mode].vars[i]})"`}></i>${esc(n)}</li>`
          : "";
      })
      .join("");
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-key]");
    if (b) select(byKey.get(b.dataset.key));
    const t = ev.target.closest("[data-more]");
    if (t) {
      const shut = $(t.getAttribute("aria-controls")).toggleAttribute("hidden");
      t.setAttribute("aria-expanded", !shut);
      t.textContent = shut ? `+${t.dataset.more} more` : "Show fewer";
    }
    const s = ev.target.closest("[data-zoom]");
    if (s) s.dataset.zoom === "0" ? ((z = 1), (ox = oy = 0), draw()) : zoom(+s.dataset.zoom);
    if (s?.closest(".names")) document.querySelector('.zoom [data-zoom="0"]').focus({ preventScroll: true }); // the key's button is gone now
  });
  const ro = new ResizeObserver(draw);
  ro.observe(canvas);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  document.fonts?.ready.then(draw);
  document.fonts?.load("italic 600 14px Overpass").then(draw, () => {});
  return {
    meta,
    units,
    byKey,
    days,
    select,
    panel,
    loadColumns,
    how: (u, q) => match(u, q, columns),
    draw,
    legend,
    filter: (f) => {
      test = f;
      draw();
    },
    setMode: (m) => {
      mode = m;
      draw();
    },
  };
}
// The dataset to open for a dot: the one in the address when that is a member of the series, else its newest.
const asked = (u) => {
  const id = location.hash.slice(1);
  return u.ids?.includes(id) ? id : u.id;
};
// Largest (or newest) first by one fact about a dataset. Those without it come last, and the more downloaded wins a tie.
const byMost = (key) => (a, b) =>
  (a[key] == null) - (b[key] == null) || (b[key] > a[key]) - (b[key] < a[key]) || (b.downloads ?? 0) - (a.downloads ?? 0);
const catOf = (u) => u.category || "No category";
// Category bars that double as filters. Counts follow the current search.
function bars(hit, chosen, n) {
  const c = {};
  hit.forEach((u) => {
    c[catOf(u)] = (c[catOf(u)] || 0) + 1;
  });
  const all = Object.entries(c).sort((a, b) => b[1] - a[1]),
    top = all.slice(0, n),
    max = all.length ? all[0][1] : 1;
  if (chosen && !top.some((t) => t[0] === chosen)) top.push([chosen, c[chosen] || 0]);
  return top
    .map(
      ([name, k]) =>
        `<button data-c="${esc(name)}" aria-pressed="${name === chosen}"><span>${esc(name)}</span><b><i style="width:${(k / max) * 100}%;background:var(${name === "Surveys" ? "--k1" : name === "Census" ? "--k2" : "--k0"})"></i></b><span>${num(k)}</span></button>`,
    )
    .join("");
}
// Search, category filter and details.
async function mapPage({ onRun, onPick, onFail, also, narrow, ...opts }) {
  let cat = null,
    more = false,
    from = null; // the row a dataset was opened from, for keyboard users to return to
  const showList = () => {
    $("panel").hidden = true;
    $("list").hidden = false;
  };
  const L = await landscape({
    canvas: $("map"),
    tip: $("tip"),
    ...opts,
    onFail() {
      showList();
      onFail();
    },
    onSelect(u, p) {
      if (!$("list").hidden) from = u.key;
      $("panel").innerHTML = `<button class="back" id="back">Back to the list</button>` + L.panel(u, p);
      $("panel").hidden = false;
      $("list").hidden = true;
      $("panel").scrollTop = 0;
      onPick(u);
      $("back").focus({ preventScroll: true });
      $("back").onclick = () => {
        showList();
        L.select(null);
        onPick(null);
        document.querySelector(`#list [data-key="${from}"]`)?.focus({ preventScroll: true });
      };
    },
  });
  // Titles that match come first, then tags, then column names, each in the order the "Browse" menu gives.
  function run() {
    const q = $("q").value.trim(),
      how = new Map(L.units.map((u) => [u, L.how(u, q)])),
      order = byMost($("view").value === "cat" ? "downloads" : $("view").value),
      found = L.units.filter((u) => how.get(u) && also(u, L)),
      hit = found
        .filter((u) => !cat || catOf(u) === cat)
        .sort((a, b) => how.get(a).rank - how.get(b).rank || order(a, b)),
      s = new Set(hit);
    showList();
    L.select(null);
    onPick(null);
    L.filter(q || cat || narrow() ? (u) => s.has(u) : null);
    $("bars").innerHTML = bars(found, cat, more ? 99 : 8);
    onRun(hit, q, cat, how);
  }
  $("q").oninput = run;
  $("bars").onclick = (e) => {
    const b = e.target.closest("[data-c]");
    if (!b) return;
    cat = cat === b.dataset.c ? null : b.dataset.c;
    run();
  };
  $("allcats").onclick = () => {
    more = !more;
    $("allcats").textContent = more ? "Show fewer" : "Show all categories";
    run();
  };
  // The key names what the colours show: on a phone the menu scrolls away.
  const showKey = () => {
    $("keyname").textContent = $("mode").value === "kind" ? "" : $("mode").selectedOptions[0].textContent; // surveys and census name themselves
    $("key").innerHTML = L.legend();
  };
  $("mode").onchange = (e) => {
    L.setMode(e.target.value);
    showKey();
  };
  L.setMode($("mode").value); // chosen before the data arrived, or put back by the browser on reload
  showKey();
  run();
  return Object.assign(L, { run });
}
