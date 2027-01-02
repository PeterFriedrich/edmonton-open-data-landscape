// The two tools on top of search and categories: the filters, and the visitor's own list.
let due = false; // the list and map are out of date, to be redone once no dataset is open
const FEAT = (() => {
  let L = null;
  const plural = (n) => `${num(n)} ${n === 1 ? "dataset" : "datasets"}`;
  const rerun = () => {
    const y = $("panel").hidden ? $("left").scrollTop : 0; // an open dataset closes, and its scroll isn't the list's
    L.run();
    $("left").scrollTop = y;
  };

  // --- The filter menus. A count says what you would get: it follows the search, the category and the other menu.
  const MENUS = {
    refreshed: {
      all: "Any time",
      say: "refreshed ",
      choices: [
        ["Past week", (u) => age(u) <= 7],
        ["Past month", (u) => age(u) <= 31],
        ["Past year", (u) => age(u) <= 365],
        ["Past 3 years", (u) => age(u) <= 1095],
        ["Over 3 years ago", (u) => age(u) > 1095],
      ],
    },
    downloads: {
      all: "Any number",
      say: "downloaded ",
      unit: " times",
      choices: [25, 50, 100, 250].map((n) => [`${n} or more`, (u) => u.downloads != null && u.downloads >= n]),
    },
    // The sizes are the bands of the map's colours. An unknown size matches no choice.
    rows: {
      all: "Any size",
      say: "with ",
      choices: [
        ["Under 100 rows", (u) => u.rows != null && u.rows < 100],
        ...[100, 1e3, 1e4, 1e5].map((n) => [`${num(n)} rows or more`, (u) => u.rows != null && u.rows >= n]),
      ],
    },
    geo: {
      all: "With or without",
      say: "",
      choices: [
        ["Has locations", (u) => !!u.geo],
        ...["points", "lines", "areas"].map((g) => [`Has ${g}`, (u) => !!u.geo?.includes(g)]),
      ],
    },
  };
  const age = (u) => (u.refreshed ? L.days(u.refreshed) : NaN); // NaN: an unknown date matches no choice, only "Any time"
  const DIMS = Object.keys(MENUS),
    chosen = (d) => MENUS[d].choices[$("f-" + d).value - 1];
  const pass = (u, skip) => DIMS.every((d) => d === skip || !chosen(d) || chosen(d)[1](u));
  function drawMenus() {
    const on = DIMS.filter(chosen).length,
      name = phone.matches ? "Filter" : "Filter datasets";
    $("morebtn").textContent = on ? `${name} (${on})` : name;
    $("morebtn").classList.toggle("on", on > 0);
    if (!L) return;
    const c = document.querySelector("#bars [aria-pressed=true]")?.dataset.c,
      found = L.units.filter((u) => L.how(u, $("q").value.trim()) && (!c || catOf(u) === c));
    $("reset").hidden = !($("q").value.trim() || c || DIMS.some(chosen) || $("mode").value !== "kind");
    for (const d of DIMS) {
      const us = found.filter((u) => pass(u, d)),
        o = $("f-" + d).options;
      [[MENUS[d].all, () => true], ...MENUS[d].choices].forEach(([name, ok], i) => {
        const n = us.filter(ok).length;
        o[i].textContent = `${name} (${num(n)})`;
        o[i].disabled = !n && !o[i].selected;
      });
    }
  }
  for (const d of DIMS) {
    $("f-" + d).innerHTML = [MENUS[d].all, ...MENUS[d].choices.map((c) => c[0])]
      .map((n, i) => `<option value="${i}">${n}</option>`)
      .join("");
    $("f-" + d).onchange = rerun;
  }
  // The filters open in a box over the map, so it closes when you go elsewhere.
  const more = (open) => {
    $("extra").hidden = !open;
    $("morebtn").setAttribute("aria-expanded", open);
  };
  const away = (e) => !e.target.closest?.(".extra") && more(false);
  $("morebtn").onclick = () => more($("extra").hidden);
  document.addEventListener("pointerdown", away);
  document.addEventListener("focusin", away);
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || $("extra").hidden) return;
    more(false);
    $("morebtn").focus();
  });
  // A computer has a bar above the map. A phone has no bar: the filters sit beside the search box, and the colours in the map's key.
  const place = () => {
    more(false);
    if (phone.matches) {
      $("q").after($("reset"), $("filters")); // "Filter" stays at the edge, so "Reset" never appears under the thumb that is on it
      $("key").after($("by"));
    } else $("ticks").append($("filters"), $("by"), $("reset"));
    drawMenus();
  };
  phone.addEventListener("change", place);
  place();
  // Back to how the page starts: no search, category or filter, and colours by type. The zoom (its "All" button) and your list stay.
  $("mode").addEventListener("change", drawMenus);
  $("reset").onclick = () => {
    $("q").value = "";
    if ($("mode").value !== "kind") {
      $("mode").value = "kind";
      $("mode").dispatchEvent(new Event("change"));
    }
    for (const d of DIMS) $("f-" + d).value = 0;
    const c = document.querySelector("#bars [aria-pressed=true]");
    c ? c.click() : rerun();
    $("morebtn").focus({ preventScroll: true });
  };

  // --- Your list. Kept in this browser only.
  const KEY = "landscape-saved";
  let keys = [],
    only = false,
    open = false,
    copied = null,
    emptied = null; // emptied: what "Undo" puts back, until the list next changes or the page closes
  try {
    keys = JSON.parse(localStorage.getItem(KEY)) || [];
  } catch {
    /* storage blocked: the list lasts until the page closes */
  }
  const has = (k) => keys.includes(k),
    items = () => keys.map((k) => L.byKey.get(k)).filter(Boolean);
  const page = (id) => `https://data.edmonton.ca/d/${id}`;
  // The data link gives column names and sample rows. The City's page gives a program that only reads text little more than the title.
  const linksFor = (u, id = u.id) =>
    `${id !== u.id ? `One of the ${num(u.n_members)} datasets in the series “${u.title}”` : u.title + (u.n_members > 1 ? ` (one of ${num(u.n_members)} datasets in this series)` : "")}\nPage: ${page(id)}\nData: https://data.edmonton.ca/resource/${id}.json?$limit=5`;
  const links = () =>
    items()
      .map((u) => linksFor(u))
      .join("\n\n");
  const saveBtn = (k) =>
    `<button class="save" data-save="${esc(k)}" aria-pressed="${has(k)}">${has(k) ? "Saved. Press to remove" : "Save to your list"}</button>`;
  const addBtn = (u) =>
    `<button class="add" data-save="${esc(u.key)}" aria-pressed="${has(u.key)}" aria-label="${has(u.key) ? "Remove from" : "Save to"} your list: ${esc(u.title)}">${has(u.key) ? "✓" : "+"}</button>`;
  function drawList() {
    const us = items(),
      el = $("mine"),
      y = el.querySelector(".mine")?.scrollTop || 0;
    el.hidden = !keys.length && !emptied;
    document.body.classList.toggle("only", only);
    if (emptied) {
      el.innerHTML = `<div class="undo"><span role="status">List emptied.</span><button data-act="undo">Undo</button></div>`;
      return;
    }
    el.innerHTML =
      `<button id="open" aria-expanded="${open}"><span>Your list: ${plural(us.length)}</span></button>` +
      (open
        ? `<ul class="mine">${us.map((u) => `<li><button data-key="${esc(u.key)}">${esc(u.title)}</button><button data-save="${esc(u.key)}" aria-label="Remove ${esc(u.title)}">×</button></li>`).join("")}</ul>
      ${us.length < keys.length ? `<p class="hint">${plural(keys.length - us.length)} you saved ${keys.length - us.length === 1 ? "is" : "are"} no longer on the map.</p>` : ""}
      <div class="acts"><button data-act="links">Copy links</button><button data-act="only" aria-pressed="${only}">${only ? "Show everything again" : "Show only these on the map"}</button><button data-act="empty">Empty the list</button></div><div id="copied" role="status"></div>`
        : "");
    if (open) {
      el.querySelector(".mine").scrollTop = y;
      if (copied) showCopied();
    }
  }
  function showCopied() {
    $("copied").innerHTML =
      `<p>${copied.ok ? "Copied. This is the text:" : "Your browser blocked copying. Select the text and copy it:"}</p><textarea readonly rows="7" aria-label="Text to copy"></textarea>`;
    const a = $("copied").querySelector("textarea");
    a.value = copied.text;
    if (!copied.ok) {
      a.focus({ preventScroll: true });
      a.select();
    }
  }
  function setKeys(next) {
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      /* as above */
    }
    showKeys(next);
  }
  function showKeys(next) {
    keys = next;
    copied = emptied = null;
    const was = only;
    if (!items().length) only = open = false;
    const b = document.querySelector("#panel [data-save]");
    if (b) b.outerHTML = saveBtn(b.dataset.save);
    document.querySelectorAll("#res .add").forEach((x) => {
      x.outerHTML = addBtn(L.byKey.get(x.dataset.save));
    });
    drawList();
    if (was && $("panel").hidden) return rerun();
    due ||= was; // a dataset is open: the list catches up when it closes
    L.draw();
  }
  // Another tab changed the list. Without this, the next save here would undo that.
  addEventListener("storage", (e) => {
    if (L && (e.key === KEY || e.key === null)) showKeys(JSON.parse(e.newValue) || []);
  });
  async function copy(text) {
    let ok = true;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      ok = false;
    }
    copied = { ok, text };
    showCopied();
  }
  // One dataset, from its details. If the browser blocks copying, the text appears below the buttons to copy by hand.
  async function copyOne(b) {
    const text = linksFor(L.byKey.get(b.dataset.one), asked(L.byKey.get(b.dataset.one))),
      out = b.closest(".pair").nextElementSibling;
    try {
      await navigator.clipboard.writeText(text);
      b.textContent = "Copied";
      setTimeout(() => {
        b.textContent = "Copy links";
      }, 2000);
    } catch {
      out.innerHTML = `<p>Your browser blocked copying. Select the text and copy it:</p><textarea readonly rows="4" aria-label="Text to copy"></textarea>`;
      const t = out.querySelector("textarea");
      t.value = text;
      t.focus({ preventScroll: true });
      t.select();
    }
  }
  document.addEventListener("click", (e) => {
    const s = e.target.closest("[data-save]"),
      a = e.target.closest("[data-act]")?.dataset.act;
    if (s) {
      const k = s.dataset.save,
        row = s.classList.contains("add");
      setKeys(has(k) ? keys.filter((x) => x !== k) : [...keys, k]);
      (row ? document.querySelector(`#res .add[data-save="${k}"]`) : document.querySelector("#panel .save"))?.focus({
        preventScroll: true,
      });
    }
    if (e.target.closest("#open")) {
      open = !open;
      copied = null;
      drawList();
      $("open").focus();
      if (!open && only) {
        only = false;
        drawList();
        rerun();
      }
    }
    if (a === "only") {
      only = !only;
      drawList();
      rerun();
    }
    if (a === "empty") {
      const old = keys;
      setKeys([]);
      emptied = old;
      drawList();
      document.querySelector("[data-act=undo]").focus({ preventScroll: true });
    }
    if (a === "undo") {
      setKeys(emptied);
      $("open").focus({ preventScroll: true });
    }
    if (a === "links") copy(links());
    if (a === "one") copyOne(e.target.closest("button"));
  });
  // Searching means looking at everything again.
  $("q").addEventListener(
    "input",
    () => {
      if (only) {
        only = false;
        drawList();
      }
    },
    true,
  );

  return {
    add: addBtn,
    menus: drawMenus,
    tail: () =>
      DIMS.filter(chosen)
        .map(
          (d) =>
            ", " +
            MENUS[d].say +
            chosen(d)[0].toLowerCase().replace(/^past/, "in the past").replace(/^has/, "with") +
            (MENUS[d].unit || ""),
        )
        .join(""),
    hooks: {
      extra: (u) =>
        `<div class="pair">${saveBtn(u.key)}<button class="save" data-act="one" data-one="${esc(u.key)}" aria-live="polite">Copy links</button></div><div class="byhand" role="status"></div>`,
      also: (u, l) => {
        L ??= l;
        return only ? has(u.key) : pass(u);
      },
      narrow: () => only || DIMS.some(chosen),
      over({ ctx, px, size, z, rep, closed }) {
        document.body.classList.toggle("topics", z >= 2); // the key says to zoom in for topic names, then whose they are
        if (!L) return;
        ctx.strokeStyle = css("--mark");
        ctx.lineWidth = 2.5;
        const us = [...new Set(items().map(rep))], // a saved member marks its closed family's dot
          many = us.length > 30;
        if (many) ctx.lineWidth = 1.2; // a long list gets thin rings, so the dots stay visible
        for (const u of us) {
          const [x, y] = px(u);
          ctx.beginPath();
          ctx.arc(x, y, size + (many ? 1.2 : 3.5) + (closed(u) ? 3.5 : 0), 0, 7);
          ctx.stroke();
        }
      },
    },
    ready(l) {
      L = l;
      $("usedwhy").textContent = L.meta.downloads_from;
      drawMenus();
      drawList();
      L.draw();
    },
  };
})();

{
  const STEP = 15;
  let hits = [],
    n = STEP,
    narrowed = false,
    how = null; // how each hit was found (match in core.js)
  const show = () => {
    const view = $("view").value;
    $("cats").hidden = view !== "cat";
    $("found").hidden = view === "cat" && !narrowed;
    // What the number in each row is.
    if (L)
      $("since").textContent =
        view === "rows"
          ? "Number of rows (for a series, its largest)"
          : view === "refreshed"
            ? "Date last refreshed"
            : "Number of downloads since " + L.meta.downloads_from;
  };
  // Leaving the categories also clears the chosen one, so no hidden filter is left on.
  $("view").onchange = () => {
    const on = document.querySelector("#bars [aria-pressed=true]");
    if ($("view").value !== "cat" && on) on.click();
    else L?.run();
  };
  const rows = () => {
    const view = $("view").value,
      fact = (u) => (view === "refreshed" ? (u.refreshed ?? "unknown") : num(u[view === "rows" ? "rows" : "downloads"]));
    $("res").innerHTML =
      hits
        .slice(0, n)
        .map(
          (u) =>
            `<li><button data-key="${esc(u.key)}"><span>${esc(u.title)}</span><b>${esc(fact(u))}</b><small>${esc(catOf(u))}${view === "refreshed" ? "" : `, refreshed ${esc(u.refreshed ?? "unknown")}`}</small>${how.get(u).why ? `<small>${esc(how.get(u).why)}</small>` : ""}</button>${FEAT.add(u)}</li>`,
        )
        .join("") || "<li>No matching datasets. Try one word.</li>";
    $("more").hidden = hits.length <= n;
  };
  // A word button fills the search box; pressing it again clears it.
  $("words").onclick = (e) => {
    const b = e.target.closest("[data-q]");
    if (!b) return;
    $("q").value = b.getAttribute("aria-pressed") === "true" ? "" : b.dataset.q;
    $("q").dispatchEvent(new Event("input"));
  };
  $("more").onclick = () => {
    n += 30;
    rows();
  };
  // On a computer the details take the list's place, so remember where the list was and go back to it. (Phones get the sheet from core.js.)
  let was = 0;
  const keep = () => {
    if (!$("list").hidden) was = $("left").scrollTop;
  };
  document.addEventListener("pointerdown", keep, true);
  document.addEventListener("click", keep, true);
  $("panel").addEventListener("click", (e) => {
    if (e.target.closest("#back")) $("left").scrollTop = was;
  });
  // A line above the list, for what the map can't show.
  const say = (text) => {
    $("notice").textContent = text;
    $("notice").hidden = !text;
  };
  // Column names arrive after the first search. That mustn't close a dataset opened meanwhile, so the search then waits for the list.
  const catchUp = () => {
    if (!due || open) return;
    due = false;
    L.run();
  };
  const columns = () =>
    L?.loadColumns().then(
      (first) => {
        due ||= first && !!$("q").value.trim();
        catchUp();
      },
      (e) => {
        console.error(e);
        say("Column names didn't load, so the search covers titles and tags only.");
      },
    );
  $("q").addEventListener("focus", columns);
  $("q").addEventListener("input", () => {
    say("");
    columns();
  });

  // The address follows the open dataset (#5nkz-hxik), so it can be copied, reloaded, and stepped through with Back.
  // A series is one dot, so the link of any of its datasets opens it, and the address keeps the id it came with.
  let shown = null; // the id the open details lead to: a series has one dot but many ids
  let failed = false; // the message about it must outlast the address change that closing causes
  let open = null,
    L = null,
    byId = new Map();
  const inAddress = () => location.hash.slice(1);
  const onOpen = (u) => {
    open = u;
    if (!L) return;
    // Set once the address is settled, below.
    queueMicrotask(() => (shown = u && asked(u)));
    if (u) say("");
    else setTimeout(catchUp);
    if (u ? byId.get(inAddress()) === u : !byId.has(inAddress())) return;
    const y = scrollY;
    location.hash = u ? u.id : "";
    if (!u) scrollTo(0, y); // an empty hash would jump a phone to the top
  };
  // A link to something that has no dot says why.
  async function explain(id) {
    if (!/^[a-z0-9]{4}-[a-z0-9]{4}$/.test(id)) return;
    let gone;
    try {
      gone = (await getJSON("removed.json"))[id];
    } catch (e) {
      console.error(e);
      if (inAddress() === id)
        say(
          `Dataset ${id} has no dot on the map, and the list of former datasets didn't load. Reload the page to try again.`,
        );
      return;
    }
    if (inAddress() !== id) return;
    if (!gone) say(`There is no dataset ${id} in the catalogue as of ${L.meta.date}.`);
    else if (gone.now === "dataset") say(`“${gone.title}” is in the City's catalogue, but it has no dot on this map.`);
    else if (gone.now)
      say(`“${gone.title}” is now a ${gone.now} on the City's portal, not a dataset, so it isn't on the map.`);
    else say(`“${gone.title}” has left the City's portal. We last saw it on ${gone.last_seen}.`);
  }
  const go = () => {
    const id = inAddress(),
      u = byId.get(id);
    if (failed && !id) return (failed = false);
    say("");
    if (u) {
      if (u !== open || shown !== asked(u)) L.select(u);
      return;
    }
    if (open) $("back") && !$("panel").hidden ? $("back").click() : L.select(null);
    explain(id);
  };
  mapPage({
    onOpen,
    onFail: () => {
      failed = true;
      say("That dataset's details didn't load. Try again.");
    },
    ...FEAT.hooks,
    onPick: (u) => {
      if (u) $("left").scrollTop = 0;
    },
    onRun(h, q, cat, found) {
      $("left").scrollTop = 0;
      hits = h;
      how = found;
      n = STEP;
      narrowed = !!(q || cat || FEAT.hooks.narrow());
      document
        .querySelectorAll("#words [data-q]")
        .forEach((b) => b.setAttribute("aria-pressed", b.dataset.q.toLowerCase() === q.toLowerCase()));
      rows();
      show();
      FEAT.menus();
      $("count").hidden = !narrowed;
      $("count").classList.toggle("live", narrowed);
      if (narrowed)
        $("count").textContent =
          `${num(h.length)} ${h.length === 1 ? "dataset" : "datasets"}${cat ? " in " + cat : ""}${q ? (h.length === 1 ? " matches “" : " match “") + q + "”" : ""}${FEAT.tail()}`;
    },
  }).then(
    (l) => {
      FEAT.ready(l);
      $("asof").textContent = l.meta.date;
      $("stale").textContent = staleNote(l.meta.date);
      byId = new Map(l.units.flatMap((u) => [u.id, ...(u.ids ?? [])].map((id) => [id, u])));
      L = l;
      show();
      addEventListener("hashchange", go);
      if ($("q").value.trim()) columns(); // typed before the map was ready
      go();
    },
    (e) => {
      console.error(e);
      say("The map didn't load. Reload the page to try again.");
    },
  );
}
