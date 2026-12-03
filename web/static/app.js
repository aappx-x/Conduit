"use strict";

const pages = {
  overview: ["Overview", "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z"],
  conversations: ["Conversations", "M4 4h16v13H9l-5 4z M8 9h8 M8 13h5"],
  contacts: ["Contacts", "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M20 21v-2a4 4 0 0 0-3-4 M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M17 3a4 4 0 0 1 0 8"],
  media: ["Media", "M3 4h18v16H3z M3 16l5-5 4 4 3-3 6 5 M16 8h.01"],
  integrations: ["Integrations", "M9 15l6-6 M6 13l-2 2a4 4 0 0 0 6 6l4-4a4 4 0 0 0 0-6 M10 13a4 4 0 0 1 0-6l4-4a4 4 0 0 1 6 6l-2 2"],
  settings: ["Settings", "M4 7h16 M4 17h16 M8 4v6 M15 14v6"]
};
const states = {
  connected: "WhatsApp connected",
  pairing: "Waiting for pairing",
  disconnected: "WhatsApp disconnected",
  unavailable: "Bridge offline"
};
const workspace = document.querySelector("#workspace");
const nav = document.querySelector("#nav");
const indicator = document.querySelector("#connection");
let connection = "unavailable";
let sendControl;
let connectionPanel;
let toastTimer;
let selected = "";
let selectedName = "";

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function icon(key) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", pages[key][1]);
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "1.6");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");
  svg.append(path);
  return svg;
}

function button(label, action, className = "btn") {
  const node = el("button", className, label);
  node.type = "button";
  if (action) node.addEventListener("click", action);
  return node;
}

function toast(message) {
  const node = document.querySelector("#toast");
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { node.hidden = true; }, 5500);
}

async function request(path, params = {}, payload) {
  const query = new URLSearchParams(params).toString();
  const response = await fetch("/api/" + path + (query ? "?" + query : ""), payload ? {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  } : undefined);
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    throw new Error(result.message || "The request failed. Try again.");
  }
  return response;
}

async function data(path, params) {
  return (await request(path, params)).json();
}

async function updateStatus() {
  connection = await data("status").then(result => result.state).catch(() => "unavailable");
  const label = states[connection] || states.unavailable;
  indicator.dataset.state = connection;
  indicator.textContent = label;
  const rail = document.querySelector("#rail-status");
  rail.textContent = label;
  rail.parentElement.dataset.state = connection;
  if (connectionPanel?.isConnected) connectionPanel.textContent = label;
  if (sendControl?.isConnected) sendControl.disabled = connection !== "connected" || sendControl.dataset.pending === "yes";
}

function heading(title, description, action) {
  const head = el("div", "page-head");
  const copy = el("div");
  copy.append(el("h1", "", title), el("p", "muted", description));
  head.append(copy);
  if (action) head.append(action);
  return head;
}

function panel(title, body) {
  const card = el("section", "card");
  const header = el("div", "panel-head");
  header.append(el("h2", "", title));
  card.append(header, body);
  return card;
}

function formatTime(value) {
  if (!value) return "";
  const time = new Date(value.replace(" ", "T"));
  return Number.isNaN(time.valueOf()) ? value : time.toLocaleString([], {dateStyle: "medium", timeStyle: "short"});
}

function openChat(jid, name) {
  selected = jid;
  selectedName = name;
  if (location.hash === "#conversations") render();
  else location.hash = "conversations";
}

function row(title, detail, at, action, active = false) {
  const node = action ? button("", action, "row") : el("div", "row");
  if (active) {
    node.classList.add("selected");
    node.setAttribute("aria-current", "true");
  }
  const copy = el("div", "copy");
  copy.append(el("strong", "", title), el("small", "", detail));
  node.append(el("span", "avatar", title.trim().slice(0, 2).toUpperCase()), copy);
  if (at) node.append(el("time", "", formatTime(at)));
  return node;
}

function empty(text) {
  return el("p", "empty", text);
}

async function overview(view) {
  view.append(heading("Overview", "Activity from your local WhatsApp history.", button("Refresh", render)));
  const result = await data("overview");
  const metrics = el("div", "metrics");
  for (const [key, label, symbol] of [
    ["conversations", "Conversations", "conversations"],
    ["sent", "Messages sent", "integrations"],
    ["received", "Messages received", "media"]
  ]) {
    const card = el("div", "card metric");
    const caption = el("div", "metric-label muted");
    caption.append(icon(symbol), el("span", "", label));
    card.append(caption, el("strong", "", Number(result.counts[key]).toLocaleString()));
    metrics.append(card);
  }
  const recent = el("div", "list");
  for (const item of result.recent) {
    recent.append(row(item.chat, (item.outgoing ? "Sent · " : "Received · ") +
      (item.content || item.filename || item.kind), item.time, () => openChat(item.chat_jid, item.chat)));
  }
  if (!recent.children.length) recent.append(empty("Recent messages will appear after history sync."));
  const distribution = el("div", "panel-body");
  const total = result.distribution.reduce((sum, item) => sum + item.total, 0);
  for (const item of result.distribution) {
    const line = el("div", "bar-row");
    const label = el("div", "bar-label");
    label.append(el("span", "", item.kind), el("span", "", item.total.toLocaleString()));
    const bar = el("progress");
    bar.max = total;
    bar.value = item.total;
    bar.setAttribute("aria-label", item.kind + " message count");
    line.append(label, bar);
    distribution.append(line);
  }
  if (!total) distribution.append(el("p", "muted", "Message types will appear after history sync."));
  const chats = el("div", "list");
  for (const item of result.conversations) {
    chats.append(row(item.name, "", item.time, () => openChat(item.jid, item.name)));
  }
  if (!chats.children.length) chats.append(empty("No conversations have synced yet."));
  const grid = el("div", "grid");
  grid.append(panel("Recent activity", recent), panel("Message types", distribution),
    panel("Recent conversations", chats));
  view.append(metrics, grid);
  if (!result.store_ready) view.append(el("p", "notice", "Start the bridge to create the local message store."));
}

function selectType(mediaOnly = false) {
  const select = el("select");
  select.setAttribute("aria-label", "Message type");
  const types = mediaOnly ? ["media", "image", "video", "audio", "document"] :
    ["all", "text", "image", "video", "audio", "document"];
  for (const type of types) {
    const option = el("option", "", {all: "All messages", media: "All media"}[type] ||
      type.charAt(0).toUpperCase() + type.slice(1));
    option.value = type;
    select.append(option);
  }
  return select;
}

function renderPager(container, offset, count, size, load) {
  const actions = el("div", "panel-head");
  const previous = button("Previous", () => load(Math.max(0, offset - size)));
  const next = button("Next", () => load(offset + size));
  previous.disabled = offset === 0;
  next.disabled = count < size;
  if (!(previous.disabled && next.disabled)) {
    actions.append(previous, next);
    container.append(actions);
  }
}

function chatList(contacts, onChoose) {
  const container = el("div");
  const header = el("div", "panel-head");
  const search = el("input");
  search.type = "search";
  search.placeholder = contacts ? "Search contacts" : "Search conversations";
  search.setAttribute("aria-label", search.placeholder);
  header.append(search);
  const results = el("div");
  container.append(header, results);
  let generation = 0;
  let timer;
  async function load(offset = 0) {
    const id = ++generation;
    results.replaceChildren(empty("Loading…"));
    try {
      const items = await data(contacts ? "contacts" : "conversations", {q: search.value.trim(), offset});
      if (id !== generation) return;
      const list = el("div", "list");
      for (const item of items) {
        const entry = row(item.name, contacts ? item.jid : "", item.time,
          () => onChoose(item), !contacts && selected === item.jid);
        entry.dataset.jid = item.jid;
        list.append(entry);
      }
      if (!items.length) list.append(empty(search.value ? "No matches found." : "No synced conversations yet."));
      results.replaceChildren(list);
      renderPager(results, offset, items.length, 100, load);
    } catch (error) {
      if (id === generation) results.replaceChildren(el("p", "empty error", error.message), button("Retry", () => load(offset)));
    }
  }
  search.addEventListener("input", () => {
    ++generation;
    clearTimeout(timer);
    timer = setTimeout(() => load(), 180);
  });
  load();
  return {
    container,
    mark(jid) {
      const rows = results.querySelectorAll("button.row");
      for (const node of rows) {
        node.classList.remove("selected");
        node.removeAttribute("aria-current");
      }
      for (const node of rows) {
        if (node.dataset.jid === jid) {
          node.classList.add("selected");
          node.setAttribute("aria-current", "true");
        }
      }
    }
  };
}

async function download(item, control) {
  control.disabled = true;
  try {
    const response = await request("download", {}, {message_id: item.id, chat_jid: item.chat_jid});
    const url = URL.createObjectURL(await response.blob());
    const anchor = el("a");
    const filename = response.headers.get("Content-Disposition")?.split("UTF-8''")[1];
    anchor.href = url;
    anchor.download = filename ? decodeURIComponent(filename) : item.filename || "attachment";
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  } catch (error) {
    toast(error.message);
  } finally {
    control.disabled = false;
  }
}

function attachment(item) {
  const control = button("Download " + (item.filename || item.kind));
  control.addEventListener("click", () => download(item, control));
  return control;
}

function thread(container, jid, name) {
  const header = el("div", "panel-head");
  const filter = selectType();
  const actions = el("div", "actions");
  actions.append(filter, button("Refresh", () => load(0)));
  header.append(el("h2", "", name), actions);
  const result = el("div");
  const compose = el("form", "compose");
  const input = el("textarea");
  input.rows = 1;
  input.maxLength = 4000;
  input.required = true;
  input.placeholder = "Write a message";
  input.setAttribute("aria-label", "Message");
  const send = el("button", "btn primary", "Send");
  sendControl = send;
  send.disabled = connection !== "connected";
  compose.append(input, send);
  compose.addEventListener("submit", async event => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || send.disabled) return;
    send.dataset.pending = "yes";
    send.disabled = true;
    input.readOnly = true;
    try {
      await request("send", {}, {recipient: jid, message});
      input.value = "";
      toast("Message sent.");
      await load(0);
    } catch (error) {
      toast(error.message);
    } finally {
      send.dataset.pending = "no";
      send.disabled = connection !== "connected";
      input.readOnly = false;
    }
  });
  container.replaceChildren(header, result, compose);
  let generation = 0;
  async function load(offset) {
    const id = ++generation;
    result.replaceChildren(empty("Loading messages…"));
    try {
      const messages = await data("messages", {jid, kind: filter.value, offset});
      if (id !== generation) return;
      const history = el("div", "history");
      for (const item of messages.slice().reverse()) {
        const bubble = el("div", item.outgoing ? "bubble out" : "bubble");
        if (item.content) bubble.append(el("p", "", item.content));
        if (item.kind !== "text") {
          const file = el("div");
          file.append(attachment(item));
          bubble.append(file);
        }
        const author = item.outgoing ? "You" : item.sender;
        bubble.append(el("time", "", [author, formatTime(item.time)].filter(Boolean).join(" · ")));
        history.append(bubble);
      }
      if (!messages.length) history.append(empty("No messages match this view."));
      result.replaceChildren(history);
      renderPager(result, offset, messages.length, 50, load);
      history.scrollTop = history.scrollHeight;
    } catch (error) {
      if (id === generation) result.replaceChildren(el("p", "empty error", error.message));
    }
  }
  filter.addEventListener("change", () => load(0));
  load(0);
}

function conversations(view) {
  view.append(heading("Conversations", "Browse your history and reply to synced conversations."));
  const split = el("div", "split");
  const inbox = el("div", "inbox");
  const detail = el("section", "thread");
  const list = chatList(false, item => {
    selected = item.jid;
    selectedName = item.name;
    list.mark(item.jid);
    thread(detail, selected, selectedName);
  });
  inbox.append(list.container);
  split.append(inbox, detail);
  view.append(split);
  if (selected) thread(detail, selected, selectedName);
  else detail.append(empty("Select a conversation to read its messages."));
}

function contacts(view) {
  view.append(heading("Contacts", "Direct conversations in your synced history."));
  const card = el("div", "card");
  card.append(chatList(true, item => openChat(item.jid, item.name)).container);
  view.append(card);
}

function media(view) {
  const filter = selectType(true);
  view.append(heading("Media", "Find and download attachments from synced conversations.", filter));
  const card = el("div", "card");
  view.append(card);
  let generation = 0;
  async function load(offset) {
    const id = ++generation;
    card.replaceChildren(empty("Loading attachments…"));
    try {
      const items = await data("media", {offset, kind: filter.value});
      if (id !== generation) return;
      const list = el("div", "list");
      for (const item of items) {
        const line = row(item.filename || item.kind, item.chat + " · " + item.kind, item.time);
        line.append(attachment(item));
        list.append(line);
      }
      if (!items.length) list.append(empty("No attachments match this view."));
      card.replaceChildren(list);
      renderPager(card, offset, items.length, 50, load);
    } catch (error) {
      if (id === generation) card.replaceChildren(el("p", "empty error", error.message), button("Retry", () => load(offset)));
    }
  }
  filter.addEventListener("change", () => load(0));
  load(0);
}

function integrations(view) {
  view.append(heading("Integrations", "Manage the local WhatsApp connection.", button("Check status", updateStatus)));
  const body = el("div", "panel-body");
  connectionPanel = el("p", "chip", states[connection]);
  body.append(connectionPanel, el("p", "notice",
    "Start the bridge and scan the terminal QR code from WhatsApp → Linked devices. Restart the bridge if the pairing code expires."));
  view.append(panel("WhatsApp", body));
}

function settings(view) {
  view.append(heading("Settings", "Local workspace configuration."));
  const body = el("div", "panel-body");
  body.append(el("p", "muted", "Conduit stores synced history and linked-device data on this computer."),
    el("p", "notice", "Change the workspace port or bridge address in the startup environment. See the README for the available options."));
  view.append(panel("Storage and network", body));
}

const views = {overview, conversations, contacts, media, integrations, settings};

async function render() {
  const key = location.hash.slice(1);
  const page = Object.hasOwn(views, key) ? key : "overview";
  document.title = pages[page][0] + " — Conduit";
  document.querySelector("#crumb").textContent = pages[page][0];
  for (const link of nav.children) {
    if (link.hash === "#" + page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const view = el("div");
  workspace.replaceChildren(view);
  try {
    if (page === "overview") {
      const loading = empty("Loading overview…");
      view.append(loading);
      await views[page](view);
      loading.remove();
    } else {
      await views[page](view);
    }
  } catch (error) {
    view.replaceChildren(heading(pages[page][0], error.message, button("Retry", render)));
  }
}

for (const [key, [label]] of Object.entries(pages)) {
  const link = el("a");
  link.href = "#" + key;
  link.append(icon(key), el("span", "", label));
  nav.append(link);
}
window.addEventListener("hashchange", render);
render();
updateStatus();
setInterval(updateStatus, 10000);
