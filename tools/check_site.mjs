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
const { units, date } = await data("map.json"),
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
  check(`${name}: all three dot colours are on the map`, drawn.every((n) => n > 500), drawn);
  check(`${name}: the footer gives the catalogue date`, (await text(".foot")).includes(`as of ${date}`));
  check(`${name}: no sideways scroll`, (await sideways()) <= 0, await sideways());

  // "Show only" is a thin bar above the map on a computer and three rows above it on a phone. "Reset" doesn't change its size.
  const box = (s) => page.locator(s).boundingBox();
  const bar = await box("#ticks"), map = await box("#map");
  if (phone) {
    const key = await box(".tools"), word = await box(".chips button:first-child");
    check(`${name}: the blue bar is short`, (await box(".top")).height <= 124, await box(".top"));
    // 5 px above and below a word button still presses it: it looks 28 px high, and a thumb needs more.
    const hits = await page.evaluate(({ x, y, height }) => [y - 5, y + height + 5].map((at) => document.elementFromPoint(x + 20, at)?.dataset.q), word);
    check(`${name}: a word button takes taps beyond its edge`, word.height <= 30 && hits.every((q) => q === "building permit"), [word, hits]);
    const browse = await box("#browse h2");
    check(`${name}: "Show only" is above the map, and short`, bar.y + bar.height <= map.y + 1 && bar.height <= 155, [bar, map]);
    const button = await box("#morebtn"), first = await box("#f-refreshed");
    check(`${name}: "More filters" has space under it`, first.y - button.y - button.height >= 5, [button, first]);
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
    await page.locator("#panel .rel [data-key]").first().click();
    await page.waitForTimeout(700);
    const [mapNext, cardNext] = [await box("#map"), await box("#panel")];
    check(`${name}: a similar dataset opens in a short card, and the map moves no further than that needs`, cardNext.height <= 170 && map.y - mapNext.y <= Math.max(0, map.y + map.height - cardNext.y) + 1, [mapNext, cardNext]);
    await page.locator(".shut").click();
    await page.evaluate(() => scrollTo(0, 0));
    const low = await blueDot(0, 1), [seen, sheet] = await tapDot(low), moved = map.y - seen.y, gap = sheet.y - (low[1] - moved);
    check(`${name}: the lowest dot ends just above the card`, moved > 0 && gap >= 18 && gap <= 32, [low, seen, sheet]);
    await shot("low");
    await page.locator(".shut").click();
    await page.evaluate(() => scrollTo(0, 0));
    check(`${name}: the title under the map is in view`, browse.y > map.y + map.height && browse.y + browse.height <= height, [browse, map]);
    check(`${name}: the key is right under the map, and all of both is in view`, Math.abs(key.y - map.y - map.height) <= 1 && key.y + key.height <= height, [key, map]);
  } else {
    check(`${name}: "Show only" is one row above the map`, bar.y + bar.height <= map.y + 1 && bar.height <= 40, bar);
    check(`${name}: the blue bar is thin`, (await box(".top")).height <= 44, await box(".top"));
  }
  await page.selectOption("#mode", "downloads");
  check(`${name}: "Reset" shows and the bar keeps its size`, (await page.locator("#reset").isVisible()) && (await box("#ticks")).height === bar.height, await box("#ticks"));
  const over = await page.evaluate(() => {
    const m = document.querySelector("#f-refreshed").getBoundingClientRect(), r = document.querySelector("#reset").getBoundingClientRect();
    return [document.elementFromPoint(m.right - 12, m.top + 1)?.id, r.top >= document.querySelector("#ticks").getBoundingClientRect().top];
  });
  check(`${name}: and it takes no taps from the menu or the bar above`, over[0] === "f-refreshed" && over[1], over);
  if (!phone) {
    await page.locator("#res [data-key], #bars [data-c]").first().waitFor();
    await page.evaluate((id) => (location.hash = id), units[0].id);
    await title();
    await page.selectOption("#mode", "refreshed");
    check(`${name}: colours change with a dataset open, and it stays open`, (await text("#keyname")) === "Last refreshed" && (await page.locator("#panel .title").isVisible()));
    await page.evaluate(() => (document.querySelector("#left").scrollTop = 300));
    await page.selectOption("#f-downloads", "1");
    check(`${name}: a filter closes the dataset and shows the list from its top`, (await page.locator("#found").isVisible()) && (await page.evaluate(() => document.querySelector("#left").scrollTop)) === 0);
    await page.click("#reset");
    check(`${name}: "Reset" puts everything back`, (await page.locator("#reset").isHidden()) && (await page.inputValue("#mode")) === "kind" && (await page.inputValue("#f-downloads")) === "0");
    await page.selectOption("#mode", "downloads");
  }
  // "More filters": two more rows on a phone, a box over the map on a computer. Closed, it takes no height (the bar's own checks are above).
  await open("");
  {
    const shut = () => page.locator("#extra").isHidden(), still = await box("#map"), thin = await box("#ticks");
    check(`${name}: "More filters" starts closed`, (await shut()) && (await text("#morebtn")).startsWith("More filters") && (await page.getAttribute("#morebtn", "aria-expanded")) === "false");
    await page.click("#morebtn");
    const opened = await box("#extra"), pushed = (await box("#map")).y - still.y;
    check(`${name}: it opens, and ${phone ? "adds two rows" : "the map stays where it was"}`, opened.x >= 0 && opened.x + opened.width <= width && (await page.getAttribute("#morebtn", "aria-expanded")) === "true" && (phone ? pushed > 60 && pushed <= 80 : pushed === 0 && opened.y >= thin.y + thin.height), [opened, pushed]);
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
    check(`${name}: the button says how many are on, and "Reset" shows without changing the bar`, (await text("#morebtn")).startsWith("More filters (2)") && (await page.locator("#reset").isVisible()) && (phone || (await box("#ticks")).height === thin.height), await box("#ticks"));
    check(`${name}: "More filters" causes no sideways scroll`, (await sideways()) <= 0, await sideways());
    await shot("more-filters");
    if (phone) {
      await page.touchscreen.tap(still.x + 20, still.y + 200);
      check(`${name}: a tap on the map leaves its rows open`, !(await shut()));
      await page.evaluate(() => scrollTo(0, 0));
      if (await page.locator(".shut").isVisible()) await page.locator(".shut").click();
      await page.click("#morebtn");
      check(`${name}: the button closes them, and the map goes back`, (await shut()) && (await box("#map")).y === still.y, await box("#map"));
    } else {
      await page.focus("#f-geo");
      await page.keyboard.press("Escape");
      check(`${name}: Escape closes it and goes back to the button`, (await shut()) && (await page.evaluate(() => document.activeElement.id)) === "morebtn");
      await page.keyboard.press("Enter");
      for (const id of ["f-rows", "f-geo"]) {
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
    check(`${name}: closed, the filters stay on and the button still says so`, (await text("#morebtn")).startsWith("More filters (2)") && (await page.inputValue("#f-rows")) === "3");
    await page.click("#reset");
    check(`${name}: "Reset" clears them too`, !(await text("#morebtn")).includes("(") && (await page.inputValue("#f-rows")) === "0" && (await page.inputValue("#f-geo")) === "0" && (await page.locator("#reset").isHidden()));
    if (!phone) {
      // "Reset" may not wrap to a second line. This one choice makes the bar its widest (976 px), which fits beside the list from 1326 px up.
      // Under 900 px the bar may take two rows, but the same number before and after, so the map doesn't move (measured: all but 892 to 897 px).
      for (const w of [801, 820, 870, 890, 900, 975, 1000, 1270, 1320, 1331]) {
        await page.setViewportSize({ width: w, height });
        const before = await box("#ticks");
        await page.click("#morebtn");
        await page.selectOption("#f-rows", { index: 2 });
        const after = await box("#ticks"), menu = await box("#extra");
        check(`${name}: at ${w} px the bar ${w < 900 ? "keeps its height" : "stays one row"} and the box is in the window`, (w < 900 || before.height <= 40) && after.height === before.height && menu.x + menu.width <= w, [before, after, menu]);
        await page.click("#reset");
      }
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
    const next = page.locator("#panel .rel [data-key]").first(), to = await next.innerText();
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
