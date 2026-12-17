// main.jsx
import React5, { useCallback, useEffect as useEffect3, useRef as useRef3, useState as useState5 } from "react";
import { ROUTES_AREA, SIDEBAR_NAV_AREA } from "@hermes/plugin-sdk";

// common.jsx
import React, { createContext, useContext, useEffect, useRef, useState } from "react";
var Context = createContext(null);
var useApp = () => useContext(Context);
var roles = { GitHubManager: "GitHub Manager", ProjectManager: "Project Manager", Technician: "Technician", RepairService: "Repair Service", QA: "QA Engineer" };
var label = (name) => roles[name] || name;
var copy = (obj) => JSON.parse(JSON.stringify(obj));
var id = (value) => value ? value.slice(0, 7) : "\u2014";
var format = (at, full = false) => at ? new Date(at * 1e3).toLocaleString(
  void 0,
  full ? { dateStyle: "medium", timeStyle: "short" } : { hour: "2-digit", minute: "2-digit", second: "2-digit" }
) : "\u2014";
var age = (sec) => sec == null ? "\u2014" : sec < 60 ? Math.round(sec) + "s" : sec < 3600 ? Math.floor(sec / 60) + "m " + Math.floor(sec % 60) + "s" : Math.floor(sec / 3600) + "h " + Math.floor(sec / 60 % 60) + "m";
var count = (n) => new Intl.NumberFormat().format(n);
var title = (code) => code.replaceAll(/[._-]/g, " ").replace(/^\w/, (l) => l.toUpperCase());
var tones = {
  running: "good",
  work: "blue",
  delivery: "blue",
  waiting: "amber",
  blocked: "amber",
  stalled: "red",
  approval: "purple",
  verify: "purple",
  failed: "red",
  closed: "dim",
  parked: "dim",
  controlled: "amber",
  invalid: "red",
  finished: "good",
  skipped: "amber"
};
var states = { work: "Ready", approval: "Needs approval", delivery: "Merge queued", verify: "Verifying", controlled: "Operator control", waiting: "Dependency", invalid: "Invalid pipeline" };
var names = { GitHubManager: "indigo", Architect: "teal", QA: "orange", Developer: "blue", Reviewer: "purple", Merger: "green", Technician: "brown", RepairService: "red" };
var paint = (name) => "var(--gl-" + (names[name] || "teal") + ")";
var kinds = ["Overview", "Cards", "Team", "Pipelines", "Schedules", "Activity", "Stats", "Settings"];
var shapes = {
  Overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  Cards: "M4 5h16v15H4z M8 2v5m8-5v5M7 11h10M7 15h7",
  Team: "M16 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M9 3a4 4 0 1 1 0 8a4 4 0 0 1 0-8 M16 4a4 4 0 0 1 0 7m2 3q4 1 4 6",
  Pipelines: "M4 5h6v6H4zM14 13h6v6h-6zM10 8h7v5M7 11v5h7",
  Schedules: "M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M12 7v5l4 2",
  Activity: "M2 12h5l3-8 4 16 3-8h5",
  Stats: "M4 3v18h17M8 6h7M12 11h8M8 16h10",
  Settings: "M3 6h5m5 0h8M3 12h11m5 0h2M3 18h3m5 0h10 M8 4h5v4H8z M14 10h5v4h-5z M6 16h5v4H6z",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M6 18L18 6",
  arrow: "M4 12h15m-6-6 6 6-6 6",
  link: "M14 4h6v6M20 4 10 14M10 5H4v15h15v-6",
  refresh: "M20 10a8 8 0 1 0-2 8 M20 4v6h-6",
  play: "M7 4v16l13-8z",
  pause: "M8 5v14M16 5v14",
  search: "M10 3a7 7 0 1 1 0 14a7 7 0 1 1 0-14M15 15l6 6",
  check: "M4 12l5 5L20 6",
  left: "M14 6l-6 6 6 6",
  right: "M10 6l6 6-6 6",
  edit: "M4 20l5-1L21 7l-4-4L5 15zM14 6l4 4"
};
function Icon({ name, size = 16 }) {
  return /* @__PURE__ */ React.createElement(
    "svg",
    {
      width: size,
      height: size,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      strokeWidth: "1.7",
      strokeLinecap: "round",
      strokeLinejoin: "round",
      "aria-hidden": "true"
    },
    /* @__PURE__ */ React.createElement("path", { d: shapes[name] })
  );
}
function Brand() {
  return /* @__PURE__ */ React.createElement("div", { className: "gl-brand" }, /* @__PURE__ */ React.createElement("svg", { width: "32", height: "32", viewBox: "0 0 36 36", "aria-hidden": "true" }, /* @__PURE__ */ React.createElement("rect", { width: "36", height: "36", rx: "9", fill: "#115c55" }), /* @__PURE__ */ React.createElement("path", { d: "M17 5 7 19h10zm3 3v11h8z", fill: "#d5efdc" }), /* @__PURE__ */ React.createElement("path", { d: "M5 21h26l-6 6H11z", fill: "#fff" }), /* @__PURE__ */ React.createElement("path", { d: "m8 31 8-8m0 8 8-8", stroke: "#e9b65d", strokeWidth: "2", strokeLinecap: "round" })), "Gal\xE8re");
}
function Button({ children, icon, tone = "", ...props }) {
  const { pending } = useApp();
  return /* @__PURE__ */ React.createElement("button", { type: "button", className: "gl-btn " + tone, ...props, disabled: props.disabled || pending }, icon && /* @__PURE__ */ React.createElement(Icon, { name: icon }), children);
}
function Link({ url, children }) {
  const { ctx } = useApp();
  if (!/^https?:\/\//i.test(url || "")) return /* @__PURE__ */ React.createElement("span", { className: "gl-mono" }, children || url);
  return /* @__PURE__ */ React.createElement(
    "a",
    {
      className: "gl-link",
      href: url,
      target: "_blank",
      rel: "noopener noreferrer",
      onClick: (e) => {
        if (ctx.os?.openExternal) {
          e.preventDefault();
          ctx.os.openExternal(url);
        }
      }
    },
    children || url,
    /* @__PURE__ */ React.createElement(Icon, { size: 13, name: "link" })
  );
}
function Tag({ value, children, tone }) {
  return /* @__PURE__ */ React.createElement("span", { className: "gl-tag " + (tone || tones[value] || "dim") }, children || states[value] || title(value));
}
function Heading({ name, note, children }) {
  return /* @__PURE__ */ React.createElement("div", { className: "gl-heading" }, /* @__PURE__ */ React.createElement("div", null, /* @__PURE__ */ React.createElement("h2", null, name), note && /* @__PURE__ */ React.createElement("p", null, note)), /* @__PURE__ */ React.createElement("div", { className: "gl-row" }, children));
}
function Panel({ name, action, children, sub }) {
  return /* @__PURE__ */ React.createElement("section", { className: "gl-panel" }, name && /* @__PURE__ */ React.createElement("div", { className: "gl-panel-title" }, /* @__PURE__ */ React.createElement("div", null, /* @__PURE__ */ React.createElement("h3", null, name), sub && /* @__PURE__ */ React.createElement("p", null, sub)), action), children);
}
function Empty({ children }) {
  return /* @__PURE__ */ React.createElement("div", { className: "gl-empty" }, children);
}
function Field({ label: caption, note, children }) {
  return /* @__PURE__ */ React.createElement("label", { className: "gl-field" }, /* @__PURE__ */ React.createElement("span", null, caption), children, note && /* @__PURE__ */ React.createElement("small", null, note));
}
function Input({ value, onChange, label: caption, note, options, rows, type, ...props }) {
  const bind = { ...props, value: value ?? "", onChange: (e) => onChange(type === "number" ? Number(e.target.value) : e.target.value) };
  return /* @__PURE__ */ React.createElement(Field, { label: caption, note }, options ? /* @__PURE__ */ React.createElement("select", { ...bind }, options.map((v) => Array.isArray(v) ? /* @__PURE__ */ React.createElement("option", { key: v[0], value: v[0] }, v[1]) : /* @__PURE__ */ React.createElement("option", { key: v }, v))) : rows ? /* @__PURE__ */ React.createElement("textarea", { rows, ...bind }) : /* @__PURE__ */ React.createElement("input", { type: type || "text", ...bind }));
}
function Check({ checked, onChange, children }) {
  return /* @__PURE__ */ React.createElement("label", { className: "gl-check" }, /* @__PURE__ */ React.createElement("input", { type: "checkbox", checked: !!checked, onChange: (e) => onChange(e.target.checked) }), children);
}
function Pairs({ items }) {
  return /* @__PURE__ */ React.createElement("dl", { className: "gl-pairs" }, items.map(([name, value]) => /* @__PURE__ */ React.createElement(React.Fragment, { key: name }, /* @__PURE__ */ React.createElement("dt", null, name), /* @__PURE__ */ React.createElement("dd", null, value ?? "\u2014"))));
}
function Sheet({ name, close, children, footer, wide = false }) {
  const ref = useRef();
  useEffect(() => {
    const el = ref.current;
    el?.focus();
  }, []);
  return /* @__PURE__ */ React.createElement("div", { className: "gl-overlay", onKeyDown: (e) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      close();
    }
  } }, /* @__PURE__ */ React.createElement("section", { className: "gl-sheet " + (wide ? "wide" : ""), role: "dialog", "aria-modal": "true", "aria-label": name, ref, tabIndex: -1 }, /* @__PURE__ */ React.createElement("div", { className: "gl-sheet-top" }, /* @__PURE__ */ React.createElement("h2", null, name), /* @__PURE__ */ React.createElement(Button, { tone: "ghost", "aria-label": "Close", icon: "close", onClick: close })), /* @__PURE__ */ React.createElement("div", { className: "gl-sheet-body" }, children), footer && /* @__PURE__ */ React.createElement("footer", null, footer)));
}
function useQuery(action, params, interval = 0) {
  const { read, revision, fail } = useApp();
  const [data, setData] = useState();
  const key = JSON.stringify(params);
  useEffect(() => {
    let timer, alive = true;
    const load = async () => {
      try {
        const x = await read(action, JSON.parse(key));
        if (alive) setData(x);
      } catch (e) {
        if (alive) fail(e);
      }
      if (alive && interval) timer = setTimeout(load, interval);
    };
    load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [key, action, interval, revision]);
  return data;
}

// work.jsx
import React2, { useEffect as useEffect2, useRef as useRef2, useState as useState2 } from "react";
function EventList({ events }) {
  const { state, open } = useApp();
  return events.length ? /* @__PURE__ */ React2.createElement("div", null, events.map((x) => {
    const row = state.cards.find((c) => c.id === x.card);
    return /* @__PURE__ */ React2.createElement("div", { key: x.seq, className: "gl-event" }, /* @__PURE__ */ React2.createElement("time", { title: format(x.at, true) }, format(x.at)), /* @__PURE__ */ React2.createElement("span", { className: "gl-dot", style: { background: paint(x.details.worker || x.actor) } }), /* @__PURE__ */ React2.createElement("div", null, /* @__PURE__ */ React2.createElement("b", null, title(x.kind)), " ", x.details.worker && /* @__PURE__ */ React2.createElement("span", null, " \xB7 ", label(x.details.worker)), /* @__PURE__ */ React2.createElement("p", null, x.actor, x.details.job ? " \xB7 " + x.details.job : "", x.details.reason ? " \xB7 " + x.details.reason : "", x.details.result ? " \xB7 " + x.details.result : "", x.details.revision ? " \xB7 " + id(x.details.revision) : "", x.details.message ? " \xB7 " + x.details.message : "")), row && /* @__PURE__ */ React2.createElement("button", { className: "gl-text-btn gl-truncate", onClick: () => open("card", { card: row.id }) }, row.title), x.run && /* @__PURE__ */ React2.createElement(Button, { tone: "ghost", title: "View session", "aria-label": "View session", icon: "arrow", onClick: () => open("session", { run: x.run, card: row?.id }) }));
  })) : /* @__PURE__ */ React2.createElement(Empty, null, "No events in this view.");
}
function Activity() {
  const { project } = useApp();
  const [limit, more] = useState2(80);
  const [filter, set] = useState2("");
  const events = useQuery("activity", { project: project.id, limit }, 8e3) || [];
  return /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement(Heading, { name: "Activity", note: "Card transitions, dispatches and administrative changes" }, /* @__PURE__ */ React2.createElement("input", { placeholder: "Filter activity", "aria-label": "Filter activity", value: filter, onChange: (e) => set(e.target.value) })), /* @__PURE__ */ React2.createElement(Panel, null, /* @__PURE__ */ React2.createElement(EventList, { events: events.filter((e) => JSON.stringify(e).toLowerCase().includes(filter.toLowerCase())) })), events.length >= limit && limit < 500 && /* @__PURE__ */ React2.createElement(Button, { onClick: () => more(limit + 80) }, "Show earlier events"));
}
function Runs({ runs }) {
  const { state, open } = useApp();
  return runs.map((r) => {
    const card = state.cards.find((c) => c.id === r.card);
    return /* @__PURE__ */ React2.createElement("div", { className: "gl-line", key: r.id }, /* @__PURE__ */ React2.createElement("div", { className: "gl-worker" }, /* @__PURE__ */ React2.createElement("i", { style: { background: paint(r.worker) } }), label(r.worker)), /* @__PURE__ */ React2.createElement("div", { className: "gl-grow gl-truncate" }, card?.title || r.job || id(r.card), /* @__PURE__ */ React2.createElement("p", null, format(r.start), " \xB7 ", age((r.finish || state.now) - r.start), " \xB7 ", r.result || r.state)), /* @__PURE__ */ React2.createElement(Button, { tone: "small", onClick: () => open("session", { run: r.id, card: card?.id, info: r }) }, "View"));
  });
}
function Overview() {
  const { state, project, act, open, go, select } = useApp();
  const cards = state.cards;
  const p = project.config;
  const needsSetup = !state.cron.enabled || !state.profiles.some((x) => x.project === project.id && x.role === "GitHubManager" && x.managed);
  const active = state.active.filter((r) => !r.project || r.project === project.id);
  const metrics = [
    ["Open cards", cards.filter((c) => !c.closed && c.hold !== "parked").length, "Cards"],
    ["Worker slots", project.used + " / " + p.slots, "Stats"],
    ["Awaiting approval", cards.filter((c) => c.state === "approval").length, "Cards"],
    ["Blocked or waiting", cards.filter((c) => c.blocked && !c.hold).length, "Cards"]
  ];
  return /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement(Heading, { name: p.name, note: p.repositories.map((x) => x.name + " \xB7 " + x.branch).join("   /   ") }, /* @__PURE__ */ React2.createElement(Tag, { tone: project.paused ? "amber" : "good" }, project.paused ? "Paused" : "Active"), needsSetup ? /* @__PURE__ */ React2.createElement(Button, { tone: "primary", icon: "play", onClick: () => open("activation", { project: project.id }) }, "Start automation") : /* @__PURE__ */ React2.createElement(Button, { icon: project.paused ? "play" : "pause", onClick: () => act(project.paused ? "resume" : "pause") }, project.paused ? "Resume" : "Pause"), /* @__PURE__ */ React2.createElement(Button, { icon: "plus", onClick: () => open("edit") }, "New card")), /* @__PURE__ */ React2.createElement("div", { className: "gl-metrics" }, metrics.map(([k, v, page]) => /* @__PURE__ */ React2.createElement("button", { key: k, onClick: () => go(page) }, /* @__PURE__ */ React2.createElement("span", null, k), /* @__PURE__ */ React2.createElement("strong", null, v)))), /* @__PURE__ */ React2.createElement("div", { className: "gl-two" }, /* @__PURE__ */ React2.createElement(Panel, { name: "Needs your decision", sub: "Across all projects" }, state.notices.map((n) => {
    const other = state.projects.find((x) => x.id === n.project);
    return /* @__PURE__ */ React2.createElement("div", { className: "gl-line", key: n.id }, /* @__PURE__ */ React2.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React2.createElement("span", { className: "gl-eyebrow" }, other?.name || "Installation", " \xB7 ", n.kind), /* @__PURE__ */ React2.createElement("h4", null, n.title), /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, n.url && /* @__PURE__ */ React2.createElement(Link, { url: n.url }, "Open source"), n.card && /* @__PURE__ */ React2.createElement("button", { className: "gl-text-btn", onClick: () => {
      if (other && other.id !== project.id) select(other.id);
      open("card", { card: n.card });
    } }, "View card"), n.kind === "repair" && /* @__PURE__ */ React2.createElement("button", { className: "gl-text-btn", onClick: () => go("Settings") }, "Repair notes"))), ["repair", "question"].includes(n.kind) && /* @__PURE__ */ React2.createElement(Button, { tone: "small", onClick: () => act("resolve", { id: n.id }) }, "Resolve"));
  }), !state.notices.length && /* @__PURE__ */ React2.createElement(Empty, null, /* @__PURE__ */ React2.createElement(Icon, { name: "check", size: 22 }), "No decisions pending.")), /* @__PURE__ */ React2.createElement(Panel, { name: "In progress", action: /* @__PURE__ */ React2.createElement("button", { className: "gl-text-btn", onClick: () => go("Stats") }, "Timeline \u2192") }, /* @__PURE__ */ React2.createElement(Runs, { runs: active }), !active.length && /* @__PURE__ */ React2.createElement(Empty, null, project.paused ? "Start the project when your team is ready." : "No active runs."))), /* @__PURE__ */ React2.createElement(Panel, { name: "Latest activity", action: /* @__PURE__ */ React2.createElement("button", { className: "gl-text-btn", onClick: () => go("Activity") }, "View all \u2192") }, /* @__PURE__ */ React2.createElement(EventList, { events: state.events.slice(0, 6) })));
}
function Pipeline({ row }) {
  const { project } = useApp();
  const snap = row.snapshot || project.config.pipelines[row.pipeline];
  if (!snap) return /* @__PURE__ */ React2.createElement(Tag, { value: "invalid" });
  return /* @__PURE__ */ React2.createElement("div", { className: "gl-progress", title: [...snap.steps, "Approval", snap.delivery].join(" \u2192 ") }, [...snap.steps, "Approval", snap.delivery].map((step, i) => {
    const progress = row.step + (row.acceptance ? 1 : 0) + (["verify", "closed"].includes(row.phase) ? 1 : 0);
    return /* @__PURE__ */ React2.createElement("i", { key: i, style: { background: i <= progress ? paint(step) : void 0, opacity: i === progress ? 1 : 0.5 } });
  }), /* @__PURE__ */ React2.createElement("small", null, row.phase === "work" ? snap.steps[row.step] : row.phase === "delivery" ? snap.delivery : row.pipeline));
}
function Cards() {
  const { state, open } = useApp();
  const [query, search] = useState2("");
  const [filter, choose] = useState2("Current");
  const rows = state.cards.filter((r) => (filter === "Current" ? !r.closed && r.hold !== "parked" : filter === "All" || r.state === filter) && (r.title + " " + r.id + " " + Object.values(r.links).join(" ")).toLowerCase().includes(query.toLowerCase())).sort((a, b) => b.effective - a.effective || a.created - b.created);
  return /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement(Heading, { name: "Cards", note: "Ordered by effective priority, including inherited urgency" }, /* @__PURE__ */ React2.createElement(Button, { tone: "primary", icon: "plus", onClick: () => open("edit") }, "New card")), /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React2.createElement("input", { className: "gl-grow", type: "search", "aria-label": "Search cards", placeholder: "Search title, ID or link", value: query, onChange: (e) => search(e.target.value) }), /* @__PURE__ */ React2.createElement("select", { "aria-label": "Filter state", value: filter, onChange: (e) => choose(e.target.value) }, [.../* @__PURE__ */ new Set(["Current", "All", ...state.cards.map((x) => x.state), "parked", "closed", filter])].map((k) => /* @__PURE__ */ React2.createElement("option", { key: k, value: k }, states[k] || title(k))))), /* @__PURE__ */ React2.createElement(Panel, null, rows.length ? /* @__PURE__ */ React2.createElement("div", { className: "gl-scroll" }, /* @__PURE__ */ React2.createElement("table", null, /* @__PURE__ */ React2.createElement("thead", null, /* @__PURE__ */ React2.createElement("tr", null, /* @__PURE__ */ React2.createElement("th", null, "Card"), /* @__PURE__ */ React2.createElement("th", null, "Status"), /* @__PURE__ */ React2.createElement("th", null, "Pipeline"), /* @__PURE__ */ React2.createElement("th", null, "Priority"), /* @__PURE__ */ React2.createElement("th", null, "Updated"))), /* @__PURE__ */ React2.createElement("tbody", null, rows.map((row) => /* @__PURE__ */ React2.createElement("tr", { key: row.id, onClick: () => open("card", { card: row.id }) }, /* @__PURE__ */ React2.createElement("td", null, /* @__PURE__ */ React2.createElement("button", { className: "gl-name" }, row.title), /* @__PURE__ */ React2.createElement("p", null, id(row.id), row.dependencies.length ? " \xB7 " + row.dependencies.length + " prerequisites" : "")), /* @__PURE__ */ React2.createElement("td", null, /* @__PURE__ */ React2.createElement(Tag, { value: row.state })), /* @__PURE__ */ React2.createElement("td", null, /* @__PURE__ */ React2.createElement(Pipeline, { row })), /* @__PURE__ */ React2.createElement("td", null, row.effective, row.effective !== row.priority && /* @__PURE__ */ React2.createElement("small", null, " \u2191 ", row.priority)), /* @__PURE__ */ React2.createElement("td", null, /* @__PURE__ */ React2.createElement("small", null, format(row.changed, true)))))))) : /* @__PURE__ */ React2.createElement(Empty, null, "No cards match this view.")));
}
function CardEditor({ row }) {
  const { project, close, act, state } = useApp();
  const [data, set] = useState2(() => row ? copy(row) : { title: "", priority: 0, links: { task: "" }, pipeline: project.config.default_pipeline, dependencies: [] });
  const [refs, edit] = useState2(Object.entries(data.links));
  const bind = (k) => ({ value: data[k], onChange: (v) => set({ ...data, [k]: v }) });
  const save = () => act(row ? "card.edit" : "card.create", {
    card: row?.id,
    title: data.title,
    priority: data.priority,
    links: Object.fromEntries(refs),
    pipeline: data.pipeline,
    dependencies: data.dependencies
  }, close);
  return /* @__PURE__ */ React2.createElement(Sheet, { name: row ? "Edit card" : "New card", close, footer: /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement(Button, { onClick: close }, "Cancel"), /* @__PURE__ */ React2.createElement(Button, { tone: "primary", onClick: save }, "Save card")) }, /* @__PURE__ */ React2.createElement(Input, { label: "Title", ...bind("title") }), /* @__PURE__ */ React2.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React2.createElement(Input, { label: "Priority", type: "number", ...bind("priority") }), /* @__PURE__ */ React2.createElement(Input, { label: "Pipeline", options: Object.keys(project.config.pipelines), ...bind("pipeline") })), row?.snapshot && /* @__PURE__ */ React2.createElement("p", null, "This execution retains its captured pipeline until Restart Card."), /* @__PURE__ */ React2.createElement("h3", null, "Named links"), refs.map(([name, url], i) => /* @__PURE__ */ React2.createElement("div", { className: "gl-row", key: i }, [name, url].map((v, j) => /* @__PURE__ */ React2.createElement(
    "input",
    {
      key: j,
      className: j ? "gl-grow" : "gl-short",
      "aria-label": j ? "Link" : "Link name",
      placeholder: j ? "https://\u2026" : "Name",
      value: v,
      disabled: !!row?.source && name === "task",
      onChange: (e) => {
        const c = copy(refs);
        c[i][j] = e.target.value;
        edit(c);
      }
    }
  )), /* @__PURE__ */ React2.createElement(Button, { tone: "ghost", icon: "close", "aria-label": "Remove link", disabled: !!row?.source && name === "task", onClick: () => edit(refs.filter((_, k) => i !== k)) }))), /* @__PURE__ */ React2.createElement("div", null, /* @__PURE__ */ React2.createElement(Button, { icon: "plus", tone: "small", onClick: () => edit([...refs, ["", ""]]) }, "Link")), /* @__PURE__ */ React2.createElement("h3", null, "Prerequisites"), state.cards.filter((x) => x.id !== row?.id).map((c) => /* @__PURE__ */ React2.createElement(
    Check,
    {
      key: c.id,
      checked: data.dependencies.includes(c.id),
      onChange: (v) => bind("dependencies").onChange(v ? [...data.dependencies, c.id] : data.dependencies.filter((x) => x !== c.id))
    },
    c.title
  )));
}
function CardSheet({ card }) {
  const { state, open, close, act, ask } = useApp();
  const data = useQuery("detail", { card }, 3500);
  if (!data) return /* @__PURE__ */ React2.createElement(Sheet, { name: "Loading card", close });
  const row = data.card;
  const send = (action, extra = {}, done) => act("card." + action, { project: row.project, card, ...extra }, done);
  const confirm = (name, note, action) => ask(name, note, () => send(action, {}, action === "delete" ? close : void 0));
  const live = row.hold === "controlled";
  const held = !!row.hold;
  return /* @__PURE__ */ React2.createElement(Sheet, { name: "Card " + id(card), close, wide: true, footer: /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement(Button, { tone: "dangerText", onClick: () => confirm("Delete card", "Clear the card, workspaces and sessions. Eligible sources may reappear as new cards.", "delete") }, "Delete"), /* @__PURE__ */ React2.createElement("span", { className: "gl-spacer" }), row.hold === "parked" ? /* @__PURE__ */ React2.createElement(Button, { onClick: () => send("unpark") }, "Unpark") : !row.closed && /* @__PURE__ */ React2.createElement(Button, { onClick: () => confirm("Park card", "Stop this task and remove its working directories. Retain the card and harness history.", "park") }, "Park"), /* @__PURE__ */ React2.createElement(Button, { onClick: () => confirm("Restart Card", "Stop current work and start the latest pipeline in fresh sessions and directories. External work stays in place.", "restart") }, "Restart Card"), /* @__PURE__ */ React2.createElement(Button, { tone: "primary", icon: "edit", onClick: () => open("edit", { row }) }, "Edit")) }, /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React2.createElement(Tag, { value: row.state }), /* @__PURE__ */ React2.createElement("span", null, "Priority ", row.priority, " \xB7 effective ", row.effective)), /* @__PURE__ */ React2.createElement("h2", null, row.title), /* @__PURE__ */ React2.createElement(Pipeline, { row }), row.snapshot && /* @__PURE__ */ React2.createElement("p", null, row.snapshot.steps.join(" \u2192 "), " \u2192 Operator \u2192 ", row.snapshot.delivery, " \xB7 execution ", row.generation), row.reason && /* @__PURE__ */ React2.createElement("div", { className: "gl-callout" }, row.reason), /* @__PURE__ */ React2.createElement(Pairs, { items: Object.entries(row.links).map(([k, url]) => [k, /* @__PURE__ */ React2.createElement(Link, { url })]) }), row.dependencies.length > 0 && /* @__PURE__ */ React2.createElement("div", null, /* @__PURE__ */ React2.createElement("h3", null, "Prerequisites"), row.dependencies.map((d) => /* @__PURE__ */ React2.createElement("button", { key: d, className: "gl-text-btn", onClick: () => open("card", { card: d }) }, state.cards.find((c) => c.id === d)?.title || d, " ", row.waiting.includes(d) ? " \xB7 waiting" : ""))), /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, live ? /* @__PURE__ */ React2.createElement(Button, { disabled: !!row.run || data.queued.length > 0, onClick: () => send("release") }, "Return to workflow") : !held && !row.closed && data.sessions.length > 0 && /* @__PURE__ */ React2.createElement(Button, { onClick: () => send("take") }, "Take control"), !held && ["blocked", "stalled", "invalid"].includes(row.phase) && /* @__PURE__ */ React2.createElement(Button, { onClick: () => send("retry") }, "Retry step"), !held && !row.source && row.phase === "approval" && /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement(Button, { onClick: () => send("accept", { delivery: false }) }, "Accept report"), /* @__PURE__ */ React2.createElement(Button, { onClick: () => send("accept", { delivery: true }) }, "Authorize delivery")), !held && !row.source && row.phase === "verify" && /* @__PURE__ */ React2.createElement(Button, { onClick: () => send("close") }, "Close card"), !held && !row.run && !row.closed && row.snapshot && /* @__PURE__ */ React2.createElement("select", { "aria-label": "Return to step", value: "", onChange: (e) => {
    const worker = e.target.value;
    if (worker) ask("Return to " + worker, "This clears any previous delivery approval.", () => send("route", { worker }));
  } }, /* @__PURE__ */ React2.createElement("option", { value: "" }, "Return to step\u2026"), row.snapshot.steps.map((x, i) => /* @__PURE__ */ React2.createElement("option", { key: i }, x)))), row.source && row.phase === "approval" && /* @__PURE__ */ React2.createElement("p", null, "Approve the current revision or confirm agreement in the linked discussion. The Manager will check your account."), /* @__PURE__ */ React2.createElement(Panel, { name: "Sessions and runs" }, data.runs.length ? /* @__PURE__ */ React2.createElement(Runs, { runs: data.runs }) : /* @__PURE__ */ React2.createElement(Empty, null, "No Worker has started.")), /* @__PURE__ */ React2.createElement(Panel, { name: "History" }, /* @__PURE__ */ React2.createElement(EventList, { events: data.events })));
}
function Session({ run, card, info }) {
  const { state, close, act, read, fail, revision } = useApp();
  const [lines, show] = useState2([]);
  const [text, set] = useState2("");
  const [meta, update] = useState2(info);
  const [active, follow] = useState2(run);
  const detail = useQuery(card ? "detail" : "overview", card ? { card } : {}, card ? 2400 : 0);
  const row = detail?.card;
  const base = detail?.runs?.find((x) => x.id === run) || info;
  const latest = detail?.runs?.find((x) => x.session === base?.session);
  const [watch, setWatch] = useState2(info?.purpose === "dialogue" || !info?.finish);
  const held = row?.hold === "controlled";
  const end = useRef2();
  useEffect2(() => {
    if (held && watch && latest && latest.id !== active) {
      follow(latest.id);
      update(latest);
    }
  }, [held, watch, latest?.id]);
  useEffect2(() => {
    let timer, alive = true, offset = 0;
    const refresh = async () => {
      try {
        const data = await read("session", { run: active, offset });
        if (!alive) return;
        update((old) => ({ ...old, ...data.run }));
        const delta = data.offset - offset;
        offset = data.offset;
        if (data.items.length) show((old) => [...old, ...data.items].slice(-1500));
        if (!data.done || delta >= 128e3) timer = setTimeout(refresh, delta >= 128e3 ? 10 : 1200);
      } catch (e) {
        if (alive) fail(e);
      }
    };
    refresh();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [active]);
  useEffect2(() => {
    if (end.current) end.current.scrollTop = end.current.scrollHeight;
  }, [lines]);
  const session = detail?.sessions?.find((s) => s.id === base?.session);
  const message = () => act("say", { card, project: row.project, session: session.id, text }, () => {
    set("");
    setWatch(true);
  });
  const cfg = meta?.config;
  return /* @__PURE__ */ React2.createElement(Sheet, { name: label(meta?.worker || "Session") + " \xB7 " + id(active), close, wide: true }, meta && /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React2.createElement(Tag, { value: meta.state }), meta.result && /* @__PURE__ */ React2.createElement("b", null, meta.result), format(meta.start, true), /* @__PURE__ */ React2.createElement("small", null, age((meta.finish || state.now) - meta.start))), cfg && /* @__PURE__ */ React2.createElement(Pairs, { items: [
    ["Harness", cfg.harness],
    ["Model", (cfg.model || "Profile default") + " \xB7 " + cfg.effort],
    ["Revision", cfg.version],
    ["Identity", Object.values(cfg.identity || {}).join(", ") || "Hermes profile"],
    ["Session", session?.thread || meta.session],
    ["Tokens", meta.metrics?.tokens]
  ] }), meta.message && /* @__PURE__ */ React2.createElement("div", { className: "gl-callout" }, meta.message)), /* @__PURE__ */ React2.createElement("div", { className: "gl-transcript", ref: end, "aria-live": "polite" }, lines.length ? lines.map((x, i) => /* @__PURE__ */ React2.createElement("div", { key: i }, /* @__PURE__ */ React2.createElement("span", null, format(x.at), " \xB7 ", x.kind), /* @__PURE__ */ React2.createElement("pre", null, x.text))) : /* @__PURE__ */ React2.createElement("span", null, "Waiting for output or detail has expired.")), session && !row.closed && row.hold !== "parked" && (held ? /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement("p", null, "Automatic progression is frozen. A queued message runs in this session after the active turn finishes."), /* @__PURE__ */ React2.createElement(Input, { rows: 3, label: "Message this Worker", value: text, onChange: set }), /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React2.createElement(Button, { tone: "primary", onClick: message, disabled: !text.trim() }, "Send"), /* @__PURE__ */ React2.createElement(Button, { disabled: !!row.run || !!detail.queued.length, onClick: () => act("card.release", { project: row.project, card }) }, "Return to workflow"), /* @__PURE__ */ React2.createElement("small", null, detail.queued.length ? detail.queued.length + " queued" : ""))) : /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React2.createElement(Button, { onClick: () => act("card.take", { project: row.project, card }, () => setWatch(true)) }, "Take control"), /* @__PURE__ */ React2.createElement("small", null, "Viewing does not pause the workflow."))));
}

// configuration.jsx
import React3, { useState as useState3 } from "react";
import { host } from "@hermes/plugin-sdk";
function useConfig() {
  const { project, act } = useApp();
  const [draft, setDraft] = useState3();
  const edit = (key, name, value, installation2 = false) => setDraft({
    name,
    key,
    existing: !!name,
    installation: installation2,
    value: copy(value),
    cfg: copy(project.config),
    revision: project.revision
  });
  const close = () => setDraft();
  const save = (value, done = close) => act("configure", { config: value, revision: draft?.revision || project.revision }, done);
  return { cfg: project.config, draft, edit, save, close, setDraft };
}
function editMap(model) {
  const { draft: d, setDraft, save } = model;
  const update = (patch) => setDraft({ ...d, value: { ...d.value, ...patch } });
  const bind = (key) => ({ value: d.value[key], onChange: (v) => update({ [key]: v }) });
  const keyField = /* @__PURE__ */ React3.createElement(Input, { label: "Name", value: d.name, disabled: d.existing, onChange: (v) => setDraft({ ...d, name: v }) });
  const commit = (remove = false) => {
    if (!d.name || !d.existing && Object.hasOwn(d.cfg[d.key], d.name)) throw new Error("Choose a unique name");
    const cfg = copy(d.cfg);
    if (remove) delete cfg[d.key][d.name];
    else cfg[d.key] = { ...cfg[d.key], [d.name]: d.value };
    save(cfg);
  };
  return { d, update, bind, keyField, commit };
}
function EditActions({ model, commit, allowDelete = true }) {
  const { ask, fail } = useApp();
  const { draft: d, close } = model;
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, d.existing && allowDelete && /* @__PURE__ */ React3.createElement(Button, { tone: "dangerText", onClick: () => ask(
    "Delete " + d.name,
    "Update any references before deleting. Existing pipeline snapshots stay on their cards.",
    () => commit(true)
  ) }, "Delete"), /* @__PURE__ */ React3.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React3.createElement(Button, { onClick: close }, "Cancel"), /* @__PURE__ */ React3.createElement(Button, { tone: "primary", onClick: () => {
    try {
      commit(false);
    } catch (e) {
      fail(e);
    }
  } }, "Save changes"));
}
function AgentForm({ model }) {
  const { act, state } = useApp();
  const { d, bind, commit, keyField, update } = editMap(model);
  const isStaff = d.key === "staff";
  const save = d.installation ? () => act("settings", { settings: { ...state.settings, staff: { ...state.settings.staff, [d.name]: d.value } } }, model.close) : commit;
  return /* @__PURE__ */ React3.createElement(
    Sheet,
    {
      name: d.existing ? label(d.name) : "Add Worker",
      close: model.close,
      footer: /* @__PURE__ */ React3.createElement(EditActions, { model, commit: save, allowDelete: !isStaff })
    },
    /* @__PURE__ */ React3.createElement("div", { className: "gl-form" }, !isStaff && keyField, !isStaff && /* @__PURE__ */ React3.createElement(Input, { label: "Role", ...bind("role"), options: ["Developer", "Reviewer", "Merger", "Architect", "QA", "Custom"] }), isStaff ? /* @__PURE__ */ React3.createElement(Input, { label: "Hermes provider", ...bind("provider"), placeholder: "Profile default" }) : /* @__PURE__ */ React3.createElement(Input, { label: "Harness", options: ["codex"], ...bind("harness") }), /* @__PURE__ */ React3.createElement(Input, { label: "Model", placeholder: isStaff ? "Profile default" : "Codex default", ...bind("model") }), /* @__PURE__ */ React3.createElement(Input, { label: "Reasoning", options: ["none", "minimal", "low", "medium", "high", "xhigh"], ...bind("effort") }), !isStaff && /* @__PURE__ */ React3.createElement(
      Input,
      {
        label: "App identity",
        options: [["", "Repository default"], ...Object.keys(d.cfg.apps)],
        value: d.value.app,
        onChange: (v) => update({ app: v || null })
      }
    )),
    /* @__PURE__ */ React3.createElement(Input, { label: "Prompt override", rows: 10, ...bind("prompt"), note: "Applied over the base instructions for this role." }),
    /* @__PURE__ */ React3.createElement("p", null, d.installation ? "These settings apply across all projects." : "The next invocation picks up saved changes. Existing runs retain their settings.")
  );
}
function Memory({ name, close }) {
  const { project } = useApp();
  const text = useQuery("memory", { project: project.id, worker: name });
  return text === void 0 ? null : /* @__PURE__ */ React3.createElement(MemoryEdit, { name, close, text });
}
function MemoryEdit({ text, name, close }) {
  const { act } = useApp();
  const [value, set] = useState3(text);
  return /* @__PURE__ */ React3.createElement(Sheet, { name: name + " memory", close, footer: /* @__PURE__ */ React3.createElement(Button, { tone: "primary", onClick: () => act("memory", { worker: name, text: value }, close) }, "Save to Git") }, /* @__PURE__ */ React3.createElement(Input, { label: "Project notes", rows: 18, value, onChange: set, note: "The latest 12,000 characters are included in each invocation. Keep secrets out of memory." }));
}
function Team() {
  const { state, project, act } = useApp();
  const model = useConfig();
  const { cfg, edit, draft } = model;
  const [memory, view] = useState3();
  const fresh = { harness: "codex", role: "Custom", model: "", effort: "high", prompt: "", app: null };
  const agents = (group, staff, global = false) => Object.entries(group).map(([name, value]) => {
    const profile = staff && state.profiles.find((p) => p.role === name && p.project === (global ? "" : project.id) && p.managed);
    return /* @__PURE__ */ React3.createElement("div", { key: name, className: "gl-line" }, /* @__PURE__ */ React3.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React3.createElement("div", { className: "gl-worker" }, /* @__PURE__ */ React3.createElement("i", { style: { background: paint(name) } }), label(name)), /* @__PURE__ */ React3.createElement("p", null, staff ? profile?.name || "Profile not created" : value.role + " \xB7 codex", " \xB7 ", value.model || "Default model", " \xB7 ", value.effort), !!value.prompt && /* @__PURE__ */ React3.createElement("small", null, "Custom instructions")), !staff && /* @__PURE__ */ React3.createElement(Button, { tone: "small", onClick: () => view(name) }, "Memory"), staff && (profile ? /* @__PURE__ */ React3.createElement(Button, { tone: "small", onClick: () => host.newChat(profile.name) }, "Chat") : /* @__PURE__ */ React3.createElement(Button, { tone: "small", onClick: () => act("profile", { role: name }) }, "Create profile")), /* @__PURE__ */ React3.createElement(Button, { tone: "small", icon: "edit", onClick: () => edit(staff ? "staff" : "workers", name, value, global) }, "Edit"));
  });
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement(Heading, { name: "Team", note: "Workers deliver project work. Staff manage the workflow." }, /* @__PURE__ */ React3.createElement(Button, { tone: "primary", icon: "plus", onClick: () => edit("workers", "", fresh) }, "Add Worker")), /* @__PURE__ */ React3.createElement(Panel, { name: "Workers", sub: "One workspace for each card and Worker" }, agents(cfg.workers, false)), /* @__PURE__ */ React3.createElement(Panel, { name: "Project Staff", sub: "Managed Hermes profiles" }, agents(cfg.staff, true)), /* @__PURE__ */ React3.createElement(Panel, { name: "Installation Staff", sub: "Shared by every project" }, agents(state.settings.staff, true, true)), draft && /* @__PURE__ */ React3.createElement(AgentForm, { model }), memory && /* @__PURE__ */ React3.createElement(Memory, { name: memory, close: () => view() }));
}
function PipelineEdit({ model }) {
  const { d, bind, commit, keyField, update } = editMap(model);
  const workers = Object.keys(d.cfg.workers);
  const normal = workers.filter((x) => d.cfg.workers[x].role !== "Merger");
  const steps = d.value.steps;
  return /* @__PURE__ */ React3.createElement(
    Sheet,
    {
      name: d.existing ? "Edit pipeline" : "New pipeline",
      close: model.close,
      footer: /* @__PURE__ */ React3.createElement(EditActions, { model, commit })
    },
    keyField,
    /* @__PURE__ */ React3.createElement("h3", null, "Steps"),
    steps.map((s, i) => /* @__PURE__ */ React3.createElement("div", { className: "gl-row", key: i }, /* @__PURE__ */ React3.createElement("span", null, i + 1), /* @__PURE__ */ React3.createElement("select", { className: "gl-grow", "aria-label": "Step " + (i + 1), value: s, onChange: (e) => update({ steps: steps.map((x, j) => j === i ? e.target.value : x) }) }, normal.map((w) => /* @__PURE__ */ React3.createElement("option", { key: w }, w))), /* @__PURE__ */ React3.createElement(Button, { disabled: i === 0, onClick: () => {
      const a = [...steps];
      [a[i - 1], a[i]] = [a[i], a[i - 1]];
      update({ steps: a });
    } }, "Move up"), /* @__PURE__ */ React3.createElement(Button, { icon: "close", "aria-label": "Remove step", disabled: steps.length === 1, onClick: () => update({ steps: steps.filter((x, j) => j !== i) }) }))),
    /* @__PURE__ */ React3.createElement("div", null, /* @__PURE__ */ React3.createElement(Button, { icon: "plus", onClick: () => update({ steps: [...steps, normal[0]] }) }, "Step")),
    /* @__PURE__ */ React3.createElement(
      Input,
      {
        label: "After operator approval",
        note: "Runs only for code deliveries, once all dependencies are closed.",
        ...bind("delivery"),
        options: workers.filter((x) => !normal.includes(x))
      }
    )
  );
}
function Routes({ model }) {
  const { cfg, save } = model;
  const [routes, set] = useState3(Object.entries(cfg.routes));
  const [defaultName, choose] = useState3(cfg.default_pipeline);
  return /* @__PURE__ */ React3.createElement(Panel, { name: "Issue routing", sub: "The first matching label selects the pipeline. The default covers the rest." }, /* @__PURE__ */ React3.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React3.createElement(Input, { label: "Default pipeline", options: Object.keys(cfg.pipelines), value: defaultName, onChange: choose }), routes.map(([tag, v], i) => /* @__PURE__ */ React3.createElement("div", { key: i, className: "gl-row" }, /* @__PURE__ */ React3.createElement("input", { "aria-label": "Issue label", placeholder: "Issue label", value: tag, onChange: (e) => {
    const a = copy(routes);
    a[i][0] = e.target.value;
    set(a);
  } }), /* @__PURE__ */ React3.createElement(Icon, { name: "arrow" }), /* @__PURE__ */ React3.createElement("select", { "aria-label": "Pipeline", value: v, onChange: (e) => {
    const a = copy(routes);
    a[i][1] = e.target.value;
    set(a);
  } }, Object.keys(cfg.pipelines).map((k) => /* @__PURE__ */ React3.createElement("option", { key: k }, k))), /* @__PURE__ */ React3.createElement(Button, { icon: "close", "aria-label": "Remove rule", onClick: () => set(routes.filter((_, k) => k !== i)) }))), /* @__PURE__ */ React3.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React3.createElement(Button, { icon: "plus", onClick: () => set([...routes, ["", defaultName]]) }, "Rule"), /* @__PURE__ */ React3.createElement(Button, { onClick: () => save({ ...cfg, routes: Object.fromEntries(routes), default_pipeline: defaultName }) }, "Save routing"))));
}
function Pipelines() {
  const model = useConfig();
  const { project } = useApp();
  const { cfg, draft, edit } = model;
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement(Heading, { name: "Pipelines", note: "Cards capture the sequence on first start and on restart." }, /* @__PURE__ */ React3.createElement(Button, { tone: "primary", icon: "plus", onClick: () => edit("pipelines", "", cfg.pipelines[cfg.default_pipeline]) }, "New pipeline")), Object.entries(cfg.pipelines).map(([name, p]) => /* @__PURE__ */ React3.createElement(
    Panel,
    {
      key: name,
      name,
      action: /* @__PURE__ */ React3.createElement(Button, { tone: "small", icon: "edit", onClick: () => edit("pipelines", name, p) }, "Edit")
    },
    /* @__PURE__ */ React3.createElement("div", { className: "gl-flow" }, [...p.steps, "Operator", p.delivery].map((x, i) => /* @__PURE__ */ React3.createElement(React3.Fragment, { key: i }, i > 0 && /* @__PURE__ */ React3.createElement(Icon, { name: "arrow" }), /* @__PURE__ */ React3.createElement("span", { style: { borderBottomColor: paint(x) } }, x))))
  )), /* @__PURE__ */ React3.createElement(Routes, { key: project.revision, model }), draft && /* @__PURE__ */ React3.createElement(PipelineEdit, { model }));
}
function JobEdit({ model }) {
  const { d, bind, commit, keyField, update } = editMap(model);
  return /* @__PURE__ */ React3.createElement(
    Sheet,
    {
      name: d.existing ? "Edit schedule" : "New schedule",
      close: model.close,
      footer: /* @__PURE__ */ React3.createElement(EditActions, { model, commit })
    },
    keyField,
    /* @__PURE__ */ React3.createElement(Input, { label: "Agent", ...bind("agent"), options: ["GitHubManager", ...Object.keys(d.cfg.workers).filter((k) => d.cfg.workers[k].role !== "Merger")] }),
    /* @__PURE__ */ React3.createElement(Input, { label: "Cron in UTC", ...bind("cron"), note: "Five fields for minute, hour, day of month, month and day of week." }),
    /* @__PURE__ */ React3.createElement(Input, { label: "Scheduled prompt", rows: 8, ...bind("prompt") }),
    /* @__PURE__ */ React3.createElement(Check, { checked: d.value.enabled, onChange: (v) => update({ enabled: v }) }, "Enabled")
  );
}
function Schedules() {
  const { state, project, act, ask } = useApp();
  const model = useConfig();
  const { cfg, draft, edit } = model;
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement(Heading, { name: "Schedules", note: "UTC cron expressions. Missed and overlapping occurrences are skipped." }, /* @__PURE__ */ React3.createElement(Button, { tone: "primary", icon: "plus", onClick: () => edit("schedules", "", { agent: "Architect", enabled: true, cron: "0 8 * * 1-5", prompt: "" }) }, "New schedule")), /* @__PURE__ */ React3.createElement(Panel, { name: "Project jobs" }, Object.entries(cfg.schedules).map(([name, value]) => {
    const due = state.schedules.find((x) => x.job === name && x.project === project.id);
    return /* @__PURE__ */ React3.createElement("div", { key: name, className: "gl-line" }, /* @__PURE__ */ React3.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React3.createElement("h4", null, name, " \xB7 ", label(value.agent)), /* @__PURE__ */ React3.createElement("p", null, /* @__PURE__ */ React3.createElement("code", null, value.cron), " UTC", due && " \xB7 Next " + format(due.due, true))), /* @__PURE__ */ React3.createElement(Tag, { tone: value.enabled ? "good" : "dim" }, value.enabled ? "Enabled" : "Off"), /* @__PURE__ */ React3.createElement(Button, { tone: "small", disabled: !!project.paused || !state.cron.enabled, icon: "play", onClick: () => ask("Run " + name, "Start one scheduled turn now. This can consume model credits and publish external changes.", () => act("run", { job: name })) }, "Run now"), /* @__PURE__ */ React3.createElement(Button, { tone: "small", icon: "edit", onClick: () => edit("schedules", name, value) }, "Edit"));
  })), /* @__PURE__ */ React3.createElement(Panel, { name: "Recent occurrences" }, state.occurrences.map((x) => /* @__PURE__ */ React3.createElement("div", { key: x.project + x.job + x.at, className: "gl-line" }, /* @__PURE__ */ React3.createElement("time", null, format(x.at, true)), /* @__PURE__ */ React3.createElement("b", { className: "gl-grow" }, x.job), /* @__PURE__ */ React3.createElement(Tag, { value: x.outcome }), /* @__PURE__ */ React3.createElement("small", null, x.reason))), !state.occurrences.length && /* @__PURE__ */ React3.createElement(Empty, null, "No occurrences yet.")), draft && /* @__PURE__ */ React3.createElement(JobEdit, { model }));
}
function ProjectSettings() {
  const { project, act, perform, write, ask, select, announce, fail } = useApp();
  const [cfg, patch] = useState3(copy(project.config));
  const [raw, setRaw] = useState3("");
  const [advanced, toggle] = useState3(false);
  const bind = (key) => ({ value: cfg[key], onChange: (v) => patch({ ...cfg, [key]: v }) });
  const [verified, check] = useState3(null);
  const setRepo = (i, key, v) => {
    const a = copy(cfg.repositories);
    a[i][key] = v;
    patch({ ...cfg, repositories: a });
  };
  const backup = cfg.backup;
  const setBackup = (key, v) => patch({ ...cfg, backup: { ...backup, [key]: v } });
  const save = () => {
    try {
      const data = advanced ? JSON.parse(raw) : cfg;
      act("configure", { config: data, revision: project.revision });
    } catch (e) {
      fail(e);
    }
  };
  return /* @__PURE__ */ React3.createElement(
    Panel,
    {
      name: "Project configuration",
      sub: "Committed to project Git \xB7 " + id(project.revision),
      action: /* @__PURE__ */ React3.createElement(Button, { tone: "small", onClick: () => {
        if (!advanced) setRaw(JSON.stringify(cfg, null, 2));
        toggle(!advanced);
      } }, advanced ? "Back to form" : "Edit JSON")
    },
    /* @__PURE__ */ React3.createElement("div", { className: "gl-pad" }, advanced ? /* @__PURE__ */ React3.createElement(
      Input,
      {
        rows: 24,
        className: "gl-mono",
        label: "Full project document",
        value: raw,
        onChange: setRaw,
        note: "Use JSON for additional App IDs, per-repository identities and other installations\u2019 label-to-branch mappings in peers. Exclude credentials."
      }
    ) : /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React3.createElement(Input, { label: "Project name", ...bind("name") }), /* @__PURE__ */ React3.createElement(Input, { label: "Operator account", ...bind("operator") }), /* @__PURE__ */ React3.createElement(Input, { label: "Intake label", ...bind("label") }), /* @__PURE__ */ React3.createElement(Input, { label: "Worker slots", type: "number", min: 1, ...bind("slots") }), /* @__PURE__ */ React3.createElement(Input, { label: "Outside contributions", ...bind("external_issues"), options: [["authorize", "Require operator authorization"], ["allow", "Allow labeled issues"]] })), /* @__PURE__ */ React3.createElement(Input, { label: "Project instructions", rows: 5, ...bind("instructions") }), /* @__PURE__ */ React3.createElement("h3", null, "Repositories"), cfg.repositories.map((repo, i) => /* @__PURE__ */ React3.createElement("div", { className: "gl-form", key: i }, /* @__PURE__ */ React3.createElement(Input, { label: "Repository", value: repo.name, onChange: (v) => setRepo(i, "name", v) }), /* @__PURE__ */ React3.createElement(Input, { label: "Target branch", value: repo.branch, onChange: (v) => setRepo(i, "branch", v) }), /* @__PURE__ */ React3.createElement(Input, { label: "Default App", value: repo.app, options: Object.keys(cfg.apps), onChange: (v) => setRepo(i, "app", v) }), /* @__PURE__ */ React3.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React3.createElement(Button, { tone: "small", disabled: cfg.repositories.length === 1, onClick: () => patch({ ...cfg, repositories: cfg.repositories.filter((_, k) => k !== i) }) }, "Remove")))), /* @__PURE__ */ React3.createElement("div", null, /* @__PURE__ */ React3.createElement(Button, { icon: "plus", tone: "small", onClick: () => patch({ ...cfg, repositories: [...cfg.repositories, { name: "", branch: "main", app: Object.keys(cfg.apps)[0] }] }) }, "Repository")), /* @__PURE__ */ React3.createElement("h3", null, "GitHub Apps"), /* @__PURE__ */ React3.createElement("p", null, "Store private keys only in Hermes plugin settings. Use Edit JSON for additional Apps and identity assignments."), Object.entries(cfg.apps).map(([name, app]) => /* @__PURE__ */ React3.createElement("div", { className: "gl-form", key: name }, ["slug", "id", "installation"].map((key) => /* @__PURE__ */ React3.createElement(
      Input,
      {
        key,
        label: name + " \xB7 " + titleFor(key),
        type: key === "slug" ? "text" : "number",
        value: app[key],
        onChange: (v) => patch({ ...cfg, apps: { ...cfg.apps, [name]: { ...app, [key]: v } } })
      }
    )))), /* @__PURE__ */ React3.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React3.createElement(Button, { icon: "check", onClick: () => perform(async () => check(await write("verify", { config: cfg }))) }, "Verify access"), verified?.map((x) => /* @__PURE__ */ React3.createElement(Tag, { key: x.identity + x.repository, tone: "good" }, x.identity, " \xB7 ", x.repository))), /* @__PURE__ */ React3.createElement("h3", null, "Configuration backup"), /* @__PURE__ */ React3.createElement(Check, { checked: !!backup, onChange: (v) => patch({ ...cfg, backup: v ? { name: "", app: Object.keys(cfg.apps)[0], branch: "main", backup: "galere/active" } : null }) }, "Back up configuration and Worker memory in a dedicated GitHub repository"), backup && /* @__PURE__ */ React3.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React3.createElement(Input, { label: "Configuration repository", placeholder: "owner/config", value: backup.name, onChange: (v) => setBackup("name", v) }), /* @__PURE__ */ React3.createElement(Input, { label: "App", options: Object.keys(cfg.apps), value: backup.app, onChange: (v) => setBackup("app", v) }), /* @__PURE__ */ React3.createElement(Input, { label: "Merge from", value: backup.branch, onChange: (v) => setBackup("branch", v) }), /* @__PURE__ */ React3.createElement(Input, { label: "Back up to", value: backup.backup, onChange: (v) => setBackup("backup", v) }))), /* @__PURE__ */ React3.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React3.createElement(Button, { tone: "primary", onClick: save }, "Save to Git"), project.config.backup && /* @__PURE__ */ React3.createElement(Button, { onClick: () => perform(async () => {
      const error = await write("sync", { project: project.id });
      announce({ text: error || "Synchronized with GitHub", error: !!error });
    }) }, "Sync now"), /* @__PURE__ */ React3.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React3.createElement(Button, { tone: "dangerText", onClick: () => ask(
      "Remove project",
      "Stop work, delete managed project profiles and release local files. Back up your configuration first. Remote repositories stay untouched.",
      () => act("remove", {}, () => select(""))
    ) }, "Remove project")), project.sync_message && /* @__PURE__ */ React3.createElement("div", { className: "gl-callout" }, project.sync_message))
  );
}
function titleFor(key) {
  return { slug: "App slug", id: "App ID", installation: "Installation ID" }[key];
}
function Limits() {
  const { state, act } = useApp();
  const [value, set] = useState3(copy(state.settings));
  const fields = {
    memory_mib: "Available memory floor (MiB)",
    disk_mib: "Free disk floor (MiB)",
    cpu_percent: "CPU ceiling (%)",
    retries: "Resend attempts",
    run_minutes: "Run timeout (min)",
    miss_limit: "Misses before repair",
    miss_minutes: "Miss window (min)",
    detail_days: "Detail retention (days)",
    detail_mib: "Detail budget (MiB)"
  };
  const tech = value.technician;
  const update = (patch) => set({ ...value, technician: { ...tech, ...patch } });
  return /* @__PURE__ */ React3.createElement(Panel, { name: "Machine and retention", sub: "Across all projects. A zero resource threshold disables that check." }, /* @__PURE__ */ React3.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React3.createElement("div", { className: "gl-form" }, Object.entries(fields).map(([k, name]) => /* @__PURE__ */ React3.createElement(Input, { key: k, label: name, type: "number", min: 0, value: value[k], onChange: (v) => set({ ...value, [k]: v }) }))), value.run_minutes > 55 && /* @__PURE__ */ React3.createElement("p", null, "GitHub App tokens expire after one hour. Long turns may lose repository access."), /* @__PURE__ */ React3.createElement(Check, { checked: tech.enabled, onChange: (enabled) => update({ enabled }) }, "Run periodic Technician checks in addition to incident recovery"), /* @__PURE__ */ React3.createElement(Input, { label: "Technician cron in UTC", value: tech.cron, onChange: (cron) => update({ cron }) }), /* @__PURE__ */ React3.createElement(Input, { label: "Technician scheduled prompt", rows: 3, value: tech.prompt, onChange: (prompt) => update({ prompt }) }), /* @__PURE__ */ React3.createElement("div", null, /* @__PURE__ */ React3.createElement(Button, { tone: "primary", onClick: () => act("settings", { settings: value }) }, "Save installation settings"))));
}
function Settings() {
  const { state, project, act, open, ask } = useApp();
  const enabled = state.cron.enabled;
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement(Heading, { name: "Settings", note: "Gal\xE8re " + state.version + " \xB7 shared Hermes installation" }, /* @__PURE__ */ React3.createElement(Button, { icon: "plus", onClick: () => open("wizard") }, "Connect a project")), /* @__PURE__ */ React3.createElement(Panel, { name: "Hermes scheduler", sub: "Last pulse " + format(state.pulse, true) }, /* @__PURE__ */ React3.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React3.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React3.createElement("b", null, enabled ? "Checking every minute" : "Scheduling disabled"), /* @__PURE__ */ React3.createElement("p", null, "Runs while the Hermes gateway is active. Closing this page has no effect.")), enabled ? /* @__PURE__ */ React3.createElement(Button, { onClick: () => ask("Disable scheduler", "This removes the installation cron job. Running Workers can finish. No new work starts until you re-enable scheduling.", () => act("scheduler", { enabled: false })) }, "Disable") : project && /* @__PURE__ */ React3.createElement(Button, { onClick: () => open("activation", { project: project.id }) }, "Enable")), /* @__PURE__ */ React3.createElement("div", { className: "gl-line" }, Object.entries(state.prerequisites).map(([name, ok]) => /* @__PURE__ */ React3.createElement(Tag, { key: name, tone: ok ? "good" : "red" }, name, ok ? "" : " missing")), /* @__PURE__ */ React3.createElement(Button, { onClick: () => act("check_tools") }, "Check Codex"), /* @__PURE__ */ React3.createElement(Link, { url: "https://github.com/milyin/hermes-galere/blob/main/docs/SETUP.md" }, "Setup guide"))), project && /* @__PURE__ */ React3.createElement(ProjectSettings, { key: project.revision }), /* @__PURE__ */ React3.createElement(Limits, { key: JSON.stringify(state.settings) }), /* @__PURE__ */ React3.createElement(Panel, { name: "Repair notebook", sub: "Local proposals stay separate from the installed plugin." }, !state.repairs.length && /* @__PURE__ */ React3.createElement(Empty, null, "No repairs recorded."), state.repairs.map((x) => /* @__PURE__ */ React3.createElement("details", { key: x.id, className: "gl-pad" }, /* @__PURE__ */ React3.createElement("summary", null, x.title, " \xB7 ", x.status, " \xB7 ", format(x.created, true)), /* @__PURE__ */ React3.createElement(Pairs, { items: Object.entries(x.details).map(([k, v]) => [k, String(v)]) })))));
}

// stats.jsx
import React4, { useState as useState4 } from "react";
var pct = (n) => Math.min(100, Math.max(0, n)) + "%";
var hours = [["15m", 900], ["1h", 3600], ["6h", 21600], ["24h", 86400], ["7d", 604800], ["30d", 2592e3]];
var readings = [
  ["available_mib", "Available memory", "MiB", "var(--gl-teal)"],
  ["disk_mib", "Free disk", "MiB", "var(--gl-purple)"],
  ["cpu_percent", "CPU", "%", "var(--gl-orange)"]
];
function Chart({ stats, points, max, caption, unit, color, step = false }) {
  const [selected, select] = useState4();
  const span = stats.end - stats.start;
  const gap = 180;
  const x = (at) => (at - stats.start) * 1e3 / span;
  const y = (v) => 40 - 35 * v / max;
  let d = "";
  for (let i = 0; i < points.length; i++) {
    const [at, v] = points[i], previous = points[i - 1];
    if (!previous || !step && at - previous[0] > gap) d += "M" + x(at) + " " + y(v) + "h0.3";
    else if (step) d += "H" + x(at) + "V" + y(v);
    else d += "L" + x(at) + " " + y(v);
  }
  const last = selected || points.at(-1);
  return /* @__PURE__ */ React4.createElement("div", { className: "gl-axis-row" }, /* @__PURE__ */ React4.createElement("div", null, /* @__PURE__ */ React4.createElement("b", null, caption), /* @__PURE__ */ React4.createElement("p", null, last ? count(Math.round(last[1])) + " " + unit : "No sample")), /* @__PURE__ */ React4.createElement("div", { className: "gl-track", onMouseMove: (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const at = stats.start + (e.clientX - rect.x) * span / rect.width;
    let nearest;
    for (const row of points) if (!nearest || Math.abs(row[0] - at) < Math.abs(nearest[0] - at)) nearest = row;
    select(nearest);
  }, onMouseLeave: () => select() }, /* @__PURE__ */ React4.createElement("svg", { viewBox: "0 0 1000 46", preserveAspectRatio: "none", height: "46", width: "100%", "aria-label": caption }, /* @__PURE__ */ React4.createElement("path", { d, fill: "none", stroke: color, strokeWidth: "1.8", vectorEffect: "non-scaling-stroke", strokeLinejoin: "round", strokeLinecap: "round" })), selected && /* @__PURE__ */ React4.createElement("span", { className: "gl-marker-note", style: { left: pct(x(selected[0]) / 10) } }, format(selected[0]))));
}
function laneSlots(stats, project) {
  const changes = [];
  for (const entry of stats.timeline) {
    if (entry.kind !== "run" || entry.project !== project || entry.agent_type !== "worker") continue;
    changes.push([Math.max(entry.start, stats.start), 1]);
    if (entry.finish && entry.finish <= stats.end) changes.push([entry.finish, -1]);
  }
  let n = 0;
  const values = [[stats.start, n]];
  changes.sort((a, b) => a[0] - b[0]).forEach(([at, add]) => values.push([at, n += add]));
  values.push([Math.min(stats.now, stats.end), n]);
  return values;
}
function Timeline({ stats, projects }) {
  const { open } = useApp();
  const [selected, select] = useState4();
  const span = stats.end - stats.start;
  const x = (at) => (at - stats.start) * 100 / span;
  const position = (start, end) => ({ left: pct(x(start)), width: pct(x(Math.min(stats.end, end)) - x(Math.max(stats.start, start))) });
  const tick = (at) => new Date(at * 1e3).toLocaleString(void 0, span >= 604800 ? { month: "short", day: "numeric" } : { hour: "2-digit", minute: "2-digit" });
  const axis = [0, 0.25, 0.5, 0.75, 1];
  function lane(p, name, card, job) {
    const events = stats.timeline.filter((r) => r.project === p && (card && r.card === card.id || job && r.job === job));
    return /* @__PURE__ */ React4.createElement("div", { className: "gl-axis-row", key: p + (card?.id || job) }, /* @__PURE__ */ React4.createElement("div", { className: "gl-lane-name", title: name }, card ? /* @__PURE__ */ React4.createElement("button", { className: "gl-text-btn gl-truncate", onClick: () => open("card", { card: card.id }) }, name) : /* @__PURE__ */ React4.createElement("b", null, name), /* @__PURE__ */ React4.createElement("p", null, card ? age(card.working) + " work \xB7 " + age(card.waiting) + " wait" : "Schedule")), /* @__PURE__ */ React4.createElement("div", { className: "gl-track" }, card && /* @__PURE__ */ React4.createElement("div", { className: "gl-wait", style: position(card.from, card.to) }), events.map((r, i) => {
      const run = r.kind === "run";
      const text = (run ? label(r.worker) + " \xB7 " + age((r.finish || stats.now) - r.start) : r.kind + " \xB7 " + r.reason) + " \xB7 " + format(r.at, true);
      return /* @__PURE__ */ React4.createElement(
        "button",
        {
          key: i,
          className: "gl-block " + r.kind + (r.finish ? "" : " live"),
          "aria-label": text,
          title: text,
          onClick: () => select(r),
          style: run ? { ...position(r.start, r.finish || stats.now), background: paint(r.worker) } : { left: pct(x(r.at)) }
        },
        run && /* @__PURE__ */ React4.createElement("span", null, label(r.worker))
      );
    })));
  }
  const agents = [...new Set(stats.timeline.filter((r) => r.kind === "run").map((x2) => x2.worker))];
  return /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Panel, { name: "Timeline", sub: format(stats.start, true) + " \u2014 " + format(stats.end, true) }, /* @__PURE__ */ React4.createElement("div", { className: "gl-legend" }, agents.map((name) => /* @__PURE__ */ React4.createElement("span", { key: name }, /* @__PURE__ */ React4.createElement("i", { style: { background: paint(name) } }), label(name))), /* @__PURE__ */ React4.createElement("span", null, /* @__PURE__ */ React4.createElement("i", { className: "gl-stripe" }), "Waiting"), /* @__PURE__ */ React4.createElement("span", null, /* @__PURE__ */ React4.createElement("i", { className: "gl-ref" }), "Refused"), /* @__PURE__ */ React4.createElement("span", null, /* @__PURE__ */ React4.createElement("i", { className: "gl-skip" }), "Skipped")), /* @__PURE__ */ React4.createElement("div", { className: "gl-scroll" }, /* @__PURE__ */ React4.createElement("div", { className: "gl-timeline" }, /* @__PURE__ */ React4.createElement("div", { className: "gl-axis-row gl-axis" }, /* @__PURE__ */ React4.createElement("div", null, "Local time"), /* @__PURE__ */ React4.createElement("div", null, axis.map((n) => /* @__PURE__ */ React4.createElement("time", { key: n, style: { left: pct(100 * n), transform: "translateX(-" + 100 * n + "%)" } }, tick(stats.start + span * n))))), projects.map((proj) => {
    const tasks = stats.lanes.filter((r) => r.project === proj.id);
    const jobs = [...new Set([...stats.jobs, ...stats.timeline].filter((x2) => x2.project === proj.id && x2.job).map((x2) => x2.job))];
    const usage = laneSlots(stats, proj.id);
    return /* @__PURE__ */ React4.createElement(React4.Fragment, { key: proj.id }, /* @__PURE__ */ React4.createElement("div", { className: "gl-group" }, proj.name), tasks.map((row) => lane(proj.id, row.title, row)), jobs.map((name) => lane(proj.id, name, null, name)), proj.id && /* @__PURE__ */ React4.createElement(
      Chart,
      {
        stats,
        points: usage,
        caption: "Worker slots",
        unit: "/ " + proj.slots,
        max: Math.max(proj.slots, ...usage.map((x2) => x2[1])),
        color: "var(--gl-blue)",
        step: true
      }
    ));
  }), /* @__PURE__ */ React4.createElement("div", { className: "gl-group" }, "Machine health"), readings.map(([key, name, unit, color]) => {
    const points = stats.samples.map((r) => [r.at, r[key]]).filter((r) => r[1] != null);
    return /* @__PURE__ */ React4.createElement(
      Chart,
      {
        key,
        stats,
        points,
        caption: name,
        unit,
        color,
        max: key === "cpu_percent" ? 100 : Math.max(1, ...points.map((x2) => x2[1]))
      }
    );
  })))), selected && /* @__PURE__ */ React4.createElement(
    Panel,
    {
      name: selected.worker ? label(selected.worker) : selected.kind === "refusal" ? "Launch refused" : "Occurrence skipped",
      sub: format(selected.at, true),
      action: /* @__PURE__ */ React4.createElement(Button, { icon: "close", "aria-label": "Close selection", onClick: () => select() })
    },
    /* @__PURE__ */ React4.createElement("div", { className: "gl-pad" }, selected.kind === "run" ? /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Pairs, { items: [
      ["Run", selected.id],
      ["Outcome", selected.result || selected.message || selected.state],
      ["Duration", age((selected.finish || stats.now) - selected.start)],
      ["Model", selected.config.model || "Default"],
      ["Reasoning", selected.config.effort],
      ["Harness", selected.config.harness],
      ["Revision", selected.config.version],
      ["Identity", Object.values(selected.config.identity).join(", ") || "Hermes profile"]
    ] }), /* @__PURE__ */ React4.createElement("div", null, /* @__PURE__ */ React4.createElement(Button, { onClick: () => open("session", { run: selected.id, info: selected, card: selected.card }) }, "View session"))) : /* @__PURE__ */ React4.createElement(Pairs, { items: Object.entries(selected.details || { reason: selected.reason, job: selected.job }).map(([k, v]) => [k, String(v)]) }))
  ));
}
function Usage({ stats }) {
  const { state } = useApp();
  const skipped = stats.occurrences.filter((x) => x.outcome === "skipped");
  const pn = (p) => state.projects.find((x) => x.id === p)?.name || "Installation";
  return /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Panel, { name: "Agent usage", sub: "Costs appear only when supplied by the harness." }, /* @__PURE__ */ React4.createElement("div", { className: "gl-scroll" }, /* @__PURE__ */ React4.createElement("table", null, /* @__PURE__ */ React4.createElement("thead", null, /* @__PURE__ */ React4.createElement("tr", null, ["Agent", "Runs", "Working", "Tokens", "Cost", "Rework", "Resends"].map((k) => /* @__PURE__ */ React4.createElement("th", { key: k }, k)))), /* @__PURE__ */ React4.createElement("tbody", null, stats.usage.map((x) => /* @__PURE__ */ React4.createElement("tr", { key: x.project + x.worker }, /* @__PURE__ */ React4.createElement("td", null, /* @__PURE__ */ React4.createElement("b", null, label(x.worker)), /* @__PURE__ */ React4.createElement("p", null, pn(x.project))), /* @__PURE__ */ React4.createElement("td", null, x.runs), /* @__PURE__ */ React4.createElement("td", null, age(x.seconds)), /* @__PURE__ */ React4.createElement("td", null, count(x.tokens)), /* @__PURE__ */ React4.createElement("td", null, x.cost == null ? "\u2014" : x.cost.toFixed(3)), /* @__PURE__ */ React4.createElement("td", null, x.changes), /* @__PURE__ */ React4.createElement("td", null, x.retries)))))), !stats.usage.length && /* @__PURE__ */ React4.createElement(Empty, null, "No agent runs in this interval.")), /* @__PURE__ */ React4.createElement(Panel, { name: "Time by card", sub: "Working time includes operator conversations." }, stats.lanes.map((c) => /* @__PURE__ */ React4.createElement("div", { key: c.id, className: "gl-line" }, /* @__PURE__ */ React4.createElement("span", { className: "gl-grow gl-truncate" }, c.title), /* @__PURE__ */ React4.createElement("div", { className: "gl-bar" }, /* @__PURE__ */ React4.createElement("i", { style: { width: pct(100 * c.working / Math.max(1, c.working + c.waiting)) } })), /* @__PURE__ */ React4.createElement("small", null, age(c.working), " work \xB7 ", age(c.waiting), " wait"))), !stats.lanes.length && /* @__PURE__ */ React4.createElement(Empty, null, "No cards in this interval.")), /* @__PURE__ */ React4.createElement(Panel, { name: "Skipped occurrences \xB7 " + skipped.length }, skipped.slice(-50).reverse().map((x) => /* @__PURE__ */ React4.createElement("div", { className: "gl-line", key: x.project + x.job + x.at }, /* @__PURE__ */ React4.createElement("span", { className: "gl-grow" }, pn(x.project), " \xB7 ", x.job), /* @__PURE__ */ React4.createElement(Tag, { value: "skipped" }, x.reason), /* @__PURE__ */ React4.createElement("small", null, format(x.at, true))))));
}
function Stats() {
  const { project, state } = useApp();
  const [all, both] = useState4(false);
  const [span, zoom] = useState4(21600);
  const [step, shift] = useState4(0);
  const [view, set] = useState4("Timeline");
  const data = useQuery("stats", { project: all ? "" : project.id, span, step }, 15e3);
  const projects = all ? [...state.projects, { id: "", name: "Installation Staff" }] : state.projects.filter((x) => x.id === project.id);
  return /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Heading, { name: "Stats", note: "Select a block or marker to inspect an event" }, /* @__PURE__ */ React4.createElement("select", { "aria-label": "Scope", value: all ? "all" : "project", onChange: (e) => both(e.target.value === "all") }, /* @__PURE__ */ React4.createElement("option", { value: "project" }, project.config.name), /* @__PURE__ */ React4.createElement("option", { value: "all" }, "All projects")), /* @__PURE__ */ React4.createElement(Button, { icon: "left", "aria-label": "Earlier", onClick: () => shift(step + 1) }), /* @__PURE__ */ React4.createElement("select", { "aria-label": "Interval", value: span, onChange: (e) => {
    zoom(Number(e.target.value));
    shift(0);
  } }, hours.map(([name, time]) => /* @__PURE__ */ React4.createElement("option", { key: time, value: time }, name))), /* @__PURE__ */ React4.createElement(Button, { icon: "right", "aria-label": "Later", disabled: !step, onClick: () => shift(step - 1) }), !!step && /* @__PURE__ */ React4.createElement(Button, { onClick: () => shift(0) }, "Now")), /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React4.createElement("div", { className: "gl-switch" }, ["Timeline", "Usage"].map((k) => /* @__PURE__ */ React4.createElement("button", { key: k, "aria-pressed": k === view, onClick: () => set(k) }, k)))), data ? view === "Timeline" ? /* @__PURE__ */ React4.createElement(Timeline, { key: String(all) + step + span, stats: data, projects }) : /* @__PURE__ */ React4.createElement(Usage, { stats: data }) : /* @__PURE__ */ React4.createElement(Empty, null, "Loading statistics\u2026"));
}

// styles.css
var styles_default = '.gl-root {\n  --bg:light-dark(#f6f7f8,#17191c);--paper:light-dark(#fff,#212329);--ink:light-dark(#192730,#edf2f4);\n  --dim:light-dark(#60707a,#aebac4);--edge:light-dark(#dce2e5,#373e46);--tint:light-dark(#eaf1f0,#283833);\n  --accent:light-dark(#125f55,#75d6ba);--primary:light-dark(#10584e,#9be4ce);--inverted:light-dark(white,#0b372e);\n  --gl-teal:#239988;--gl-green:#55994e;--gl-red:#c15451;--gl-blue:#4378ba;--gl-purple:#8e67b6;\n  --gl-orange:#bb7426;--gl-indigo:#6070a3;--gl-brown:#957453;\n  --danger:light-dark(#ac3835,#ff9993);--quiet:light-dark(#edf0f3,#30363e);\n  font:13px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums;\n  background:var(--bg);color:var(--ink);height:100%;width:100%;min-height:0;min-width:0;overflow:hidden;\n  position:relative;container-type:inline-size;text-align:left;isolation:isolate;\n}\n.gl-root *{box-sizing:border-box}\n.gl-root :is(h1,h2,h3,h4,p,ol,dl,dd,pre){margin:0}\n.gl-root h1{font-size:clamp(24px,4cqw,35px);font-weight:650;letter-spacing:-.04em;line-height:1.2}\n.gl-root h2{font-size:22px;letter-spacing:-.035em;font-weight:625;line-height:1.3}\n.gl-root h3{font-size:15px;letter-spacing:-.02em;font-weight:625;line-height:1.4}\n.gl-root h4{font-size:14px;font-weight:550;line-height:1.45;margin:3px 0}\n.gl-root :is(p,small,time){font-size:12px;color:var(--dim);line-height:1.55}\n.gl-root :is(p,dd,h2,h3,h4,pre,.gl-link){overflow-wrap:anywhere}\n.gl-root :is(.gl-mono,code,pre){font:12px/1.55 ui-monospace,SFMono-Regular,Consolas,monospace}\n.gl-root :is(input,textarea,select,button){font:inherit;color:inherit;line-height:1.45;margin:0}\n.gl-root :is(input:not([type=checkbox]),textarea,select){border-radius:7px;border:1px solid var(--edge);\n  padding:7px 10px;background:var(--paper);min-width:0;max-width:100%;box-shadow:0 1px 2px #17272706}\n.gl-root input[type=checkbox]{width:15px;height:15px;accent-color:var(--accent);flex-shrink:0}\n.gl-root :is(input,textarea)::placeholder{color:var(--dim);opacity:.85}\n.gl-root textarea{resize:vertical;min-height:64px;white-space:pre-wrap}\n.gl-root button{border:0;background:transparent;cursor:pointer;padding:0;text-align:inherit}\n.gl-root :is(button,input,select,textarea):disabled{cursor:default;opacity:.5}\n.gl-root :is(button,a,select,input,textarea):focus-visible{outline:2px solid var(--accent);outline-offset:2px}\n.gl-root .gl-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;border:1px solid var(--edge);\n  border-radius:7px;color:var(--ink);font-weight:520;background:var(--paper);padding:7px 12px;min-height:34px;\n  transition:background .12s,border-color .12s;white-space:nowrap;box-shadow:0 1px 2px #1c332006}\n.gl-root .gl-btn:hover:not(:disabled){background:var(--tint);border-color:color-mix(in srgb,var(--accent) 45%,var(--edge))}\n.gl-root .gl-btn.primary{background:var(--primary);border-color:var(--primary);color:var(--inverted)}\n.gl-root .gl-btn.primary:hover:not(:disabled){background:color-mix(in srgb,var(--primary) 88%,#000)}\n.gl-root .gl-btn.ghost,.gl-root .gl-btn.dangerText{background:transparent;border-color:transparent;box-shadow:none;padding:6px 8px;color:var(--dim)}\n.gl-root .gl-btn.small{font-size:12px;min-height:29px;padding:5px 9px}\n.gl-root .gl-btn.dangerText{color:var(--danger)}\n.gl-root .gl-btn.danger,.gl-root .gl-btn.danger:hover:not(:disabled){background:#ac3835;color:white}\n.gl-root .gl-link,.gl-root .gl-text-btn{display:inline-flex;gap:3px;align-items:center;color:var(--accent);text-decoration:none;font-weight:550}\n.gl-root .gl-link:hover,.gl-root .gl-text-btn:hover{text-decoration:underline}\n.gl-root .gl-link svg,.gl-root .gl-btn svg{flex-shrink:0}\n.gl-frame{height:100%;overflow:auto;max-width:1420px;margin:auto;padding:0 clamp(16px,3.8cqw,48px) 40px}\n.gl-head,.gl-row,.gl-heading,.gl-panel-title,.gl-sheet-top,.gl-sheet footer,.gl-line,.gl-brand,.gl-worker,.gl-check,.gl-flow{\n  display:flex;align-items:center;gap:10px;flex-wrap:wrap}\n.gl-head{padding:24px 0 16px;gap:8px}\n.gl-brand{font-size:20px;letter-spacing:-.04em;font-weight:650}\n.gl-divider{height:22px;width:1px;background:var(--edge);margin:0 6px}\n.gl-root .gl-project{max-width:36cqw;border:none;background:transparent;font-weight:550;box-shadow:none}\n.gl-spacer{flex:1}\n.gl-grow{flex:1 1 160px;min-width:0}\n.gl-root .gl-truncate{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}\n.gl-root .gl-signal{display:flex;align-items:center;gap:7px;font-size:12px;color:var(--dim)}\n.gl-signal i,.gl-worker i,.gl-dot,.gl-legend i{display:inline-block;width:8px;height:8px;border-radius:50%;background:#c99042}\n.gl-signal i.on{background:#339878;box-shadow:0 0 0 3px #389e7422}\n.gl-nav{display:flex;gap:clamp(12px,2.4cqw,30px);overflow-x:auto;border-bottom:1px solid var(--edge);scrollbar-width:thin}\n.gl-nav button{display:inline-flex;align-items:center;gap:7px;padding:9px 0 12px;font-weight:525;color:var(--dim);border-bottom:2px solid transparent}\n.gl-nav button:hover,.gl-nav button[aria-current]{color:var(--accent);border-bottom-color:currentColor}\n.gl-nav button span{font-size:11px;background:var(--tint);border-radius:4px;padding:0 4px}\n.gl-body,.gl-pad,.gl-sheet-body,.gl-welcome{display:flex;flex-direction:column;gap:18px}\n.gl-body{padding-top:25px}\n.gl-heading,.gl-panel-title,.gl-sheet-top,.gl-line{justify-content:space-between}\n.gl-heading{min-height:38px;gap:15px;margin-bottom:3px}\n.gl-heading p,.gl-panel-title p{margin-top:4px}\n.gl-heading p{font-size:13px}\n.gl-eyebrow,.gl-group{text-transform:uppercase;font-size:10.5px;font-weight:650;letter-spacing:.09em;color:var(--dim)}\n.gl-welcome{width:min(720px,100%);margin:clamp(8px,6cqw,76px) auto;gap:30px}\n.gl-welcome h1{margin-top:9px}\n.gl-welcome>div:first-child p{font-size:15px;max-width:550px;margin:12px 0 22px}\n.gl-flow{padding:16px 19px;gap:12px;color:var(--dim)}\n.gl-welcome .gl-flow{justify-content:center;padding:0}\n.gl-flow span{font-weight:540;border:1px solid var(--edge);background:var(--paper);border-bottom:2px solid var(--edge);padding:6px 12px;border-radius:6px;color:var(--ink)}\n.gl-panel{background:var(--paper);border:1px solid var(--edge);border-radius:12px;min-width:0;box-shadow:0 2px 3px #22363703;overflow:hidden}\n.gl-panel-title,.gl-pad{padding:16px 19px}\n.gl-line{padding:13px 19px;gap:11px}\n.gl-panel-title+.gl-line,.gl-line+.gl-line,.gl-panel-title+.gl-pad,.gl-panel-title+.gl-flow,.gl-panel .gl-event{border-top:1px solid var(--edge)}\n.gl-line p{margin-top:2px}\n.gl-empty{padding:36px 20px;min-height:110px;display:flex;justify-content:center;align-items:center;gap:10px;color:var(--dim);text-align:center}\n.gl-metrics,.gl-two,.gl-form{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:13px}\n.gl-two{grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}\n.gl-form{grid-template-columns:repeat(auto-fit,minmax(min(204px,100%),1fr));align-items:end;gap:14px}\n.gl-metrics button{padding:15px 19px;border-radius:11px;border:1px solid var(--edge);background:var(--paper);display:flex;flex-direction:column;gap:6px;color:var(--dim);font-size:12px}\n.gl-metrics button:hover{border-color:var(--accent)}\n.gl-metrics strong{font-size:26px;font-weight:560;letter-spacing:-.04em;color:var(--ink)}\n.gl-tag{display:inline-flex;align-items:center;gap:5px;border-radius:5px;font-weight:550;padding:3px 7px;font-size:11.5px;line-height:1.45;white-space:nowrap;\n  color:var(--dim);background:color-mix(in srgb,currentColor 10%,var(--paper))}\n.gl-tag.amber{color:light-dark(#91520d,#ffc576)}\n.gl-tag.good{color:light-dark(#116754,#70d9b8)}\n.gl-tag.blue{color:light-dark(#2b5b9b,#9ebffc)}\n.gl-tag.purple{color:light-dark(#704596,#cca8ee)}\n.gl-tag.red{color:var(--danger)}\n.gl-worker{font-weight:575;gap:7px;min-width:100px}\n.gl-event{display:grid;grid-template-columns:auto 10px minmax(100px,1fr) minmax(0,32%) auto;gap:11px;align-items:center;padding:10px 19px}\n.gl-event time{font-size:11px}\n.gl-event b{font-weight:540}\n.gl-event>.gl-btn{grid-column:5}\n.gl-scroll{overflow:auto}\n.gl-root table{border-collapse:collapse;font-size:13px;width:100%;text-align:left}\n.gl-root :is(td,th){border-bottom:1px solid var(--edge);padding:13px 16px;text-align:left;vertical-align:middle}\n.gl-root th{background:var(--bg);font-size:11.5px;color:var(--dim);font-weight:580;white-space:nowrap}\n.gl-root td:first-child{min-width:165px;max-width:400px}\n.gl-root tbody tr:last-child td{border-bottom:0}\n.gl-root tr:has(.gl-name){cursor:pointer}\n.gl-root tr:has(.gl-name):hover{background:var(--tint)}\n.gl-root .gl-name{font-weight:560;overflow-wrap:anywhere}\n.gl-progress{display:flex;align-items:center;gap:3px;min-width:124px}\n.gl-progress i{height:6px;width:13px;background:var(--edge);border-radius:2px}\n.gl-progress small{margin-left:4px}\n.gl-short{width:128px}\n.gl-overlay{position:absolute;inset:0;background:#071e2b55;z-index:30;display:flex;justify-content:flex-end;align-items:stretch}\n.gl-sheet{width:min(100%,520px);display:flex;flex-direction:column;color:var(--ink);background:var(--paper);box-shadow:-8px 0 50px #102e2a1a;outline:0}\n.gl-sheet.wide{width:min(100%,700px)}\n.gl-sheet-body{padding:20px 24px;overflow:auto;flex:1;overscroll-behavior:contain}\n.gl-sheet-body>*{flex-shrink:0}\n.gl-sheet-top,.gl-sheet footer{padding:15px 23px;border-bottom:1px solid var(--edge)}\n.gl-sheet-top h2{font-size:19px}\n.gl-sheet footer{border:0;border-top:1px solid var(--edge);justify-content:flex-end}\n.gl-sheet-body>p{font-size:13px}\n.gl-field{min-width:0;display:grid;grid-template-columns:minmax(0,1fr);gap:6px}\n.gl-field>span{font-size:12px;font-weight:560}\n.gl-check{gap:8px;cursor:pointer;flex-wrap:nowrap}\n.gl-list{padding-left:20px;display:grid;gap:15px}\n.gl-pairs{display:grid;grid-template-columns:minmax(95px,25%) 1fr;gap:8px;overflow-wrap:anywhere}\n.gl-pairs dt{color:var(--dim)}\n.gl-pairs dd{min-width:0}\n.gl-switch{border:1px solid var(--edge);border-radius:8px;display:flex;padding:3px;gap:3px;background:var(--bg)}\n.gl-switch button{flex:1;padding:5px 12px;text-align:center;border-radius:5px;white-space:nowrap;color:var(--dim)}\n.gl-switch button[aria-pressed=true]{background:var(--paper);box-shadow:0 1px 4px #102c241a;color:var(--ink);font-weight:550}\n.gl-callout{padding:12px;border-radius:7px;background:var(--tint);color:var(--accent);overflow-wrap:anywhere}\n.gl-toast{position:absolute;inset:auto 20px 22px auto;max-width:min(460px,90%);display:flex;align-items:center;gap:14px;border:1px solid var(--edge);\n  box-shadow:0 6px 30px #10232226;background:var(--ink);color:var(--paper);padding:12px 15px;z-index:60;border-radius:9px;overflow-wrap:anywhere}\n.gl-toast.error{color:#fff;background:#903732}\n.gl-toast{pointer-events:none;bottom:80px}\n.gl-toast button{pointer-events:auto}\n.gl-transcript{display:flex;flex-direction:column;gap:14px;background:#172328;color:#dae6e9;border-radius:9px;min-height:180px;max-height:48vh;overflow:auto;padding:17px}\n.gl-transcript span{font-size:11px;color:#7acbb9}\n.gl-transcript pre{white-space:pre-wrap;margin-top:3px}\n.gl-root details summary{cursor:pointer}\n\n.gl-timeline{min-width:610px;padding:0 20px 16px}\n.gl-legend{display:flex;flex-wrap:wrap;gap:14px;padding:0 20px 16px;color:var(--dim);font-size:12px}\n.gl-legend span{display:inline-flex;align-items:center;gap:6px}\n.gl-legend i{border-radius:2px;width:10px;height:10px}\n.gl-axis-row{display:grid;grid-template-columns:clamp(150px,22cqw,224px) minmax(0,1fr);align-items:center;min-height:48px;border-bottom:1px solid var(--edge)}\n.gl-axis-row>div:first-child{min-width:0;padding:7px 12px 7px 0}\n.gl-axis-row b,.gl-axis-row .gl-text-btn{font-size:12px;font-weight:560}\n.gl-axis-row .gl-text-btn{width:100%;text-align:left}\n.gl-axis-row p{font-size:10.5px}\n.gl-axis{min-height:34px;font-size:11px;color:var(--dim);border-top:1px solid var(--edge)}\n.gl-axis>div:last-child{position:relative;height:19px}\n.gl-axis time{position:absolute;white-space:nowrap;font-size:11px}\n.gl-group{padding:10px 0 7px;border-bottom:1px solid var(--edge)}\n.gl-track{height:100%;position:relative;background-image:linear-gradient(to right,var(--edge) 1px,transparent 1px);\n  background-size:25% 100%;border-right:1px solid var(--edge)}\n.gl-track svg{display:block;width:100%;height:100%;position:absolute}\n.gl-track .gl-wait,.gl-legend .gl-stripe{background:repeating-linear-gradient(130deg,var(--edge),var(--edge) 2px,transparent 2px,transparent 5px)}\n.gl-track .gl-wait{position:absolute;top:calc(50% - 6px);height:12px}\n.gl-track .gl-block{position:absolute;top:calc(50% - 12px);height:24px;border-radius:4px;min-width:5px;color:white;font-size:11px;\n  overflow:hidden;white-space:nowrap;box-shadow:0 0 0 1px var(--paper);font-weight:550;line-height:24px}\n.gl-track .gl-block span{padding:0 6px}\n.gl-track .gl-block.live.run{border-right:2px dashed #defeed}\n.gl-track .gl-block:focus,.gl-track .gl-block:hover{outline:2px solid var(--ink);z-index:6}\n.gl-track .gl-block.refusal,.gl-legend .gl-ref{border-radius:2px;transform:rotate(45deg);background:var(--gl-red)}\n.gl-track .gl-block.refusal{width:11px;height:11px;margin-left:-5px;top:calc(50% - 6px)}\n.gl-track .gl-block.skip,.gl-legend .gl-skip{border-radius:1px;background:var(--gl-orange);width:4px;min-width:4px}\n.gl-marker-note{position:absolute;bottom:0;background:var(--ink);color:var(--paper);padding:1px 5px;border-radius:4px;font-size:10px;transform:translateX(-50%)}\n.gl-bar{background:var(--edge);height:7px;border-radius:2px;width:30%;overflow:hidden}\n.gl-bar i{display:block;height:100%;background:var(--gl-blue)}\n@container (max-width:820px) {\n  .gl-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}\n  .gl-two{grid-template-columns:1fr}\n  .gl-nav button svg{display:none}\n  .gl-event{padding:9px 13px;gap:8px}\n}\n@container (max-width:520px) {\n  .gl-frame{padding:0 13px 20px}\n  .gl-head{padding-top:14px}\n  .gl-head .gl-signal{display:none}\n  .gl-root .gl-project{max-width:32cqw}\n  .gl-heading h2{font-size:19px}\n  .gl-nav{gap:17px}\n  .gl-panel-title,.gl-pad,.gl-line,.gl-sheet-body,.gl-sheet-top,.gl-sheet footer{padding:13px}\n  .gl-metrics button{padding:12px}\n  .gl-metrics strong{font-size:23px}\n  .gl-overlay .gl-sheet{width:100%}\n  .gl-event{grid-template-columns:1fr auto;gap:4px}\n  .gl-event time,.gl-event .gl-dot{display:none}\n  .gl-event .gl-text-btn{grid-row:2}\n  .gl-event>.gl-btn{grid-column:2}\n  .gl-heading .gl-row,.gl-sheet footer{gap:6px}\n  .gl-flow{gap:5px;padding:13px}\n  .gl-flow span{font-size:11px;padding:4px 6px}\n  .gl-sheet footer .gl-btn{padding:6px 9px}\n  .gl-short{width:90px}\n}\n';

// main.jsx
var pages = { Overview, Cards, Team, Pipelines, Schedules, Activity, Stats, Settings };
var installation = "https://github.com/milyin/hermes-galere/blob/main/docs/SETUP.md";
function Wizard() {
  const { close, perform, write, select, open, pending } = useApp();
  const [values, set] = useState5({ name: "", repo: "", branch: "main", operator: "", label: "galere", slug: "", app: "", install: "", remote: "", base: "main", backup: "galere/active" });
  const [restore, setRestore] = useState5(false);
  const [verified, check] = useState5();
  const input = (key, label2, placeholder, type) => /* @__PURE__ */ React5.createElement(Input, { ...{ type, label: label2, placeholder }, value: values[key], onChange: (v) => {
    check(null);
    set({ ...values, [key]: v });
  } });
  const config = () => ({
    name: values.name.trim() || values.repo.split("/").pop(),
    operator: values.operator.trim().replace(/^@/, ""),
    repositories: [{ name: values.repo.trim(), branch: values.branch.trim() }],
    label: values.label.trim(),
    apps: { default: { id: Number(values.app), installation: Number(values.install), slug: values.slug.trim() } },
    backup: restore ? { name: values.remote.trim(), branch: values.base.trim(), backup: values.backup.trim() } : null
  });
  const save = () => perform(async () => {
    const project = await write(restore ? "restore" : "create", { config: config() });
    select(project);
    close();
    open("activation", { project });
  });
  return /* @__PURE__ */ React5.createElement(Sheet, { name: restore ? "Restore from GitHub" : "Connect a project", close, footer: /* @__PURE__ */ React5.createElement(React5.Fragment, null, /* @__PURE__ */ React5.createElement(Button, { onClick: close }, "Cancel"), /* @__PURE__ */ React5.createElement(Button, { tone: "primary", icon: "arrow", onClick: save }, restore ? "Restore project" : "Create project")) }, /* @__PURE__ */ React5.createElement("div", { className: "gl-switch" }, ["Existing repository", "Restore backup"].map((name, i) => /* @__PURE__ */ React5.createElement("button", { key: i, "aria-pressed": restore === !!i, onClick: () => setRestore(!!i) }, name))), /* @__PURE__ */ React5.createElement("p", null, restore ? "Restore the project configuration and Worker memory. Local cards and history stay on the original installation." : "Start with one repository and one GitHub App. The new project stays paused until you start it."), !restore && /* @__PURE__ */ React5.createElement("div", { className: "gl-form" }, input("name", "Project name", "Defaults to the repository name"), input("operator", "Operator account", "GitHub username"), input("repo", "Repository", "owner/repository"), input("branch", "Target branch", "main"), input("label", "Intake label", "galere")), /* @__PURE__ */ React5.createElement("h3", null, "GitHub App"), /* @__PURE__ */ React5.createElement("p", null, "Save the base64 private key in Hermes \u2192 Plugins \u2192 Gal\xE8re \u2192 Settings. Only enter the public IDs here. ", /* @__PURE__ */ React5.createElement(Link, { url: installation }, "Setup guide")), /* @__PURE__ */ React5.createElement("div", { className: "gl-form" }, input("slug", "App slug", "team-galere"), input("app", "App ID", "123456", "number"), input("install", "Installation ID", "987654", "number")), restore && /* @__PURE__ */ React5.createElement("div", { className: "gl-form" }, input("remote", "Configuration repository", "owner/config"), input("backup", "Backup branch", "galere/active")), !restore && /* @__PURE__ */ React5.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React5.createElement(Button, { disabled: pending, icon: "check", onClick: () => perform(async () => check(await write("verify", { config: config() }))) }, "Verify access"), verified?.map((x) => /* @__PURE__ */ React5.createElement(Tag, { key: x.identity, tone: "good" }, x.identity, " \xB7 ", x.repository))));
}
function Activation({ project }) {
  const { close, state, perform, write } = useApp();
  const [phase, set] = useState5("");
  const config = state.project?.config;
  const activate = () => perform(async () => {
    set("Checking Codex and Git");
    await write("check_tools");
    for (const role of ["GitHubManager", "ProjectManager", "Technician", "RepairService"]) {
      set("Preparing " + role);
      await write("profile", { project, role });
    }
    set("Enabling Hermes cron");
    await write("scheduler", { enabled: true, minutes: 1 });
    set("Starting the project");
    await write("resume", { project });
    close();
  }, () => set(""));
  return /* @__PURE__ */ React5.createElement(Sheet, { name: "Start automation", close, footer: /* @__PURE__ */ React5.createElement(React5.Fragment, null, /* @__PURE__ */ React5.createElement(Button, { onClick: close }, "Keep paused"), /* @__PURE__ */ React5.createElement(Button, { tone: "primary", icon: "play", onClick: activate }, phase || "Enable and start")) }, /* @__PURE__ */ React5.createElement("h3", null, "What will run"), /* @__PURE__ */ React5.createElement("ol", { className: "gl-list" }, /* @__PURE__ */ React5.createElement("li", null, /* @__PURE__ */ React5.createElement("b", null, "Managed Staff profiles"), /* @__PURE__ */ React5.createElement("p", null, "Gal\xE8re creates the GitHub Manager and Project Manager for this project and shares a Technician and Repair Service across projects. If you use provider keys stored in the owner's environment, configure model access for each new profile.")), /* @__PURE__ */ React5.createElement("li", null, /* @__PURE__ */ React5.createElement("b", null, "One Hermes cron job"), /* @__PURE__ */ React5.createElement("p", null, "The gateway checks work every minute, including when you close the WebApp. Staff turns and Codex runs can incur model charges.")), /* @__PURE__ */ React5.createElement("li", null, /* @__PURE__ */ React5.createElement("b", null, "GitHub and local workspaces"), /* @__PURE__ */ React5.createElement("p", null, "Workers clone repositories, run tools with your Codex permissions, post comments and open PRs as the selected App. The Merger integrates work after operator approval."))), config && /* @__PURE__ */ React5.createElement("p", null, "Open issues with the ", /* @__PURE__ */ React5.createElement("b", null, config.label), " label are eligible. You can adjust schedules, prompts and pipelines before starting."), /* @__PURE__ */ React5.createElement("p", null, "Check that the gateway can run Git, gh and a signed-in Codex CLI. ", /* @__PURE__ */ React5.createElement(Link, { url: installation }, "Read the install guide")));
}
function Welcome() {
  const { open, state } = useApp();
  return /* @__PURE__ */ React5.createElement("div", { className: "gl-welcome" }, /* @__PURE__ */ React5.createElement("div", null, /* @__PURE__ */ React5.createElement("span", { className: "gl-eyebrow" }, "Project setup"), /* @__PURE__ */ React5.createElement("h1", null, "Connect your first repository"), /* @__PURE__ */ React5.createElement("p", null, "Gal\xE8re assigns work to coding agents, keeps track of reviews and waits for your approval before merging."), /* @__PURE__ */ React5.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React5.createElement(Button, { tone: "primary", icon: "plus", onClick: () => open("wizard") }, "Connect a project"), /* @__PURE__ */ React5.createElement(Link, { url: installation }, "Read the setup guide"))), /* @__PURE__ */ React5.createElement(Panel, { name: "Before you start" }, /* @__PURE__ */ React5.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React5.createElement("div", null, /* @__PURE__ */ React5.createElement("b", null, "Local tools"), /* @__PURE__ */ React5.createElement("p", null, "Available to the Hermes process")), /* @__PURE__ */ React5.createElement("div", { className: "gl-row" }, Object.entries(state.prerequisites).map(([k, v]) => /* @__PURE__ */ React5.createElement(Tag, { key: k, tone: v ? "good" : "amber" }, k, v ? "" : " missing")))), /* @__PURE__ */ React5.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React5.createElement("div", null, /* @__PURE__ */ React5.createElement("b", null, "GitHub App"), /* @__PURE__ */ React5.createElement("p", null, "Install it on your repository and add its key to Gal\xE8re in Hermes plugin settings.")), /* @__PURE__ */ React5.createElement(Link, { url: "https://github.com/settings/apps/new" }, "Create App")), /* @__PURE__ */ React5.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React5.createElement("div", null, /* @__PURE__ */ React5.createElement("b", null, "Operator approval"), /* @__PURE__ */ React5.createElement("p", null, "Use a separate human GitHub account to authorize delivery.")))), /* @__PURE__ */ React5.createElement("div", { className: "gl-flow" }, ["Labeled issue", "Developer", "Reviewer", "Your approval", "Merger"].map((name, i) => /* @__PURE__ */ React5.createElement(React5.Fragment, { key: name }, i > 0 && /* @__PURE__ */ React5.createElement(Icon, { name: "arrow" }), /* @__PURE__ */ React5.createElement("span", null, name)))));
}
function App({ ctx }) {
  const [state, setState] = useState5();
  const [project, setProject] = useState5("");
  const [page, go] = useState5("Overview");
  const [stack, setStack] = useState5([]);
  const [pending, busy] = useState5(false);
  const [revision, reload] = useState5(0);
  const [notice, announce] = useState5();
  const [confirmation, confirm] = useState5();
  const seq = useRef3(0);
  const call = useCallback(async (route, action, data) => {
    const res = await ctx.rest("/" + route, { method: "POST", body: { action, data }, timeoutMs: 12e4 });
    if (!res?.ok) throw new Error(res?.error || "Hermes could not reach Gal\xE8re.");
    return res.value;
  }, [ctx]);
  const read = (action, data = {}) => call("view", action, data);
  const write = (action, data = {}) => call("action", action, data);
  const fail = (e) => announce({ error: true, text: e.message || String(e) });
  const refresh = async () => {
    const n = ++seq.current;
    try {
      const data = await read("overview", { project });
      if (seq.current === n) setState(data);
    } catch (e) {
      if (n === seq.current) fail(e);
    }
  };
  useEffect3(() => {
    refresh();
    const timer = setInterval(refresh, 5e3);
    return () => {
      ++seq.current;
      clearInterval(timer);
    };
  }, [project, revision]);
  useEffect3(() => {
    if (!notice || notice.error) return;
    const t = setTimeout(() => announce(), 4e3);
    return () => clearTimeout(t);
  }, [notice]);
  const select = (id2) => {
    setProject(id2);
    go("Overview");
    setStack([]);
  };
  const open = (kind, data = {}) => setStack((s) => [...s, { kind, ...data }]);
  const close = () => setStack((s) => s.slice(0, -1));
  const perform = async (fn, reset) => {
    if (pending) return;
    busy(true);
    announce();
    try {
      await fn();
      reload((n) => n + 1);
    } catch (e) {
      fail(e);
      reset?.();
    } finally {
      busy(false);
    }
  };
  const act = (action, data = {}, then) => perform(async () => {
    const reply = await write(action, { project: state.project?.id, ...data });
    then?.(reply);
    const text = action === "check_tools" ? "Codex ready \xB7 " + reply.model : action === "run" ? reply ? "Invocation started" : "Skipped \xB7 see Schedules for the reason" : action === "sync" ? reply || "Configuration synchronized" : action === "configure" ? "Saved to project Git" : action === "say" ? "Message queued" : "Changes saved";
    announce({ text, error: action === "sync" && !!reply });
  });
  const ask = (name, note, work) => confirm({ name, note, work });
  const Page = pages[page];
  const sheets = { wizard: Wizard, activation: Activation, card: CardSheet, edit: CardEditor, session: Session };
  const current = state?.project;
  const live = state?.cron.enabled && state.pulse && state.now - state.pulse < Math.max(150, state.cron.minutes * 125);
  const api = { ctx, state, project: current, revision, read, write, refresh, go, select, open, close, perform, pending, act, ask, fail, announce };
  return /* @__PURE__ */ React5.createElement(Context.Provider, { value: api }, /* @__PURE__ */ React5.createElement("div", { className: "gl-root" }, /* @__PURE__ */ React5.createElement("style", null, styles_default), state ? /* @__PURE__ */ React5.createElement("div", { className: "gl-frame" }, /* @__PURE__ */ React5.createElement("div", { className: "gl-head" }, /* @__PURE__ */ React5.createElement(Brand, null), current && /* @__PURE__ */ React5.createElement(React5.Fragment, null, /* @__PURE__ */ React5.createElement("span", { className: "gl-divider" }), /* @__PURE__ */ React5.createElement("select", { "aria-label": "Project", className: "gl-project", value: current.id, onChange: (e) => select(e.target.value) }, state.projects.map((x) => /* @__PURE__ */ React5.createElement("option", { key: x.id, value: x.id }, x.name))), /* @__PURE__ */ React5.createElement(Button, { tone: "ghost", title: "Add project", "aria-label": "Add project", icon: "plus", onClick: () => open("wizard") })), /* @__PURE__ */ React5.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React5.createElement("button", { className: "gl-signal", onClick: () => go("Settings") }, /* @__PURE__ */ React5.createElement("i", { className: live ? "on" : "" }), live ? "Gateway active" : state.cron.enabled ? "Awaiting pulse" : "Scheduling off"), /* @__PURE__ */ React5.createElement(Button, { tone: "ghost", icon: "refresh", "aria-label": "Refresh", onClick: () => reload((v) => v + 1) })), /* @__PURE__ */ React5.createElement("nav", { className: "gl-nav" }, kinds.filter((k) => current || ["Overview", "Settings"].includes(k)).map((k) => /* @__PURE__ */ React5.createElement("button", { key: k, "aria-current": page === k ? "page" : void 0, onClick: () => go(k) }, /* @__PURE__ */ React5.createElement(Icon, { name: k }), k, k === "Overview" && state.notices.length > 0 && /* @__PURE__ */ React5.createElement("span", null, state.notices.length)))), /* @__PURE__ */ React5.createElement("main", { className: "gl-body", key: page + current?.id }, !current && page !== "Settings" ? /* @__PURE__ */ React5.createElement(Welcome, null) : /* @__PURE__ */ React5.createElement(Page, null))) : /* @__PURE__ */ React5.createElement("div", { className: "gl-empty" }, "Connecting to Hermes\u2026"), stack.map(({ kind, ...props }, index) => {
    const Component = sheets[kind];
    return /* @__PURE__ */ React5.createElement(Component, { key: kind + index, ...props });
  }), confirmation && /* @__PURE__ */ React5.createElement(Sheet, { name: confirmation.name, close: () => confirm(), footer: /* @__PURE__ */ React5.createElement(React5.Fragment, null, /* @__PURE__ */ React5.createElement(Button, { onClick: () => confirm() }, "Cancel"), /* @__PURE__ */ React5.createElement(Button, { tone: "danger", onClick: () => {
    confirm();
    confirmation.work();
  } }, confirmation.name)) }, /* @__PURE__ */ React5.createElement("p", null, confirmation.note)), notice && /* @__PURE__ */ React5.createElement("div", { className: "gl-toast " + (notice.error ? "error" : ""), role: "alert" }, notice.text, /* @__PURE__ */ React5.createElement("button", { "aria-label": "Dismiss", onClick: () => announce() }, /* @__PURE__ */ React5.createElement(Icon, { name: "close" })))));
}
var main_default = {
  id: "galere",
  name: "Gal\xE8re",
  register(ctx) {
    ctx.registerMany([
      { id: "page", area: ROUTES_AREA, data: { path: "/galere" }, render: () => /* @__PURE__ */ React5.createElement(App, { ctx }) },
      { id: "nav", area: SIDEBAR_NAV_AREA, data: { path: "/galere", label: "Gal\xE8re", codicon: "project" } }
    ]);
  }
};
export {
  Activation,
  main_default as default
};
