"use strict";
/*
 * Sphere Defense Bug Tracker: web interface.
 *
 * This page has no special access: everything it does is an HTTP call to the same API
 * that Postman and the tests use. Read the `api()` function to see how.
 *
 * Security note: text from the API (titles, comments…) is always inserted with
 * textContent / append(string), never innerHTML, so a bug titled "<script>…" can't run code.
 */

const DEFAULT_KEY = "dev-key-123";
const LABELS = { in_progress: "In progress", wont_fix: "Won't fix", ui: "UI" };
const ACTIONS = {
  in_progress: "Start work", fixed: "Mark fixed", verified: "Verify fix",
  closed: "Close", reopened: "Reopen", wont_fix: "Won't fix",
};
const FILTERS = [
  // [query parameter, enum name in the API schema, "all" label]
  ["status", "Status", "All statuses"],
  ["severity", "Severity", "All severities"],
  ["priority", "Priority", "All priorities"],
  ["game_area", "GameArea", "All areas"],
  ["platform", "Platform", "All platforms"],
];
const SORTS = [
  ["created_at:desc", "Newest first"],
  ["created_at:asc", "Oldest first"],
  ["updated_at:desc", "Recently updated"],
  ["severity:desc", "Most severe"],
  ["priority:desc", "Highest priority"],
  ["title:asc", "Title A–Z"],
];
const GAME_STATE = [
  ["time_left_seconds", "Time left (s)"],
  ["player_hp", "Player HP"],
  ["barrier_hp", "Barrier HP"],
  ["kills", "Kills"],
  ["enemies_alive", "Enemies alive"],
];

const state = {
  enums: {},        // allowed values, read from the API's own schema
  workflow: null,   // { transitions: {status: [next…]}, note_required: [...] }
  page: { limit: 20, offset: 0 },
  currentId: null,
};

const $ = (selector) => document.querySelector(selector);
const label = (value) => LABELS[value] ?? value.charAt(0).toUpperCase() + value.slice(1).replaceAll("_", " ");
const apiKey = () => localStorage.getItem("apiKey") || DEFAULT_KEY;

// ------------------------------------------------------------------ talking to the API

class ApiError extends Error {
  constructor(status, error) {
    super(error.message);
    this.status = status;
    this.code = error.code;
    this.details = error.details;
  }
}

async function api(method, path, body) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-API-Key"] = apiKey();

  const response = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 204) return null;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, data?.error ?? { code: "http_error", message: response.statusText });
  }
  return data;
}

/** One readable line for an API error, including field problems. */
function errorText(err) {
  if (Array.isArray(err.details) && err.details.length) {
    return err.details.map((d) => `${d.field ?? d.location}: ${d.message}`).join(" · ");
  }
  if (err.status === 401) return `${err.message}. Check the key under “API key”.`;
  return err.message;
}

// ------------------------------------------------------------------ small DOM helpers

/** el("div", {class: "x", onclick: fn, "data-testid": "y"}, child, "text", …) */
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : String(child)); // strings become text, never HTML
  }
  return node;
}

function options(values, selected, emptyLabel) {
  const list = values.map((v) => el("option", { value: v, selected: v === selected }, label(v)));
  if (emptyLabel !== undefined) list.unshift(el("option", { value: "", selected: !selected }, emptyLabel));
  return list;
}

const badge = (kind, value) => el("span", { class: `badge ${kind}-${value}` }, label(value));
const formatDate = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

function toast(message, type = "info") {
  const node = el("div", { class: `toast ${type}`, role: type === "error" ? "alert" : "status" }, message);
  $("#toasts").append(node);
  setTimeout(() => node.remove(), type === "error" ? 6000 : 3000);
}

// ------------------------------------------------------------------ stats & list

async function loadStats() {
  try {
    const s = await api("GET", "/stats");
    $("#stats").replaceChildren(
      el("span", { class: "stat" }, el("b", {}, s.total), " total"),
      el("span", { class: "stat" }, el("b", {}, s.open), " open"),
      el("span", { class: `stat ${s.open_critical ? "alert" : ""}`, "data-testid": "open-critical" },
        el("b", {}, s.open_critical), " open critical"),
    );
  } catch (err) {
    toast(errorText(err), "error");
  }
}

function currentQuery() {
  const [sort, order] = $("#sort").value.split(":");
  const params = new URLSearchParams({ sort, order, limit: state.page.limit, offset: state.page.offset });
  for (const [name] of FILTERS) {
    const value = $(`#f-${name}`).value;
    if (value) params.set(name, value);
  }
  const term = $("#search").value.trim();
  if (term.length >= 2) params.set("search", term); // the API requires at least 2 characters
  return params;
}

async function loadBugs() {
  try {
    const page = await api("GET", `/bugs?${currentQuery()}`);
    renderRows(page);
  } catch (err) {
    toast(errorText(err), "error");
  }
}

function renderRows(page) {
  const rows = page.items.map((bug) =>
    el("tr", {
        tabindex: 0,
        "data-testid": "bug-row",
        "data-id": bug.id,
        class: bug.id === state.currentId ? "selected" : null,
        onclick: () => openBug(bug.id),
        onkeydown: (e) => { if (e.key === "Enter") openBug(bug.id); },
      },
      el("td", { class: "id" }, bug.id),
      el("td", { class: "title" }, bug.title),
      el("td", {}, badge("sev", bug.severity)),
      el("td", { class: `prio-${bug.priority}` }, label(bug.priority)),
      el("td", {}, badge("st", bug.status)),
      el("td", {}, label(bug.game_area)),
      el("td", {}, bug.assignee ?? "—"),
      el("td", { class: "nowrap" }, new Date(bug.updated_at).toLocaleDateString()),
    ));
  $("#bug-rows").replaceChildren(...rows);
  $("#empty").hidden = page.items.length > 0;

  const from = page.total ? page.offset + 1 : 0;
  const to = page.offset + page.items.length;
  $("#page-info").textContent = page.total ? `${from}–${to} of ${page.total}` : "0 bugs";
  $("#prev").disabled = page.offset === 0;
  $("#next").disabled = to >= page.total;
}

function refreshList({ resetPage = false } = {}) {
  if (resetPage) state.page.offset = 0;
  loadBugs();
}

// ------------------------------------------------------------------ details drawer

async function openBug(id) {
  try {
    const [bug, history, comments] = await Promise.all([
      api("GET", `/bugs/${id}`),
      api("GET", `/bugs/${id}/history`),
      api("GET", `/bugs/${id}/comments`),
    ]);
    state.currentId = id;
    renderDrawer(bug, history, comments);
    $("#drawer").hidden = false;
    document.querySelectorAll("#bug-rows tr").forEach((tr) => tr.classList.toggle("selected", tr.dataset.id === String(id)));
  } catch (err) {
    toast(errorText(err), "error");
    if (err.status === 404) closeDrawer();
  }
}

function closeDrawer() {
  $("#drawer").hidden = true;
  state.currentId = null;
  document.querySelectorAll("#bug-rows tr.selected").forEach((tr) => tr.classList.remove("selected"));
}

function renderDrawer(bug, history, comments) {
  const notePanel = el("div", { class: "note-panel", hidden: true, "data-testid": "note-panel" });

  const transitionButtons = state.workflow.transitions[bug.status].map((next) =>
    el("button", {
      type: "button",
      class: next === "wont_fix" ? "danger" : "ghost",
      "data-testid": `action-${next}`,
      onclick: () => state.workflow.note_required.includes(next)
        ? askForNote(notePanel, bug, next)
        : changeStatus(bug, next),
    }, ACTIONS[next] ?? label(next)));

  const gameState = bug.game_state
    ? GAME_STATE.filter(([key]) => bug.game_state[key] !== null && bug.game_state[key] !== undefined)
    : [];

  $("#drawer").replaceChildren(
    el("div", { class: "drawer-head" },
      el("h2", {}, el("span", { class: "bug-id" }, `#${bug.id} `), bug.title),
      el("button", { type: "button", class: "ghost", "aria-label": "Close", "data-testid": "close-details", onclick: closeDrawer }, "✕"),
    ),
    el("div", { class: "badges" },
      badge("st", bug.status),
      badge("sev", bug.severity),
      el("span", { class: "badge" }, `${label(bug.priority)} priority`),
      el("span", { class: "badge" }, label(bug.game_area)),
      el("span", { class: "badge" }, `${label(bug.platform)} · v${bug.build_version}`),
    ),
    el("div", { class: "actions" },
      transitionButtons,
      el("span", { class: "spacer" }),
      el("button", { type: "button", class: "ghost", "data-testid": "edit-bug", onclick: () => openForm(bug) }, "Edit"),
      el("button", { type: "button", class: "danger", "data-testid": "delete-bug", onclick: () => deleteBug(bug) }, "Delete"),
    ),
    notePanel,

    bug.description && el("section", {}, el("h3", {}, "Description"), el("p", {}, bug.description)),
    el("section", {},
      el("h3", {}, "Steps to reproduce"),
      el("ol", { "data-testid": "steps" }, bug.steps_to_reproduce.map((step) => el("li", {}, step))),
    ),
    el("section", { class: "two-col" },
      el("div", {}, el("h3", {}, "Expected"), el("p", {}, bug.expected_result)),
      el("div", {}, el("h3", {}, "Actual"), el("p", {}, bug.actual_result)),
    ),
    gameState.length > 0 && el("section", {},
      el("h3", {}, "Game state when it happened"),
      el("div", { class: "kv" }, gameState.map(([key, text]) => el("div", {}, el("span", {}, text), el("b", {}, bug.game_state[key])))),
    ),
    el("section", { class: "two-col" },
      el("div", {}, el("h3", {}, "Reported by"), el("p", {}, bug.reporter), el("small", { class: "muted" }, formatDate(bug.created_at))),
      el("div", {}, el("h3", {}, "Assigned to"), el("p", {}, bug.assignee ?? "Nobody yet"), el("small", { class: "muted" }, `Updated ${formatDate(bug.updated_at)}`)),
    ),

    el("section", {},
      el("h3", {}, "History"),
      el("ul", { class: "timeline", "data-testid": "history" }, history.map((h) =>
        el("li", {},
          h.from_status ? [badge("st", h.from_status), " → "] : "Reported as ",
          badge("st", h.to_status),
          h.note && el("div", {}, h.note),
          el("small", {}, formatDate(h.changed_at)),
        ))),
    ),

    el("section", {},
      el("h3", {}, `Comments (${comments.length})`),
      el("div", { "data-testid": "comments" }, comments.map((c) =>
        el("div", { class: "comment" },
          el("strong", {}, c.author), " ", el("small", {}, formatDate(c.created_at)),
          el("p", {}, c.text),
        ))),
      commentForm(bug),
    ),
  );
}

function askForNote(panel, bug, next) {
  const note = el("textarea", { rows: 3, placeholder: "Explain why…", "data-testid": "note-input" });
  panel.replaceChildren(
    el("strong", {}, `${ACTIONS[next] ?? label(next)}: reason required`),
    note,
    el("div", { class: "dialog-actions" },
      el("button", { type: "button", class: "ghost", onclick: () => { panel.hidden = true; } }, "Cancel"),
      el("button", { type: "button", class: "primary", "data-testid": "confirm-note",
        onclick: () => changeStatus(bug, next, note.value) }, "Confirm"),
    ),
  );
  panel.hidden = false;
  note.focus();
}

async function changeStatus(bug, next, note) {
  const body = { status: next };
  if (note !== undefined) body.note = note; // sent even if empty: the API decides if that's allowed
  try {
    await api("POST", `/bugs/${bug.id}/transition`, body);
    toast(`Bug #${bug.id} is now “${label(next)}”`);
    await afterChange(bug.id);
  } catch (err) {
    toast(errorText(err), "error");
  }
}

function commentForm(bug) {
  const author = el("input", { name: "author", placeholder: "Your name", value: localStorage.getItem("commentAuthor") ?? "", "data-testid": "comment-author" });
  const text = el("textarea", { name: "text", rows: 2, placeholder: "Add a comment…", "data-testid": "comment-text" });
  return el("form", {
      class: "comment-form",
      novalidate: true,
      onsubmit: async (e) => {
        e.preventDefault();
        localStorage.setItem("commentAuthor", author.value.trim());
        try {
          await api("POST", `/bugs/${bug.id}/comments`, { author: author.value, text: text.value });
          toast("Comment added");
          await afterChange(bug.id);
        } catch (err) {
          toast(errorText(err), "error");
        }
      },
    },
    text,
    el("div", { class: "row" }, author, el("button", { type: "submit", class: "primary", "data-testid": "add-comment" }, "Comment")),
  );
}

async function deleteBug(bug) {
  if (!confirm(`Delete bug #${bug.id} “${bug.title}”?\nIts comments and history are deleted too. This can't be undone.`)) return;
  try {
    await api("DELETE", `/bugs/${bug.id}`);
    toast(`Bug #${bug.id} deleted`);
    closeDrawer();
    loadBugs();
    loadStats();
  } catch (err) {
    toast(errorText(err), "error");
  }
}

async function afterChange(id) {
  loadBugs();
  loadStats();
  if (id) await openBug(id);
}

// ------------------------------------------------------------------ report / edit form

/** bug = edit that bug; prefill = starting values for a new report (e.g. from the game's link). */
function openForm(bug = null, prefill = {}) {
  const editing = bug !== null;
  const form = $("#bug-form");
  const value = (key, fallback = "") => (editing ? bug[key] ?? fallback : prefill[key] ?? fallback);

  const input = (name, attrs = {}) => el("input", { name, value: attrs.value ?? value(name), ...attrs, "data-testid": `field-${name}` });
  const textarea = (name, rows, text) => {
    const node = el("textarea", { name, rows, "data-testid": `field-${name}` });
    node.value = text ?? value(name);
    return node;
  };
  const select = (name, enumName, fallback) =>
    el("select", { name, "data-testid": `field-${name}` }, options(state.enums[enumName], value(name, fallback)));
  const field = (text, control, { span = 2, hint } = {}) =>
    el("label", { class: `field span-${span}` },
      el("span", { class: "field-label" }, text),
      control,
      hint && el("small", { class: "hint" }, hint),
      el("small", { class: "field-error", "data-error-for": control.name }),
    );

  const gameStateInputs = GAME_STATE.map(([key, text]) => {
    const source = editing ? bug.game_state : prefill.game_state;
    const current = source ? source[key] : null;
    return el("label", { class: "field" },
      el("span", { class: "field-label" }, text),
      el("input", { name: `game_state.${key}`, type: "number", step: "any", value: current ?? "", "data-testid": `field-game_state.${key}` }),
      el("small", { class: "field-error", "data-error-for": `game_state.${key}` }),
    );
  });

  const formError = el("p", { class: "form-error", hidden: true, "data-testid": "form-error" });

  form.replaceChildren(
    el("h2", {}, editing ? `Edit bug #${bug.id}` : "Report a bug"),
    formError,
    el("div", { class: "form-grid" },
      field("Title", input("title", { placeholder: "Short summary of the problem" }), { span: 4 }),
      field("Severity", select("severity", "Severity", "major"), { span: 1 }),
      field("Priority", select("priority", "Priority", "medium"), { span: 1 }),
      field("Game area", select("game_area", "GameArea", "other"), { span: 1 }),
      field("Platform", select("platform", "Platform", "web"), { span: 1 }),
      field("Steps to reproduce", textarea("steps_to_reproduce", 4, editing ? bug.steps_to_reproduce.join("\n") : ""),
        { span: 4, hint: "One step per line" }),
      field("Expected result", textarea("expected_result", 2)),
      field("Actual result", textarea("actual_result", 2)),
      field("Description", textarea("description", 2), { span: 4, hint: "Optional details, logs, ideas" }),
      field("Build version", input("build_version", { value: value("build_version", "0.1.0"), placeholder: "0.1.0" }), { span: 1 }),
      editing
        ? field("Reporter", el("input", { name: "reporter", value: bug.reporter, disabled: true }), { span: 1, hint: "Can't be changed" })
        : field("Reporter", input("reporter", { value: localStorage.getItem("commentAuthor") ?? "" }), { span: 1 }),
      field("Assignee", input("assignee", { placeholder: "Nobody" })),
      el("fieldset", { class: "span-4" },
        el("legend", {}, "Game state when it happened (optional)"),
        el("div", { class: "game-state" }, gameStateInputs),
      ),
    ),
    el("div", { class: "dialog-actions" },
      el("button", { type: "button", class: "ghost", onclick: () => $("#bug-dialog").close() }, "Cancel"),
      el("button", { type: "submit", class: "primary", "data-testid": "save-bug" }, editing ? "Save changes" : "Report bug"),
    ),
  );

  form.onsubmit = (e) => {
    e.preventDefault();
    saveForm(form, bug, formError);
  };
  $("#bug-dialog").showModal();
  form.elements.title.focus();
}

/** Reads the form into the shape the API expects. */
function readForm(form) {
  const text = (name) => form.elements[name].value;
  const data = {
    title: text("title"),
    description: text("description"),
    steps_to_reproduce: text("steps_to_reproduce").split("\n").map((s) => s.trim()).filter(Boolean),
    expected_result: text("expected_result"),
    actual_result: text("actual_result"),
    severity: text("severity"),
    priority: text("priority"),
    game_area: text("game_area"),
    platform: text("platform"),
    build_version: text("build_version"),
    assignee: text("assignee").trim() || null,
    game_state: null,
  };
  const gameState = {};
  for (const [key] of GAME_STATE) {
    const raw = form.elements[`game_state.${key}`].value;
    if (raw !== "") gameState[key] = Number(raw);
  }
  if (Object.keys(gameState).length) data.game_state = gameState;
  return data;
}

/** game_state as stored, without empty entries, for comparing with the form. */
function cleanGameState(gs) {
  if (!gs) return null;
  const kept = Object.fromEntries(Object.entries(gs).filter(([, v]) => v !== null && v !== undefined));
  return Object.keys(kept).length ? kept : null;
}

async function saveForm(form, bug, formError) {
  clearErrors(form, formError);
  const data = readForm(form);

  try {
    if (bug === null) {
      data.reporter = form.elements.reporter.value;
      if (data.assignee === null) delete data.assignee;
      if (data.game_state === null) delete data.game_state;
      localStorage.setItem("commentAuthor", data.reporter.trim());
      const created = await api("POST", "/bugs", data);
      $("#bug-dialog").close();
      toast(`Bug #${created.id} reported`);
      state.page.offset = 0;
      await afterChange(created.id);
    } else {
      // PATCH: send only what changed.
      const before = { ...bug, game_state: cleanGameState(bug.game_state) };
      const changes = Object.fromEntries(
        Object.entries(data).filter(([key, v]) => JSON.stringify(v) !== JSON.stringify(before[key] ?? null)));
      if (!Object.keys(changes).length) {
        $("#bug-dialog").close();
        toast("Nothing changed");
        return;
      }
      await api("PATCH", `/bugs/${bug.id}`, changes);
      $("#bug-dialog").close();
      toast(`Bug #${bug.id} saved`);
      await afterChange(bug.id);
    }
  } catch (err) {
    showErrors(form, formError, err);
  }
}

function clearErrors(form, formError) {
  form.querySelectorAll(".field-error").forEach((n) => { n.textContent = ""; });
  form.querySelectorAll(".field.invalid").forEach((n) => n.classList.remove("invalid"));
  formError.hidden = true;
}

/** Puts each validation message from the API under the field it belongs to. */
function showErrors(form, formError, err) {
  const unmatched = [];
  if (err.code === "validation_error" && Array.isArray(err.details)) {
    for (const d of err.details) {
      const field = d.field ?? "";
      const target =
        form.querySelector(`[data-error-for="${CSS.escape(field)}"]`) ??
        form.querySelector(`[data-error-for="${CSS.escape(field.split(".")[0])}"]`); // e.g. steps_to_reproduce.2
      if (target) {
        target.textContent = d.message;
        target.closest(".field")?.classList.add("invalid");
      } else {
        unmatched.push(`${field || d.location}: ${d.message}`);
      }
    }
    formError.textContent = unmatched.length ? unmatched.join(" · ") : "Please fix the highlighted fields.";
  } else {
    formError.textContent = errorText(err);
  }
  formError.hidden = false;
  formError.scrollIntoView({ block: "nearest" });
}

// ------------------------------------------------------------------ settings

function openSettings() {
  const form = $("#settings-form");
  form.elements.key.value = apiKey();
  $("#settings-dialog").showModal();
}

// ------------------------------------------------------------------ start-up

function buildToolbar() {
  $("#filters").replaceChildren(...FILTERS.map(([name, enumName, allLabel]) =>
    el("select", { id: `f-${name}`, "aria-label": allLabel, "data-testid": `filter-${name}`,
      onchange: () => refreshList({ resetPage: true }) },
      options(state.enums[enumName], "", allLabel))));
  $("#sort").replaceChildren(...SORTS.map(([value, text]) => el("option", { value }, text)));
}

function wireEvents() {
  let typing;
  $("#search").addEventListener("input", () => {
    clearTimeout(typing);
    typing = setTimeout(() => refreshList({ resetPage: true }), 300); // wait until typing pauses
  });
  $("#sort").addEventListener("change", () => refreshList({ resetPage: true }));
  $("#clear-filters").addEventListener("click", () => {
    $("#search").value = "";
    FILTERS.forEach(([name]) => { $(`#f-${name}`).value = ""; });
    $("#sort").selectedIndex = 0;
    refreshList({ resetPage: true });
  });
  $("#prev").addEventListener("click", () => {
    state.page.offset = Math.max(0, state.page.offset - state.page.limit);
    loadBugs();
  });
  $("#next").addEventListener("click", () => {
    state.page.offset += state.page.limit;
    loadBugs();
  });
  $("#new-bug-btn").addEventListener("click", () => openForm());
  $("#settings-btn").addEventListener("click", openSettings);
  $("#settings-cancel").addEventListener("click", () => $("#settings-dialog").close());
  $("#settings-reset").addEventListener("click", () => { $("#settings-form").elements.key.value = DEFAULT_KEY; });
  $("#settings-form").addEventListener("submit", (e) => {
    e.preventDefault();
    localStorage.setItem("apiKey", e.target.elements.key.value.trim());
    $("#settings-dialog").close();
    toast("API key saved");
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("#drawer").hidden && !document.querySelector("dialog[open]")) closeDrawer();
  });
}

async function init() {
  try {
    // Allowed values come from the API's own OpenAPI schema, so the page never goes out of date.
    const spec = await fetch("/openapi.json").then((r) => r.json());
    for (const [, enumName] of FILTERS) state.enums[enumName] = spec.components.schemas[enumName].enum;
    state.workflow = await api("GET", "/workflow");
  } catch (err) {
    toast("Can't reach the API. Is the server running?", "error");
    return;
  }
  buildToolbar();
  wireEvents();
  loadBugs();
  loadStats();
  reportFromGameLink();
}

/**
 * The game opens this page as /?report=1&player_hp=29&barrier_hp=0&… (B key in game).
 * Open the report form with those values filled in; the tester adds the rest and sends it.
 */
function reportFromGameLink() {
  const params = new URLSearchParams(location.search);
  if (params.get("report") !== "1") return;

  const prefill = { game_state: {} };
  for (const key of ["platform", "build_version", "description"]) {
    if (params.has(key)) prefill[key] = params.get(key);
  }
  for (const [key] of GAME_STATE) {
    const raw = params.get(key);
    if (raw !== null && raw !== "" && !Number.isNaN(Number(raw))) prefill.game_state[key] = Number(raw);
  }

  history.replaceState(null, "", location.pathname); // refreshing the page won't reopen the form
  openForm(null, prefill);
  toast("Details from the game were filled in. Add the title and steps, then send.");
}

init();
