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

async function handleCommand(command) {
  let result;
  try {
    if (command.action === "list_tabs") {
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
