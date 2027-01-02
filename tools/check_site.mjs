// Opens a built site in headless Chromium and checks what the Python tests can't: that it draws, searches and follows links.
// Run here, not in CI (Playwright isn't a dependency of this repo; PLAYWRIGHT names a folder that has it).
//   .venv/bin/python -m src.site_build DATE && node tools/check_site.mjs [output/site] [screenshot folder]
import { createServer } from "node:http";
import { readFile, mkdir } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";

const root = path.resolve(process.argv[2] ?? "output/site"),
  shots = process.argv[3];
const { chromium } = createRequire(import.meta.url)(
  process.env.PLAYWRIGHT ?? "/home/opc/edmonton-civic-map/node_modules/playwright",
);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".woff2": "font/woff2" };
const server = createServer(async (q, r) => {
  const file = path.join(root, path.normalize(decodeURIComponent(new URL(q.url, "http://x").pathname)).replace(/\/$/, "/index.html"));
  try {
    const body = await readFile(file);
    r.writeHead(200, { "content-type": TYPES[path.extname(file)] ?? "text/plain" }).end(body);
  } catch {
    r.writeHead(404).end();
  }
}).listen(0, "127.0.0.1");
await new Promise((done) => server.once("listening", done));
const home = `http://127.0.0.1:${server.address().port}/`;
const data = async (f) => JSON.parse(await readFile(path.join(root, f), "utf-8"));
const { units, families, date } = await data("map.json"),
  removed = Object.entries(await data("removed.json")),
  columns = await data("columns.json");

// A stamped site (src/stamp_site.py) must not ask for a script, style or font without its version.
const stamped = (await readFile(path.join(root, "index.html"), "utf-8")).includes("?v=");
console.log(`${root}: ${stamped ? "stamped" : "not stamped, versions not checked"}`);

let failed = 0;
const check = (what, ok, saw = "") => {
  if (!ok) failed++;
  console.log(`${ok ? "ok  " : "FAIL"} ${what}${ok ? "" : ` | saw: ${JSON.stringify(saw)}`}`);
};
const browser = await chromium.launch();
const run = async ([name, width, height, colorScheme]) => {
  if (!name.includes(process.env.ONLY ?? "")) return; // ONLY="390 light" runs one window
  const phone = width < 800,
    context = await browser.newContext({ viewport: { width, height }, colorScheme, hasTouch: phone }),
    page = await context.newPage(),
    errors = [],
    outside = [],
    plain = [];
  let slow = false; // hold the column names back, to test what happens while they load
  await page.route("**/columns.json", async (r) => { if (slow) await new Promise((done) => setTimeout(done, 1000)); await r.continue(); });
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && !m.text().includes("favicon") && !m.location().url.includes("favicon") && errors.push(m.text()));
  page.on("request", (q) => q.url().startsWith(home) || outside.push(q.url()));
  page.on("request", (q) => /\.(js|css|woff2)$/.test(q.url()) && plain.push(q.url()));
  const open = async (url) => {
    await page.goto("about:blank");
    await page.goto(home + url);
    if (!url.startsWith("how")) await page.waitForFunction(() => document.querySelector("#asof").textContent !== "…");
  };
  const soon = (fn, arg) => page.waitForFunction(fn, arg, { timeout: 4000 }).then(() => true, () => false);
  const text = (s) => page.locator(s).first().innerText();
  const title = () => page.locator("#panel .title").innerText({ timeout: 5000 });
  const shot = async (s) => shots && (await mkdir(shots, { recursive: true }), await page.screenshot({ path: path.join(shots, `${name.replace(" ", "-")}-${s}.png`) }));
  const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);

  await open("");
  await page.waitForTimeout(300);
  await shot("map");
  // The dots' own colours are on the canvas (S51: the whole map turned white).
  const drawn = await page.evaluate(() => {
    const c = document.querySelector("#map"), px = c.getContext("2d").getImageData(0, 0, c.width, c.height).data, seen = {};
    for (let i = 0; i < px.length; i += 4) { const k = px.slice(i, i + 3).join(); seen[k] = (seen[k] ?? 0) + 1; }
    return ["--k0", "--k1", "--k2"].map((v) => seen[[1, 3, 5].map((i) => parseInt(css(v).slice(i, i + 2), 16)).join()] ?? 0);
  });
  check(`${name}: all three dot colours are on the map`, drawn.every((n) => n > 300), drawn); // a phone has about 460 of the census green, most of it in families
  check(`${name}: the footer gives the catalogue date`, (await text(".foot")).includes(`as of ${date}`));
  check(`${name}: no sideways scroll`, (await sideways()) <= 0, await sideways());

  // The filters and colours: a thin bar above the map alone on a computer. On a phone the filters are beside the search box and the colours in the key.
  // `pick` opens the filters' box first when the menu is in it, and closes it again.
  const pick = async (menu, choice) => {
    const shut = await page.locator("#extra").isHidden();
    if (shut) await page.click("#morebtn");
    await page.selectOption(menu, choice);
    if (shut) await page.click("#morebtn");
  };
  const box = (s) => page.locator(s).boundingBox();
  const bar = await box("#ticks"), map = await box("#map");
  // "Try:" and the search words after it: none is cut off at the end of its strip. Narrow windows show fewer.
  for (const w of phone ? [width] : [801, 851, 911, 986, 1270, 1271, width]) {
    await page.setViewportSize({ width: w, height });
    const row = await page.evaluate(() => {
      const e = document.querySelector(".chips"), seen = [...e.querySelectorAll("button")].filter((b) => b.offsetWidth);
      return { says: e.firstElementChild.textContent, words: seen.length, room: e.getBoundingClientRect().right - parseFloat(getComputedStyle(e).paddingRight) - (seen.at(-1)?.getBoundingClientRect().right ?? 1e4) };
    });
    check(`${name}: at ${w} px the search words start with "Try:" and none is cut off`, row.says === "Try:" && row.room >= 0 && row.words === (phone || w >= 986 ? 4 : w >= 911 ? 3 : w >= 851 ? 2 : 1), row);
  }
  if (phone) {
    const key = await box(".tools"), word = await box(".chips button >> nth=0");
    check(`${name}: the blue bar is short`, (await box(".top")).height <= 124, await box(".top"));
    // 5 px above and below a word button still presses it: it looks 28 px high, and a thumb needs more.
    const hits = await page.evaluate(({ x, y, height }) => [y - 5, y + height + 5].map((at) => document.elementFromPoint(x + 20, at)?.dataset.q), word);
    check(`${name}: a word button takes taps beyond its edge`, word.height <= 30 && hits.every((q) => q === "Building permits"), [word, hits]);
    const browse = await box("#browse h2");
    const button = await box("#morebtn"), search = await box("#q"), change = await box("#mode"), top = await box(".top");
    check(`${name}: no bar; "Filter" is beside the search box, and the map right under the blue bar`, !bar && Math.abs(button.y - search.y) <= 1 && button.x >= search.x + search.width && (await text("#morebtn")).startsWith("Filter") && !(await text("#morebtn")).includes("datasets") && Math.abs(map.y - top.y - top.height) <= 1, [bar, button, search, top, map]);
    const word2 = await box(".by .short"), put = await page.evaluate(({ x, y, width: w, height: h }) => [document.elementFromPoint(x + w / 2, y + h / 2)?.id, !!document.querySelector(".tools #mode")], word2);
    check(`${name}: "Change" in the key opens the colour menu, with room for a thumb`, put[0] === "mode" && put[1] && change.height >= 40 && change.width >= 44, [put, change]);
    // The short card leaves the map where it is, unless it would cover the dot. Then the page slides, no further than that takes.
    const blueDot = (from, to) => page.evaluate(([from, to]) => {
      const c = document.querySelector("#map"), r = c.getBoundingClientRect(), k = c.width / r.width, px = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
      const blue = [1, 3, 5].map((i) => parseInt(css("--k0").slice(i, i + 2), 16));
      for (let i = 4 * c.width * Math.floor(c.height * to) - 4; i > 4 * c.width * c.height * from; i -= 4) if (blue.every((v, j) => px[i + j] === v)) return [r.left + ((i / 4) % c.width) / k, r.top + Math.floor(i / 4 / c.width) / k - 3];
    }, [from, to]);
    const tapDot = async (dot) => {
      await page.touchscreen.tap(...dot);
      await page.locator("#panel .title").waitFor();
      await page.waitForTimeout(700); // the card and the page both slide
      return [await box("#map"), await box("#panel"), await box("#panel .go")];
    };
    const [mapAt, cardAt, go] = await tapDot(await blueDot(0.5, 0.6));
    check(`${name}: a dot the card doesn't cover leaves the map where it was`, mapAt.y === map.y, [map, mapAt, cardAt]);
    check(`${name}: the card is short, with the whole City button in it`, cardAt.height <= 170 && go.y + go.height <= height - 8, [cardAt, go]);
    const words = () => page.evaluate(() => { const r = document.createRange(); r.selectNodeContents(document.querySelector(".handle")); const { left, right, top, bottom } = r.getBoundingClientRect(); return { left, right, top, bottom }; });
    const hint = await words(), shut = await box(".shut"), under = await box("#panel .title");
    check(`${name}: the card says "Drag up for more", clear of its title and "Close"`, (await text(".handle")) === "Drag up for more" && hint.right < shut.x && hint.bottom + 5 <= under.y, [hint, shut, under]);
    await shot("card");
    await page.locator(".handle").click();
    await page.waitForTimeout(400);
    check(`${name}: tapping its handle opens the rest, and it then says "Show less"`, (await box("#panel")).height > height * 0.85 && (await text(".handle")) === "Show less", await box("#panel"));
    // From the full card, a similar dataset opens as a short card, and the map makes room for that one, not the full one.
    await page.locator("#panel .rel:not(.fam) [data-key]").first().click();
    await page.waitForTimeout(700);
    const [mapNext, cardNext] = [await box("#map"), await box("#panel")];
    check(`${name}: a similar dataset opens in a short card, and the map moves no further than that needs`, cardNext.height <= 170 && map.y - mapNext.y <= Math.max(0, map.y + map.height - cardNext.y) + 1, [mapNext, cardNext]);
    await page.locator(".shut").click();
    await page.evaluate(() => scrollTo(0, 0));
    // At the full height the card covers no dot. On a shorter screen it covers the lowest, so the page slides.
    const [stays] = await tapDot(await blueDot(0, 1));
    check(`${name}: the card covers no dot, so the map stays for the lowest one too`, stays.y === map.y, [map, stays]);
    await page.locator(".shut").click();
    await page.setViewportSize({ width, height: 560 });
    await page.waitForTimeout(300);
    const low = await blueDot(0, 1), [seen, sheet] = await tapDot(low), moved = map.y - seen.y, gap = sheet.y - (low[1] - moved);
    check(`${name}: the lowest dot ends just above the card`, moved > 0 && gap >= 18 && gap <= 32, [low, seen, sheet]);
    await shot("low");
    await page.locator(".shut").click();
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(300);
    await page.evaluate(() => scrollTo(0, 0));
    check(`${name}: the title under the map is in view`, browse.y > map.y + map.height && browse.y + browse.height <= height, [browse, map]);
    check(`${name}: the key is right under the map, and all of both is in view`, Math.abs(key.y - map.y - map.height) <= 1 && key.y + key.height <= height, [key, map]);
  } else {
    const left = await box("#left");
    check(`${name}: the bar is one row, above the map and not above the list`, Math.abs(bar.y + bar.height - map.y) <= 1 && bar.height <= 40 && Math.abs(bar.x - map.x) <= 1 && bar.x >= left.x + left.width - 1 && Math.abs(left.y - bar.y) <= 1, [bar, map, left]);
    for (const c of ["#morebtn", "#mode"]) {
      const b = await box(c), space = [b.y - bar.y, bar.y + bar.height - 1 - b.y - b.height]; // 1: the bar's own line
      check(`${name}: ${c} has space above and below it in the bar`, b.height >= 24 && space.every((v) => v >= 6), [b, space]);
    }
    check(`${name}: the blue bar is thin`, (await box(".top")).height <= 44, await box(".top"));
  }
  await page.selectOption("#mode", "downloads");
  if (phone) {
    const now = await box("#morebtn"), before = await page.evaluate(() => {
      const r = document.querySelector("#reset");
      r.hidden = true;
      const b = document.querySelector("#morebtn").getBoundingClientRect();
      r.hidden = false;
      return { x: b.x, right: b.right };
    }), reset = await box("#reset");
    check(`${name}: "Reset" doesn't move "Filter" or come up where it was`, Math.abs(now.x - before.x) < 1 && (reset.x + reset.width <= before.x || reset.x >= before.right), [before, now, reset]);
    await page.setViewportSize({ width: 320, height });
    const [title320, how320] = await page.evaluate(() => {
      const r = document.createRange();
      r.selectNodeContents(document.querySelector("h1"));
      return [r.getBoundingClientRect().right, document.querySelector(".how").getBoundingClientRect().x];
    });
    check(`${name}: at 320 px the title keeps clear of the link`, title320 <= how320, [title320, how320]);
    await page.setViewportSize({ width, height });
    const slow = await context.newPage();
    await slow.route("**/map.json*", () => {}); // never answers
    await slow.goto(home, { waitUntil: "domcontentloaded" });
    check(`${name}: the button has its short name before the data arrives`, (await slow.locator("#morebtn").textContent()) === "Filter", await slow.locator("#morebtn").textContent());
    await slow.close();
  }
  const still0 = phone ? ".top" : "#ticks", was0 = phone ? (await page.evaluate(() => scrollTo(0, 0)), 116) : bar.height;
  check(`${name}: "Reset" shows and ${phone ? "the blue bar" : "the bar"} keeps its size`, (await page.locator("#reset").isVisible()) && Math.abs((await box(still0)).height - was0) < 1, await box(still0));
  if (!phone) {
    await page.locator("#res [data-key], #bars [data-c]").first().waitFor();
    await page.evaluate((id) => (location.hash = id), units[0].id);
    await title();
    await page.selectOption("#mode", "refreshed");
    check(`${name}: colours change with a dataset open, and it stays open`, (await text("#keyname")) === "Last refreshed" && (await page.locator("#panel .title").isVisible()));
    await page.evaluate(() => (document.querySelector("#left").scrollTop = 300));
    await pick("#f-downloads", "1");
    check(`${name}: a filter closes the dataset and shows the list from its top`, (await page.locator("#found").isVisible()) && (await page.evaluate(() => document.querySelector("#left").scrollTop)) === 0);
    await page.click("#reset");
    check(`${name}: "Reset" puts everything back`, (await page.locator("#reset").isHidden()) && (await page.inputValue("#mode")) === "kind" && (await page.inputValue("#f-downloads")) === "0");
    await page.selectOption("#mode", "downloads");
  }
  // The filters: a box over the map, which stays where it is.
  await open("");
  {
    const shut = () => page.locator("#extra").isHidden(), still = await box("#map"), thin = await box(still0);
    check(`${name}: the filters start closed`, (await shut()) && (await text("#morebtn")).startsWith("Filter") && (await page.getAttribute("#morebtn", "aria-expanded")) === "false");
    await page.click("#morebtn");
    const opened = await box("#extra"), pushed = (await box("#map")).y - still.y;
    check(`${name}: it opens, under its button, and the map stays where it was`, opened.x >= 0 && opened.x + opened.width <= width && (await page.getAttribute("#morebtn", "aria-expanded")) === "true" && pushed === 0 && opened.y >= (await box("#morebtn")).y + (await box("#morebtn")).height && opened.height <= 190, [opened, pushed]);
    const said = async (s) => (await page.locator(`${s} option`).allTextContents()).map((o) => +o.match(/\(([\d,]+)\)$/)[1].replace(/,/g, ""));
    const count = (ok) => units.filter(ok).length, big = (n) => (u) => u.rows != null && u.rows >= n, has = (g) => (u) => u.geo?.includes(g);
    const sizesSaid = await said("#f-rows"), placesSaid = await said("#f-geo");
    const sizesAre = [units.length, count((u) => u.rows != null && u.rows < 100), ...[100, 1e3, 1e4, 1e5].map((n) => count(big(n)))];
    const placesAre = [units.length, count((u) => u.geo?.length), ...["points", "lines", "areas"].map((g) => count(has(g)))];
    check(`${name}: the size menu counts are right, and an unknown size is in none`, `${sizesSaid}` === `${sizesAre}` && sizesSaid[1] + sizesSaid[2] === units.length - count((u) => u.rows == null), [sizesSaid, sizesAre]);
    check(`${name}: so are the location menu's`, `${placesSaid}` === `${placesAre}`, [placesSaid, placesAre]);
    await page.selectOption("#f-rows", { index: 3 });
    await page.selectOption("#f-geo", { index: 1 });
    const both = count((u) => big(1000)(u) && u.geo), line2 = await text("#count");
    check(`${name}: both together leave the right datasets, and the list says so`, both > 0 && line2.startsWith(`${both} datasets`) && line2.includes("with 1,000 rows or more, with locations"), [both, line2]);
    check(`${name}: the button says how many are on, and "Reset" shows without changing the bar`, (await text("#morebtn")).includes(" (2)") && (await page.locator("#reset").isVisible()) && (await box(still0)).height === thin.height, await box(still0));
    check(`${name}: the open filters cause no sideways scroll`, (await sideways()) <= 0, await sideways());
    await shot("more-filters");
    if (phone) {
      await page.touchscreen.tap(still.x + 8, still.y + still.height - 8);
      check(`${name}: a tap on the map closes it`, await shut());
      await page.evaluate(() => scrollTo(0, 0));
      if (await page.locator(".shut").isVisible()) await page.locator(".shut").click();
    } else {
      await page.focus("#f-geo");
      await page.keyboard.press("Escape");
      check(`${name}: Escape closes it and goes back to the button`, (await shut()) && (await page.evaluate(() => document.activeElement.id)) === "morebtn");
      await page.keyboard.press("Enter");
      for (const id of ["f-refreshed", "f-downloads", "f-rows", "f-geo"]) {
        await page.keyboard.press("Tab");
        check(`${name}: Tab goes to ${id} in the open box`, !(await shut()) && (await page.evaluate(() => document.activeElement.id)) === id);
      }
      await page.keyboard.press("Tab");
      check(`${name}: and the next one leaves it and closes it`, await shut(), await page.evaluate(() => document.activeElement.id));
      if (await shut()) await page.click("#morebtn");
      const wasOpen = !(await shut());
      await page.mouse.click(still.x + 30, still.y + still.height - 30);
      check(`${name}: so does a click on the map`, wasOpen && (await shut()));
    }
    check(`${name}: closed, the filters stay on and the button still says so`, (await text("#morebtn")).includes(" (2)") && (await page.inputValue("#f-rows")) === "3");
    await page.click("#reset");
    check(`${name}: "Reset" clears them too`, !(await text("#morebtn")).includes("(") && (await page.inputValue("#f-rows")) === "0" && (await page.inputValue("#f-geo")) === "0" && (await page.locator("#reset").isHidden()));
    if (!phone) {
      // Everything on at once, at its widest: one row, nothing over its neighbour, and the same height as before.
      for (const w of [801, 870, 871, 900, 1000, 1270, 1331]) {
        await page.setViewportSize({ width: w, height });
        const before = await box("#ticks");
        await page.click("#morebtn");
        await page.selectOption("#f-rows", { index: 2 });
        await page.selectOption("#f-downloads", { index: 1 });
        const after = await box("#ticks"), menu = await box("#extra"), row = [await box("#morebtn"), await box("#by"), await box("#mode"), await box("#reset")];
        const clear = row[0].x + row[0].width <= row[1].x && row[2].x + row[2].width <= row[3].x && row[3].x + row[3].width <= w && (await page.evaluate(() => document.querySelector("#by").scrollWidth <= document.querySelector("#by").clientWidth));
        check(`${name}: at ${w} px the bar stays one row, its parts don't touch, and the box is in the window`, before.height <= 40 && after.height === before.height && menu.x + menu.width <= w && clear, [before, after, menu, row]);
        check(`${name}: at ${w} px "Reset" is right after the colour menu`, row[3].x - row[2].x - row[2].width <= 20, row);
        await page.click("#reset");
      }
      // A window made narrow and wide again keeps the choices and puts everything back.
      await pick("#f-rows", { index: 2 });
      await page.setViewportSize({ width: 600, height });
      await page.locator(".top #morebtn").waitFor({ timeout: 3000 }).catch(() => {}); // the page hears of the new size a frame later
      const narrow = await page.evaluate(() => [!!document.querySelector(".top #morebtn"), !!document.querySelector(".tools #mode"), document.querySelector("#morebtn").textContent]);
      await page.setViewportSize({ width, height });
      await page.locator("#ticks #morebtn").waitFor({ timeout: 3000 }).catch(() => {}); // the page hears of the new size a frame later
      const wide = await page.evaluate(() => [!!document.querySelector("#ticks #morebtn"), !!document.querySelector("#ticks #mode"), document.querySelector("#morebtn").textContent]);
      check(`${name}: made narrow and wide again, the controls move and the filter stays on`, `${narrow}` === "true,true,Filter (1)" && `${wide}` === "true,true,Filter datasets (1)", [narrow, wide]);
      await page.click("#reset");
      await page.setViewportSize({ width, height });
    }
  }
  await page.selectOption("#mode", "downloads");
  const unknown = units.some((u) => u.downloads == null);
  check(`${name}: "too new or unknown" is hollow in the key`, (await page.locator("#key .hollow").count()) === (unknown ? 1 : 0) || !unknown);
  await shot("downloads");
  await page.selectOption("#mode", "rows");
  const bands = [0, 100, 1e3, 1e4, 1e5].filter((b, i, all) => units.some((u) => u.rows >= b && !(u.rows >= all[i + 1]))).length;
  check(`${name}: the key for size names every band in use, and "unknown" is hollow`, (await page.locator("#key li").count()) === bands + units.some((u) => u.rows == null) && (await page.locator("#key .hollow").count()) === +units.some((u) => u.rows == null), await text("#key"));
  // A big dataset must not get the pale colour.
  const colours = await page.evaluate(() => [...document.querySelectorAll("#key li")].map((li) => [li.textContent, li.firstChild.style.background]));
  check(`${name}: 100,000 rows or more has the strongest colour`, colours.some(([t, c]) => t === "100,000 or more" && c.includes("--b4")), colours);
  // Its bands have the longest names. The key may not grow a line for them.
  const sizeKey = await box(".tools");
  await page.selectOption("#mode", "refreshed");
  check(`${name}: the key for size is no taller than the one for dates`, sizeKey.height <= (await box(".tools")).height, sizeKey);
  await page.selectOption("#mode", "rows");
  await shot("rows");
  await page.selectOption("#mode", "downloads");

  // A search word goes into the box as it is written on its button, and finds what the singular finds.
  await page.fill("#q", "planted"); // the first search loads the column names, and they change the counts
  check(`${name}: the column names load for a search`, await soon(() => document.querySelector("#res").innerText.includes("Column: ")));
  await page.fill("#q", "");
  for (const b of await page.locator("#words [data-q]").all()) {
    if (!(await b.isVisible())) continue;
    const says = await b.innerText(), found = async () => (await text("#count")).split(" ")[0];
    await b.click();
    const got = [await page.inputValue("#q"), await b.getAttribute("aria-pressed"), await found()];
    await page.fill("#q", says.replace(/s$/, ""));
    const one = await found();
    check(`${name}: "${says}" is searched as written and finds what the singular finds`, got[0] === says && got[1] === "true" && +got[2] > 0 && got[2] === one, [got, one]);
    await page.fill("#q", says);
    await b.click();
    check(`${name}: pressing "${says}" again clears it`, (await page.inputValue("#q")) === "" && (await b.getAttribute("aria-pressed")) === "false");
  }

  // The "Browse" menu: each order puts its most first, its number is the one in the row, and a search keeps title matches first.
  await open("");
  await page.locator("#bars [data-c]").nth(1).click();
  const inCategory = await text("#count");
  const line = {};
  for (const by of ["downloads", "rows", "refreshed"]) {
    await page.selectOption("#view", by);
    const shown = await page.locator("#res [data-key]").evaluateAll((l) => l.map((x) => [x.dataset.key, x.querySelector("b").textContent]));
    const of = (key) => units.find((u) => u.key === key)[by], best = units.map((u) => u[by]).filter((v) => v != null).sort((a, b) => (a < b) - (a > b));
    check(`${name}: "${by}" lists the most first, with that number in the row`, shown.length === 15 && shown.every(([key, b], i) => of(key) === best[i] && b === (by === "refreshed" ? best[i] : best[i].toLocaleString("en-CA"))), shown);
    line[by] = await text("#since");
    await page.evaluate(() => document.querySelector("#browse").scrollIntoView());
    await shot(`by-${by}`);
  }
  check(`${name}: the line above the list says what the number is`, /downloads/.test(line.downloads) && /rows/.test(line.rows) && /refreshed/.test(line.refreshed), line);
  check(`${name}: leaving the categories clears the chosen one`, inCategory.includes(" in ") && (await page.locator("#count").isHidden()) && (await page.locator("#cats").isHidden()), inCategory);
  await page.selectOption("#view", "rows");
  await page.fill("#q", "tree"); // its titles differ in order by size and by downloads
  await page.waitForTimeout(300);
  const trees = await page.locator("#res li").evaluateAll((l) => l.map((x) => [/^(Tag|Column): /m.test(x.innerText), x.querySelector("[data-key]").dataset.key]));
  const sizes = (other) => trees.filter(([o]) => o === other).map(([, key]) => units.find((u) => u.key === key).rows ?? -1);
  check(`${name}: a search lists title matches first, the largest at the top`, !trees[0][0] && trees.every(([o], i) => !i || o >= trees[i - 1][0]) && sizes(false).length > 1 && sizes(false).every((n, i, all) => !i || n <= all[i - 1]), [trees, sizes(false)]);
  await shot("search-rows");
  await page.selectOption("#view", "cat");
  check(`${name}: and going back to the categories keeps the search`, (await page.locator("#cats").isVisible()) && (await page.inputValue("#q")) === "tree");
  check(`${name}: the menu causes no sideways scroll`, (await sideways()) <= 0, await sideways());

  // A word that is only a column name: found once the column names load, and the row says which.
  slow = true;
  await open("");
  await page.fill("#q", "ward");
  const before = parseInt((await text("#count")).replace(",", ""));
  await page.waitForFunction((n) => parseInt(document.querySelector("#count").textContent) > n, before, { timeout: 5000 });
  slow = false;
  const rows = async () => (await page.locator("#more").isVisible()) && (await page.click("#more"), true);
  while (await rows());
  const why = await page.locator("#res li").evaluateAll((l) => l.map((x) => (/^(Tag|Column): /m.exec(x.innerText) ?? ["Title"])[0].trim()));
  const order = ["Title", "Tag:", "Column:"];
  check(`${name}: title matches first, then tags, then columns`, why.includes("Column:") && why.every((w, i) => !i || order.indexOf(w) >= order.indexOf(why[i - 1])), why);
  await page.evaluate(() => (document.querySelector("#left").scrollTop = 0, scrollTo(0, 0)));
  await shot("search");

  // A dataset opened while the column names load stays open, and the search catches up when it closes.
  slow = true;
  await open("");
  await page.fill("#q", "ward");
  await page.locator("#res [data-key]").first().click();
  await page.waitForTimeout(1500);
  slow = false;
  check(`${name}: late column names don't close an open dataset`, await page.locator("#panel .title").isVisible());
  await page.locator(phone ? ".shut" : "#back").click();
  await page.waitForTimeout(200);
  check(`${name}: and the search then includes them`, parseInt(await text("#count")) > before, await text("#count"));

  if (phone) {
    // A linked dataset opens before the fonts arrive: the card is measured again once its title has re-wrapped.
    await page.route("**/*.woff2", async (r) => (await new Promise((done) => setTimeout(done, 800)), r.continue()));
    const room = async () => { const g = await box("#panel .go"); return height - g.y - g.height; };
    const gaps = [];
    for (const u of units.filter((u) => u.title.length > 60).slice(0, 8)) {
      await page.goto("about:blank");
      await page.goto(home + "#" + u.id, { waitUntil: "commit" });
      await title();
      await page.waitForFunction(() => document.fonts.status === "loaded" && document.fonts.check("800 18px Overpass"));
      await page.waitForTimeout(400);
      gaps.push(await room());
    }
    await page.unroute("**/*.woff2");
    check(`${name}: a late font doesn't cut the card short or leave a gap`, gaps.every((g) => g >= 9 && g <= 12), gaps);
  }

  // Links.
  const series = units.find((u) => u.ids);
  await open("#" + series.ids[0]);
  check(`${name}: a series member's link opens its dot`, (await title()) === series.title);
  check(`${name}: and the address keeps the member's id`, page.url().endsWith("#" + series.ids[0]), page.url());
  if (!phone) {
    const next = page.locator("#panel .rel:not(.fam) [data-key]").first(), to = await next.innerText();
    await next.click();
    await page.waitForFunction((t) => document.querySelector("#panel .title")?.innerText === t, to);
    await page.goBack();
    await page.waitForFunction((t) => document.querySelector("#panel .title")?.innerText === t, series.title);
    check(`${name}: Back returns to it`, true);
  }
  const survey = units.find((u) => u.programme === "Edmonton Insight Community"), loner = units.find((u) => !u.programme);
  await open("#" + survey.id);
  await title();
  const note = await page.locator("#surveylist").count(), listed = await page.locator("#surveylist ~ .rel [data-key]").count();
  await open("#" + loner.id);
  await title();
  check(`${name}: an Insight Community survey says its list is made another way, and another dataset doesn't`, note === 1 && listed === 10 && (await page.locator("#surveylist").count()) === 0, [note, listed]);
  await open("#" + series.ids[0]);
  await title();
  check(`${name}: the City button leads to the dataset in the link`, (await page.locator("#panel .go").getAttribute("href")).endsWith(series.ids[0]));
  await page.evaluate((id) => (location.hash = id), series.id);
  check(`${name}: and follows the address to another member`, await soon((id) => document.querySelector("#panel .go").href.endsWith(id), series.id));
  for (const [id, r] of removed) {
    await open("#" + id);
    await page.locator("#notice").waitFor({ timeout: 5000 });
    const said = await text("#notice");
    check(`${name}: ${id} says ${r.now ? "it is a " + r.now : "when it was last seen"}`, said.includes(r.now ?? r.last_seen) && said.includes(r.title), said);
    await shot(`gone-${id}`);
  }
  await open("#zzzz-9999");
  await page.locator("#notice").waitFor({ timeout: 5000 });
  check(`${name}: an unknown id says so`, (await text("#notice")).includes("zzzz-9999"));

  // The saved list, with a dataset removed from its own details while only the list is shown; and one that left the map.
  const close = () => page.locator(phone ? ".shut" : "#back").click();
  const lit = () => page.locator("#res li").count();
  await page.evaluate((k) => localStorage.setItem("landscape-saved", JSON.stringify([k, "gone00000000"])), units[0].key);
  await open("");
  await page.click("#open");
  check(`${name}: a saved dataset that left the map is mentioned`, (await text("#mine")).includes("no longer on the map"));
  await page.click("[data-act=only]");
  await page.locator("#mine .mine [data-key]").first().click();
  await title();
  await page.locator("#panel .save").first().click();
  await close();
  await page.waitForTimeout(150);
  check(`${name}: removing the last saved dataset brings everything back`, (await page.locator("body.only").count()) === 0 && (await lit()) > 1, await lit());
  const other = await context.newPage();
  await other.goto(home);
  await other.evaluate((k) => localStorage.setItem("landscape-saved", JSON.stringify([k])), units[1].key);
  check(`${name}: a list changed in another tab is picked up`, await soon(() => document.querySelector("#open")?.innerText.includes("1 dataset")));
  await other.close();
  await page.evaluate(() => localStorage.clear());

  // Failed loads say so, and the message stays.
  await page.route("**/panels/*.json", (r) => r.abort());
  await page.route("**/removed.json", (r) => r.abort());
  const quiet = errors.length;
  await open("");
  await page.evaluate((id) => (location.hash = id), units[0].id);
  await page.waitForTimeout(400);
  check(`${name}: details that don't load say so`, (await page.locator("#notice").isVisible()) && (await text("#notice")).includes("didn't load"));
  await open("#zzzz-9999");
  await page.locator("#notice").waitFor({ timeout: 5000 });
  check(`${name}: a missing list of former datasets isn't taken as "no such dataset"`, (await text("#notice")).includes("didn't load"), await text("#notice"));
  await page.unroute("**/panels/*.json");
  await page.unroute("**/removed.json");
  errors.length = quiet;

  // The colour menu can change before the data arrives.
  await page.route("**/map.json", async (r) => (await new Promise((done) => setTimeout(done, 500)), r.continue()));
  await page.goto("about:blank");
  await page.goto(home, { waitUntil: "domcontentloaded" });
  await page.selectOption("#mode", "downloads");
  await page.waitForFunction(() => document.querySelector("#asof").textContent !== "…");
  await page.unroute("**/map.json");
  check(`${name}: colours chosen before the data loads are used`, (await text("#key")).includes("250 or more"), await text("#key"));

  // One download of the column names however fast someone types.
  let asks = 0;
  page.on("request", (q) => q.url().endsWith("columns.json") && asks++);
  slow = true;
  await open("");
  await page.locator("#q").pressSequentially("transit", { delay: 20 });
  await page.waitForTimeout(1300);
  slow = false;
  check(`${name}: the column names are downloaded once`, asks === 1, asks);
  if (!phone) {
    const row = page.locator("#res [data-key]").nth(2), key = await row.getAttribute("data-key");
    await row.focus();
    await page.keyboard.press("Enter");
    await title();
    check(`${name}: keyboard focus moves to Back`, await page.evaluate(() => document.activeElement.id === "back"));
    await page.keyboard.press("Enter");
    check(`${name}: and returns to the row`, (await page.evaluate(() => document.activeElement.dataset.key)) === key);
  }

  // The key says there are more names, and its button zooms in far enough to show them.
  await open("");
  const key = async () => [await page.locator(".hidden-names").isVisible(), await page.locator(".shown-names").isVisible(), (await box(".tools")).height], whole = await key();
  check(`${name}: the key says to zoom in for topic names`, whole[0] && !whole[1], whole);
  await page.locator(".names button").focus();
  await page.keyboard.press("Enter");
  const zoomed = await key();
  check(`${name}: one press shows them, and the key says whose they are`, !zoomed[0] && zoomed[1], zoomed);
  check(`${name}: and keyboard focus moves to "All"`, await page.evaluate(() => document.activeElement.dataset.zoom === "0"));
  check(`${name}: and the key keeps its height`, whole[2] === zoomed[2], [whole, zoomed]);
  await page.locator('[data-zoom="0"]').click();
  check(`${name}: "All" brings the hint back`, (await key())[0], await key());

  // The dataset with the most tags: the rest open on request.
  const wordy = units.reduce((a, u) => ((u.tags ?? []).join().length > (a.tags ?? []).join().length ? u : a));
  await open("#" + wordy.id);
  await title();
  const last = wordy.tags.at(-1), tagText = () => page.locator("#panel dl").innerText();
  check(`${name}: long tag lists are cut`, !(await tagText()).endsWith(last) && /\+\d+ more/.test(await tagText()), await tagText());
  const moreTags = page.locator('#panel [aria-controls="moretags"]');
  await moreTags.click();
  check(`${name}: and open in full`, (await tagText()).includes(wordy.tags.join(", ")), await tagText());
  await moreTags.click();
  check(`${name}: and close again`, /\+\d+ more/.test(await tagText()), await tagText());
  if (!phone) {
    const sizes = [(await box("#panel .go")).height, (await box("#panel .save >> nth=0")).height, await page.locator("#panel .title").evaluate((e) => parseFloat(getComputedStyle(e).fontSize))];
    check(`${name}: the details' buttons and title are compact`, sizes[0] <= 36 && sizes[1] <= 32 && sizes[2] <= 20, sizes);
  }

  // The source shows for another publisher's dataset and not for the City's.
  for (const u of [units.find((u) => u.source), units.find((u) => !u.source)]) {
    await open("#" + u.id);
    await title();
    const facts = await page.locator("#panel dl").innerText();
    check(`${name}: ${u.source ? "another publisher is named as the source" : "a City dataset has no source line"}`, u.source ? facts.includes(`Source\n${u.source}`) : !facts.includes("Source\n"), facts);
  }

  // Details: columns, tags and the counterpart line.
  const panels = Object.assign({}, ...(await Promise.all([..."0123456789abcdef"].map((h) => data(`panels/${h}.json`).catch(() => ({}))))));
  const twin = units.find((u) => panels[u.key].counterparts.some((c) => c.look_for)) ?? units.find((u) => panels[u.key].counterparts.length);
  await open("#" + twin.id);
  await title();
  const detail = await page.locator("#panel").innerText();
  check(`${name}: the counterpart line shows`, detail.includes("Also counted by"), detail);
  check(`${name}: tags and columns are listed`, (!twin.tags || detail.includes(twin.tags[0])) && /\d columns?/.test(detail), detail);
  await shot("details");
  check(`${name}: no sideways scroll with details open`, (await sideways()) <= 0, await sideways());

  // The City's maps and charts, and locations: the dataset with the most views, one with maps and charts, and one with neither.
  const count = (u, kind) => panels[u.key].views.filter((v) => v.kind === kind).length;
  const most = units.reduce((a, u) => (panels[u.key].views.length > panels[a.key].views.length ? u : a)), n = panels[most.key].views.length;
  await open("#" + most.id);
  await title();
  const shown = () => page.locator("#panel .views a").evaluateAll((l) => l.filter((a) => a.offsetParent).length);
  check(`${name}: a long list of maps and charts is cut`, n > 6 && (await shown()) === 5, [n, await shown()]);
  await shot("views");
  await page.locator('#panel [aria-controls="moreviews"]').click();
  check(`${name}: and opens in full`, (await shown()) === n, [n, await shown()]);
  check(`${name}: and doesn't scroll sideways`, (await sideways()) <= 0, await sideways());
  await page.locator('#panel [aria-controls="moreviews"]').click();
  check(`${name}: and closes again`, (await shown()) === 5, await shown());
  const both = units.find((u) => u.geo && count(u, "map") && count(u, "chart"));
  await open("#" + both.id);
  await title();
  const said = await page.locator("#panel").innerText(), links = await page.locator("#panel .views a").evaluateAll((l) => l.map((a) => a.href));
  check(`${name}: the City's maps and charts are counted`, said.includes(`The City has ${count(both, "map")} map`) && said.includes(`${count(both, "chart")} chart`), said);
  check(`${name}: and link to the portal`, links.join() === panels[both.key].views.map((v) => `https://data.edmonton.ca/d/${v.id}`).join(), links);
  check(`${name}: and the kind of location is named`, said.includes(`Has locations\n${both.geo[0]}`), said);
  await shot("locations");
  const commas = (n) => n.toLocaleString("en-CA"), rowsOf = (u) => panels[u.key].rows;
  const single = units.find((u) => u.n_members === 1 && rowsOf(u)?.high > 999 && panels[u.key].columns.length > 1),
    range = units.find((u) => u.n_members > 1 && rowsOf(u) && rowsOf(u).low < rowsOf(u).high);
  for (const [u, text] of [[single, `${commas(rowsOf(single).high)} rows, ${panels[single.key].columns.length} columns`],
    [range, `${commas(rowsOf(range).low)} to ${commas(rowsOf(range).high)} rows each`]]) {
    await open("#" + u.id);
    await title();
    const facts = await page.locator("#panel").innerText();
    check(`${name}: the size shows, ${u.n_members > 1 ? "smallest to largest in a series" : "rows and columns"}`, facts.includes(`Size\n${text}`), facts);
    check(`${name}: and doesn't scroll sideways`, (await sideways()) <= 0, await sideways());
  }
  await shot("size");
  await open("#" + units.find((u) => !u.geo && !panels[u.key].views.length).id);
  await title();
  const bare = await page.locator("#panel").innerText();
  check(`${name}: a dataset without them says nothing`, !bare.includes("The City has") && !bare.includes("Has locations"), bare);

  // Families: one ringed dot each until opened (docs/PLAN_family_dots.md). Only `landscape` knows where the dots are, and it hands
  // that to its `over` hook at every draw, so app.js gets a line in front here that keeps a copy. Nothing for tests ships.
  // `press` opens a dot as a reader does: a click, or on a phone a tap that only shows its name (`said`; `held`: what was open then) and a second one.
  const seeDots = async (r) => {
    const res = await r.fetch(), body = await res.text();
    await r.fulfill({ response: res, body: `const plainMap = landscape; landscape = async (o) => (self.L = await plainMap({ ...o, over: (d) => ((self.D = d), o.over(d)) }));
self.tap = (x, y) => { const c = document.querySelector("#map"), b = c.getBoundingClientRect(); c.dispatchEvent(new MouseEvent("click", { clientX: b.left + x, clientY: b.top + y, bubbles: true })); return location.hash.slice(1); };
self.said = () => { const t = document.querySelector("#tip"); return t.hidden || !t.classList.contains("tap") ? null : t.firstChild.textContent; };
self.press = (x, y) => { const held = tap(x, y), name = said(); return { held, said: name, got: name === null ? held : tap(x, y) }; };\n${body}` });
  };
  await page.route("**/js/app.js*", seeDots);
  // Four tabs, a quarter of the work each: in one tab the slow checks take minutes.
  const inTabs = async (fn, arg) => {
    const parts = await Promise.all([0, 1, 2, 3].map(async (part) => {
      const tab = await context.newPage();
      tab.on("pageerror", (e) => errors.push(e.message));
      await tab.emulateMedia({ reducedMotion: "reduce" });
      await tab.route("**/js/app.js*", seeDots);
      await tab.goto(home);
      await tab.waitForFunction(() => document.querySelector("#asof").textContent !== "…" && self.D);
      const out = await tab.evaluate(fn, arg(part));
      await tab.close();
      return out;
    }));
    return parts.reduce((a, b) => Object.fromEntries(Object.keys(a).map((k) => [k, Array.isArray(a[k]) ? [...a[k], ...b[k]] : a[k] + b[k]])));
  }, quarter = (part) => families.filter((_, i) => i % 4 === part);
  const byKey = new Map(units.map((u) => [u.key, u])), kin = (id) => families.find((f) => f.dots.some((k) => byKey.get(k).id === id));
  await open("");
  const closedAll = await page.evaluate((fams) => ({ dots: L.units.filter((u) => D.rep(u) === u).length, rep: fams.every((f) => f.dots.every((k) => D.rep(L.byKey.get(k)).key === f.dots[0])) }), families);
  const underKey = () => page.evaluate(() => {
    const m = document.querySelector("#map").getBoundingClientRect(), key = document.querySelector(".tools").getBoundingClientRect();
    return L.units.filter((u) => { const [x, y] = D.px(D.rep(u)); return x + m.left > key.left - 8 && x + m.left < key.right + 8 && y + m.top > key.top - 8 && y + m.top < key.bottom + 8; }).map((u) => u.title);
  });
  const folded = units.length - families.reduce((n, f) => n + f.dots.length - 1, 0);
  check(`${name}: each family is one dot`, families.length > 0 && closedAll.dots === folded && closedAll.rep, [closedAll, folded]);
  check(`${name}: the key names the ring and covers no dot`, (await text(".ringed")) === (phone ? "Several datasets" : "Several versions or parts") && !(await underKey()).length, await underKey());
  const keyHeights = {};
  for (const mode of ["kind", "downloads", "refreshed", "rows"]) {
    await page.selectOption("#mode", mode);
    const tall = (await box(".tools")).height;
    const without = await page.evaluate(() => { const li = document.querySelector(".ringed"); li.style.display = "none"; const h = document.querySelector(".tools").getBoundingClientRect().height; li.style.display = ""; return h; });
    keyHeights[mode] = [without, tall];
  }
  check(`${name}: the ring's entry doesn't make the key taller`, Object.values(keyHeights).every(([a, b]) => a === b), keyHeights);
  await page.selectOption("#mode", "kind");

  // Every member opens from its link, chosen, with all of its family listed once.
  const wrong = [];
  for (const f of families)
    for (const k of f.dots) {
      if (wrong.length > 4) break; // each one waits 4 seconds
      const u = byKey.get(k);
      await page.evaluate((id) => (location.hash = id), u.id);
      const good = await soon(([title, k, n]) => {
        const rows = [...document.querySelectorAll("#panel .fam [data-key]")];
        return document.querySelector("#panel .title")?.textContent === title && rows.length === n && rows.filter((b) => b.ariaCurrent === "true").map((b) => b.dataset.key).join() === k;
      }, [u.title, k, f.dots.length]);
      const keys = await page.locator("#panel .fam [data-key]").evaluateAll((l) => l.map((b) => b.dataset.key));
      if (!good || `${keys}` !== `${f.dots}`) wrong.push(u.title);
    }
  check(`${name}: every family member opens from its link with its family listed`, !wrong.length, wrong);

  // Where dots end up, and clicks 12 px off them, in 8 directions, for every family.
  await page.emulateMedia({ reducedMotion: "reduce" }); // opens at once, so 81 families don't wait for 81 animations
  await open("");
  const near = await inTabs(async (fams) => {
    const c = document.querySelector("#map"), out = { clicks: 0, chose: 0, left: [], overlap: [], off: [] };
    const real = performance.now.bind(performance);
    let later = 0; // the page's clock jumps ahead after each opening, so its guard against double-clicks is over
    performance.now = () => real() + later;
    for (const f of fams) {
      const us = f.dots.map((k) => L.byKey.get(k));
      await L.select(us[0]);
      later += 1000;
      const r = c.getBoundingClientRect();
      us.forEach((u, i) => {
        const [x, y] = D.px(u);
        if (x < 0 || y < 0 || x > r.width || y > r.height) out.off.push(u.title);
        for (const v of us.slice(i + 1)) if (Math.hypot(x - D.px(v)[0], y - D.px(v)[1]) < 15) out.overlap.push(u.title);
      });
      for (const u of us)
        for (let a = 0; a < 8; a++) {
          const held = us.find((v) => v !== u);
          L.select(held); // so a click on this one chooses it, and doesn't close the family
          later += 1000;
          const [x, y] = D.px(u), X = x + 12 * Math.cos((a * Math.PI) / 4), Y = y + 12 * Math.sin((a * Math.PI) / 4);
          const closes = Math.hypot(D.px(held)[0] - X, D.px(held)[1] - Y) < 14; // right on the chosen dot, which closes the family
          press(X, Y);
          out.clicks++;
          out.chose += u.id === location.hash.slice(1);
          if (!us.some((m) => m.id === location.hash.slice(1)) && (location.hash.length > 1 || !closes)) out.left.push([u.title, location.hash]);
        }
    }
    L.select(null);
    return out;
  }, quarter);
  check(`${name}: an open family's dots don't overlap and stay on the map`, !near.overlap.length && !near.off.length, near);
  check(`${name}: a click 12 px off a member's dot never opens another dataset`, near.clicks > 1000 && near.chose > near.clicks * 0.7 && !near.left.length, near);

  // The dots the thin lines lead to make room too: each opens by a click on it, and still none by a click just off a member's dot.
  const led = await inTabs(async (fams) => {
    const c = document.querySelector("#map"), out = { tried: 0, blocked: [], close: [], under: [], beside: 0, left: [] };
    const phone = innerWidth < 800;
    const real = performance.now.bind(performance);
    let later = 0;
    performance.now = () => real() + later;
    const click = (x, y) => ((later += 1000), press(x, y));
    for (const f of fams) {
      const us = f.dots.map((k) => L.byKey.get(k)), u = us[0];
      await L.select(u);
      const keys = (await (await fetch(`panels/${u.key[0]}.json`)).json())[u.key].neighbours.map((n) => n.key), linked = [...new Set(keys.map((k) => D.rep(L.byKey.get(k))))];
      for (const v of linked) {
        const [x, y] = D.px(v), away = (w) => Math.hypot(D.px(w)[0] - x, D.px(w)[1] - y);
        out.tried++;
        if (us.some((w) => away(w) < 27) || linked.some((w) => w !== v && away(w) < 20)) out.close.push(v.title);
        const { held, said, got } = click(x, y);
        if (got !== v.id || (phone && (held !== u.id || !said?.startsWith(v.title)))) out.blocked.push([u.title, v.title, said]);
        await L.select(u);
      }
      const [x, y] = D.px(us[1]);
      for (let a = 0; a < 8; a++) {
        const got = click(x + 12 * Math.cos((a * Math.PI) / 4), y + 12 * Math.sin((a * Math.PI) / 4)).got;
        out.beside++;
        if (got && !us.some((m) => m.id === got)) out.left.push(us[1].title); // nothing: nearest the chosen dot, which closes the family
        await L.select(u);
      }
    }
    if (innerWidth < 800)
      for (const k of fams.flatMap((f) => f.dots)) { // every member: only a few have a linked dot near the sheet
        await L.select(null), scrollTo(0, 0);
        await L.select(L.byKey.get(k));
        const top = document.querySelector("#panel").getBoundingClientRect().top - c.getBoundingClientRect().top;
        for (const n of (await (await fetch(`panels/${k[0]}.json`)).json())[k].neighbours) if (D.px(D.rep(L.byKey.get(n.key)))[1] > top) out.under.push([k, n.key]);
      }
    L.select(null);
    return out;
  }, quarter);
  check(`${name}: with a family open, every linked dot has room and opens by a click`, led.tried > 500 && !led.blocked.length && !led.close.length, led);
  if (phone) check(`${name}: none of them is under the sheet`, !led.under.length, led.under);
  check(`${name}: with them there, a click 12 px off a member's dot stays in the family`, led.beside > 600 && !led.left.length, led);

  // A double-click where the first click makes things move: a linked dot goes back to its own place, and zoomed in, the map slides to a dot by its edge.
  const twice = async ([fams, zoomed]) => {
    const c = document.querySelector("#map"), out = { tried: 0, slid: 0, strays: [] }, real = performance.now.bind(performance);
    let later = 0;
    performance.now = () => real() + later;
    for (const f of fams) {
      const us = f.dots.map((k) => L.byKey.get(k));
      await L.select(us[0]);
      const r = c.getBoundingClientRect(), keys = [...document.querySelectorAll("#panel .rel:not(.fam) [data-key]")].map((b) => b.dataset.key);
      for (const v of zoomed ? us.slice(1) : new Set(keys.map((k) => D.rep(L.byKey.get(k))))) {
        await L.select(us[0]);
        const [x, y] = D.px(v), b = c.getBoundingClientRect(), click = () => c.dispatchEvent(new MouseEvent("click", { clientX: b.left + x, clientY: b.top + y, bubbles: true }));
        if (x < 0 || y < 0 || x > r.width || y > r.height) continue;
        later += 1000;
        if (innerWidth < 800) click(); // its name; the next one opens it
        click();
        if (location.hash.slice(1) !== v.id) continue; // another check's business
        if (zoomed) await new Promise((done) => setTimeout(done, 20)); // the map slides once its details are here
        const now = c.getBoundingClientRect();
        out.tried++;
        out.slid += Math.hypot(D.px(v)[0] + now.left - x - b.left, D.px(v)[1] + now.top - y - b.top) > 46;
        click();
        if (location.hash.slice(1) !== v.id) out.strays.push([us[0].title, v.title, location.hash]);
      }
    }
    L.select(null);
    return out;
  };
  const back = await inTabs(twice, (part) => [quarter(part), false]);
  check(`${name}: a double-click on a linked dot that made room opens it and nothing else`, back.tried > 500 && !back.strays.length, [back.tried, back.strays.length, back.strays.slice(0, 4)]);
  for (let i = 0; i < 4; i++) await page.click('[data-zoom="1.6"]');
  const slide = await page.evaluate(twice, [families, true]);
  check(`${name}: nor does a double-click on a member by the map's edge leave it, zoomed in`, slide.slid > 2 && !slide.strays.length, [slide.tried, slide.slid, slide.strays.length, slide.strays.slice(0, 4)]);

  // Zoomed in, a linked dot that is in view stays in view.
  const unseen = await page.evaluate(async ([fams, phone]) => {
    const c = document.querySelector("#map"), out = { tried: 0, moved: 0, gone: [] };
    for (const [i, u] of L.units.entries()) {
      if (i % 3 || (!phone && !fams.some((f) => f.dots.includes(u.key)))) continue; // on a computer only a family's linked dots move
      await L.select(u);
      const r = c.getBoundingClientRect(), low = Math.min(r.height, phone ? document.querySelector("#panel").getBoundingClientRect().top - r.top : Infinity), at = D.px(u);
      const linked = [...document.querySelectorAll("#panel .rel:not(.fam) [data-key]")].map((b) => D.rep(L.byKey.get(b.dataset.key))), to = linked.map((v) => D.px(v)), seen = ([x, y]) => x >= 0 && x <= r.width && y >= 0 && y <= low;
      const member = fams.find((f) => f.dots.includes(u.key));
      if (member && member.dots[0] !== u.key) continue; // its first dot stays put, so the map's own shift can be read off it
      await L.select(null);
      const now = D.px(u), dx = at[0] - now[0], dy = at[1] - now[1];
      linked.forEach((v, j) => {
        const [x, y] = D.px(v), own = [x + dx, y + dy];
        if (!seen(own)) return;
        out.tried++;
        out.moved += Math.hypot(own[0] - to[j][0], own[1] - to[j][1]) > 2;
        if (!seen(to[j])) out.gone.push([u.title, v.title, own, to[j]]);
      });
    }
    return out;
  }, [families, phone]);
  check(`${name}: zoomed in, a linked dot in view isn't moved out of it`, unseen.tried > 50 && unseen.moved > 10 && !unseen.gone.length, [unseen.tried, unseen.moved, unseen.gone.length, unseen.gone.slice(0, 4)]);
  await open("");

  // A phone has no hover, so while any dataset is open there, only it, its family and the dots its lines lead to take taps.
  if (phone) {
    const lone = units.filter((u) => !families.some((f) => f.dots.includes(u.key))).map((u) => u.key);
    const locking = async ([lone, fams, every, part]) => {
      const c = document.querySelector("#map"), out = { sets: 0, tried: 0, blocked: [], close: [], under: [], other: 0, opened: [], empty: 0, stayed: [], own: [], names: 0, unnamed: [], out: [], onto: [], hides: 0, could: 0 };
      const real = performance.now.bind(performance);
      let later = 0;
      performance.now = () => real() + later;
      const click = (x, y) => { const b = c.getBoundingClientRect(); later += 1000; c.dispatchEvent(new MouseEvent("click", { clientX: b.left + x, clientY: b.top + y, bubbles: true })); return location.hash.slice(1); };
      const all = [...lone, ...fams.map((f) => f.dots[0])];
      for (const [i, k] of all.entries()) {
        if (i % 4 !== part) continue;
        const u = L.byKey.get(k), us = (fams.find((f) => f.dots[0] === k)?.dots ?? [k]).map((m) => L.byKey.get(m));
        await L.select(null), scrollTo(0, 0); // where a reader starts; further down, less of the map is under the card
        await L.select(u);
        const near = (await (await fetch(`panels/${k[0]}.json`)).json())[k].neighbours.map((n) => D.rep(L.byKey.get(n.key))), linked = [...new Set(near)];
        const top = document.querySelector("#panel").getBoundingClientRect().top - c.getBoundingClientRect().top, far = (v, x, y) => Math.hypot(D.px(v)[0] - x, D.px(v)[1] - y);
        out.sets++;
        for (const v of [...us, ...linked]) if (D.px(v)[1] > top) out.under.push([u.title, v.title]);
        if (us.length === 1 && (i % 3 === 0 || every))
          for (const v of linked) {
            const [x, y] = D.px(v);
            out.tried++;
            if (far(u, x, y) < 27 || linked.some((w) => w !== v && far(w, x, y) < 20)) out.close.push(v.title);
            later += 1000;
            const { held, said, got } = press(x, y);
            if (got !== v.id || held !== u.id || !said?.startsWith(v.title)) out.blocked.push([u.title, v.title, said]);
            await L.select(u);
          }
        // One tap after another, without opening any: each name shows, in view, off its own dot, and what it hides of the rest is counted.
        if (us.length > 1 || i % 3 === 0 || every) {
          const all = [...us.filter((v) => v !== u), ...linked], m = c.getBoundingClientRect();
          for (const v of all) {
            const [x, y] = D.px(v);
            if (click(x, y) !== u.id || !said()?.startsWith(v.title)) { out.unnamed.push([u.title, v.title, said()]), await L.select(u); continue; }
            out.names++;
            const t = document.querySelector("#tip").getBoundingClientRect(), on = (w, by) => { const [a, b] = D.px(w); return a + m.left > t.left - by && a + m.left < t.right + by && b + m.top > t.top - by && b + m.top < t.bottom + by; };
            if (t.left < m.left || t.right > m.right || t.top < Math.max(0, m.top) || t.bottom > document.querySelector("#panel").getBoundingClientRect().top) out.out.push([u.title, v.title, t.top, t.bottom]);
            if (on(v, 5)) out.onto.push([u.title, v.title]);
            out.could += all.length, out.hides += [u, ...all].filter((w) => w !== v && on(w, 5)).length;
          }
          await L.select(u);
        }
        if (i % 5) continue; // the rest of the map, for one dataset in five
        const dots = L.units.filter((v) => D.rep(v) === v && !us.includes(v) && !linked.includes(v)), spots = dots.map((v) => D.px(v));
        for (const [x, y] of spots) {
          if ([...us, ...linked].some((v) => far(v, x, y) < 24)) continue; // 22, and a click is cut to whole pixels
          out.other++;
          if (click(x, y) !== u.id || said() !== null) (out.opened.push([u.title, location.hash]), await L.select(u));
        }
        for (let x = 5; x < c.clientWidth; x += 60)
          for (let y = 5; y < c.clientHeight; y += 60) {
            if (us.some((v) => far(v, x, y) < 47) || [...linked, ...dots].some((v) => far(v, x, y) < 24)) continue;
            out.empty++;
            if (click(x, y)) out.stayed.push(u.title);
            await L.select(u);
          }
        if (click(...D.px(u))) out.own.push(u.title);
      }
      L.select(null);
      return out;
    };
    const lock = await inTabs(locking, (part) => [lone, families, !!process.env.ALL, part]); // ALL=1 taps every dataset's linked dots, not one in three
    console.log(`     ${name}: ${JSON.stringify(lock, (k, v) => (Array.isArray(v) ? v.length : v))}`);
    const some = (l) => [l.length, l.slice(0, 5)];
    check(`${name}: with a dataset of no family open, every linked dot has room, a tap names it and a second opens it`, lock.tried > 1500 && !lock.blocked.length && !lock.close.length, [lock.tried, some(lock.blocked), some(lock.close)]);
    check(`${name}: one tap after another names every related dataset and family member, and the first stays open`, lock.names > 2000 && !lock.unnamed.length, [lock.names, some(lock.unnamed)]);
    check(`${name}: a name is in view and off its own dot, and hides few of the others`, !lock.out.length && !lock.onto.length && lock.hides < lock.could * 0.04, [some(lock.out), some(lock.onto), lock.hides, lock.could]);
    check(`${name}: none of those is under the sheet`, !lock.under.length, some(lock.under));
    check(`${name}: a tap on any other dot does nothing`, lock.other > 10000 && !lock.opened.length, [lock.other, some(lock.opened)]);
    await pick("#f-downloads", { index: 2 });
    const grey = await page.evaluate(async (keys) => {
      const c = document.querySelector("#map"), out = { taps: 0, lost: [] }, real = performance.now.bind(performance);
      let later = 0;
      performance.now = () => real() + later;
      for (const k of keys) {
        const u = L.byKey.get(k);
        await L.select(u);
        const near = [...document.querySelectorAll("#panel .rel:not(.fam) [data-key]")].map((b) => D.rep(L.byKey.get(b.dataset.key))), far = (v, x, y) => Math.hypot(D.px(v)[0] - x, D.px(v)[1] - y);
        for (const [x, y] of L.units.filter((v) => D.rep(v) === v).map((v) => D.px(v))) {
          if ([u, ...near].some((v) => far(v, x, y) < 24)) continue;
          const b = c.getBoundingClientRect();
          later += 1000;
          out.taps++;
          c.dispatchEvent(new MouseEvent("click", { clientX: b.left + x, clientY: b.top + y, bubbles: true }));
          if (location.hash.slice(1) !== u.id) (out.lost.push([u.title, location.hash]), await L.select(u));
        }
      }
      L.select(null);
      return out;
    }, lone.filter((_, i) => i % 50 === 0));
    check(`${name}: nor does a tap on a dot a filter greys out`, grey.taps > 3000 && !grey.lost.length, [grey.taps, some(grey.lost)]);
    await page.click("#reset");
    check(`${name}: a tap on empty map, or on the dataset itself, closes it`, lock.empty > 1000 && !lock.stayed.length && !lock.own.length, [lock.empty, some(lock.stayed), some(lock.own)]);
  }

  await page.emulateMedia({ reducedMotion: "no-preference" });
  await open("");
  // They start from under the family's dots, so a second click just after choosing a member must not open one on its way out.
  const passing = await page.evaluate(async (fams) => {
    const c = document.querySelector("#map"), out = { clicks: 0, left: [] }, real = performance.now.bind(performance);
    let later = 0;
    performance.now = () => real() + later;
    for (const f of fams) {
      const us = f.dots.map((k) => L.byKey.get(k));
      for (let a = 0; a < 4; a++) {
        await L.select(us[0]);
        later += 1000;
        await L.select(us[1]);
        const [x, y] = D.px(us[1]), b = c.getBoundingClientRect();
        c.dispatchEvent(new MouseEvent("click", { clientX: b.left + x + 8 * Math.cos((a * Math.PI) / 2), clientY: b.top + y + 8 * Math.sin((a * Math.PI) / 2), bubbles: true }));
        out.clicks++;
        if (!us.some((m) => m.id === location.hash.slice(1))) out.left.push(us[1].title);
      }
    }
    L.select(null);
    return out;
  }, families);
  check(`${name}: nor does a second click while they are still moving`, passing.clicks > 300 && !passing.left.length, passing);

  // By mouse or touch: open, choose another, a near miss, close, a double-click.
  const hit = ([x, y]) => (phone ? page.touchscreen.tap(x, y) : page.mouse.click(x, y));
  const spot = (k, dx = 0, dy = 0) => page.evaluate(([k, dx, dy]) => { const r = document.querySelector("#map").getBoundingClientRect(), [x, y] = D.px(L.byKey.get(k)); return [x + r.left + dx, y + r.top + dy]; }, [k, dx, dy]);
  const pressed = async (k) => { await hit(await spot(k)); if (phone) await page.waitForTimeout(300), await hit(await spot(k)); }; // on a phone the first tap is its name
  const now = async () => ((await page.locator("#panel .title").isVisible()) ? await title() : null), settle = () => page.waitForTimeout(800);
  for (const [what, id] of [["on one spot", "i4z4-cnw9"], ["scattered", "c5sm-a7kb"]]) {
    const f = kin(id);
    await open("");
    await hit(await spot(f.dots[0]));
    await settle();
    const names = f.dots.map((k) => byKey.get(k).title), first = await now();
    await shot(`family-${what.replaceAll(" ", "-")}`);
    await pressed(f.dots[1]);
    await settle();
    check(`${name}, ${what}: one click opens the family, and the next chooses another member`, first === names[0] && (await now()) === names[1], [first, await now()]);
    // 30 px from the family, where another dataset's dot is within its usual reach.
    const miss = await page.evaluate((keys) => {
      const c = document.querySelector("#map").getBoundingClientRect(), us = keys.map((k) => L.byKey.get(k)), lines = document.querySelectorAll("#panel .rel:not(.fam) [data-key]"),
        led = [...lines].map((b) => D.rep(L.byKey.get(b.dataset.key))), rest = L.units.filter((u) => D.rep(u) === u && !us.includes(u)), away = (u, x, y) => Math.hypot(D.px(u)[0] - x, D.px(u)[1] - y);
      for (const m of us) for (let a = 0; a < 32; a++) {
        const [x, y] = D.px(m), X = x + 30 * Math.cos((a * Math.PI) / 16), Y = y + 30 * Math.sin((a * Math.PI) / 16);
        if (document.elementFromPoint(c.left + X, c.top + Y)?.id === "map" && us.every((u) => away(u, X, Y) > 24) && led.every((u) => away(u, X, Y) > 11) && rest.some((u) => away(u, X, Y) < 15)) return [c.left + X, c.top + Y];
      }
    }, f.dots);
    if (miss) await hit(miss), await settle();
    check(`${name}, ${what}: a near miss changes nothing`, !!miss && (await now()) === names[1], [miss, await now()]);
    await hit(await spot(f.dots[1]));
    await settle();
    check(`${name}, ${what}: the chosen dot again closes it`, (await now()) === null && (await page.evaluate((k) => D.rep(L.byKey.get(k)).key, f.dots[1])) === f.dots[0], await now());
    const at = await spot(f.dots[0]);
    await hit(at), await page.waitForTimeout(100), await hit(at), await settle();
    check(`${name}, ${what}: a double-click leaves it open`, (await now()) === names[0], await now());
    await hit(phone ? await spot(f.dots[0]) : at);
    await settle();
    check(`${name}, ${what}: a second click in the same place closes it`, (await now()) === null, await now());
  }

  // A dataset with no family: on a phone it holds the map until closed, on a computer another dot still opens.
  {
    const k = units.find((u) => u.title === "Local Food - Edmonton Insight Community").key, own = byKey.get(k).title;
    const pick = () => page.evaluate((k) => {
      const c = document.querySelector("#map").getBoundingClientRect(), u = L.byKey.get(k), far = (v, x, y) => Math.hypot(D.px(v)[0] - x, D.px(v)[1] - y),
        led = [...document.querySelectorAll("#panel .rel:not(.fam) [data-key]")].map((b) => D.rep(L.byKey.get(b.dataset.key))), rest = L.units.filter((v) => D.rep(v) === v && v !== u && !led.includes(v)),
        seen = (x, y) => document.elementFromPoint(c.left + x, c.top + y)?.id === "map", at = (v) => D.px(v), out = {};
      out.other = rest.map(at).find(([x, y]) => seen(x, y) && [u, ...led].every((v) => far(v, x, y) > 50));
      [out.linked, out.linked2] = led.filter((v) => seen(...at(v))).map(at);
      for (let x = 8; x < c.width && !out.empty; x += 8) for (let y = 8; y < c.height; y += 8) if (seen(x, y) && far(u, x, y) > 50 && [...led, ...rest].every((v) => far(v, x, y) > 25)) { out.empty = [x, y]; break; }
      for (const n in out) out[n] = [out[n][0] + c.left, out[n][1] + c.top];
      return out;
    }, k);
    await open("");
    await hit(await spot(k)), await settle();
    const first = await now(), { other } = await pick();
    await hit(other), await settle();
    const then = await now();
    if (!phone) check(`${name}: on a computer another dataset still opens by a click`, first === own && then !== null && then !== own, [first, then]);
    else {
      check(`${name}: a tap opens a dataset, and one on another dot then does nothing`, first === own && then === own, [first, then]);
      await shot("lone");
      const label = () => page.evaluate(() => said()), { linked, linked2, empty } = await pick();
      await hit(linked), await settle();
      const one = [await label(), await now()];
      await shot("name");
      await hit(linked2), await settle();
      const two = [await label(), await now()];
      check(`${name}: a tap on a linked dot shows its name, and one on the next shows that, with the dataset still open`, one[0] && two[0] && one[0] !== two[0] && one[1] === own && two[1] === own, [one, two]);
      await page.click('[data-zoom="1.6"]'), await page.click('[data-zoom="0"]');
      check(`${name}: zooming keeps the name`, (await label()) === two[0], await label());
      await hit(empty), await settle();
      check(`${name}: a tap on empty map takes the name away first`, (await label()) === null && (await now()) === own, [await label(), await now()]);
      await hit(linked), await settle();
      await page.locator("#tip").tap({ timeout: 3000 }).catch(() => {}), await settle();
      const led = await now();
      check(`${name}: a tap on the name opens its dataset`, led !== null && one[0].startsWith(led) && (await label()) === null, [one, led]);
      const ledKey = units.find((u) => page.url().endsWith("#" + u.id)).key;
      await hit(await spot(ledKey)), await settle();
      check(`${name}: a tap on the dataset itself closes it`, (await now()) === null, await now());
      const middle = await spot(k);
      await hit(middle), await page.waitForTimeout(100), await hit(middle), await settle();
      check(`${name}: a double tap leaves it open`, (await now()) === own, await now());
      await hit((await pick()).empty), await settle();
      check(`${name}: a tap on empty map closes it`, (await now()) === null, await now());
      // A mouse in a narrow window has hover, so there one click opens.
      await hit(await spot(k)), await settle();
      await page.mouse.click(...(await pick()).linked), await settle();
      const byMouse = await now();
      check(`${name}: with a mouse, one click on a linked dot opens it`, byMouse !== null && byMouse !== own, byMouse);
      await page.locator(".shut").click();
      // So has a pen that reports it: it moves over the map before it touches down and as it lifts. Another pen taps like a finger.
      const pen = (to, hovers) => page.evaluate(([x, y, hovers]) => {
        const c = document.querySelector("#map"), on = { pointerId: 7, pointerType: "pen", clientX: x, clientY: y, bubbles: true }, fire = (t) => c.dispatchEvent(new PointerEvent(t, on));
        if (hovers) fire("pointermove");
        fire("pointerdown"), fire("pointerup"), c.dispatchEvent(new MouseEvent("click", on));
        if (hovers) fire("pointermove");
      }, [...to, hovers]);
      const penned = [];
      for (const hovers of [false, true]) {
        await hit(await spot(k)), await settle();
        await pen((await pick()).linked, hovers), await settle();
        penned.push(await now());
        await page.locator(".shut").click();
      }
      check(`${name}: a pen that hovers opens a linked dot at once, and one that doesn't shows its name`, penned[0] === own && penned[1] !== null && penned[1] !== own, penned);
      // A name whose dot has left the view is gone, so it doesn't take the tap that closes the dataset.
      await hit(await spot(k)), await settle();
      await hit((await pick()).linked), await settle();
      const before = await label();
      for (let i = 0; i < 8 && (await label()) !== null; i++) await page.click('[data-zoom="1.6"]');
      const gone = await label(), bare = (await pick()).empty;
      if (bare) await hit(bare), await settle();
      check(`${name}: with the named dot out of view, one tap on empty map closes the dataset`, before !== null && gone === null && !!bare && (await now()) === null, [before, gone, bare, await now()]);
      await open("");
      // Zoomed in, a dot by the map's edge moves to the middle as it opens, so the second half of a double tap lands on empty map.
      for (let i = 0; i < 4; i++) await page.click('[data-zoom="1.6"]');
      const edge = await page.evaluate((fams) => {
        const c = document.querySelector("#map").getBoundingClientRect(), dots = L.units.filter((v) => D.rep(v) === v), at = (v) => D.px(v);
        const u = dots.find((v) => {
          const [x, y] = at(v), to = c.width / 2; // it lands at 'to', and what is now at x + (x - to) comes under the finger
          return !fams.some((f) => f.dots.includes(v.key)) && (x < 20 || x > c.width - 20) && x > 2 && x < c.width - 2 && document.elementFromPoint(c.left + x, c.top + y)?.id === "map" &&
            dots.every((w) => w === v || Math.hypot(at(w)[0] - x, at(w)[1] - y) > 15) && dots.every((w) => w === v || Math.hypot(at(w)[0] - (2 * x - to), at(w)[1] - y) > 30);
        });
        return u && { key: u.key, title: u.title, at: [at(u)[0] + c.left, at(u)[1] + c.top] };
      }, families);
      if (edge) await hit(edge.at), await page.waitForTimeout(150);
      const slid = edge ? Math.abs((await spot(edge.key))[0] - edge.at[0]) : 0;
      if (edge) await hit(edge.at), await settle();
      check(`${name}: a double tap at the map's edge, where opening moves the map, leaves it open`, slid > 100 && (await now()) === edge.title, [edge, slid, await now()]);
    }
  }

  // The second half of a double-click does nothing, off the dot's middle while the others move out past it, or when opening moves the map.
  const strays = [];
  let tried = 0;
  for (const [dx, dy] of [[8, 0], [-8, 0], [0, 8], [0, -8]]) {
    const f = kin("i4z4-cnw9");
    await open("");
    const at = await spot(f.dots[0], dx, dy);
    await hit(at), await page.waitForTimeout(90);
    if (!page.url().endsWith("#" + byKey.get(f.dots[0]).id)) continue; // another dataset's dot is nearer there
    tried++;
    await hit(at), await settle();
    if ((await now()) !== byKey.get(f.dots[0]).title) strays.push([dx, dy, await now()]);
  }
  check(`${name}: nor does a double-click off the middle of its dot`, tried > 0 && !strays.length, [tried, strays]);
  if (!phone) {
    const f = kin("i4z4-cnw9"), m = await box("#map");
    await open("");
    await hit(await spot(f.dots[0])), await settle(); // so its details are here already
    await page.locator("#back").click();
    for (let i = 0; i < 4; i++) await page.click('[data-zoom="1.6"]');
    for (let i = 0; i < 12; i++) { // drag its dot to 12 px from the left edge
      const [x] = await spot(f.dots[0]), by = Math.max(-500, Math.min(500, m.x + 12 - x));
      if (Math.abs(by) < 1) break;
      await page.mouse.move(m.x + m.width / 2, m.y + 300), await page.mouse.down(), await page.mouse.move(m.x + m.width / 2 + by, m.y + 300, { steps: 3 }), await page.mouse.up();
    }
    for (let i = 0; i < 12; i++) {
      const [, y] = await spot(f.dots[0]), by = Math.max(-250, Math.min(250, m.y + 300 - y));
      if (Math.abs(by) < 1) break;
      await page.mouse.move(m.x + 400, m.y + 300), await page.mouse.down(), await page.mouse.move(m.x + 400, m.y + 300 + by, { steps: 3 }), await page.mouse.up();
    }
    const at = await spot(f.dots[0]);
    await hit(at), await page.waitForTimeout(150);
    const slid = (await spot(f.dots[0]))[0] - at[0];
    await hit(at), await settle();
    check(`${name}: nor one at the map's edge, where opening moves the map`, at[0] - m.x < 24 && slid > 100 && (await now()) === byKey.get(f.dots[0]).title, [at, slid, await now()]);
  }

  // Leaving a family offers the way back, and choosing any of its members ends that.
  const tight = kin("i4z4-cnw9"), outside1 = units.find((u) => !families.some((f) => f.dots.includes(u.key)));
  await open("#" + byKey.get(tight.dots[1]).id);
  await title();
  await page.evaluate((id) => (location.hash = id), outside1.id);
  await soon((t) => document.querySelector("#panel .title")?.innerText === t, outside1.title);
  const backTo = page.locator("#panel .backto"), offered = (await backTo.count()) && (await backTo.innerText());
  if (phone) await shot("family-back");
  await page.evaluate((id) => (location.hash = id), byKey.get(tight.dots[2]).id);
  await soon((t) => document.querySelector("#panel .title")?.innerText === t, byKey.get(tight.dots[2]).title);
  const gone = await backTo.count();
  await page.evaluate((id) => (location.hash = id), outside1.id);
  await soon((t) => document.querySelector("#panel .title")?.innerText === t, outside1.title);
  if (phone) await page.locator(".handle").click();
  await backTo.click();
  await soon((t) => document.querySelector("#panel .title")?.innerText === t, byKey.get(tight.dots[2]).title);
  check(`${name}: after leaving a family, one press goes back to the member you left`, `${offered}`.startsWith(`Back to the ${tight.dots.length} `) && gone === 0 && (await title()) === byKey.get(tight.dots[2]).title, [offered, gone, await title()]);

  // Colours and filters with families closed. The ring takes the colour of its largest member that passes, and a click opens one that passes.
  const dotColours = (ks) => page.evaluate((ks) => {
    const c = document.querySelector("#map"), s = devicePixelRatio, px = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    return ks.map((k) => {
      const [x, y] = D.px(L.byKey.get(k)), i = 4 * (Math.round(y * s) * c.width + Math.round(x * s));
      return "#" + [...px.slice(i, i + 3)].map((v) => v.toString(16).padStart(2, "0")).join("");
    });
  }, ks);
  const colourOf = (v) => page.evaluate((v) => css(v), v);
  const age = (u) => Math.round((Date.parse(date) - Date.parse(u.refreshed)) / 864e5);
  const bandOf = {
    downloads: (u) => [25, 50, 100, 250].filter((b) => u.downloads >= b).length,
    refreshed: (u) => [1095, 365, 31, 7].filter((d) => age(u) <= d).length,
    rows: (u) => [100, 1e3, 1e4, 1e5].filter((b) => u.rows >= b).length,
  };
  // Families with no other dot near, and the names left out, so the pixel in the middle of a dot is that dot's own.
  await page.route("**/names.json", (r) => r.fulfill({ json: [] }));
  await open("");
  const clear = await page.evaluate((fams) => {
    const dots = L.units.filter((u) => D.rep(u) === u);
    return fams.map((f) => f.dots[0]).filter((k) => { const [x, y] = D.px(L.byKey.get(k)); return dots.every((u) => u.key === k || Math.hypot(D.px(u)[0] - x, D.px(u)[1] - y) > (D.closed(u) ? 10 : 6)); });
  }, families);
  const fam = families.filter((f) => clear.includes(f.dots[0])), firsts = fam.map((f) => f.dots[0]), members = (f) => f.dots.map((k) => byKey.get(k));
  // Which of them don't have the colour they should.
  const off = async (want) => {
    const saw = await dotColours(firsts), out = [];
    for (const [i, f] of fam.entries()) if (saw[i] !== (await colourOf(want(f)))) out.push([byKey.get(firsts[i]).title, saw[i], want(f)]);
    return out;
  };
  const byType = await off((f) => ["--k0", "--k1", "--k2"][{ Surveys: 1, Census: 2 }[byKey.get(f.dots[0]).category] ?? 0]);
  check(`${name}: a family's type colour is its first member's`, fam.length >= (phone ? 5 : 50) && !byType.length, [fam.length, byType]);
  for (const mode of ["downloads", "refreshed", "rows"]) {
    await page.selectOption("#mode", mode);
    const bad = await off((f) => `--b${Math.max(...members(f).map(bandOf[mode]))}`);
    check(`${name}: by ${mode}, a family has its largest member's colour`, !bad.length, bad);
  }
  const small = (u) => u.rows != null && u.rows < 100;
  const mixed = fam.find((f) => members(f).some(small) && !small(members(f)[0]));
  await page.selectOption("#f-rows", "1", { force: true });
  const lone = members(mixed).filter(small);
  check(`${name}: with "Under 100 rows" on, a family with one shows in that colour`, (await dotColours([mixed.dots[0]]))[0] === (await colourOf("--b0")), [members(mixed).map((u) => u.rows), await dotColours([mixed.dots[0]])]);
  await hit(await spot(mixed.dots[0]));
  await settle();
  check(`${name}: and a click opens the member that passes`, (await now()) === lone[0].title, [await now(), lone[0].title]);
  await hit(await spot(mixed.dots[0]));
  await settle();
  if (phone) {
    check(`${name}: and a tap there then names that dot, though the filter leaves it out`, (await now()) === lone[0].title && (await page.evaluate(() => said())) === members(mixed)[0].title, await now());
    await hit(await spot(lone[0].key)), await settle();
    check(`${name}: and one on the open member closes it`, (await now()) === null, await now());
    const there = await spot(mixed.dots[0]);
    await page.mouse.click(...there), await settle();
    const opened = await now();
    await page.mouse.move(...(await spot(mixed.dots[0], 1))), await page.mouse.move(...(await spot(mixed.dots[0])));
    const offer = await page.locator("#tip").innerText();
    await page.mouse.click(...(await spot(mixed.dots[0]))), await settle();
    check(`${name}: with a mouse, a second click there closes it, as its label says`, opened === lone[0].title && offer.includes("click again to close") && (await now()) === null, [opened, offer, await now()]);
  } else check(`${name}: and a second click there closes it, though that dot is one the filter leaves out`, (await now()) === null, await now());
  await page.selectOption("#f-rows", "0", { force: true });
  await page.selectOption("#mode", "kind");
  // Each menu: a family shows if any member passes, and is a small grey dot if none does.
  const passes = { "f-refreshed": (u) => age(u) <= 7, "f-downloads": (u) => u.downloads >= 25, "f-rows": small, "f-geo": (u) => !!u.geo };
  const dimmed = await colourOf("--dim");
  for (const [id, ok] of Object.entries(passes)) {
    await page.selectOption("#" + id, "1", { force: true });
    const saw = await dotColours(firsts), none = fam.map((f) => !members(f).some(ok)), hidden = none.filter(Boolean).length;
    const bad = fam.filter((f, i) => (saw[i] === dimmed) !== none[i]).map((f) => byKey.get(f.dots[0]).title);
    check(`${name}: ${id} keeps a family if any member passes`, !bad.length && hidden < fam.length, [bad, hidden, fam.length]);
    await page.selectOption("#" + id, "0", { force: true });
  }
  // A saved member that isn't the first marks its family's dot, and is what "Show only these" opens.
  const kept = fam.find((f) => f.dots.length > 2), keptOne = byKey.get(kept.dots[2]);
  await page.evaluate((k) => localStorage.setItem("landscape-saved", JSON.stringify([k])), keptOne.key);
  await open("");
  const mark = await colourOf("--mark"), ringed = await page.evaluate(([k, mark]) => {
    const c = document.querySelector("#map"), g = c.getContext("2d"), s = devicePixelRatio, [x, y] = D.px(L.byKey.get(k)), want = [1, 3, 5].map((i) => parseInt(mark.slice(i, i + 2), 16));
    let n = 0;
    for (let a = 0; a < 24; a++) { const p = g.getImageData(Math.round((x + 10.4 * Math.cos((a * Math.PI) / 12)) * s), Math.round((y + 10.4 * Math.sin((a * Math.PI) / 12)) * s), 1, 1).data; n += want.every((v, i) => Math.abs(p[i] - v) < 90); }
    return n;
  }, [kept.dots[0], mark]);
  check(`${name}: a saved member marks its family's dot`, ringed >= 16, ringed);
  await page.click("#open");
  await page.click("[data-act=only]");
  const onlyGrey = (await dotColours([kept.dots[0]]))[0] === dimmed;
  await page.evaluate(() => scrollTo(0, 0));
  await hit(await spot(kept.dots[0]));
  await settle();
  check(`${name}: "Show only these" keeps its family, and a click opens the saved one`, !onlyGrey && (await now()) === keptOne.title, [onlyGrey, await now()]);
  await page.evaluate(() => localStorage.clear());
  if (!phone) {
    await page.setViewportSize({ width: 1000, height });
    await open("");
    for (const mode of ["kind", "downloads", "refreshed", "rows"]) {
      await page.selectOption("#mode", mode);
      check(`${name}: at 1000 px the key by ${mode} covers no dot`, !(await underKey()).length, [await box(".tools"), await underKey()]);
      await shot(`key-1000-${mode}`);
    }
    await page.setViewportSize({ width, height });
  }
  await page.unroute("**/js/app.js*");
  await page.unroute("**/names.json");

  await open("how.html#exceptions");
  await page.waitForFunction(() => document.querySelectorAll("#near li").length === 5);
  for (const b of await page.locator("#pick button").all()) {
    await b.click();
    check(`${name}: explainer example "${await b.innerText()}" draws`, (await page.locator("#near li").count()) === 5 && (await page.locator("svg#map line").count()) === 5);
  }
  await page.evaluate(() => scrollTo(0, 0));
  await shot("how");
  check(`${name}: no sideways scroll on the explainer`, (await sideways()) <= 0, await sideways());
  await page.locator('a[href="similarity.html"]').click();
  await page.waitForFunction(() => document.querySelectorAll("#meaning li").length === 5);
  for (const b of await page.locator("#pick button").all()) {
    await b.click();
    check(`${name}: how similarity works, ${await b.innerText()}: two lists of five and the map`, (await page.locator("#shared li").count()) === 5 && (await page.locator("#map line").count()) === 5);
  }
  check(`${name}: how similarity works doesn't scroll sideways`, (await sideways()) <= 0, await sideways());
  await shot("similarity");
  check(`${name}: Overpass loaded from the site`, await page.evaluate(() => [...document.fonts].some((f) => f.status === "loaded")));
  check(`${name}: no script errors`, !errors.length, errors);
  check(`${name}: nothing requested from another site`, !outside.length, outside);
  if (stamped) check(`${name}: every script, style and font was asked for by version`, !plain.length, plain);
  await context.close();
};
// 390 x 664: an iPhone's screen between the browser's own bars, where the space is tightest.
await Promise.all([["1280 light", 1280, 800, "light"], ["1280 dark", 1280, 800, "dark"], ["390 light", 390, 664, "light"]].map(run));
await browser.close();
server.close();
console.log(failed ? `${failed} failed` : `all passed (${Object.keys(columns).length} datasets with column names)`);
process.exit(failed ? 1 : 0);
