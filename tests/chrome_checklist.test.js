// Offline only. No Chrome process, network, or local user settings are involved.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");

const source = (file, suffix = "") =>
  readFileSync(join(__dirname, "../integrations/chrome_bridge" + suffix, file), "utf8");
const worker = source("service_worker.js");

function fixture({ controls = [], top = 0, height = 1750, interrupt = () => {} } = {}) {
  const tab = { active: true, id: 2, windowId: 1, status: "complete", url: "https://example.com/tasks" };
  const win = { focused: true, type: "normal" };
  const moves = [];
  const hook = { addListener() {} };
  const sandbox = {
    scrollX: 0, scrollY: top, innerWidth: 800, innerHeight: 1000,
    location: { href: tab.url },
    NodeFilter: { SHOW_TEXT: 4 },
    scrollTo({ top, behavior }) {
      assert.equal(behavior, "instant");
      moves.push(top);
      sandbox.scrollY = top;
    },
    chrome: {
      runtime: { onInstalled: hook, onStartup: hook },
      action: { onClicked: hook },
      tabs: { query: async () => [{ ...tab }] },
      windows: { get: async () => win },
      scripting: { executeScript: async ({ target, args, func }) => {
        assert.equal(target.tabId, 2);
        if (moves.length) assert.deepEqual([...target.documentIds], ["a"]);
        return [{ documentId: "a", result: func(...args) }];
      } },
    },
    document: {
      hasFocus: () => win.focused,
      visibilityState: "visible",
      scrollingElement: { scrollHeight: height },
      elementFromPoint: () => true,
      querySelectorAll: () => boxes,
      createTreeWalker: label => {
        let i = 0;
        return { nextNode: () => label.nodes[i++] };
      },
    },
    setTimeout(done) { interrupt(sandbox, tab, win); done(); },
  };
  sandbox.window = sandbox;
  const boxes = controls.map(({ y, text, checked = false, visible = true, mixed = false, role = false }) => ({
    checked, indeterminate: mixed,
    matches: selector => role ? selector.startsWith("[role") : selector.startsWith("input"),
    closest: () => null,
    checkVisibility: () => visible,
    contains: () => true,
    getBoundingClientRect() {
      const top = y - sandbox.scrollY;
      return { top, bottom: top + 20, width: 20, height: 20, left: 10, right: 30 };
    },
    getAttribute: key => ({ "aria-label": text, "aria-checked": String(checked) })[key],
    get value() { throw Error("read a form value"); },
    click() { throw Error("clicked"); },
  }));
  vm.createContext(sandbox);
  vm.runInContext(worker, sandbox);
  return { moves, win, tab, boxes, sandbox, read: async () => {
    await vm.runInContext('nativePort = {postMessage(m) { globalThis.response = m.result }}; handleCommand({action:"read_checklist"})', sandbox);
    return JSON.parse(JSON.stringify(sandbox.response));
  } };
}

test("both extension copies use the same isolated reader and unchanged permissions", () => {
  for (const name of ["service_worker.js", "manifest.json"]) assert.equal(source(name), source(name, "_ext"));
  const manifest = JSON.parse(source("manifest.json"));
  assert.deepEqual(manifest.permissions, ["tabs", "activeTab", "scripting", "nativeMessaging"]);
  assert.equal(manifest.host_permissions, undefined);
  assert.ok(manifest.action.default_title);
});

test("scrolls with overlap, deduplicates, ignores hidden controls and restores", async () => {
  const { read, moves } = fixture({ controls: [
    { text: "Research", y: 50 }, { text: "Hidden", y: 200, visible: false },
    { text: "Read", checked: true, y: 930 }, { text: "Draft", role: true, y: 1450 },
  ] });
  assert.deepEqual(await read(), {
    status: "done", pages: 2, partial: false,
    items: [{ text: "Research", completed: false }, { text: "Read", completed: true },
            { text: "Draft", completed: false }],
  });
  assert.deepEqual(moves, [750, 0]);
});

test("ambiguous repeated labels require review, with any unfinished entry retained", async () => {
  for (const [y, done] of [[200, true], [1150, true], [2600, true], [2500, false]]) {
    const { read } = fixture({ height: 2800, controls: [
      { text: "Practice", y: 100, checked: true }, { text: "Practice", y, checked: done },
    ] });
    const result = await read();
    assert.equal(result.partial, true);
    assert.deepEqual(result.items, [{ text: "Practice", completed: done }]);
  }
});

test("only label text nodes are read and form values are skipped", async () => {
  const { read, boxes } = fixture({ controls: [{ y: 100 }], height: 950 });
  const input = { closest: () => true };
  boxes[0].labels = [{ nodes: [
    { parentElement: input, get data() { throw Error("read the input"); } },
    { parentElement: boxes[0], data: "  Finish   notes " },
  ] }];
  assert.deepEqual((await read()).items, [{ text: "Finish notes", completed: false }]);
});

test("at most five viewports with partial status and original offset restored", async () => {
  const { read, moves } = fixture({ controls: [{ text: "Start", y: 330 }], top: 300, height: 25000 });
  const result = await read();
  assert.equal(result.pages, 5);
  assert.equal(result.partial, true);
  assert.deepEqual(moves, [1100, 1900, 2700, 3500, 300]);
});

test("tab switch, URL change, focus loss or manual scroll interrupts before any further movement", async () => {
  for (const interrupt of [
    (_, tab) => { tab.id++; },
    (_, tab) => { tab.url += "?changed"; },
    s => { s.location.href += "#other"; },
    (_, __, win) => { win.focused = false; },
    s => { s.scrollY += 3; },
    s => { s.scrollX++; },
  ]) {
    const { read, moves } = fixture({ controls: [{ text: "Test", y: 80 }], interrupt });
    assert.equal((await read()).status, "failed");
    assert.deepEqual(moves, [750]);
  }
});

test("unfocused, incognito, restricted, inaccessible and unlabeled pages fail closed", async () => {
  for (const modify of [
    f => { f.win.focused = false; },
    f => { f.tab.incognito = true; },
    f => { f.tab.active = false; },
    f => { f.tab.url = "chrome://settings"; },
    f => { f.sandbox.chrome.scripting.executeScript = async () => { throw Error("denied"); }; },
    f => { f.boxes.length = 0; },
    f => { f.boxes[0].indeterminate = true; },
  ]) {
    const f = fixture({ height: 900, controls: [{ text: "Test", y: 120 }] });
    modify(f);
    const reply = await f.read();
    assert.equal(reply.status, "failed");
    assert.equal(reply.items, undefined);
    assert.deepEqual(f.moves, []);
  }
});
