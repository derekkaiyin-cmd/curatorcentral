// Local check of the built site through a local static server (not file://).
// Usage: node scripts/check_site.mjs http://127.0.0.1:PORT/
// Starts headless Chrome, opens the page at phone width, reads the Chinese view,
// switches to English, reads again, and checks the institution cards are name + link only.
import { spawn } from "node:child_process";

const base = process.argv[2] || "http://127.0.0.1:8765/";
const port = 9377;
const chrome = spawn("google-chrome", [
  "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
  `--remote-debugging-port=${port}`, `--user-data-dir=/tmp/hkpub-check-profile-${Date.now()}`,
  "about:blank",
], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let targets;
for (let i = 0; i < 60; i++) {
  try {
    targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
    if (targets.find((t) => t.type === "page")) break;
  } catch {}
  await sleep(250);
}
const page = targets.find((t) => t.type === "page");
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0;
const pending = new Map();
const responses = [];
const errors = [];
ws.onmessage = (ev) => {
  const msg = JSON.parse(ev.data);
  if (msg.method === "Network.responseReceived") responses.push({ url: msg.params.response.url, status: msg.params.response.status });
  if (msg.method === "Network.loadingFailed") errors.push("load failed: " + msg.params.errorText);
  if (msg.method === "Runtime.exceptionThrown") errors.push("js: " + (msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text));
  if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") errors.push("console error");
  if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
};
const send = (method, params = {}) => new Promise((r) => { const my = ++id; pending.set(my, r); ws.send(JSON.stringify({ id: my, method, params })); });
const evalJs = async (expression) => (await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result?.result?.value;

const snapshot = `(() => {
  const txt = (s) => (document.querySelector(s)?.textContent || "").trim();
  const inst = [...document.querySelectorAll("#institutions a.inst, #institutions .inst")];
  return {
    htmlLang: document.documentElement.lang,
    title: document.title,
    kicker: txt(".kicker"),
    h1: txt("h1"),
    forDate: txt("#forDate"),
    headings: [...document.querySelectorAll("h2")].map((h) => h.textContent.trim()),
    newsLink: (() => {
      const a = document.getElementById("news-link");
      return a ? { href: a.getAttribute("href"), text: a.textContent.trim().replace(/\\s+/g, " ") } : null;
    })(),
    switch: [txt("#btn-today"), txt("#btn-future")],
    categories: [...document.querySelectorAll("#groups button.cat")].map((b) => b.textContent.trim().replace(/\\s+/g, " ")),
    institutions: inst.map((a) => ({ text: a.textContent.trim().replace(/\\s+/g, " "), href: a.getAttribute("href"), tag: a.tagName })),
    institutionChildren: inst.map((a) => [...a.children].map((c) => c.className).join(",")),
    robots: document.querySelector('meta[name="robots"]')?.getAttribute("content") || null,
    warnHidden: document.getElementById("warn")?.hidden,
    langPressed: [document.getElementById("lang-zh")?.getAttribute("aria-pressed"), document.getElementById("lang-en")?.getAttribute("aria-pressed")],
    bodyBg: getComputedStyle(document.body).backgroundColor,
    heroBg: getComputedStyle(document.querySelector(".hero")).backgroundColor,
  };
})()`;

await send("Network.enable");
await send("Runtime.enable");
await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
await send("Page.navigate", { url: base });
await sleep(2500);
await evalJs("try { localStorage.clear(); } catch (e) {}");
await send("Page.navigate", { url: base });
await sleep(2500);
const zh = await evalJs(snapshot);

// Open the first category to confirm the list level works.
await evalJs("document.querySelector('#groups button.cat')?.click()");
await sleep(500);
const zhList = await evalJs("[...document.querySelectorAll('#groups details.item')].length");
await evalJs("document.querySelector('[data-back]')?.click()");
await sleep(300);

await evalJs("document.getElementById('lang-en').click()");
await sleep(600);
const en = await evalJs(snapshot);
await send("Page.reload");
await sleep(2500);
const enReload = await evalJs(snapshot);
await evalJs("document.getElementById('lang-zh').click()");
await sleep(500);
const zhBack = await evalJs(snapshot);

const newsUrl = new URL("news.html", base).href;
await send("Page.navigate", { url: newsUrl });
await sleep(1500);
const newsSnapshot = `(() => {
  const txt = (s) => (document.querySelector(s)?.textContent || "").trim();
  const rows = [...document.querySelectorAll("table.brief-table tbody tr")].map((tr) => [...tr.children].map((td) => td.textContent.trim()));
  return {
    htmlLang: document.documentElement.lang,
    title: document.title,
    kicker: txt(".kicker"),
    h1: txt("h1"),
    briefDate: txt(".brief-date"),
    lead: txt(".brief-lead"),
    headers: [...document.querySelectorAll("table.brief-table th")].map((th) => th.textContent.trim()),
    rowCount: rows.length,
    firstEvent: rows[0]?.[0] || "",
    sourceHrefs: [...document.querySelectorAll("a.source-link")].map((a) => a.getAttribute("href")),
    lastSource: rows[rows.length - 1]?.[1] || "",
    dates: [...document.querySelectorAll("article.brief")].map((a) => a.getAttribute("data-date")),
    calendarDaysWithNews: [...document.querySelectorAll("a.cal-day.has-news, button.cal-day.has-news")].map((b) => b.getAttribute("data-date")),
    calendarHrefs: [...document.querySelectorAll("a.cal-day.has-news")].map((b) => b.getAttribute("href")),
    briefCount: document.querySelectorAll("article.brief").length,
    emptyCalendarDays: document.querySelectorAll(".cal-day[aria-disabled='true']").length,
    robots: document.querySelector('meta[name="robots"]')?.getAttribute("content") || null,
    langPressed: [document.getElementById("lang-zh")?.getAttribute("aria-pressed"), document.getElementById("lang-en")?.getAttribute("aria-pressed")],
  };
})()`;
const newsZh = await evalJs(newsSnapshot);
await evalJs("document.getElementById('lang-en').click()");
await sleep(400);
const newsEn = await evalJs(newsSnapshot);
await evalJs("document.getElementById('lang-zh').click()");
await sleep(300);
await evalJs(`(() => {
  const prev = document.getElementById("cal-prev");
  if (prev) prev.click();
})()`);
await sleep(300);
const earlierHref = await evalJs(`(() => {
  const link = document.querySelector('a.cal-day.has-news[data-date="2026-12-31"]');
  return link ? link.getAttribute("href") : null;
})()`);
if (earlierHref) {
  await send("Page.navigate", { url: new URL(earlierHref, newsUrl).href });
  await sleep(1500);
}
const earlierDay = await evalJs(newsSnapshot);

const out = { base, responses, errors, zh, zhListItemsInFirstCategory: zhList, en, enAfterReload: { htmlLang: enReload.htmlLang, h1: enReload.h1, langPressed: enReload.langPressed }, zhBack: { htmlLang: zhBack.htmlLang, h1: zhBack.h1, headings: zhBack.headings }, newsZh, newsEn, earlierHref, earlierDay };
console.log(JSON.stringify(out, null, 1));
ws.close();
chrome.kill();
process.exit(0);
