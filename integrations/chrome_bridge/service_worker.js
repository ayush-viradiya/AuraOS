const HOST_NAME = "com.marklvii.jarvis_chrome";
let nativePort = null;

function connectNative() {
  if (nativePort) return;
  try {
    nativePort = chrome.runtime.connectNative(HOST_NAME);
  } catch (error) {
    scheduleReconnect();
    return;
  }

  nativePort.onMessage.addListener((message) => {
    if (message.type === "command") {
      handleCommand(message);
    }
  });
  nativePort.onDisconnect.addListener(() => {
    nativePort = null;
    scheduleReconnect();
  });
}

function scheduleReconnect() {
  setTimeout(connectNative, 5000);
}

function post(message) {
  if (!nativePort) return false;
  try {
    nativePort.postMessage(message);
    return true;
  } catch (error) {
    return false;
  }
}

function safeTab(tab) {
  return {
    id: tab.id,
    windowId: tab.windowId,
    title: String(tab.title || "").slice(0, 300),
    url: String(tab.url || "").slice(0, 2048),
    active: Boolean(tab.active),
    status: String(tab.status || ""),
  };
}

async function currentTabs() {
  const tabs = await chrome.tabs.query({});
  return tabs.filter((tab) => !tab.incognito && Number.isInteger(tab.id))
    .map(safeTab);
}

async function removeAndVerify(tab) {
  await chrome.tabs.remove(tab.id);
  const remaining = await currentTabs();
  return !remaining.some((item) => item.id === tab.id);
}

function matchingTabs(tabs, requestedUrl) {
  let target;
  try {
    target = new URL(
      /^[a-z][a-z0-9+.-]*:\/\//i.test(requestedUrl)
        ? requestedUrl : `https://${requestedUrl}`
    );
  } catch (error) {
    return [];
  }
  const host = target.hostname.toLowerCase().replace(/^www\./, "");
  const path = target.pathname.replace(/\/+$/, "") || "/";
  return tabs.filter((tab) => {
    try {
      const current = new URL(tab.url);
      if (current.hostname.toLowerCase().replace(/^www\./, "") !== host) {
        return false;
      }
      if (path !== "/" && current.pathname.replace(/\/+$/, "") !== path) {
        return false;
      }
      return !target.search || current.search === target.search;
    } catch (error) {
      return false;
    }
  });
}

// Serialized by executeScript into the isolated main-frame world. Each call
// checks the page and the last position before reading or moving anything.
function checklistViewport(url, previous, moveTo) {
  const position = () => ({ x: scrollX, y: scrollY, height: innerHeight, width: innerWidth });
  const here = position();
  if (document.visibilityState !== "visible" || !document.hasFocus() ||
      location.href !== url || !document.scrollingElement ||
      (previous && Object.keys(here).some(k => here[k] !== previous[k]))) return null;
  if (moveTo !== null) {
    window.scrollTo({ top: moveTo, left: here.x, behavior: "instant" });
    return { position: position() };
  }

  const items = [];
  let partial = false;
  const boxes = document.querySelectorAll('input[type="checkbox"], [role="checkbox"][aria-checked]');
  const hidden = '[hidden],[aria-hidden="true"],[inert],[contenteditable]:not([contenteditable="false"])';
  const normalize = s => String(s || "").replace(/\s+/g, " ").trim();
  function visible(el) {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1 || r.bottom <= 0 || r.right <= 0 ||
        r.top >= innerHeight || r.left >= innerWidth || el.closest(hidden)) return false;
    if (el.checkVisibility && !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
    const x = (Math.max(0, r.left) + Math.min(innerWidth, r.right)) / 2;
    const y = (Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2;
    return el.contains(document.elementFromPoint(x, y));
  }
  function labelText(element) {
    if (!element || element === document.body || element === document.documentElement) return "";
    // Stay within the label or task item. Never read form fields, rich editors,
    // descendants of nested lists or unrelated page text.
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    let text = "";
    for (let i = 0; i < 48 && text.length < 300; i++) {
      const node = walker.nextNode();
      if (!node) break;
      const parent = node.parentElement;
      if (parent.closest("input, textarea, select, button, script, style, [role=textbox]")) continue;
      const nested = parent.closest("li,[role=listitem]");
      if (nested && nested !== element && element.contains(nested)) continue;
      if (visible(parent)) text += " " + node.data.slice(0, 301);
    }
    return normalize(text);
  }

  for (let i = 0; i < boxes.length; i++) {
    if (i >= 600 || items.length >= 100) { partial = true; break; }
    const el = boxes[i];
    if (!visible(el)) continue;
    const checked = el.matches('input[type="checkbox"]')
      ? (el.indeterminate ? "mixed" : String(el.checked)) : el.getAttribute("aria-checked");
    if (!["true", "false"].includes(checked)) { partial = true; continue; }
    let text = normalize(el.getAttribute("aria-label"));
    if (!text && el.labels?.length) text = labelText(el.labels[0]);
    if (!text && el.getAttribute("aria-labelledby")) {
      const id = el.getAttribute("aria-labelledby").trim().split(/\s+/)[0];
      text = labelText(document.getElementById(id));
    }
    if (!text && el.matches('[role="checkbox"]')) text = labelText(el);
    if (!text) {
      const item = el.closest("li,[role=listitem],.task-list-item");
      if (item && item.querySelectorAll('input[type="checkbox"], [role="checkbox"]').length === 1) {
        text = labelText(item);
      }
    }
    if (!text || text.length > 300) partial = true;
    if (text) {
      const box = el.getBoundingClientRect();
      items.push({ text: text.slice(0, 300), completed: checked === "true",
                   x: box.left + here.x, y: box.top + here.y });
    }
  }
  return { position: here, items, partial, bottom: document.scrollingElement.scrollHeight - innerHeight };
}

let readingChecklist = false;

async function readChecklist() {
  if (readingChecklist) return { status: "failed", reason: "A checklist scan is already running." };
  readingChecklist = true;
  let original, documentId, origin, position;
  const changed = "The focused tab, page or scroll position changed. Checklist scan stopped.";
  async function inspect(moveTo = null) {
    const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    if (!tab?.active || tab.incognito || tab.pendingUrl || !Number.isInteger(tab.id) ||
        !/^https?:\/\//i.test(tab.url) || tab.status !== "complete") return null;
    const win = await chrome.windows.get(tab.windowId);
    if (!win.focused || win.type !== "normal" || win.incognito) return null;
    if (!original) original = tab;
    if (tab.id !== original.id || tab.windowId !== original.windowId || tab.url !== original.url) return null;
    const target = { tabId: original.id };
    if (documentId) target.documentIds = [documentId];
    const [frame] = await chrome.scripting.executeScript({
      target, func: checklistViewport, args: [original.url, position || null, moveTo],
    });
    if (!frame?.result || (documentId && frame.documentId !== documentId)) return null;
    documentId = frame.documentId;
    position = frame.result.position;
    if (!origin) origin = position;
    return frame.result;
  }

  try {
    const rows = new Map();
    let pages = 0, partial = false, restored = true;
    try {
      while (pages < 5) {
        const page = await inspect();
        if (!page) return { status: "failed", reason: changed };
        pages++;
        partial ||= page.partial || origin.y > 1;
        for (const entry of page.items) {
          const key = entry.text.toLowerCase();
          const prior = rows.get(key);
          if (prior) {
            // Only an adjacent viewport's overlap at the same document
            // position can be treated as an unambiguous repeat.
            if (prior.page !== pages - 1 || prior.text !== entry.text ||
                prior.completed !== entry.completed ||
                Math.abs(prior.x - entry.x) > 1 || Math.abs(prior.y - entry.y) > 1) {
              partial = true;
            }
            prior.completed &&= entry.completed;
            prior.page = pages;
          } else if (rows.size < 100) {
            rows.set(key, { ...entry, page: pages });
          } else partial = true;
        }
        if (position.y >= page.bottom - 1) break;
        if (!documentId || pages >= 5 || rows.size >= 100) { partial = true; break; }
        const y = position.y;
        const next = Math.min(page.bottom, y + Math.floor(position.height * 0.8));
        if (!await inspect(next)) return { status: "failed", reason: changed };
        if (position.y <= y) { partial = true; break; }
        await new Promise(resolve => setTimeout(resolve, 100));
      }
    } finally {
      // Never overwrite a user's movement or scroll a newly selected document.
      if (origin && position.y !== origin.y) {
        restored = Boolean(await inspect(origin.y)) && Math.abs(position.y - origin.y) <= 1;
      }
    }
    if (!restored) return { status: "failed", reason: changed };
    if (!rows.size) return { status: "failed", reason: "No visible labeled checkboxes found." };
    const items = [...rows.values()].map(({ text, completed }) => ({ text, completed }));
    return { status: "done", items, pages, partial };
  } catch {
    return { status: "failed", reason: "Cannot read this tab. Focus a normal webpage and click the AuraOS bridge icon to grant tab access." };
  } finally {
    readingChecklist = false;
  }
}

async function handleCommand(command) {
  let result;
  try {
    if (command.action === "read_checklist") {
      result = await readChecklist();
    } else if (command.action === "list_tabs") {
      const tabs = await currentTabs();
      result = { status: "done", verified: true, tabs };
    } else if (command.action === "create_tab") {
      const url = new URL(command.url);
      if (!["http:", "https:"].includes(url.protocol)) {
        throw new Error("only HTTP and HTTPS pages can be opened");
      }
      const tab = await chrome.tabs.create({
        url: url.href,
        active: command.active !== false,
      });
      const confirmed = await chrome.tabs.get(tab.id);
      result = {
        status: "done",
        verified: true,
        evidence: "Chrome confirmed the new tab exists",
        tab: safeTab(confirmed),
      };
    } else if (command.action === "navigate_active") {
      const url = new URL(command.url);
      if (!["http:", "https:"].includes(url.protocol)) {
        throw new Error("only HTTP and HTTPS pages can be opened");
      }
      const [active] = await chrome.tabs.query({
        active: true,
        lastFocusedWindow: true,
      });
      if (!active || !Number.isInteger(active.id)) {
        throw new Error("there is no active Chrome tab to navigate");
      }
      const tab = await chrome.tabs.update(active.id, { url: url.href });
      const confirmed = await chrome.tabs.get(tab.id);
      result = {
        status: "done",
        verified: true,
        evidence: "Chrome confirmed the active tab and its current URL",
        tab: safeTab(confirmed),
      };
    } else if (command.action === "close_tab") {
      const tabs = await currentTabs();
      let matches;
      if (Number.isInteger(command.tab_id)) {
        const selected = tabs.find((tab) => tab.id === command.tab_id);
        matches = selected && (!command.url ||
          matchingTabs([selected], String(command.url)).length > 0)
          ? [selected] : [];
      } else {
        matches = matchingTabs(tabs, String(command.url || ""));
      }
      if (matches.length === 0) {
        result = { status: "failed", reason: "no open tab matches the requested tab ID or URL" };
      } else if (matches.length > 1) {
        result = {
          status: "ask",
          reason: "multiple tabs match; no tab was closed",
          candidates: matches.map(({ id, title, url }) => ({ id, title, url })),
        };
      } else {
        const target = matches[0];
        const closed = await removeAndVerify(target);
        result = !closed
          ? { status: "unverified", reason: "Chrome did not confirm the tab closed", tab: target }
          : { status: "done", verified: true, closed: target };
      }
    } else if (command.action === "close_active") {
      const [active] = await chrome.tabs.query({
        active: true,
        lastFocusedWindow: true,
      });
      if (!active || active.incognito || !Number.isInteger(active.id)) {
        result = { status: "failed", reason: "no active regular Chrome tab was found" };
      } else {
        const closed = await removeAndVerify(active);
        result = !closed
          ? { status: "unverified", reason: "Chrome did not confirm the active tab closed", tab: safeTab(active) }
          : { status: "done", verified: true, closed: safeTab(active) };
      }
    } else if (command.action === "inspect_dom" || command.action === "click_dom") {
      const [active] = await chrome.tabs.query({
        active: true,
        lastFocusedWindow: true,
      });
      if (!active || active.incognito || !Number.isInteger(active.id)) {
        result = { status: "failed", reason: "no active regular Chrome tab was found" };
      } else {
        const query = String(command.query || "").trim().toLowerCase();
        const roleFilter = String(command.role || "").trim().toLowerCase();
        const doClick = command.action === "click_dom";
        const [execRes] = await chrome.scripting.executeScript({
          target: { tabId: active.id },
          args: [query, roleFilter, doClick],
          func: (q, rf, clickNow) => {
            const sel = 'button,a[href],input:not([type="hidden"]),select,textarea,[role="button"],[role="link"],[role="tab"],[role="menuitem"],[role="checkbox"],[role="switch"],[role="searchbox"],[role="textbox"]';
            const norm = (s) => String(s || "").replace(/\s+/g, " ").trim().toLowerCase();
            const items = [];
            for (const el of document.querySelectorAll(sel)) {
              const st = window.getComputedStyle(el);
              const r = el.getBoundingClientRect();
              if (st.display === "none" || st.visibility === "hidden" || parseFloat(st.opacity || "1") <= 0.05 || r.width < 4 || r.height < 4) continue;
              if (el.disabled || el.getAttribute("aria-disabled") === "true") continue;
              let name = (el.getAttribute("aria-label") || el.innerText || el.textContent || el.getAttribute("title") || el.getAttribute("placeholder") || el.getAttribute("value") || "").replace(/\s+/g, " ").trim();
              if (!name) continue;
              const role = (el.getAttribute("role") || el.tagName).toLowerCase();
              const ctxEl = el.closest("form,nav,header,footer,section,article,main,li,tr,[role='dialog']");
              const ctx = ctxEl ? (ctxEl.getAttribute("aria-label") || ctxEl.tagName.toLowerCase()) : "";
              items.push({ el, role, name: name.slice(0, 120), ctx: ctx.slice(0, 40), rect: { x: r.left, y: r.top, width: r.width, height: r.height } });
            }
            if (!clickNow && !q) {
              return { status: "done", url: location.href, title: document.title, count: items.length, controls: items.slice(0, 50).map(({ el, ...rest }) => rest) };
            }
            const matches = items.filter((it) => {
              if (rf && !it.role.includes(rf)) return false;
              const nl = norm(it.name);
              return nl === q || nl.includes(q);
            });
            if (matches.length === 0) return { status: "failed", reason: `no visible enabled control matched '${q}'` };
            if (matches.length > 1 && !matches.every((m) => norm(m.name) === q) === false && clickNow) {
              const exact = matches.filter((m) => norm(m.name) === q);
              const pool = exact.length ? exact : matches;
              if (pool.length > 1) {
                return { status: "ask", reason: `multiple controls matched '${q}'`, candidates: pool.slice(0, 6).map(({ el, ...rest }) => rest) };
              }
              pool[0].el.scrollIntoView({ block: "center", inline: "center" });
              pool[0].el.click();
              return { status: "done", verified: true, clicked: pool[0].name, role: pool[0].role, url: location.href, title: document.title };
            }
            if (clickNow && matches.length > 1) {
              return { status: "ask", reason: `multiple controls matched '${q}'`, candidates: matches.slice(0, 6).map(({ el, ...rest }) => rest) };
            }
            if (clickNow) {
              matches[0].el.scrollIntoView({ block: "center", inline: "center" });
              matches[0].el.click();
              return { status: "done", verified: true, clicked: matches[0].name, role: matches[0].role, url: location.href, title: document.title };
            }
            return { status: "done", url: location.href, title: document.title, count: matches.length, controls: matches.slice(0, 20).map(({ el, ...rest }) => rest) };
          },
        });
        result = execRes && execRes.result ? execRes.result : { status: "failed", reason: "DOM script returned no result" };
      }
    } else {
      result = { status: "failed", reason: "unknown browser bridge command" };
    }
  } catch (error) {
    result = { status: "failed", reason: String(error).slice(0, 300) };
  }

  post({ type: "response", id: command.id, result });
}

chrome.runtime.onInstalled.addListener(connectNative);
chrome.runtime.onStartup.addListener(connectNative);
chrome.action.onClicked.addListener(connectNative);
