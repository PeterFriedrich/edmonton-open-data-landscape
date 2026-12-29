// The example datasets, by unit key (src/site_build.py). Their most similar datasets come from the panel files.
const EX = [
  { name: "Playgrounds", key: "e394e7beb022" },
  { name: "Building permits", key: "9fecbecb8bc7" },
  { name: "Bike counts", key: "a2d4d74920b1" },
];
const $ = (i) => document.getElementById(i),
  esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
$("pick").innerHTML = EX.map((e, i) => `<button data-i="${i}" aria-pressed="${!i}">${esc(e.name)}</button>`).join("");
const getJSON = async (path) => {
  const r = await fetch(path, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
};
Promise.all([getJSON("map.json"), ...EX.map((e) => getJSON(`panels/${e.key[0]}.json`))]).then(
  ([{ units: U }, ...panels]) => {
    const by = new Map(U.map((u) => [u.key, u])),
      xs = U.map((u) => u.x),
      ys = U.map((u) => u.y),
      x0 = Math.min(...xs),
      x1 = Math.max(...xs),
      y0 = Math.min(...ys),
      y1 = Math.max(...ys),
      W = 1000,
      H = ((W * (x1 - x0)) / (y1 - y0)) * 1.15,
      P = 24;
    const at = (u) => [P + ((u.y - y0) / (y1 - y0)) * (W - 2 * P), P + ((u.x - x0) / (x1 - x0)) * (H - 2 * P)];
    $("map").setAttribute("viewBox", `0 0 ${W} ${H}`);
    const col = (u) => `var(--k${u.category === "Surveys" ? 1 : u.category === "Census" ? 2 : 0})`,
      dot = (u, r, x = "") => {
        const [a, b] = at(u);
        return `<circle cx="${a}" cy="${b}" r="${r}" style="fill:${col(u)};${x}"/>`;
      };
    const show = (i) => {
      const e = EX[i],
        me = by.get(e.key),
        near = panels[i][e.key].neighbours.slice(0, 5).map((n) => by.get(n.key)),
        [a, b] = at(me);
      $("pick")
        .querySelectorAll("button")
        .forEach((x, j) => x.setAttribute("aria-pressed", j === i));
      $("said").textContent = `Most similar to “${me.title}”:`;
      $("near").innerHTML = near.map((u) => `<li>${esc(u.title)}</li>`).join("");
      $("map").innerHTML =
        U.map((u) => dot(u, 4.5, "opacity:.4")).join("") +
        near
          .map((u) => {
            const [c, d] = at(u);
            return `<line x1="${a}" y1="${b}" x2="${c}" y2="${d}"/>`;
          })
          .join("") +
        near.map((u) => dot(u, 9, "stroke:var(--ink);stroke-width:2")).join("") +
        `<circle cx="${a}" cy="${b}" r="13" style="fill:var(--mark);stroke:var(--map);stroke-width:3"/>`;
    };
    $("pick").onclick = (e) => {
      const x = e.target.closest("button");
      if (x) show(+x.dataset.i);
    };
    show(0);
  },
  (e) => {
    console.error(e);
    $("said").textContent = "The examples didn't load. Reload the page to try again.";
  },
);
