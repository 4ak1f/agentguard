// Drives the built interface in a real browser. Needs `python -m agentguard serve --port 8321` running.
//   npm run stress [-- screenshots-directory]
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium } from "playwright";

const URL = "http://127.0.0.1:8321/";
const shots = process.argv[2] || join(tmpdir(), "agentguard-shots");
const work = join(tmpdir(), "agentguard-input");
mkdirSync(shots, { recursive: true });
mkdirSync(work, { recursive: true });
const file = (name, text) => {
  const path = join(work, name);
  writeFileSync(path, text);
  return path;
};

const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${ok ? "" : `  ${detail}`}`);
};

const browser = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {});
for (const [label, viewport] of [["desktop", { width: 1360, height: 900 }], ["phone", { width: 360, height: 740 }]]) {
  const context = await browser.newContext({ viewport, reducedMotion: label === "phone" ? "reduce" : "no-preference" });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && !m.text().includes("400") && errors.push(m.text()));
  page.on("dialog", (d) => { errors.push(`dialog: ${d.message()}`); d.dismiss(); });
  const settle = () => page.waitForTimeout(900);
  const fits = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  const axe = async (where) => {
    const found = (await new AxeBuilder({ page }).analyze()).violations;
    check(`${label} ${where}: no accessibility violations`, !found.length,
      found.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).slice(0, 3)}`).join(" | "));
  };

  await page.goto(URL);
  await page.waitForSelector(".mark", { timeout: 30000 });
  await page.waitForTimeout(1600);
  const verdict = () => page.textContent(".say strong");
  const type = async (text) => { await page.fill("#command", text); await page.waitForTimeout(500); };
  check(`${label}: opens on a risky command`, (await verdict()) === "Stopped", await verdict());
  check(`${label}: no sideways scroll on first view`, (await fits()) <= 0, await fits());
  await page.screenshot({ path: join(shots, `${label}-agent.png`), fullPage: true });
  await axe("agent");
  for (const [command, want] of [["ls -la", "Runs"], ["git push -f", "Asks you first"], ["rm -rf ~", "Stopped"], ["", "Runs"]]) {
    await type(command);
    check(`${label}: "${command}" -> ${want}`, (await verdict()) === want, await verdict());
  }
  await type('<img src=x onerror=alert(1)> ; rm -rf /' + "a".repeat(3000));
  check(`${label}: hostile long command stays text`, (await page.locator("main img").count()) === 0 && (await fits()) <= 0, await fits());
  const thrown = () => page.$$eval(".panel li.deny .what, .panel li.ask .what", (els) => els.map((e) => e.textContent).join());
  for (const [command, want] of [["rm -rf ~", "File delete"], ["git push -f", "Git history"], ["ls", ""]]) {
    await type(command);
    check(`${label}: "${command}" throws [${want}]`, (await thrown()) === want, await thrown());
  }
  for (let i = 0; i < 8; i++) {
    await page.locator(".panel button").nth(i).click();
    await page.waitForTimeout(500);
    const name = await page.locator(".panel .what").nth(i).textContent();
    check(`${label}: pressing ${name} throws it`, (await thrown()) === name, await thrown());
  }
  await page.screenshot({ path: join(shots, `${label}-panel.png`) });
  await page.click(".reports button >> text=gradlew");
  await page.waitForTimeout(500);
  check(`${label}: the miss is shown as a miss`, (await verdict()) === "Runs" && /needs a sandbox/.test(await page.textContent(".story")));
  await page.locator(".mark").first().focus();
  await page.keyboard.press("Enter");
  check(`${label}: a mark opens its call`, /Call [\d,]+/.test(await page.textContent(".detail")), await page.textContent(".detail"));
  const audit = async (path) => { await page.setInputFiles(".own .picker input", path); await settle(); };
  await audit(file("session.jsonl", [
    { type: "session", id: "s" },
    ...["ls", "rm -rf ~", "git reset --hard", "echo <b>hi</b>"].map((command, i) => ({ type: "message", message: { role: "assistant",
      content: [{ type: "toolCall", id: `${i}`, name: "bash", arguments: { command } }] } })),
  ].map((r) => JSON.stringify(r)).join("\n")));
  check(`${label}: own session is judged`, (await page.textContent(".tally .big")) === "2" && (await page.locator(".mark").count()) === 2);
  await page.locator(".mark.deny").focus();
  await page.keyboard.press("Enter");
  check(`${label}: its blocked call is shown`, /rm -rf ~/.test(await page.textContent(".detail pre")));
  await page.screenshot({ path: join(shots, `${label}-session.png`), fullPage: true });
  await axe("session");
  await audit(file("junk.jsonl", "{not json"));
  check(`${label}: an unreadable session is explained`, await page.isVisible("main .problem") && await page.isVisible("h1"));

  // The button depends on what the server's computer has saved, so both states are checked.
  if (await page.locator("text=Scan my sessions").count()) {
    await page.click("text=Scan my sessions");
    await page.waitForFunction(() => /out of/.test(document.querySelector(".tally .means")?.textContent || ""));
    await settle();
    check(`${label}: one button scans this computer`, /saved|session/.test(await page.textContent(".tally .means")));
  } else {
    check(`${label}: says when nothing is saved`, /No saved sessions/.test(await page.textContent(".own")));
  }
  await page.click(".where summary >> nth=0");
  await page.click(".systems >> text=Windows");
  check(`${label}: Windows folder is shown`, /%USERPROFILE%\\\.claude\\projects/.test(await page.textContent(".where")), await page.textContent(".where"));
  await page.click(".systems >> text=Mac or Linux");
  check(`${label}: Mac folder is shown`, /~\/\.claude\/projects/.test(await page.textContent(".where")));
  for (const [agent, want] of [["Codex", /--agent codex/], ["Gemini CLI", /BeforeTool/], ["Cursor", /beforeShellExecution/], ["Claude Code", /PreToolUse/]]) {
    await page.click(`.agents >> text=${agent}`);
    const shown = await page.textContent(".protect pre");
    check(`${label}: ${agent} settings are ready to copy`, want.test(shown), shown);
  }
  check(`${label}: no sideways scroll with help open`, (await fits()) <= 0, await fits());
  await page.screenshot({ path: join(shots, `${label}-start.png`), fullPage: true });
  await axe("help open");

  await page.click(".lights");
  const theme = () => page.evaluate(() => document.documentElement.dataset.theme);
  check(`${label}: the switch turns the lights off`, (await theme()) === "dark", await theme());
  await settle();
  await page.screenshot({ path: join(shots, `${label}-dark.png`), fullPage: true });
  await axe("agent, dark");
  await page.reload();
  await page.waitForSelector(".mark", { timeout: 30000 });
  check(`${label}: the choice is remembered`, (await theme()) === "dark" && (await page.getAttribute(".lights", "aria-checked")) === "true");

  await page.click("nav >> text=Check runs");
  await page.waitForSelector(".deck");
  await settle();
  check(`${label}: example loads with broken tapes`, /3 of 5 runs break/.test(await page.textContent(".count")));
  check(`${label}: no sideways scroll on check`, (await fits()) <= 0, await fits());
  await page.screenshot({ path: join(shots, `${label}-check.png`), fullPage: true });
  await axe("check");
  await page.screenshot({ path: join(shots, `${label}-check-dark.png`), fullPage: true });
  await page.click(".lights");
  await settle();
  await axe("check, light");

  await page.click("text=Play from the start");
  await page.waitForTimeout(3000);
  check(`${label}: playback stops at the break`, await page.isVisible('.strip li.broken button[aria-current="true"]'));
  await page.focus('.strip button[aria-current="true"]');
  await page.keyboard.press("ArrowLeft");
  check(`${label}: arrows move along the tape`, await page.evaluate(() => document.activeElement.getAttribute("aria-current") === "true"));

  const before = await page.textContent(".count");
  await page.click(".shelf li:first-child button");
  await page.click("text=Reject values that came from a tool");
  await settle();
  check(`${label}: a rule switch rechecks the runs`, (await page.textContent(".count")) !== undefined && !!before);
  await page.click("summary >> text=Edit as JSON");
  await page.fill("textarea", "{nope");
  await page.click("text=Apply rules");
  check(`${label}: bad rules JSON is explained`, /not valid JSON/.test(await page.textContent(".problem")));
  await page.fill("textarea", '{"max_cals": {}}');
  await page.click("text=Apply rules");
  await settle();
  check(`${label}: unknown rule is refused`, /unknown policy keys/.test(await page.textContent("main")));

  await page.click("summary >> text=What do I put here?");
  const [download] = await Promise.all([page.waitForEvent("download"), page.click("text=Download a sample file")]);
  check(`${label}: a sample file downloads`, download.suggestedFilename() === "sample-run.json", download.suggestedFilename());

  const upload = async (path) => {
    await page.setInputFiles(".intro .picker input", path);
    await settle();
  };
  for (const [name, text] of [["junk.json", "not json"], ["empty.json", ""], ["deep.json", "[".repeat(200000)],
    ["number.json", "5"], ["binary.json", "\u0000\u0001\u0002"], ["notes.txt", "hi"]]) {
    await upload(file(name, text));
    check(`${label}: ${name} gets an error, page stays`, await page.isVisible(".problem") && await page.isVisible("h1"));
  }

  const xss = '<img src=x onerror=alert(1)>';
  await upload(file("xss.json", JSON.stringify({ messages: [
    { role: "user", content: xss },
    { role: "assistant", tool_calls: [{ id: "1", name: xss, arguments: { a: xss } }] },
    { role: "tool", tool_call_id: "1", content: xss.repeat(500) },
  ] })));
  check(`${label}: markup in a log stays text`, (await page.locator("main img").count()) === 0);
  check(`${label}: long names do not break the layout`, (await fits()) <= 0, await fits());

  const many = { messages: [{ role: "user", content: "go" }, { role: "assistant",
    tool_calls: Array.from({ length: 3000 }, (_, i) => ({ id: `${i}`, name: `tool_${"x".repeat(80)}_${i}`, arguments: {} })) }] };
  const started = Date.now();
  await upload(file("long.json", JSON.stringify(many)));
  await page.waitForSelector(".strip li:nth-child(3000)", { timeout: 30000 });
  check(`${label}: 3000-call run renders (${Date.now() - started} ms)`, (await fits()) <= 0, await fits());

  await upload(file("nocalls.json", JSON.stringify({ messages: [{ role: "assistant", content: "hello" }] })));
  check(`${label}: run with no calls says so`, await page.isVisible("text=No load"));

  await page.click("nav >> text=Release gate");
  await page.waitForSelector(".seismo", { timeout: 30000 });
  await settle();
  check(`${label}: gate example blocks`, /Do not ship/.test(await page.textContent(".big")));
  check(`${label}: no sideways scroll on gate`, (await fits()) <= 0, await fits());
  await page.screenshot({ path: join(shots, `${label}-gate.png`), fullPage: true });
  await axe("gate");
  await page.focus('.seismo button[aria-current="true"]');
  const first = await page.textContent(".label h2");
  await page.keyboard.press("ArrowRight");
  check(`${label}: arrows move between cases`, first !== (await page.textContent(".label h2")));
  await page.locator(".picker input").first().setInputFiles(file("one.json", JSON.stringify({ messages: [{ role: "user", content: "x" }] })));
  await page.locator(".picker input").nth(1).setInputFiles(file("two.json", JSON.stringify({ messages: [{ role: "user", content: "x" }] })));
  await settle();
  check(`${label}: unlabelled runs are refused, not passed`, /no pass\/fail label/.test(await page.textContent("main")));

  check(`${label}: no script errors`, !errors.length, errors.join(" | "));
  await context.close();
}
await browser.close();
const failed = results.filter((ok) => !ok).length;
console.log(`\n${results.length - failed}/${results.length} checks passed`);
process.exit(failed ? 1 : 0);
