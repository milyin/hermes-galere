const GALERE_BUILD = "d4ecd18531e9d5c1";
// main.jsx
import React24, { useCallback as useCallback2, useEffect as useEffect16, useRef as useRef14, useState as useState21, useSyncExternalStore as useSyncExternalStore2 } from "react";
import { host as host2, PALETTE_AREA, ROUTES_AREA, SIDEBAR_NAV_AREA } from "@hermes/plugin-sdk";

// common.jsx
import React, { createContext, useContext, useEffect, useId, useLayoutEffect, useRef, useState } from "react";

// docs.mjs
var documentation = "https://milyin.github.io/hermes-galere/docs/";
var topics = {
  home: "",
  setup: "setup/",
  tools: "setup/#prerequisites",
  codex: "setup/#how-codex-runs",
  copilot: "setup/#how-copilot-runs",
  ollama: "setup/#how-ollama-runs",
  gateway: "team/#gateway",
  operator: "team/#operator",
  app: "team/#github-app",
  accounts: "team/#accounts-at-a-glance",
  staff: "team/#staff",
  forum: "forum/",
  workers: "team/#workers",
  manager: "team/#github-manager",
  technician: "team/#technician",
  register: "github-app/#register-the-bot",
  existing: "github-app/#use-an-existing-app",
  grant: "github-app/#grant-access-to-your-repositories",
  download: "github-app/#download-the-private-key",
  terminal: "keys/#import-from-a-terminal-instead",
  rotation: "keys/#storage-and-rotation",
  verify: "connect/#review-the-connection",
  profiles: "connect/#give-staff-access-to-models",
  start: "connect/#start-automation",
  first: "first-issue/",
  cards: "cards/",
  intake: "cards/#intake-label",
  planning: "cards/#umbrella-issues",
  links: "cards/#create-or-edit-a-card",
  priority: "cards/#priority-and-dependencies",
  status: "cards/#understand-a-cards-status",
  approval: "cards/#approval-and-delivery",
  queues: "cards/#merge-queues",
  reports: "cards/#decide-what-to-do-with-a-report",
  scratch: "cards/#sessions-and-card-scratch-directories",
  conversation: "cards/#talk-to-a-worker",
  restart: "cards/#retry-park-restart-or-delete",
  model: "pipelines/#choose-a-model-and-instructions",
  memory: "pipelines/#worker-memory",
  pipeline: "pipelines/",
  steps: "pipelines/#edit-a-worker-step",
  loops: "pipelines/#stop-repeated-work",
  results: "pipelines/#results-and-destinations",
  preview: "pipelines/#test-a-reply",
  snapshot: "pipelines/#change-a-running-pipeline",
  scheduler: "schedules/#scheduler-and-schedules",
  cron: "schedules/#set-a-schedule",
  slots: "schedules/#worker-slots",
  limits: "schedules/#machine-limits",
  runs: "schedules/#find-a-run",
  stats: "schedules/#activity-and-stats",
  logs: "schedules/#diagnostic-log",
  retention: "schedules/#history-and-retention",
  repositories: "projects/#several-repositories-or-apps",
  backup: "backup/",
  maintenance: "maintenance/",
  update: "maintenance/#verify-an-update",
  repair: "maintenance/#review-a-local-repair",
  troubleshooting: "troubleshooting/",
  config: "configuration/",
  merge: "configuration/#merge-a-template-update",
  developer: "configuration/#developer-settings"
};

// common.jsx
var Context = createContext(null);
var useApp = () => useContext(Context);
var harnessNames = { codex: "Codex", copilot: "Copilot", ollama: "Ollama" };
var roles = {
  GitHubManager: "GitHub Manager",
  ProjectManager: "Project Manager",
  Technician: "Technician",
  RepairService: "Repair Service"
};
var label = (name) => Object.hasOwn(roles, name) ? roles[name] : name;
var copy = (obj) => JSON.parse(JSON.stringify(obj));
var id = (value) => value ? value.slice(0, 7) : "\u2014";
var cardLabel = (row) => row && row.name + " \xB7 " + row.title;
function CardRef({ name, id: id2 }) {
  const value = name || id2;
  const label2 = name ? "Card name" : "Card ID";
  const { announce } = useApp();
  if (!value) return null;
  async function copyReference(event) {
    event.stopPropagation();
    window.getSelection()?.selectAllChildren(event.currentTarget);
    try {
      await navigator.clipboard.writeText(value);
      announce({ text: label2 + " copied." });
    } catch {
      announce({ text: label2 + " selected. Use Copy to copy it to the clipboard." });
    }
  }
  return /* @__PURE__ */ React.createElement(
    "button",
    {
      type: "button",
      className: "gl-card-id",
      "aria-label": "Copy " + label2.toLowerCase() + " " + value,
      title: "Copy " + label2.toLowerCase() + " \xB7 " + value,
      onClick: copyReference
    },
    value
  );
}
function projectName(state, key) {
  if (!key) return "Installation";
  const project = state.projects.find((p) => p.id === key);
  if (!project) return "Removed project \xB7 " + id(key);
  return state.projects.some((p) => p.id !== key && p.name === project.name) ? project.name + " \xB7 " + id(key) : project.name;
}
var format = (at2, full = false) => at2 ? new Date(at2 * 1e3).toLocaleString(
  void 0,
  full ? { dateStyle: "medium", timeStyle: "short" } : { hour: "2-digit", minute: "2-digit", second: "2-digit" }
) : "\u2014";
var age = (sec) => sec == null ? "\u2014" : sec < 60 ? Math.round(sec) + "s" : sec < 3600 ? Math.floor(sec / 60) + "m " + Math.floor(sec % 60) + "s" : Math.floor(sec / 3600) + "h " + Math.floor(sec / 60 % 60) + "m";
function cardDisk(readings2, id2) {
  if (!readings2) return "Measuring\u2026";
  const bytes = readings2[id2];
  if (bytes == null) return "Unavailable";
  return formatBytes(bytes);
}
function formatBytes(bytes) {
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let unit = 0;
  while (unit < units.length - 1 && bytes >= 1024 ** (unit + 1)) unit++;
  return Number((bytes / 1024 ** unit).toFixed(1)) + " " + units[unit];
}
var count = (n) => new Intl.NumberFormat().format(n);
var title = (code) => code.replaceAll(/[._-]/g, " ").replace(/^\w/, (l) => l.toUpperCase());
var tags = {
  running: ["Running", "good"],
  verifying: ["Verifying reply", "amber"],
  reserved: ["Reserved", "blue"],
  controlled: ["Operator control", "amber"],
  blocked: ["Blocked", "amber"],
  quiet_host: ["Waiting for quiet host", "amber"],
  stalled: ["Stalled", "red"],
  invalid: ["Invalid pipeline", "red"],
  parked: ["Parked", "dim"],
  failed: ["Failed", "red"],
  finished: ["Finished", "good"],
  skipped: ["Skipped", "amber"]
};
var tagLabel = (key) => tags[key]?.[0] || title(key);
function runState(run) {
  return !run.handled && run.metrics?.worker_finished != null ? "verifying" : run.state;
}
function runDuration(run, now) {
  return age((run.metrics?.worker_finished ?? run.finish ?? now) - run.start);
}
var names = {
  GitHubManager: "indigo",
  Architect: "teal",
  Developer: "blue",
  Reviewer: "purple",
  Technician: "brown",
  RepairService: "red"
};
var paint = (name) => "var(--gl-" + (Object.hasOwn(names, name) ? names[name] : "teal") + ")";
function skipReason(reason) {
  const reasons = {
    paused: "The project was paused.",
    running: "A previous turn was still running. Check Stats \u2192 Runs and skips.",
    missed: "The scheduler missed this time. Check gateway status in Settings \u2192 System.",
    slots: "All Worker slots were in use. Wait for a slot or review the project limit.",
    global_slots: "All global Worker slots were in use. Review the limit in Settings \u2192 System.",
    memory: "Available memory was below the installation minimum.",
    disk: "Free disk space was below the installation minimum.",
    workspace_disk: "Free space on the project scratch disk was below the installation minimum.",
    workspace_unavailable: "Check the project scratch directory, mount and write permissions on the gateway.",
    cpu: "CPU usage reached the installation limit.",
    cpu_temperature: "CPU temperature reached the installation limit.",
    codex_quota: "Codex usage reached the current allowance. Check Shared statistics in Stats.",
    codex_priority: "Codex Workers had priority. This check can run at its next scheduled time."
  };
  return Object.hasOwn(reasons, reason) ? reasons[reason] : reason;
}
var shapes = {
  Overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  "Merge Queues": "M6 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM6 8v8m0 6a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM18 8q0 5-6 5t-6 4",
  Cards: "M4 5h16v15H4z M8 2v5m8-5v5M7 11h10M7 15h7",
  Team: "M16 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M9 3a4 4 0 1 1 0 8a4 4 0 0 1 0-8 M16 4a4 4 0 0 1 0 7m2 3q4 1 4 6",
  Projects: "M3 5h7l2 3h9v12H3z M3 11h18",
  Workflow: "M4 5h6v6H4zM14 13h6v6h-6zM10 8h7v5M7 11v5h7",
  Pipelines: "M4 5h6v6H4zM14 13h6v6h-6zM10 8h7v5M7 11v5h7",
  Schedules: "M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M12 7v5l4 2",
  Forum: "M4 3h12a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H9l-5 4v-4H3V4a1 1 0 0 1 1-1z M20 7h1v12h-2v3l-5-3h-4 M7 7h6M7 10h4",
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
  undo: "M9 5l-6 6 6 6M3 11h11a6 6 0 0 1 6 6v2",
  redo: "M15 5l6 6-6 6M21 11H10a6 6 0 0 0-6 6v2",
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
  return /* @__PURE__ */ React.createElement("div", { className: "gl-brand" }, /* @__PURE__ */ React.createElement("svg", { width: "32", height: "32", viewBox: "0 0 36 36", "aria-hidden": "true" }, /* @__PURE__ */ React.createElement("rect", { width: "36", height: "36", rx: "9", fill: "#115c55" }), /* @__PURE__ */ React.createElement("path", { d: "M17 5 7 19h10zm3 3v11h8z", fill: "#d5efdc" }), /* @__PURE__ */ React.createElement("path", { d: "M5 21h26l-6 6H11z", fill: "#fff" }), /* @__PURE__ */ React.createElement("path", { d: "m8 31 8-8m0 8 8-8", stroke: "#e9b65d", strokeWidth: "2", strokeLinecap: "round" })), /* @__PURE__ */ React.createElement("span", null, "Gal\xE8re"));
}
function Button({ children, icon, tone = "", ...props }) {
  const { pending } = useApp();
  return /* @__PURE__ */ React.createElement(
    "button",
    {
      type: "button",
      className: "gl-btn " + tone,
      ...props,
      "aria-disabled": pending || void 0,
      onClick: pending ? (e) => e.preventDefault() : props.onClick
    },
    icon && /* @__PURE__ */ React.createElement(Icon, { name: icon }),
    children != null && /* @__PURE__ */ React.createElement("span", null, children)
  );
}
function HarnessGuide({ harness, children }) {
  if (harness === "ollama") return /* @__PURE__ */ React.createElement(Doc, { topic: "ollama" }, children);
  if (harness === "copilot") return /* @__PURE__ */ React.createElement(Doc, { topic: "copilot" }, children);
  if (harness === "codex") return /* @__PURE__ */ React.createElement(Doc, { topic: "codex" }, children);
  return /* @__PURE__ */ React.createElement(Doc, { topic: "tools" }, children);
}
function Doc({ topic, children, standalone = false }) {
  return /* @__PURE__ */ React.createElement(Link, { url: documentation + topics[topic], inline: !standalone }, children);
}
function Link({ url, children, button = false, inline = false }) {
  const { ctx, selectable } = useApp();
  if (!/^https?:\/\//i.test(url || "")) return /* @__PURE__ */ React.createElement("span", { className: "gl-mono" }, children || url);
  return /* @__PURE__ */ React.createElement(
    "a",
    {
      className: button ? "gl-btn gl-link" : inline ? "gl-link gl-doc" : "gl-link",
      title: "Opens outside Gal\xE8re",
      href: url,
      draggable: selectable ? false : void 0,
      target: "_blank",
      rel: "noopener noreferrer",
      onClick: (e) => {
        if (ctx.os?.openExternal) {
          e.preventDefault();
          ctx.os.openExternal(url);
        }
      }
    },
    /* @__PURE__ */ React.createElement("span", null, children || url),
    !inline && /* @__PURE__ */ React.createElement(Icon, { size: 13, name: "link" })
  );
}
function Tag({ value, children, tone }) {
  return /* @__PURE__ */ React.createElement("span", { className: "gl-tag " + (tone || tags[value]?.[1] || "dim") }, children || tagLabel(value));
}
var hasIntake = (cfg) => Object.values(cfg.schedules).some((job) => job.enabled && job.agent === "GitHubManager");
function IntakeOff() {
  return /* @__PURE__ */ React.createElement("div", { className: "gl-stack", role: "status" }, /* @__PURE__ */ React.createElement("h4", null, "Automatic GitHub checks are off"), /* @__PURE__ */ React.createElement("p", null, "Enable or add a GitHub Manager schedule to pick up issues and approvals. Use Run now on a Manager job for a single check."));
}
function IssueList({ repository, intake, children }) {
  const params = new URLSearchParams({ q: 'is:issue is:open label:"' + intake.replaceAll('"', '\\"') + '"' });
  return /* @__PURE__ */ React.createElement(Link, { url: "https://github.com/" + repository + "/issues?" + params }, children || repository + " issues");
}
function LogLink({ action, trace, children = "View diagnostic log" }) {
  const { showLogs, operation } = useApp();
  const current = trace || (action && operation?.action === action ? operation.trace : void 0);
  return /* @__PURE__ */ React.createElement(
    "button",
    {
      className: "gl-text-btn gl-log-link",
      type: "button",
      onClick: () => showLogs({ filter: action || "all", trace: current })
    },
    children
  );
}
function RunLink({ run, card, project, children = "View run log" }) {
  const { open } = useApp();
  return /* @__PURE__ */ React.createElement(Button, { tone: "small", onClick: () => open("session", { run, card, project }) }, children);
}
function Help({ title: title2, children, expanded }) {
  return /* @__PURE__ */ React.createElement("details", { className: "gl-help", open: expanded || void 0 }, /* @__PURE__ */ React.createElement("summary", null, title2), /* @__PURE__ */ React.createElement("div", { className: "gl-stack" }, children));
}
function Problem({ children }) {
  return children ? /* @__PURE__ */ React.createElement("div", { className: "gl-problem", role: "alert" }, children) : null;
}
function Message({ quiet = false }) {
  const { notice, announce, recovery, state, retryRead, operation, pending } = useApp();
  if (recovery)
    return /* @__PURE__ */ React.createElement("div", { className: "gl-update" + (state ? "" : " gl-update-start"), role: "alert" }, /* @__PURE__ */ React.createElement("div", { className: "gl-stack" }, !state && /* @__PURE__ */ React.createElement(Brand, null), /* @__PURE__ */ React.createElement("strong", null, recovery.overviewError ? "Couldn\u2019t load the overview" : "Finish updating Gal\xE8re"), recovery.overviewError ? /* @__PURE__ */ React.createElement("p", null, recovery.overviewError) : recovery === "reload" ? /* @__PURE__ */ React.createElement("p", null, "This tab is using the previous version. Reload the tab to continue.") : recovery.httpBuild ? /* @__PURE__ */ React.createElement(React.Fragment, null, /* @__PURE__ */ React.createElement("p", null, "The HTTP API is running build ", /* @__PURE__ */ React.createElement("code", null, recovery.httpBuild), ". Gal\xE8re has build", " ", /* @__PURE__ */ React.createElement("code", null, recovery.installedBuild), " installed. The gateway couldn\u2019t load a matching overview."), /* @__PURE__ */ React.createElement("p", null, "Run this command in the default Hermes profile, then choose Check again."), /* @__PURE__ */ React.createElement("code", null, "hermes galere-check ", /* @__PURE__ */ React.createElement("span", { className: "gl-flags" }, "--refresh-http --require-http")), /* @__PURE__ */ React.createElement("p", null, "If the gateway itself is out of date, run ", /* @__PURE__ */ React.createElement("code", null, "hermes gateway restart"), " when safe and reload this tab.")) : recovery === "incomplete" ? /* @__PURE__ */ React.createElement("p", null, "Wait for the installation to finish. If this message stays, check the installed files with", " ", /* @__PURE__ */ React.createElement("code", null, "hermes galere-check"), ".") : /* @__PURE__ */ React.createElement("p", null, "The Hermes gateway is still serving an older Gal\xE8re API. If it stays on this version, wait until it\u2019s safe to interrupt other work. Run ", /* @__PURE__ */ React.createElement("code", null, "hermes gateway restart"), " on the gateway machine, then reload this tab."), state && /* @__PURE__ */ React.createElement("p", null, "Changes are paused. Copy any unsaved edits before reloading."), /* @__PURE__ */ React.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React.createElement("button", { type: "button", className: "gl-btn", onClick: retryRead }, recovery.overviewError ? "Try again" : "Check again"), recovery.overviewError ? /* @__PURE__ */ React.createElement(Doc, { topic: "troubleshooting" }, "Troubleshooting") : /* @__PURE__ */ React.createElement(Doc, { topic: "update" }, "How to verify an update"))));
  if (!quiet && pending && operation?.state === "running")
    return /* @__PURE__ */ React.createElement("div", { className: "gl-message gl-running" }, /* @__PURE__ */ React.createElement("span", { className: "gl-grow", role: "status" }, operation.name, "\u2026"), /* @__PURE__ */ React.createElement(LogLink, { action: operation.action }));
  if (!notice) return null;
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      className: "gl-message" + (notice.error ? " gl-problem" : ""),
      role: notice.error ? "alert" : "status"
    },
    /* @__PURE__ */ React.createElement("span", { className: "gl-grow" }, notice.text),
    notice.run && /* @__PURE__ */ React.createElement(RunLink, { run: notice.run }),
    !notice.run && notice.log && /* @__PURE__ */ React.createElement(LogLink, { ...notice.log }),
    notice.retry && /* @__PURE__ */ React.createElement(Button, { onClick: notice.retry }, "Try again"),
    /* @__PURE__ */ React.createElement("button", { type: "button", "aria-label": "Dismiss", onClick: () => announce() }, /* @__PURE__ */ React.createElement(Icon, { name: "close" }))
  );
}
function useDirty(changed) {
  const { drafts } = useApp();
  const id2 = useId();
  useEffect(() => {
    if (!changed) return;
    drafts.current.add(id2);
    const warn = (event) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      drafts.current.delete(id2);
      window.removeEventListener("beforeunload", warn);
    };
  }, [changed, drafts, id2]);
}
function useDismiss(changed, close, note = "You\u2019ll lose your unsaved edits. Cancel to continue editing.") {
  const { ask } = useApp();
  useDirty(changed);
  return () => changed ? ask("Discard changes", note, close) : close();
}
function useInvalidFocus(root, pending) {
  const [request, move] = useState(0);
  const applied = useRef(0);
  useLayoutEffect(() => {
    if (pending || applied.current === request) return;
    applied.current = request;
    const scope = root.current;
    const element = scope.querySelector('[aria-invalid="true"]:enabled:not([inert] *)') || scope.querySelector(".gl-form-error:not([inert] *)");
    if (!element) return;
    element.closest("details")?.setAttribute("open", "");
    element.focus();
    const field = element.closest(".gl-field");
    if (field && field.clientHeight <= (field.closest(".gl-sheet-body, .gl-frame")?.clientHeight || 0))
      field.scrollIntoView({ block: "nearest" });
  }, [root, pending, request]);
  return () => move((n) => n + 1);
}
function ImportKey({ appId, onSaved, imported = false }) {
  const { send, defaultProfile, perform, ask, update, operation } = useApp();
  const picker = useRef();
  const [issue, setIssue] = useState("");
  const [saved, setSaved] = useState("");
  const id2 = String(appId || "").trim();
  const valid = validId(id2);
  const [busy, checking] = useState(false);
  useEffect(() => {
    setIssue("");
  }, [id2]);
  if (!defaultProfile)
    return /* @__PURE__ */ React.createElement("p", null, "Switch to the default Hermes profile to import private keys. You can still check access with keys already in Hermes.");
  const upload = (file, replace = false) => perform(
    async () => {
      setSaved("");
      setIssue("");
      checking(true);
      if (!file.size || file.size > 65536) throw new Error("Choose a GitHub App .pem file up to 64 KiB.");
      let reply;
      try {
        reply = await send("github-key", { app_id: id2, pem: await file.text(), replace });
      } catch {
        throw new Error("Key import failed. Check the file and your connection to Hermes.");
      }
      checking(false);
      if (reply?.recovery) update(reply.recovery);
      if (!reply?.ok) throw new Error(reply?.error || "Hermes could not import this key.");
      if (!reply.saved) {
        ask(
          "Replace key",
          "Hermes already has a key for App " + id2 + ". Replacing it affects every project using this App.",
          () => upload(file, true)
        );
        return;
      }
      setSaved(id2);
      onSaved?.();
    },
    (e) => {
      checking(false);
      setIssue(e.message);
      return true;
    }
  );
  return /* @__PURE__ */ React.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React.createElement(
    "input",
    {
      hidden: true,
      type: "file",
      accept: ".pem",
      "aria-label": "GitHub App private key",
      ref: picker,
      onChange: (event) => {
        const file = event.target.files[0];
        event.target.value = "";
        if (file && valid) upload(file);
      }
    }
  ), /* @__PURE__ */ React.createElement(Button, { disabled: !valid, onClick: () => picker.current.click() }, busy ? "Importing\u2026" : "Import .pem"), saved && saved === id2 || imported ? /* @__PURE__ */ React.createElement("div", { role: "status" }, /* @__PURE__ */ React.createElement(Tag, { tone: "good" }, "Key imported for App ", id2), /* @__PURE__ */ React.createElement("div", null, /* @__PURE__ */ React.createElement("small", null, "You can delete the download."))) : /* @__PURE__ */ React.createElement("small", null, valid ? "Saves immediately in Hermes for App " + id2 : "Enter an App ID first")), /* @__PURE__ */ React.createElement(Problem, null, issue), (issue || saved === id2) && operation?.action === "github-key" && /* @__PURE__ */ React.createElement("div", null, /* @__PURE__ */ React.createElement(LogLink, { action: "github-key" }, "View import log")));
}
function Heading({ name, note, children }) {
  return /* @__PURE__ */ React.createElement("div", { className: "gl-heading" }, /* @__PURE__ */ React.createElement("div", null, /* @__PURE__ */ React.createElement("h2", null, name), note && /* @__PURE__ */ React.createElement("p", null, note)), /* @__PURE__ */ React.createElement("div", { className: "gl-row" }, children));
}
function Panel({ name, action, children, sub, onFocus }) {
  return /* @__PURE__ */ React.createElement("section", { className: "gl-panel", onFocus }, name && /* @__PURE__ */ React.createElement("div", { className: "gl-panel-title" }, /* @__PURE__ */ React.createElement("div", null, /* @__PURE__ */ React.createElement("h3", null, name), sub && /* @__PURE__ */ React.createElement("p", null, sub)), action), children);
}
function Empty({ children }) {
  return /* @__PURE__ */ React.createElement("div", { className: "gl-empty" }, children);
}
var validId = (value) => /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value));
function Input({ value, onChange, label: caption, note, error, options, rows, type, ...props }) {
  const id2 = useId();
  const { pending, recovery } = useApp();
  const copyOnly = !!recovery && !options;
  const bind = {
    ...props,
    disabled: pending && !copyOnly || props.disabled,
    readOnly: copyOnly || props.readOnly,
    id: id2,
    value: value ?? "",
    "aria-invalid": error ? true : void 0,
    "aria-describedby": [error && id2 + "-error", note && id2 + "-note"].filter(Boolean).join(" ") || void 0,
    onChange: (e) => onChange(type === "number" && e.target.value !== "" ? Number(e.target.value) : e.target.value)
  };
  return /* @__PURE__ */ React.createElement("div", { className: "gl-field" }, /* @__PURE__ */ React.createElement("label", { htmlFor: id2 }, caption), note && /* @__PURE__ */ React.createElement("small", { id: id2 + "-note" }, note), error && /* @__PURE__ */ React.createElement("span", { className: "gl-invalid", id: id2 + "-error", role: "alert" }, error), options ? /* @__PURE__ */ React.createElement("select", { ...bind }, options.map(
    (v, i) => Array.isArray(v) ? /* @__PURE__ */ React.createElement("option", { key: i, value: v[0] }, v[1]) : /* @__PURE__ */ React.createElement("option", { key: i }, v)
  )) : rows ? /* @__PURE__ */ React.createElement("textarea", { rows, ...bind }) : /* @__PURE__ */ React.createElement("input", { type: type || "text", ...bind }));
}
function Check({ checked, onChange, children, disabled = false, inputRef }) {
  const { pending } = useApp();
  return /* @__PURE__ */ React.createElement("label", { className: "gl-check" }, /* @__PURE__ */ React.createElement(
    "input",
    {
      type: "checkbox",
      ref: inputRef,
      disabled: disabled || pending,
      checked: !!checked,
      onChange: (e) => onChange(e.target.checked)
    }
  ), children);
}
function Pairs({ items }) {
  return /* @__PURE__ */ React.createElement("dl", { className: "gl-pairs" }, items.map(([name, value]) => /* @__PURE__ */ React.createElement(React.Fragment, { key: name }, /* @__PURE__ */ React.createElement("dt", null, name), /* @__PURE__ */ React.createElement("dd", null, value ?? "\u2014"))));
}
function revealFocus(event) {
  const field = event.target;
  const area = event.currentTarget;
  if (field === area || !area.contains(field) || !field.matches(":focus-visible")) return;
  const box = field.getBoundingClientRect();
  const panel = area.getBoundingClientRect();
  if (box.height <= panel.height && (box.top < panel.top || box.bottom > panel.bottom))
    field.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
}
function Sheet({ name, heading, close, children, footer, wide = false, inspecting = false, quiet = false }) {
  const ref2 = useRef();
  const closeButton = useRef();
  const onSheetFocus = useFocusFallback(closeButton);
  const { pending, recovery } = useApp();
  useLayoutEffect(() => {
    const previous = document.activeElement;
    const dialog = ref2.current;
    dialog.focus({ preventScroll: true });
    const muted = [];
    let child = dialog.parentElement;
    while (child && !child.classList.contains("gl-root")) {
      for (const other of child.parentElement.children) {
        if (other !== child && !other.inert && !other.classList.contains("gl-overlay")) {
          other.inert = true;
          muted.push(other);
        }
        if (other === child && child.parentElement.classList.contains("gl-root")) break;
      }
      if (child.classList.contains("gl-overlay")) {
        for (const other of child.closest(".gl-root").querySelectorAll(".gl-overlay")) {
          if (other === child) break;
          if (!other.inert && !other.contains(child)) {
            other.inert = true;
            muted.push(other);
          }
        }
      }
      child = child.parentElement;
    }
    return () => {
      for (const node of muted) node.inert = false;
      if (previous?.isConnected) previous.focus({ preventScroll: true });
    };
  }, []);
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      className: "gl-overlay",
      onKeyDown: (e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          if (!pending || inspecting) close();
        }
        if (e.key === "Tab") {
          e.stopPropagation();
          const controls = [
            ...ref2.current.querySelectorAll("button,a[href],input,textarea,select,summary,[tabindex]")
          ].filter(
            (el) => !el.disabled && !el.closest("[inert]") && el.tabIndex >= 0 && el.getClientRects().length
          );
          const first2 = controls[0], last = controls.at(-1);
          if (!first2 || e.shiftKey && (e.target === first2 || !controls.includes(e.target)) || !e.shiftKey && e.target === last) {
            e.preventDefault();
            const target = e.shiftKey ? last : first2;
            target?.focus();
          }
        }
      }
    },
    /* @__PURE__ */ React.createElement(
      "section",
      {
        className: "gl-sheet " + (wide ? "wide" : ""),
        role: "dialog",
        "aria-modal": "true",
        "aria-label": name,
        ref: ref2,
        onFocus: onSheetFocus,
        tabIndex: -1
      },
      /* @__PURE__ */ React.createElement("div", { className: "gl-sheet-top" }, /* @__PURE__ */ React.createElement("h2", null, heading || name), inspecting ? /* @__PURE__ */ React.createElement("button", { ref: closeButton, type: "button", className: "gl-btn ghost", "aria-label": "Close log", onClick: close }, /* @__PURE__ */ React.createElement(Icon, { name: "close" })) : /* @__PURE__ */ React.createElement(Button, { ref: closeButton, tone: "ghost", "aria-label": "Close", icon: "close", onClick: close })),
      !inspecting && /* @__PURE__ */ React.createElement(Message, { quiet }),
      /* @__PURE__ */ React.createElement("div", { className: "gl-sheet-body", tabIndex: recovery ? 0 : void 0, onFocus: revealFocus }, children),
      footer && /* @__PURE__ */ React.createElement("footer", null, footer)
    )
  );
}
function EditSheet({ name, dirty, close, save, action, disabled, wide, children }) {
  const dismiss = useDismiss(dirty, close);
  return /* @__PURE__ */ React.createElement(
    Sheet,
    {
      name,
      close: dismiss,
      wide,
      footer: /* @__PURE__ */ React.createElement(React.Fragment, null, /* @__PURE__ */ React.createElement(Button, { onClick: dismiss }, "Cancel"), /* @__PURE__ */ React.createElement(Button, { tone: "primary", disabled, onClick: save }, action))
    },
    children
  );
}
function useFocusFallback(fallback) {
  const focused = useRef();
  useLayoutEffect(() => {
    if (!focused.current || focused.current.isConnected) return;
    if (fallback.current?.closest("[inert]")) return;
    focused.current = null;
    if (document.activeElement === document.body) fallback.current?.focus();
  });
  return (event) => {
    focused.current = event.target;
  };
}
function ListDialog({
  name = "Filter",
  active,
  summary,
  clear,
  selectAll,
  restore,
  buttonRef,
  children
}) {
  const [visible, show] = useState(false);
  const close = () => show(false);
  return /* @__PURE__ */ React.createElement(React.Fragment, null, summary && /* @__PURE__ */ React.createElement("small", { className: "gl-list-count", role: "status" }, summary), /* @__PURE__ */ React.createElement(
    Button,
    {
      ref: buttonRef,
      "aria-haspopup": "dialog",
      "aria-description": active ? "Custom settings active" : void 0,
      tone: active ? "gl-list-custom" : "",
      onClick: () => show(true)
    },
    name
  ), visible && /* @__PURE__ */ React.createElement(
    Sheet,
    {
      name,
      close,
      footer: /* @__PURE__ */ React.createElement(React.Fragment, null, summary && /* @__PURE__ */ React.createElement("small", { role: "status", className: "gl-grow" }, summary), /* @__PURE__ */ React.createElement(Button, { tone: "primary", onClick: close }, "Done"))
    },
    children,
    /* @__PURE__ */ React.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React.createElement(Button, { onClick: clear }, "Clear"), selectAll && /* @__PURE__ */ React.createElement(Button, { onClick: selectAll }, "Select all"), restore && /* @__PURE__ */ React.createElement(Button, { onClick: restore }, "Restore defaults"))
  ));
}
function useQuery(action, params, interval2 = 0, delay = 0) {
  const { read, revision, fail, retryRead } = useApp();
  const [data, setData] = useState();
  const key = JSON.stringify(params);
  useEffect(() => {
    if (!action) return;
    let timer, alive = true;
    const load = async () => {
      try {
        const x = await read(action, JSON.parse(key));
        if (alive) setData({ key, action, value: x });
      } catch (e) {
        if (alive) fail(e, retryRead);
      }
      if (alive && interval2) timer = setTimeout(load, interval2);
    };
    if (delay) timer = setTimeout(load, delay);
    else load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [key, action, interval2, delay, revision]);
  return data?.key === key && data.action === action ? data.value : void 0;
}
function Tabs({ label: label2, items, selected, choose, context, focusOnMount = false, children }) {
  const key = useId();
  return /* @__PURE__ */ React.createElement(React.Fragment, null, /* @__PURE__ */ React.createElement("div", { className: "gl-tab-bar" }, context, /* @__PURE__ */ React.createElement("div", { className: "gl-subtabs", role: "tablist", "aria-label": label2 }, items.map((item, i) => /* @__PURE__ */ React.createElement(
    Button,
    {
      key: item,
      id: key + i,
      role: "tab",
      autoFocus: focusOnMount && item === selected,
      tone: "ghost",
      "aria-selected": item === selected,
      "aria-controls": key + "panel",
      tabIndex: item === selected ? 0 : -1,
      onClick: () => {
        if (item !== selected) choose(item);
      },
      onKeyDown: (e) => {
        let n = {
          Home: 0,
          End: items.length - 1,
          ArrowRight: (i + 1) % items.length,
          ArrowLeft: (i + items.length - 1) % items.length
        }[e.key];
        if (n === void 0) return;
        e.preventDefault();
        document.getElementById(key + n)?.focus();
        if (items[n] !== selected) choose(items[n]);
      }
    },
    item
  )))), /* @__PURE__ */ React.createElement(
    "div",
    {
      role: "tabpanel",
      className: "gl-stack",
      id: key + "panel",
      "aria-labelledby": key + items.indexOf(selected)
    },
    children
  ));
}
function DeliveryChecks({ results, compact: compact2 = false, suiteControl }) {
  if (results?.unavailable) return /* @__PURE__ */ React.createElement("p", null, "CI unavailable. Check every delivery on GitHub.");
  if (!results?.length) return null;
  return /* @__PURE__ */ React.createElement("div", { className: "gl-stack gl-delivery-checks" }, results.map((result) => /* @__PURE__ */ React.createElement("div", { key: result.url }, /* @__PURE__ */ React.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React.createElement(Link, { url: result.url }, result.pull), /* @__PURE__ */ React.createElement(Tag, null, result.draft == null ? "Readiness unknown" : result.draft ? "Draft" : "Ready"), /* @__PURE__ */ React.createElement(Tag, { tone: result.state === "Passed" ? "good" : result.state === "Failed" ? "red" : "dim" }, "CI \xB7 ", result.state), !compact2 && result.head && /* @__PURE__ */ React.createElement("code", null, result.head.slice(0, 8))), result.problems.length > 0 && /* @__PURE__ */ React.createElement("ul", null, result.problems.map((problem, i) => /* @__PURE__ */ React.createElement("li", { key: i }, /* @__PURE__ */ React.createElement(Link, { inline: true, url: problem.url }, problem.name), " \xB7 ", problem.state.replaceAll("_", " "), problem.dormant_blocked && /* @__PURE__ */ React.createElement(React.Fragment, null, " \xB7 ", problem.dormant_blocked), suiteControl?.(result, problem)))))));
}

// setup.jsx
import React4, { useEffect as useEffect4, useId as useId3, useLayoutEffect as useLayoutEffect2, useRef as useRef3, useState as useState4 } from "react";

// prerequisites.jsx
import React2, { useCallback, useEffect as useEffect2, useId as useId2, useRef as useRef2, useState as useState2 } from "react";
function usePrerequisites(call) {
  const request = useRef2(0);
  const [status, set] = useState2({});
  const invalidate = useCallback(() => {
    ++request.current;
    set({ stale: true });
  }, []);
  const check = useCallback(
    async (id2) => {
      const n = ++request.current;
      set({ checking: true });
      try {
        const report = await call("action", "check_prerequisites", id2 ? { app_id: Number(id2) } : {});
        if (n !== request.current) return;
        if (!Array.isArray(report?.apps) || !Array.isArray(report.starter_workers) || !report.starter_workers.length || typeof report.ready !== "boolean" || typeof report.can_restore !== "boolean" || ["git", "gh", ...Object.keys(harnessNames), "github"].some((key) => {
          const row = report.checks?.[key];
          return typeof row?.available !== "boolean" || typeof row.configured !== "boolean";
        }))
          throw new Error("Some check results are missing. Run hermes galere-check on the gateway machine.");
        set({ report });
        return report;
      } catch (e) {
        if (n === request.current) set({ failure: e.message });
        throw e;
      }
    },
    [call]
  );
  const retry = useCallback(() => {
    check().catch(() => {
    });
  }, [check]);
  return { ...status, check, retry, invalidate };
}
var levels = { required: "Required", at_least_one: "At least one", optional: "Optional" };
var tools = {
  git: ["Git", "https://git-scm.com/downloads", "Can save project settings in Git."],
  gh: ["GitHub CLI (gh)", "https://cli.github.com/", "Can use App credentials. No personal login needed."],
  codex: [
    "Codex CLI",
    "https://developers.openai.com/codex/cli/",
    /* @__PURE__ */ React2.createElement(React2.Fragment, null, "Runs with the Hermes account\u2019s ", /* @__PURE__ */ React2.createElement(Doc, { topic: "codex" }, "full access"), "."),
    /* @__PURE__ */ React2.createElement(Doc, { topic: "codex" }, "Sign-in help")
  ],
  copilot: [
    "Copilot CLI",
    "https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli",
    /* @__PURE__ */ React2.createElement(React2.Fragment, null, "Uses the Hermes account\u2019s ", /* @__PURE__ */ React2.createElement(Doc, { topic: "copilot" }, "Copilot sign-in"), " and full access."),
    /* @__PURE__ */ React2.createElement(Doc, { topic: "copilot" }, "Sign-in help")
  ],
  ollama: [
    "Ollama",
    "https://curl.se/download.html",
    /* @__PURE__ */ React2.createElement(React2.Fragment, null, "Runs a ", /* @__PURE__ */ React2.createElement(Doc, { topic: "ollama" }, "local model"), " on the gateway. Shell access starts off."),
    /* @__PURE__ */ React2.createElement(Doc, { topic: "ollama" }, "Local setup"),
    "curl"
  ]
};
function Row({ name, item, requirement, available, missing, children, ready, action }) {
  const level = requirement === "optional" ? requirement : item?.requirement || requirement;
  return /* @__PURE__ */ React2.createElement("tr", null, /* @__PURE__ */ React2.createElement("th", { scope: "row" }, name), /* @__PURE__ */ React2.createElement("td", { "data-label": "Requirement" }, level === "coding" || item?.group === "coding" && level !== "optional" ? "Codex, Copilot or Ollama" : levels[level]), /* @__PURE__ */ React2.createElement("td", { "data-label": "Availability" }, item ? /* @__PURE__ */ React2.createElement(Tag, { tone: item.available ? "good" : level === "optional" ? "dim" : "amber" }, item.available ? available : missing) : "\u2014"), /* @__PURE__ */ React2.createElement("td", { "data-label": "Configuration" }, /* @__PURE__ */ React2.createElement("div", { className: "gl-check-result" }, /* @__PURE__ */ React2.createElement("div", { className: "gl-grow" }, item ? /* @__PURE__ */ React2.createElement(React2.Fragment, null, item.configured ? /* @__PURE__ */ React2.createElement("strong", { className: "gl-ready" }, "Ready") : level !== "optional" && /* @__PURE__ */ React2.createElement("strong", null, "Action needed"), item.configured ? ready : children) : "\u2014"), action)));
}
function Prerequisites({ inWizard = false, restore = false }) {
  const { setup, open, defaultProfile } = useApp();
  const { report, checking, failure, retry, stale } = setup;
  const statusId = useId2();
  useEffect2(() => {
    if (!inWizard) retry();
  }, [inWizard, retry]);
  const checks = report?.checks;
  const backup = report?.apps.find((a) => a.backup);
  const app = restore ? backup : report?.apps.find((a) => a.slug && !a.error);
  const github2 = restore && checks ? {
    ...checks.github,
    configured: !!backup,
    error: report.apps.find((a) => a.backup_error)?.backup_error || checks.github.error
  } : checks?.github;
  const message = failure ? "Couldn\u2019t finish the checks. Try again." : stale ? "Key saved. Choose Check App in the dialog or Check again here." : !report ? "Checking prerequisites\u2026" : report.ready ? "Ready to connect. Your project starts paused." : report.can_restore ? "You can restore a backup. Project access is still missing." : "Finish the required setup to continue.";
  return /* @__PURE__ */ React2.createElement(
    Panel,
    {
      name: "Prerequisites",
      sub: /* @__PURE__ */ React2.createElement(React2.Fragment, null, "Checks run on the ", /* @__PURE__ */ React2.createElement(Doc, { topic: "gateway" }, "computer running Hermes"), ". Set up at least one Worker harness. You can mix them in a project. ", /* @__PURE__ */ React2.createElement(Doc, { topic: "tools" }, "What\u2019s checked")),
      action: /* @__PURE__ */ React2.createElement(Button, { icon: "refresh", disabled: checking, onClick: retry }, checking ? "Checking\u2026" : "Check again")
    },
    /* @__PURE__ */ React2.createElement("div", { className: "gl-checklist" }, /* @__PURE__ */ React2.createElement("table", { "aria-label": "Prerequisites", "aria-busy": !!checking }, /* @__PURE__ */ React2.createElement("thead", null, /* @__PURE__ */ React2.createElement("tr", null, ["Item", "Requirement", "Availability", "Configuration"].map((head) => /* @__PURE__ */ React2.createElement("th", { key: head, scope: "col" }, head)))), /* @__PURE__ */ React2.createElement("tbody", null, Object.entries(tools).map(([key, [title2, url, detail2, help2, client]]) => {
      const item = checks?.[key];
      const coding = Object.hasOwn(harnessNames, key);
      const optional = coding && !item?.configured && Object.keys(harnessNames).some((k) => checks?.[k]?.configured);
      return /* @__PURE__ */ React2.createElement(
        Row,
        {
          key,
          name: title2,
          item,
          requirement: coding ? optional ? "optional" : "coding" : "required",
          available: client ? `${client} installed` : "Installed",
          missing: client ? `${client} missing` : "Missing",
          ready: detail2
        },
        item?.available ? /* @__PURE__ */ React2.createElement(React2.Fragment, null, item.error, " ", help2 || /* @__PURE__ */ React2.createElement(Doc, { topic: "tools" }, "Troubleshoot")) : /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement(Link, { inline: true, url }, "Install ", client || title2), " ", "for the account running Hermes, then check again.")
      );
    }), /* @__PURE__ */ React2.createElement(
      Row,
      {
        name: /* @__PURE__ */ React2.createElement(Doc, { topic: "app" }, "GitHub App"),
        item: github2,
        requirement: "at_least_one",
        available: "Key saved",
        missing: "No key",
        ready: /* @__PURE__ */ React2.createElement(React2.Fragment, null, app?.slug, "[bot]", " ", restore ? "can read and write backups." : "can work on selected repositories."),
        action: /* @__PURE__ */ React2.createElement(
          Button,
          {
            tone: app ? "small" : "primary",
            onClick: () => open("appSetup", { restore, allowBackup: !inWizard })
          },
          app ? "Add or check App" : "Set up GitHub App"
        )
      },
      !restore && backup && /* @__PURE__ */ React2.createElement(React2.Fragment, null, "Backup access only. "),
      github2?.error || (restore ? "Give Gal\xE8re access to the repository that stores your configuration backup." : "Give Gal\xE8re a bot identity to open pull requests. You approve them from your own account.")
    )))),
    failure && /* @__PURE__ */ React2.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React2.createElement(Problem, null, failure)),
    !defaultProfile && /* @__PURE__ */ React2.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React2.createElement("p", null, "To import a new App key, switch to the default Hermes profile.")),
    /* @__PURE__ */ React2.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React2.createElement("span", { role: "status", id: statusId }, message), /* @__PURE__ */ React2.createElement(LogLink, { action: "check_prerequisites" }), !inWizard && /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React2.createElement(
      Button,
      {
        disabled: !report?.ready,
        "aria-describedby": statusId,
        tone: "primary",
        icon: "plus",
        onClick: () => open("wizard", { checked: true })
      },
      "Connect a project"
    ), /* @__PURE__ */ React2.createElement(
      Button,
      {
        disabled: !report?.can_restore,
        "aria-describedby": statusId,
        onClick: () => open("wizard", { checked: true, restore: true })
      },
      "Restore backup"
    )))
  );
}
function Welcome() {
  return /* @__PURE__ */ React2.createElement("div", { className: "gl-welcome" }, /* @__PURE__ */ React2.createElement("div", null, /* @__PURE__ */ React2.createElement("span", { className: "gl-eyebrow" }, "Get started"), /* @__PURE__ */ React2.createElement("h1", null, "Connect your first repository"), /* @__PURE__ */ React2.createElement("p", null, "Choose which GitHub issues to hand to coding agents. Gal\xE8re tracks development and review, then waits for your approval before merging. ", /* @__PURE__ */ React2.createElement(Doc, { topic: "setup" }, "Setup guide"))), /* @__PURE__ */ React2.createElement(Prerequisites, null));
}
var requiredChecks = ["app", "permissions", "branch", "operator"];
var outcomes = {
  ready: ["Ready", "good"],
  missing: ["Missing", "red"],
  unknown: ["Unverified", "amber"],
  blocked: ["Not checked", "dim"]
};
function projectReady(groups, cfg) {
  return Array.isArray(groups) && !!groups.length && groups.every(
    (item) => item?.ready === true && requiredChecks.every((key) => item.checks?.[key]?.status === "ready") && Object.values(item.checks).every((check) => check.status === "ready")
  ) && cfg.resources.every(
    (repo) => groups.some(
      (item) => item.repository === repo.name && item.checks.label?.status === "ready" && item.checks.umbrella?.status === "ready"
    )
  );
}
function CheckHelp({ name, result, cfg, repository }) {
  const ok = result.status === "ready";
  const url = "https://github.com/" + repository.name;
  if (result.status === "blocked") return /* @__PURE__ */ React2.createElement(React2.Fragment, null, "Fix the App connection, then check again.");
  return /* @__PURE__ */ React2.createElement(React2.Fragment, null, result.message && /* @__PURE__ */ React2.createElement(React2.Fragment, null, result.message, " "), name === "app" && /* @__PURE__ */ React2.createElement(React2.Fragment, null, ok ? "Installed on this repository." : "Check the key, App ID and installation.", " ", /* @__PURE__ */ React2.createElement(Doc, { topic: "grant" }, "Repository access")), name === "permissions" && /* @__PURE__ */ React2.createElement(React2.Fragment, null, ok ? "All assigned roles have the required access." : "Accept any pending permission changes on GitHub.", " ", /* @__PURE__ */ React2.createElement(Doc, { topic: "existing" }, "Check App permissions")), name === "branch" && /* @__PURE__ */ React2.createElement(React2.Fragment, null, ok && /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement("code", null, repository.branch), " "), /* @__PURE__ */ React2.createElement(Link, { inline: true, url: url + "/branches" }, "View branches")), name === "operator" && /* @__PURE__ */ React2.createElement(React2.Fragment, null, ok && /* @__PURE__ */ React2.createElement(React2.Fragment, null, "@", cfg.operator, " can approve work. "), /* @__PURE__ */ React2.createElement(Doc, { topic: "operator" }, "Choose the operator")), name === "label" && /* @__PURE__ */ React2.createElement(React2.Fragment, null, ok ? /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement("code", null, cfg.label), " exists.", " ") : result.status === "unknown" && /* @__PURE__ */ React2.createElement(React2.Fragment, null, "Check access to Issues and verify ", /* @__PURE__ */ React2.createElement("code", null, cfg.label), " again.", " "), /* @__PURE__ */ React2.createElement(Link, { inline: true, url: url + "/labels" }, ok ? "View labels" : "Find or create the label"), " ", /* @__PURE__ */ React2.createElement(Doc, { topic: "intake" }, "Intake rules")), name === "umbrella" && /* @__PURE__ */ React2.createElement(React2.Fragment, null, ok && /* @__PURE__ */ React2.createElement(React2.Fragment, null, /* @__PURE__ */ React2.createElement("code", null, "umbrella"), " exists.", " "), "Add both labels to an issue to track a project goal.", " ", /* @__PURE__ */ React2.createElement(Link, { inline: true, url: url + "/labels" }, ok ? "View umbrella label" : "Create umbrella label"), " ", /* @__PURE__ */ React2.createElement(Doc, { topic: "planning" }, "How planning works")));
}
var checkNames = {
  app: "GitHub App",
  permissions: "Permissions",
  branch: "Target branch",
  operator: "Operator account",
  label: "Intake label",
  umbrella: "Umbrella label"
};
function ProjectChecks({ groups, cfg, busy, retry, action = "verify" }) {
  const ready = projectReady(groups, cfg);
  return /* @__PURE__ */ React2.createElement("div", { className: "gl-stack gl-project-checks" }, /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React2.createElement("h4", { className: "gl-grow" }, "Project prerequisites"), action !== "startup" && /* @__PURE__ */ React2.createElement(LogLink, { action })), /* @__PURE__ */ React2.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React2.createElement("span", { className: "gl-grow", role: "status" }, busy ? "Checking assigned Apps, permissions, branches, operator and both labels\u2026" : ready ? "Access verified" : "Fix the required items and check again to continue."), retry && /* @__PURE__ */ React2.createElement(Button, { tone: "small", icon: "refresh", disabled: busy, onClick: retry }, "Check again")), !busy && groups?.map((group, i) => {
    const repository = cfg.resources.find((x) => x.name === group.repository);
    if (!repository || !group.checks) return null;
    const caption = group.identity + " \xB7 " + group.repository;
    return /* @__PURE__ */ React2.createElement("section", { className: "gl-check-group", key: i }, /* @__PURE__ */ React2.createElement("strong", null, caption), /* @__PURE__ */ React2.createElement("div", { className: "gl-checklist" }, /* @__PURE__ */ React2.createElement("table", { "aria-label": "Project prerequisites \xB7 " + caption }, /* @__PURE__ */ React2.createElement("thead", null, /* @__PURE__ */ React2.createElement("tr", null, ["Required item", "Status", "Details and help"].map((name) => /* @__PURE__ */ React2.createElement("th", { key: name, scope: "col" }, name)))), /* @__PURE__ */ React2.createElement("tbody", null, Object.entries(group.checks).map(([name, result]) => {
      const [status, tone] = outcomes[result.status] || outcomes.unknown;
      return /* @__PURE__ */ React2.createElement("tr", { key: name }, /* @__PURE__ */ React2.createElement("th", { scope: "row" }, checkNames[name]), /* @__PURE__ */ React2.createElement("td", null, /* @__PURE__ */ React2.createElement(Tag, { tone }, status)), /* @__PURE__ */ React2.createElement("td", null, /* @__PURE__ */ React2.createElement(CheckHelp, { ...{ name, result, cfg, repository } })));
    })))));
  }));
}

// diagnostics.jsx
import React3, { useEffect as useEffect3, useState as useState3 } from "react";
var traceId = () => Array.from(crypto.getRandomValues(new Uint8Array(10)), (b) => b.toString(16).padStart(2, "0")).join("");
var names2 = {
  "card.track": "Checking and tracking an umbrella issue",
  check_update: "Checking for Gal\xE8re updates",
  update_plugin: "Updating Gal\xE8re",
  assign_app: "Updating the profile\u2019s GitHub App",
  remove_app: "Removing a GitHub App key",
  repair_access: "Checking Repair Service publication access",
  repair_apply: "Applying a local Gal\xE8re patch",
  repair_publish: "Publishing a Gal\xE8re issue and pull request",
  check_prerequisites: "Checking prerequisites",
  check_tools: "Checking local tools",
  check_start: "Checking project settings",
  discover_app: "Looking up the GitHub App",
  verify: "Checking repository access",
  "github-key": "Importing the private key",
  profile: "Preparing the Hermes profile",
  refresh_staff: "Reloading Gal\xE8re in Hermes",
  refresh_http: "Reloading the Gal\xE8re HTTP API",
  scheduler: "Updating the shared scheduler",
  resume: "Rechecking access and starting automation",
  pause: "Pausing automation",
  restore: "Restoring the backup",
  create: "Creating a paused project",
  configure: "Saving configuration to project Git",
  request_merge: "Requesting a template merge proposal",
  sync: "Synchronizing the backup",
  memory: "Saving Worker notes",
  settings: "Saving installation settings",
  run: "Starting a scheduled job",
  remove: "Removing the project",
  pulse: "Scheduler check",
  say: "Queuing the message",
  discard: "Removing the queued message",
  "forum.create": "Opening a Forum topic",
  "forum.reply": "Posting a Forum reply",
  "forum.join": "Joining a Forum topic",
  "forum.close": "Closing a Forum topic"
};
var operationName = (action, role) => {
  if (role && action === "profile") return "Preparing " + label(role);
  if (role && action === "refresh_staff") return "Reloading Gal\xE8re for " + label(role);
  return names2[action] || title(action);
};
var states = {
  done: ["Done", "good"],
  running: ["In progress", "blue"],
  attention: ["Action needed", "amber"],
  failed: ["Failed", "red"],
  skipped: ["Skipped", "dim"],
  unconfirmed: ["No confirmation", "amber"]
};
var startup = ["check_tools", "verify", "profile", "check_start", "scheduler", "resume"];
var duration = (row) => {
  const ms = Math.max(0, Math.round(1e3 * (row.finish - row.start)));
  return ms < 1e3 ? ms + " ms" : (ms / 1e3).toFixed(1) + " s";
};
function LogRow({ row }) {
  const { state, open, showLogs, pending } = useApp();
  const [text, tone] = states[row.state];
  const project = state.projects.find((x) => x.id === row.project);
  return /* @__PURE__ */ React3.createElement("li", null, /* @__PURE__ */ React3.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React3.createElement("strong", { className: "gl-grow" }, operationName(row.action, row.role)), /* @__PURE__ */ React3.createElement(Tag, { tone }, text)), /* @__PURE__ */ React3.createElement("small", null, new Date(row.start * 1e3).toLocaleString(), " ", row.finish && " \xB7 " + duration(row), project && " \xB7 " + project.name, row.id && " \xB7 " + id(row.id)), row.steps?.length > 0 && /* @__PURE__ */ React3.createElement("ol", { className: "gl-log-steps" }, row.steps.map((step, index) => /* @__PURE__ */ React3.createElement("li", { key: index }, /* @__PURE__ */ React3.createElement("time", null, format(step.at)), " ", step.name))), row.issues?.length > 0 && /* @__PURE__ */ React3.createElement("p", null, "Check ", row.issues.join(", "), "."), row.reason ? /* @__PURE__ */ React3.createElement("p", { className: "gl-problem" }, row.reason) : row.error && ["check_update", "update_plugin"].includes(row.action) ? /* @__PURE__ */ React3.createElement("p", null, "The log has no further details. Check the installed revision with ", /* @__PURE__ */ React3.createElement("code", null, "hermes galere-check"), " and the source with ", /* @__PURE__ */ React3.createElement("code", null, "hermes plugins doctor galere"), ".") : row.error && /* @__PURE__ */ React3.createElement("p", null, row.error, " \xB7 Review the failed step and its instructions before trying again."), row.state === "unconfirmed" && /* @__PURE__ */ React3.createElement("p", null, "Check the project\u2019s current state before repeating the action."), row.build && row.build !== state.build && /* @__PURE__ */ React3.createElement("small", null, "Earlier build \xB7 ", row.build), row.run && /* @__PURE__ */ React3.createElement(
    "button",
    {
      type: "button",
      className: "gl-text-btn",
      disabled: pending,
      onClick: () => {
        showLogs("");
        open("session", { run: row.run });
      }
    },
    "View run log"
  ));
}
function Diagnostics({ filter, trace, entry }) {
  const { state, read, showLogs, operation, revision } = useApp();
  const [rows, setRows] = useState3();
  const [offline, warning] = useState3(false);
  const [all, expand] = useState3(filter === "all");
  useEffect3(() => {
    let alive = true, timer;
    const refresh = async () => {
      try {
        const result = await read("diagnostics");
        if (alive) {
          setRows(result);
          warning(false);
        }
      } catch {
        if (alive) warning(true);
      } finally {
        if (alive) timer = setTimeout(refresh, 1500);
      }
    };
    refresh();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [revision, operation]);
  const matches = (row) => all || (!entry || row.id === entry) && (!trace || row.trace === trace) && (filter === "startup" ? startup.includes(row.action) : row.action === filter);
  const visible = rows?.filter(matches);
  const local = operation && matches(operation) && (operation.action === "github-key" || operation.state === "unconfirmed" || ["running", "failed"].includes(operation.state) && !visible?.some(
    (row) => row.trace === operation.trace && row.action === operation.action && row.role === operation.role && row.state === operation.state
  ));
  return /* @__PURE__ */ React3.createElement(Sheet, { name: "Diagnostic log", wide: true, inspecting: true, close: () => showLogs("") }, /* @__PURE__ */ React3.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React3.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React3.createElement("h3", { className: "gl-grow" }, all ? "All operations" : filter === "startup" ? "Start automation" : operationName(filter)), filter !== "all" && /* @__PURE__ */ React3.createElement("button", { type: "button", className: "gl-text-btn", onClick: () => expand(!all) }, all ? "Show related operations" : "Show all operations")), /* @__PURE__ */ React3.createElement("p", null, "Latest first \xB7 local time \xB7 Gal\xE8re ", state.version, " \xB7 build ", /* @__PURE__ */ React3.createElement("code", null, state.build)), /* @__PURE__ */ React3.createElement("p", null, "Refreshes automatically. Go to Stats \u2192 Runs and skips for agent output. ", /* @__PURE__ */ React3.createElement(Doc, { topic: "logs" }, "Using these logs"))), offline && /* @__PURE__ */ React3.createElement("div", { role: "alert", className: "gl-problem" }, "Can\u2019t refresh the log. Retrying\u2026"), local && /* @__PURE__ */ React3.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React3.createElement("h4", null, "In this tab"), /* @__PURE__ */ React3.createElement("ol", { className: "gl-log" }, /* @__PURE__ */ React3.createElement(LogRow, { row: operation }))), !rows && !offline && /* @__PURE__ */ React3.createElement("p", { role: "status" }, "Loading the log\u2026"), visible && !visible.length && !local && /* @__PURE__ */ React3.createElement("p", null, "No matching operations in recent history."), /* @__PURE__ */ React3.createElement("ol", { className: "gl-log" }, visible?.map((row) => /* @__PURE__ */ React3.createElement(LogRow, { row, key: row.id }))));
}

// setup.jsx
var github = "https://github.com/";
var repoName = (text) => text.trim().replace(/^(https?:\/\/github\.com\/|git@github\.com:)/i, "").replace(/\/$/, "").replace(/\.git$/i, "");
var validRepo = (name) => /^[\w-]+\/[\w.-]+$/.test(name) && !name.split("/")[0].includes("_") && ![".", ".."].includes(name.split("/")[1]) && name.length <= 160;
var validLabel = (text) => /^[^\r\n,]{1,50}$/.test(text.trim());
var validBranch = (branch) => /^[a-zA-Z0-9_][a-zA-Z0-9._/-]{0,199}$/.test(branch) && !branch.includes("..") && !branch.includes("//") && !/[./]$/.test(branch) && branch !== "HEAD" && !branch.split("/").some((part) => part.startsWith(".") || part.endsWith(".lock"));
var validLogin = (name) => /^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}$/.test(name);
var appSlug = (text) => text.trim().replace(/^https:\/\/github\.com\/apps\//i, "").replace(/\/$/, "").replace(/\[bot\]$/i, "");
var installId = (text) => text.trim().replace(/^https:\/\/github\.com\/(?:organizations\/[^/]+\/)?settings\/installations\//i, "").replace(/\/$/, "");
var validSlug = (text) => /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}$/.test(text);
function appSettings(owner, org) {
  return github + (org ? "organizations/" + owner + "/" : "") + "settings/apps";
}
function registration(owner, org, restore) {
  const params = new URLSearchParams({
    name: ("galere-" + owner).slice(0, 34).replace(/-$/, ""),
    url: github + owner,
    description: "Run Gal\xE8re on selected repositories and keep automated work separate from human approvals.",
    public: "false",
    webhook_active: "false",
    request_oauth_on_install: "false",
    contents: "write",
    ...restore ? {} : { issues: "write", pull_requests: "write", checks: "read", statuses: "read" }
  });
  return appSettings(owner, org) + "/new?" + params;
}
function AccessGuide({ backup = false }) {
  return /* @__PURE__ */ React4.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React4.createElement("h4", null, "Repository permissions \xB7 Read and write"), /* @__PURE__ */ React4.createElement("ul", { className: "gl-bullets" }, /* @__PURE__ */ React4.createElement("li", null, /* @__PURE__ */ React4.createElement("b", null, "Contents"), " ", backup ? "lets Gal\xE8re fetch and update the backup branch." : "allows code changes and approved merges."), !backup && /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("li", null, /* @__PURE__ */ React4.createElement("b", null, "Issues"), " allows Gal\xE8re to track tasks and post updates."), /* @__PURE__ */ React4.createElement("li", null, /* @__PURE__ */ React4.createElement("b", null, "Pull requests"), " allows Gal\xE8re to propose changes and post reviews."))), !backup && /* @__PURE__ */ React4.createElement("p", null, "Set ", /* @__PURE__ */ React4.createElement("b", null, "Checks"), " and ", /* @__PURE__ */ React4.createElement("b", null, "Commit statuses"), " to read access for CI."), /* @__PURE__ */ React4.createElement("p", null, "GitHub also grants read access to metadata. Leave other permissions at their defaults."));
}
function KeyGuide({ settings }) {
  return /* @__PURE__ */ React4.createElement("p", null, "In ", /* @__PURE__ */ React4.createElement(Link, { url: settings || appSettings() }, "GitHub Apps"), " choose ", /* @__PURE__ */ React4.createElement("b", null, "Edit"), " next to the App, then", " ", /* @__PURE__ */ React4.createElement("b", null, "Credentials \u2192 Key pairs \u2192 New key"), ". If you see ", /* @__PURE__ */ React4.createElement("b", null, "Private keys"), ", choose", " ", /* @__PURE__ */ React4.createElement("b", null, "Generate a private key"), ". GitHub downloads a ", /* @__PURE__ */ React4.createElement(Doc, { topic: "download" }, "private key file"), " (", /* @__PURE__ */ React4.createElement("code", null, ".pem"), ").");
}
function KeyNote() {
  return /* @__PURE__ */ React4.createElement(Help, { title: "Where is the key stored?" }, /* @__PURE__ */ React4.createElement("p", null, "Use localhost or HTTPS. Hermes saves the key contents in the", " ", /* @__PURE__ */ React4.createElement(Doc, { topic: "rotation" }, "default profile\u2019s secret settings"), ", separate from project Git. The file path stays on your device. Keep the key out of chats and project files."), /* @__PURE__ */ React4.createElement("p", null, "To ", /* @__PURE__ */ React4.createElement(Doc, { topic: "terminal" }, "import from a terminal"), " on the gateway, run", " ", /* @__PURE__ */ React4.createElement("code", null, "hermes galere-import-key"), " in the default profile, then check the App here."));
}
function Registration({
  owner,
  org,
  change,
  existing,
  choose,
  restore,
  setBackup,
  ownerField,
  children
}) {
  const settings = appSettings(owner, org);
  return /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("p", null, "A ", /* @__PURE__ */ React4.createElement(Doc, { topic: "app" }, "GitHub App"), " gives Gal\xE8re its own bot identity. You approve changes from your", " ", /* @__PURE__ */ React4.createElement(Doc, { topic: "accounts" }, "personal account"), ".", " ", restore ? "This App needs access to the backup repository." : "One App can serve the entire team."), setBackup && /* @__PURE__ */ React4.createElement(Help, { title: "Restoring a configuration backup?" }, /* @__PURE__ */ React4.createElement(Check, { checked: restore, onChange: setBackup }, "Request only Contents access for backups"), /* @__PURE__ */ React4.createElement("p", null, "With this permission alone, you can restore a backup. To connect a project, also grant Issues and Pull requests access.")), /* @__PURE__ */ React4.createElement("div", { className: "gl-switch", role: "group", "aria-label": "App registration" }, ["Register a new App", "Use existing App"].map((name, i) => /* @__PURE__ */ React4.createElement("button", { key: i, type: "button", "aria-pressed": existing === !!i, onClick: () => choose(!!i) }, name))), /* @__PURE__ */ React4.createElement(
    Input,
    {
      label: "App owner",
      value: org ? "org" : "self",
      onChange: (v) => change(v === "org"),
      note: existing ? "Choose where the App was registered to open the right GitHub settings." : "Choose the account that owns the repository. A private App works only on its owner\u2019s repositories.",
      options: [
        ["self", "My personal account"],
        ["org", ownerField !== void 0 || !owner ? "Organization" : "Organization \xB7 " + owner]
      ]
    }
  ), ownerField, (validLogin(owner) || existing && !org) && (existing ? /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React4.createElement("h3", null, "Find your App on GitHub"), /* @__PURE__ */ React4.createElement("p", null, "Open ", /* @__PURE__ */ React4.createElement(Link, { url: settings }, "GitHub Apps"), " and choose ", /* @__PURE__ */ React4.createElement("b", null, "Edit"), " beside the App. Ask the owner for access if you can\u2019t see it. ", /* @__PURE__ */ React4.createElement(Doc, { topic: "existing" }, "Check an existing App")), /* @__PURE__ */ React4.createElement(Help, { title: "Which permissions does the App need?" }, /* @__PURE__ */ React4.createElement(AccessGuide, { backup: restore })))) : /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React4.createElement("h4", null, "Check these values on GitHub"), /* @__PURE__ */ React4.createElement("p", null, "Pick a unique name. For the homepage use ", /* @__PURE__ */ React4.createElement("code", null, github + owner), ". Leave", " ", /* @__PURE__ */ React4.createElement("b", null, "Webhook \u2192 Active"), " off for scheduled checks. Choose ", /* @__PURE__ */ React4.createElement("b", null, "Only on this account"), "."), /* @__PURE__ */ React4.createElement(AccessGuide, { backup: restore }), /* @__PURE__ */ React4.createElement(Help, { title: "What can I leave blank?" }, /* @__PURE__ */ React4.createElement("p", null, "Skip the callback and setup URLs, user authorization, device flow, webhook URL and secret. Leave event subscriptions empty. If a browser drops a preset, use the values above."), /* @__PURE__ */ React4.createElement("p", null, "If GitHub says the name is taken, add a short suffix. Use at most 34 characters. Keep the homepage a public URL and leave any private repository details out of the description."))), /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React4.createElement(Link, { button: true, url: registration(owner, org, restore) }, "Open prefilled GitHub form"), /* @__PURE__ */ React4.createElement(Doc, { topic: "register", standalone: true }, "GitHub form field guide"), /* @__PURE__ */ React4.createElement("p", { className: "gl-grow" }, "Choose ", /* @__PURE__ */ React4.createElement("b", null, "Create GitHub App"), ", then return here.")))), children);
}
function Progress({ labels, step }) {
  return /* @__PURE__ */ React4.createElement("ol", { className: "gl-setup-progress", "aria-label": "Setup progress" }, labels.map((s, i) => /* @__PURE__ */ React4.createElement("li", { key: s, "aria-current": i === step ? "step" : void 0, className: i <= step ? "done" : "" }, /* @__PURE__ */ React4.createElement("span", null, i < step ? /* @__PURE__ */ React4.createElement(Icon, { size: 13, name: "check" }) : i + 1), " ", /* @__PURE__ */ React4.createElement("span", null, s))));
}
function useStepHeading(step, failure) {
  const ref2 = useRef3();
  const focus = () => {
    ref2.current?.closest(".gl-sheet-body")?.scrollTo(0, 0);
    ref2.current?.focus({ preventScroll: true });
  };
  useLayoutEffect2(focus, [step]);
  useLayoutEffect2(() => {
    if (failure) focus();
  }, [failure]);
  return ref2;
}
function AppSetup({
  onVerified,
  restore = false,
  allowBackup = false,
  initialOwner = "",
  organization = false
}) {
  const { setup, perform, pending, recovery, close, focusInvalid } = useApp();
  const formId = useId3();
  const [known] = useState4(() => setup.report?.apps || []);
  const [existing, choose] = useState4(() => !!setup.report?.checks.github.available);
  const [org, change] = useState4(organization);
  const [account, edit] = useState4(initialOwner);
  const [backup, setBackup] = useState4(restore);
  const [app, setApp] = useState4("");
  const [imported, remember] = useState4([]);
  const [step, advance] = useState4(0);
  const [errors, mark] = useState4({});
  const [failure, explain] = useState4("");
  const heading = useStepHeading(step, failure);
  const id2 = app.trim();
  const owner = account.trim().replace(/^@/, "");
  const needOwner = org || !existing;
  const settings = appSettings(owner, org);
  const dismiss = useDismiss(
    !imported.includes(id2) && (!!id2 || account !== initialOwner),
    () => {
      if (!setup.report && !setup.checking) setup.retry();
      close();
    },
    "This discards the App details. Any imported key stays in Hermes."
  );
  const next = () => {
    if (pending) return;
    if (!step) {
      const problems = {};
      if (needOwner && !validLogin(owner))
        problems.owner = "Enter the account name from github.com/account, without a URL.";
      if (!problems.owner && !validId(id2))
        problems.id = "Use the number next to App ID on the GitHub App\u2019s General page. Client IDs contain letters.";
      mark(problems);
      if (Object.keys(problems).length) return focusInvalid();
      advance(1);
      return;
    }
    explain("");
    perform(
      async () => {
        const result = await setup.check(id2);
        const checked = result?.apps.find((a) => a.id === Number(id2));
        if (!checked) {
          explain(
            !result?.apps.length && result?.checks.github.error || "Import the private key for App " + id2 + ", then choose Check App."
          );
          return;
        }
        if (!checked.slug || (backup ? !checked.backup : checked.error)) {
          explain(
            backup && checked.backup_error || checked.error || "Check the App installation and repository permissions on GitHub."
          );
          return;
        }
        onVerified?.(id2);
        close();
      },
      (e) => {
        explain(e.message);
        return true;
      }
    );
  };
  return /* @__PURE__ */ React4.createElement(
    Sheet,
    {
      name: "Set up GitHub App",
      close: dismiss,
      wide: true,
      footer: /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(
        Button,
        {
          onClick: () => {
            if (!step) return dismiss();
            explain("");
            advance(0);
          }
        },
        step ? "Back" : "Cancel"
      ), /* @__PURE__ */ React4.createElement(Button, { tone: "primary", icon: step ? "check" : "arrow", type: "submit", form: formId }, step ? setup.checking ? "Checking App\u2026" : "Check App" : "Continue to access"))
    },
    /* @__PURE__ */ React4.createElement(Progress, { labels: ["GitHub App", "Installation and key"], step }),
    /* @__PURE__ */ React4.createElement(
      "form",
      {
        noValidate: true,
        id: formId,
        onSubmit: (e) => {
          e.preventDefault();
          next();
        }
      },
      /* @__PURE__ */ React4.createElement("fieldset", { className: "gl-fields gl-registration", disabled: pending && !recovery }, /* @__PURE__ */ React4.createElement("h3", { ref: heading, tabIndex: -1, className: "gl-step-title" }, step ? "Give App " + id2 + " access to your repository" : "Choose a GitHub App"), /* @__PURE__ */ React4.createElement(Problem, null, failure), step === 1 && failure && /* @__PURE__ */ React4.createElement("div", null, /* @__PURE__ */ React4.createElement(LogLink, { action: "check_prerequisites" }, "View App check log")), !step ? /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(
        Registration,
        {
          ...{ owner, org, existing, change, choose },
          restore: backup,
          setBackup: allowBackup && setBackup,
          ownerField: needOwner && /* @__PURE__ */ React4.createElement(
            Input,
            {
              label: org ? "Organization name" : "GitHub username",
              value: account,
              onChange: (v) => {
                edit(v);
                mark({ ...errors, owner: null });
              },
              error: errors.owner,
              autoCapitalize: "none",
              spellCheck: false,
              placeholder: org ? "acme" : "octocat",
              note: existing ? "Used to open the organization\u2019s App settings." : "Enter the owner\u2019s GitHub login to get a prefilled registration form. GitHub will give you an App ID."
            }
          )
        },
        existing && known.length > 0 && /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React4.createElement("small", null, "Saved keys"), known.map((a) => /* @__PURE__ */ React4.createElement(
          Button,
          {
            key: a.id,
            tone: "small",
            onClick: () => {
              setApp(String(a.id));
              mark({});
            }
          },
          a.slug ? a.slug + " \xB7 " + a.id : "App " + a.id
        ))),
        (existing || validLogin(owner)) && /* @__PURE__ */ React4.createElement(
          Input,
          {
            label: "App ID",
            inputMode: "numeric",
            value: app,
            onChange: (v) => {
              setApp(v);
              mark({ ...errors, id: null });
            },
            error: errors.id,
            note: "Copy the number next to App ID on the App\u2019s General page. Leave out the Client ID and Installation ID.",
            placeholder: "123456"
          }
        )
      )) : /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React4.createElement("h4", null, "1. Install the App"), /* @__PURE__ */ React4.createElement("p", null, "In ", /* @__PURE__ */ React4.createElement(Link, { url: settings }, "GitHub Apps"), " choose ", /* @__PURE__ */ React4.createElement("b", null, "Edit \u2192 Install App"), ", then", " ", /* @__PURE__ */ React4.createElement("b", null, "Install"), " beside the repository owner. Choose ", /* @__PURE__ */ React4.createElement("b", null, "Only select repositories"), ", select", " ", backup ? "your backup repository" : "the repositories Gal\xE8re will work on", " and confirm. For an existing installation, use ", /* @__PURE__ */ React4.createElement("b", null, "Configure"), " to check access.", " ", /* @__PURE__ */ React4.createElement(Doc, { topic: "grant" }, "Repository access guide")), /* @__PURE__ */ React4.createElement(Help, { title: "Which permissions does the App need?" }, /* @__PURE__ */ React4.createElement(AccessGuide, { backup }))), /* @__PURE__ */ React4.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React4.createElement("h4", null, "2. Import the private key"), /* @__PURE__ */ React4.createElement("p", null, "Hermes uses this key to request short-lived access for the bot.", " ", known.some((a) => String(a.id) === id2) || imported.includes(id2) ? "A key is saved for this App. Skip this step unless you want to replace it." : "If you already imported the key, skip this step."), /* @__PURE__ */ React4.createElement(KeyGuide, { settings }), /* @__PURE__ */ React4.createElement(
        ImportKey,
        {
          appId: id2,
          imported: imported.includes(id2),
          onSaved: () => {
            remember([.../* @__PURE__ */ new Set([...imported, id2])]);
            explain("");
            setup.invalidate();
          }
        }
      ), /* @__PURE__ */ React4.createElement(KeyNote, null)), /* @__PURE__ */ React4.createElement("p", null, "Choose ", /* @__PURE__ */ React4.createElement("b", null, "Check App"), " to test the key and installation permissions. You\u2019ll verify access to a specific repository when you connect it.")))
    )
  );
}
var initial = {
  repo: "",
  operator: "",
  branch: "main",
  label: "galere",
  name: "",
  backup: "galere/active",
  app: "",
  slug: "",
  install: ""
};
var fieldFor = {
  "backup.name": "repo",
  "backup.backup": "backup",
  "resources.0.name": "repo",
  "resources.0.branch": "branch",
  "apps.default.id": "app",
  "apps.default.slug": "slug",
  "apps.default.installation": "install"
};
function InitialWorkflow({ config, value, change }) {
  const { perform, read } = useApp();
  const picker = useRef3();
  const [busy, checking] = useState4(false);
  const { enabled, text, preview, error } = value;
  const edit = (text2) => change({ enabled: true, text: text2 });
  const load = async (file) => {
    if (!file) return;
    edit(text);
    checking(true);
    try {
      if (!file.size || file.size > 2e6) throw new Error();
      const bytes = await file.arrayBuffer();
      edit(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
    } catch {
      change({
        enabled: true,
        text,
        error: "Choose a UTF-8 workflow.yaml file up to 2 MB, or paste its text."
      });
    } finally {
      checking(false);
    }
  };
  const validate = () => perform(
    async () => {
      checking(true);
      try {
        const cfg = await read("template", { config, workflow: text });
        change({
          enabled: true,
          text,
          preview: {
            pipeline: cfg.default_pipeline,
            workers: Object.keys(cfg.workers).length,
            jobs: Object.values(cfg.schedules).filter((job) => job.enabled).length
          }
        });
      } finally {
        checking(false);
      }
    },
    (e) => {
      change({ enabled: true, text, error: e.message });
      return true;
    }
  );
  return /* @__PURE__ */ React4.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React4.createElement(Check, { disabled: busy, checked: enabled, onChange: (enabled2) => change({ enabled: enabled2, text }) }, "Use an existing workflow.yaml"), enabled && /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("p", null, "Choose a file or paste the text from another project\u2019s ", /* @__PURE__ */ React4.createElement(Doc, { topic: "config" }, "workflow.yaml"), ". Review the prompts and schedules before starting. Use only a workflow you trust. Keep keys and repository settings out of this file."), /* @__PURE__ */ React4.createElement("div", null, /* @__PURE__ */ React4.createElement(
    "input",
    {
      hidden: true,
      ref: picker,
      type: "file",
      "aria-label": "Workflow file",
      accept: ".yaml,.yml",
      onChange: (event) => {
        const file = event.target.files?.[0];
        event.target.value = "";
        load(file);
      }
    }
  ), /* @__PURE__ */ React4.createElement(Button, { disabled: busy, onClick: () => picker.current.click() }, "Choose workflow.yaml")), /* @__PURE__ */ React4.createElement(
    Input,
    {
      label: "Workflow YAML",
      rows: 7,
      className: "gl-config-text",
      spellCheck: false,
      autoCorrect: "off",
      autoCapitalize: "off",
      value: text,
      error,
      readOnly: busy,
      onChange: edit
    }
  ), /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React4.createElement(Button, { disabled: !text.trim() || busy, onClick: validate }, "Validate workflow"), /* @__PURE__ */ React4.createElement("span", { role: "status" }, busy ? "Checking workflow\u2026" : preview ? /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Tag, { tone: "good" }, "Valid workflow"), " Default pipeline ", preview.pipeline, " \xB7 Workers", " ", preview.workers, " \xB7 Enabled schedules ", preview.jobs) : "Validate the workflow to enable Create project."))));
}
function Wizard({ restore = false, checked = false }) {
  const { setup, write, perform, pending, recovery, open, close, select, focusInvalid } = useApp();
  const formId = useId3();
  const [values, set] = useState4(initial);
  const [workflow, changeWorkflow] = useState4({ enabled: false, text: "" });
  const [choices2, choose] = useState4({});
  const [step, advance] = useState4(0);
  const [manual, enter] = useState4(false);
  const [errors, mark] = useState4({});
  const [failure, explain] = useState4("");
  const [app, identify] = useState4();
  const [checks, record] = useState4();
  const [phase, setPhase] = useState4("");
  const [last, remember] = useState4("discover_app");
  const [opening, wait] = useState4(!checked);
  const { report, check } = setup;
  useEffect4(() => {
    if (!checked)
      check().catch(() => {
      }).finally(() => wait(false));
  }, [checked, check]);
  const available = Object.keys(harnessNames).filter((key) => report?.checks[key]?.configured);
  const starters = (report?.starter_workers || []).map((name2) => [name2, choices2[name2] || available[0]]);
  const ready = !opening && (restore ? report?.can_restore : report?.ready);
  const heading = useStepHeading(ready ? step : -1, failure);
  const name = repoName(values.repo);
  const owner = validRepo(name) ? name.split("/")[0] : "";
  const operator = values.operator.trim().replace(/^@/, "");
  const org = !restore && !!operator && owner.toLowerCase() !== operator.toLowerCase();
  const apps = report?.apps || [];
  const preferred = apps.find((a) => restore ? a.backup : a.slug && !a.error);
  const id2 = values.app || String(preferred?.id || "");
  const dismiss = useDismiss(
    JSON.stringify(values) !== JSON.stringify(initial),
    close,
    "This discards the project details. Any key already imported stays in Hermes. Cancel to continue setup."
  );
  const chooseApp = (v) => {
    identify();
    record();
    enter(false);
    explain("");
    mark({});
    set({ ...values, app: v, slug: "", install: "" });
  };
  const input = (key, label2, note, placeholder, extra = {}) => /* @__PURE__ */ React4.createElement(
    Input,
    {
      ...{ label: label2, note, placeholder },
      ...extra,
      value: values[key],
      error: errors[key],
      autoCapitalize: "none",
      spellCheck: false,
      onChange: (v) => {
        mark({ ...errors, [key]: null });
        explain("");
        record();
        set({ ...values, [key]: v });
      }
    }
  );
  const config = (app2) => restore ? {
    apps: { default: app2 },
    backup: { name, backup: values.backup.trim() }
  } : {
    name: values.name.trim() || name.split("/")[1],
    operator,
    resources: [{ type: "github_repository", name, branch: values.branch.trim() }],
    label: values.label.trim(),
    apps: { default: app2 }
  };
  const jump2 = (n) => {
    mark({});
    explain("");
    if (!n) changeWorkflow(({ enabled, text }) => ({ enabled, text }));
    advance(n);
  };
  const validate = () => {
    const problems = {};
    if (step === 0) {
      if (!validRepo(name))
        problems.repo = "Use owner/repository or paste the GitHub repository URL, for example https://github.com/octocat/widgets.";
      if (!restore && !validLogin(operator))
        problems.operator = "Enter your personal GitHub username, for example octocat. Leave out email addresses and URLs.";
      if (!restore && !validBranch(values.branch.trim()))
        problems.branch = "Use an existing Git branch name, for example main or release/2.";
      if (restore) {
        if (!validBranch(values.backup.trim()))
          problems.backup = "Enter the branch Gal\xE8re pushes to, for example galere/active.";
      } else {
        if (!validLabel(values.label))
          problems.label = "Choose a GitHub label of 1\u201350 characters without commas.";
        else if (values.label.trim().toLowerCase() === "umbrella")
          problems.label = "Reserve umbrella for project plans. Choose another intake label.";
        if (values.name.trim().length > 100 || !values.name.trim() && name.split("/")[1]?.length > 100)
          problems.name = "Enter a project name of up to 100 characters.";
      }
    }
    if (!step && (!validId(id2) || !apps.some((a) => String(a.id) === id2)))
      problems.app = "Choose a saved GitHub App.";
    if (!step && manual) {
      if (!validSlug(appSlug(values.slug)))
        problems.slug = "Use the name after github.com/apps/ in the public App URL.";
      if (!validId(installId(values.install)))
        problems.install = "Enter the number at the end of the installation\u2019s Configure URL.";
    }
    mark(problems);
    if (Object.keys(problems).length) {
      focusInvalid();
      return false;
    }
    return true;
  };
  const failed = (e) => {
    setPhase("");
    if (e.checks) {
      record(e.checks);
      advance(1);
      explain(e.message);
      return true;
    }
    const fields = Object.entries(e.fields || {}).map(([field, msg]) => [fieldFor[field] || field, msg]).filter(([k]) => Object.hasOwn(initial, k));
    if (fields.length) {
      advance(0);
      mark(Object.fromEntries(fields));
      focusInvalid();
    } else if (!restore && e.log?.action === "discover_app") {
      const selected = apps.find((a) => a.id === Number(id2));
      const waiting = { status: "blocked" };
      identify();
      record([
        {
          repository: name,
          identity: selected?.slug ? selected.slug + "[bot]" : "App " + id2,
          checks: {
            app: { status: "unknown", message: e.message },
            permissions: waiting,
            branch: waiting,
            operator: waiting,
            label: waiting,
            umbrella: waiting
          },
          ready: false
        }
      ]);
      advance(1);
    } else {
      explain(e.message);
      if (e.fields?.prerequisites) {
        advance(0);
        setup.retry();
      }
    }
    return true;
  };
  const canCreate = restore || projectReady(checks, config(app));
  const readyToSave = canCreate && (restore || (workflow.enabled ? !!workflow.preview : starters.length > 0 && starters.every(([, key]) => available.includes(key))));
  const verifyProject = async (details) => {
    setPhase("Checking access\u2026");
    remember("verify");
    record();
    const result = await write("verify", { config: config(details) });
    if (!Array.isArray(result) || !result.length || result.some((item) => !item?.checks))
      throw new Error("Some project checks are missing. Check again before creating the project.");
    record(result);
    setPhase("");
    jump2(1);
  };
  const lookup = async () => {
    setPhase("Looking up the App\u2026");
    remember("discover_app");
    record();
    const details = manual ? { id: Number(id2), slug: appSlug(values.slug), installation: Number(installId(values.install)) } : await write("discover_app", { app_id: Number(id2), repository: name });
    identify(details);
    if (!restore) return verifyProject(details);
    setPhase("");
    jump2(1);
  };
  const recheck = () => {
    explain("");
    perform(lookup, failed);
  };
  const next = () => {
    if (!ready || pending || !validate() || step === 1 && !readyToSave) return;
    explain("");
    perform(async () => {
      if (step === 0) return lookup();
      else {
        remember(restore ? "restore" : "create");
        setPhase(restore ? "Restoring\u2026" : "Creating project\u2026");
        const project = await write(restore ? "restore" : "create", {
          config: restore || workflow.enabled ? config(app) : {
            ...config(app),
            workers: Object.fromEntries(starters.map(([role, harness]) => [role, { role, harness }]))
          },
          workflow: workflow.enabled ? workflow.text : void 0
        });
        select(project);
        open("activation", { project, created: true, restore });
      }
    }, failed);
  };
  const titles2 = [
    restore ? "Find your configuration backup" : "Where should Gal\xE8re work?",
    restore ? "Restore a paused copy" : canCreate ? "Check your project" : "Check repository access"
  ];
  const actions = [
    restore ? "Find installation" : "Verify access",
    restore ? "Restore project" : "Create project"
  ];
  return /* @__PURE__ */ React4.createElement(
    Sheet,
    {
      name: restore ? "Restore from GitHub" : "Connect a project",
      close: dismiss,
      wide: true,
      footer: /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Button, { onClick: () => step === 0 || !ready ? dismiss() : jump2(step - 1) }, step === 0 || !ready ? "Cancel" : "Back"), ready && /* @__PURE__ */ React4.createElement(
        Button,
        {
          tone: "primary",
          icon: "check",
          type: "submit",
          form: formId,
          disabled: step === 1 && !readyToSave
        },
        phase && !(step === 1 && last === "verify") ? phase : actions[step]
      ))
    },
    !ready ? /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Problem, null, failure), /* @__PURE__ */ React4.createElement(Prerequisites, { inWizard: true, restore })) : /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Progress, { labels: ["Repository", "Review"], step }), /* @__PURE__ */ React4.createElement(
      "form",
      {
        noValidate: true,
        id: formId,
        onSubmit: (e) => {
          e.preventDefault();
          next();
        }
      },
      /* @__PURE__ */ React4.createElement("fieldset", { className: "gl-fields", disabled: pending && !recovery }, /* @__PURE__ */ React4.createElement("h3", { ref: heading, tabIndex: -1, className: "gl-step-title" }, titles2[step]), /* @__PURE__ */ React4.createElement(Problem, null, failure), failure && (step === 0 || restore) && /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, last === "discover_app" && /* @__PURE__ */ React4.createElement(Doc, { topic: "grant" }, "Check the App installation"), /* @__PURE__ */ React4.createElement(LogLink, { action: last })), step === 0 && /* @__PURE__ */ React4.createElement(React4.Fragment, null, restore && /* @__PURE__ */ React4.createElement("p", null, /* @__PURE__ */ React4.createElement(Doc, { topic: "backup" }, "Restore a backup"), " to recover the team, schedules, settings and Worker memory from Git. Cards, session history, Staff memory and secrets stay on the original machine."), input(
        "repo",
        restore ? "Configuration repository" : "Repository",
        restore ? "Use the repository that stores your Gal\xE8re backup." : "Enter owner/repo or a GitHub URL. Add more project resources later in project Settings \u2192 General.",
        restore ? "octocat/galere-config" : "octocat/widgets"
      ), restore ? /* @__PURE__ */ React4.createElement(React4.Fragment, null, input(
        "backup",
        "Backup branch",
        "The branch Gal\xE8re pushed the project to. Check the original project\u2019s Backup settings.",
        "galere/active"
      ), /* @__PURE__ */ React4.createElement("p", null, "The backup includes the base branch used for future updates.")) : /* @__PURE__ */ React4.createElement(React4.Fragment, null, input(
        "operator",
        "Operator account",
        /* @__PURE__ */ React4.createElement(React4.Fragment, null, "Your personal GitHub login. As the ", /* @__PURE__ */ React4.createElement(Doc, { topic: "operator" }, "operator"), ", you approve work from this account."),
        "octocat"
      ), input(
        "branch",
        "Target branch",
        "The existing branch that should receive approved changes. Check the branch selector in your repository.",
        "main"
      ), input(
        "label",
        "Intake label",
        /* @__PURE__ */ React4.createElement(React4.Fragment, null, "Create two labels on GitHub. This label selects issues for Gal\xE8re. Add", " ", /* @__PURE__ */ React4.createElement("code", null, "umbrella"), " as a second label to track a project goal. Both labels must exist before you connect. ", /* @__PURE__ */ React4.createElement(Doc, { topic: "intake" }, "Intake rules"), " ", /* @__PURE__ */ React4.createElement(Doc, { topic: "planning" }, "Planning a project"), " ", validRepo(name) && /* @__PURE__ */ React4.createElement(Link, { url: github + name + "/labels" }, "Find or create a label")),
        "galere"
      ), input(
        "name",
        "Project name (optional)",
        "Shown in Gal\xE8re. Defaults to the repository name.",
        validRepo(name) ? name.split("/")[1] : "widgets"
      )), /* @__PURE__ */ React4.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React4.createElement(
        Input,
        {
          label: "GitHub App",
          value: id2,
          onChange: chooseApp,
          error: errors.app,
          note: /* @__PURE__ */ React4.createElement(React4.Fragment, null, "Choose an App installed on this repository.", " ", /* @__PURE__ */ React4.createElement(Doc, { topic: "grant" }, "Change repository access")),
          options: apps.map((a) => [
            String(a.id),
            (a.slug ? a.slug + "[bot] \xB7 " : "App ") + a.id + (a.error && !(restore && a.backup) ? " \xB7 Check access" : "")
          ])
        }
      ), /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React4.createElement(
        Button,
        {
          onClick: () => open("appSetup", {
            onVerified: chooseApp,
            initialOwner: owner,
            organization: org,
            restore
          })
        },
        "Set up another App"
      )), /* @__PURE__ */ React4.createElement(
        Check,
        {
          checked: manual,
          onChange: (v) => {
            enter(v);
            mark({});
            explain("");
          }
        },
        "Enter App details manually"
      ), manual && /* @__PURE__ */ React4.createElement(React4.Fragment, null, input(
        "slug",
        "App slug",
        "Paste the public App URL or the part after github.com/apps/.",
        "galere-octocat"
      ), input(
        "install",
        "Installation ID",
        "In GitHub open Install App \u2192 Configure. Paste the URL or the number after /settings/installations/.",
        "987654",
        { inputMode: "url" }
      ))), /* @__PURE__ */ React4.createElement("div", { className: "gl-callout" }, restore ? /* @__PURE__ */ React4.createElement(React4.Fragment, null, "Gal\xE8re will download the backup only after you confirm.") : /* @__PURE__ */ React4.createElement(React4.Fragment, null, "Gal\xE8re ", /* @__PURE__ */ React4.createElement(Doc, { topic: "verify" }, "checks access"), " without changing GitHub. Use a trusted repository. After you ", /* @__PURE__ */ React4.createElement(Doc, { topic: "start" }, "start automation"), ", coding agents can run its code on this computer and use model credits."))), step === 1 && /* @__PURE__ */ React4.createElement(React4.Fragment, null, !restore && /* @__PURE__ */ React4.createElement(
        ProjectChecks,
        {
          groups: checks,
          cfg: config(app),
          busy: last !== "create" && !!phase,
          retry: recheck,
          action: last
        }
      ), canCreate && /* @__PURE__ */ React4.createElement(
        Pairs,
        {
          items: [
            ...restore ? [
              ["Backup", name],
              ["Read from", values.backup.trim()]
            ] : [
              ["Project", config(app).name],
              ["Repository", name],
              ["Target branch", values.branch.trim()],
              ["Approvals", "@" + operator],
              [
                "Intake",
                /* @__PURE__ */ React4.createElement(IssueList, { repository: name, intake: values.label.trim() }, "Open issues labeled ", values.label.trim())
              ]
            ],
            ["Bot", app.slug + "[bot]"],
            ["App ID", app.id],
            ["Installation ID", app.installation]
          ]
        }
      ), restore ? /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("p", null, "Gal\xE8re will fetch the backup and load its saved settings into a new local project. Import any other required App keys under project Settings \u2192 GitHub access."), /* @__PURE__ */ React4.createElement("div", { className: "gl-advice" }, /* @__PURE__ */ React4.createElement("h4", null, "Check which installation will sync this backup"), /* @__PURE__ */ React4.createElement("p", null, "The shared scheduler can sync settings even while automation is paused. Stop the old installation from writing to this branch before restoring. To keep both copies, give them separate backup branches."))) : canCreate ? /* @__PURE__ */ React4.createElement(React4.Fragment, null, !workflow.enabled && /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("p", null, "Gal\xE8re checks for labeled issues every 10 minutes by default. It creates a", " ", /* @__PURE__ */ React4.createElement(Doc, { topic: "cards" }, "card"), " for each task and waits for", " ", /* @__PURE__ */ React4.createElement(Doc, { topic: "approval" }, "your approval on GitHub"), " before merging."), /* @__PURE__ */ React4.createElement("h4", null, "Coding tools"), starters.some(([, key]) => key === "ollama") && /* @__PURE__ */ React4.createElement("p", null, /* @__PURE__ */ React4.createElement(Doc, { topic: "ollama" }, "Ollama Workers"), " start read-only. For development or publishing, enable shell commands in Workflow \u2192 Team before starting."), available.length === 1 && starters.every(([, key]) => available.includes(key)) ? /* @__PURE__ */ React4.createElement("p", null, harnessNames[available[0]], " will run each ", /* @__PURE__ */ React4.createElement(Doc, { topic: "workers" }, "Worker"), ". You can change them individually in Workflow \u2192 Team.") : /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("p", null, "Choose a CLI for each ", /* @__PURE__ */ React4.createElement(Doc, { topic: "workers" }, "Worker"), ". You can set models and reasoning levels in Workflow \u2192 Team before starting."), /* @__PURE__ */ React4.createElement("div", { className: "gl-form" }, starters.map(([name2, value]) => /* @__PURE__ */ React4.createElement(
        Input,
        {
          key: name2,
          label: name2 + " CLI",
          value,
          options: Object.entries(harnessNames),
          error: !available.includes(value) ? "Set up this CLI or choose a ready one." : void 0,
          onChange: (v) => choose({ ...choices2, [name2]: v })
        }
      ))))), /* @__PURE__ */ React4.createElement(InitialWorkflow, { config: config(app), value: workflow, change: changeWorkflow })) : /* @__PURE__ */ React4.createElement("p", null, "Use Back to change the repository, branch, operator, intake label or App."), canCreate && /* @__PURE__ */ React4.createElement("div", { className: "gl-callout" }, "This creates a paused project. You can review or change its settings before starting automation.")))
    ))
  );
}
var staffRoles = ["GitHubManager", "ProjectManager", "Technician", "RepairService"];
function StartupProgress({ attempt, review }) {
  const { steps, index, state, error, target, groups, config } = attempt;
  const heading = useRef3();
  const current = useRef3();
  useLayoutEffect2(() => {
    heading.current?.closest(".gl-sheet-body")?.scrollTo(0, 0);
    heading.current?.focus({ preventScroll: true });
  }, [state]);
  useLayoutEffect2(() => {
    if (state === "running") current.current?.scrollIntoView({ block: "nearest" });
  }, [index, state]);
  const running = state === "running";
  const failed = state === "failed";
  return /* @__PURE__ */ React4.createElement("div", { className: "gl-stack gl-start-progress" }, /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React4.createElement("h3", { ref: heading, className: "gl-step-title gl-grow", tabIndex: -1 }, running ? "Starting automation" : failed ? "Startup stopped" : "Automation started"), !running && /* @__PURE__ */ React4.createElement(LogLink, { action: "startup", trace: attempt.trace })), /* @__PURE__ */ React4.createElement("p", { role: "status" }, running ? "Step " + (index + 1) + " of " + steps.length + " \xB7 " + steps[index] : failed ? index + " of " + steps.length + " steps completed." : "All " + steps.length + " steps completed. Track progress in Stats \u2192 Runs and skips."), failed && /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Problem, null, steps[index], " failed. ", error), /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, target && /* @__PURE__ */ React4.createElement(Button, { onClick: review }, "Review ", target), target === "Team" ? /* @__PURE__ */ React4.createElement(Doc, { topic: "profiles" }, "Check model access") : target === "GitHub access" ? /* @__PURE__ */ React4.createElement(Doc, { topic: "verify" }, "Repository setup guide") : /* @__PURE__ */ React4.createElement(Doc, { topic: "troubleshooting" }, "Troubleshoot startup"))), failed && groups && /* @__PURE__ */ React4.createElement(ProjectChecks, { groups, cfg: config, action: "startup" }), /* @__PURE__ */ React4.createElement("ol", { "aria-label": "Startup steps", className: "gl-start-steps" }, steps.map((name, i) => {
    const done = i < index || state === "done";
    const active = !done && i === index;
    const status = done ? "Done" : active ? failed ? "Failed" : "In progress" : failed ? "Not run" : "Waiting";
    return /* @__PURE__ */ React4.createElement(
      "li",
      {
        key: name,
        ref: active ? current : null,
        "aria-current": active && running ? "step" : void 0
      },
      /* @__PURE__ */ React4.createElement("span", { className: "gl-step-index" }, done ? /* @__PURE__ */ React4.createElement(Icon, { name: "check", size: 15 }) : i + 1),
      /* @__PURE__ */ React4.createElement("span", { className: "gl-grow" }, name),
      /* @__PURE__ */ React4.createElement(Tag, { tone: done ? "good" : active ? failed ? "red" : "blue" : "dim" }, status)
    );
  })), !failed && groups && /* @__PURE__ */ React4.createElement(Help, { title: "Repository checks" }, /* @__PURE__ */ React4.createElement(ProjectChecks, { groups, cfg: config, action: "startup" })));
}
function Activation({ project, created = false, restore = false }) {
  const { state, perform, write, close, go, refresh } = useApp();
  const [attempt, update] = useState4();
  const current = state.project?.id === project ? state.project : null;
  const config = current?.config;
  const workers = Object.values(config?.workers || {});
  const commands = config?.resources.filter((r) => r.merge?.checks?.length || Object.keys(r.merge?.generators || {}).length) || [];
  const harnesses = [
    ...new Set(workers.filter((w) => w.harness !== "ollama" || w.ollama_shell).map((w) => w.harness))
  ];
  const cliNames = harnesses.map((key) => harnessNames[key]).join(" and ");
  const accessLabel = "full file and network access";
  const scheduler = !!state.cron.enabled;
  const affected = state.projects.filter((p) => p.id !== project && !p.paused);
  const enabled = Object.values(config?.schedules || {}).filter((x) => x.enabled).map((x) => label(x.agent));
  const running = attempt?.state === "running";
  const done = attempt?.state === "done";
  const activate = () => perform(async () => {
    const trace = traceId();
    const task = (action, data) => write(action, { project, ...data }, trace);
    const tasks = [
      ["Checking local tools", "System", () => task("check_tools")],
      [
        "Checking repository access",
        "GitHub access",
        async () => {
          const groups = await task("verify");
          progress.groups = groups;
          if (!projectReady(groups, config))
            throw new Error("All repository prerequisites must pass. Fix the items below and retry.");
        }
      ],
      ...staffRoles.map((role) => [
        "Preparing " + label(role),
        ["RepairService", "Technician"].includes(role) ? "Services" : "Team",
        () => task("profile", { role })
      ]),
      [
        "Checking project settings",
        "",
        () => task("check_start", {
          revision: current.revision,
          enabled: scheduler,
          affected: affected.map((p) => p.id)
        })
      ],
      ...!scheduler ? [
        [
          "Enabling the shared scheduler",
          "System",
          () => task("scheduler", { enabled: true, minutes: 1 })
        ]
      ] : [],
      [
        "Confirming access and starting the project",
        "",
        () => task("resume", { revision: current.revision, require_scheduler: true })
      ]
    ];
    const progress = { steps: tasks.map(([name]) => name), state: "running", config, trace };
    try {
      for (const [index, [, target, run]] of tasks.entries()) {
        Object.assign(progress, { index, target });
        update({ ...progress });
        await run();
      }
      update({ ...progress, state: "done" });
    } catch (e) {
      if (e.checks) Object.assign(progress, { groups: e.checks, target: "GitHub access" });
      else if (progress.target !== "GitHub access") progress.groups = null;
      update({ ...progress, state: "failed", error: e.message });
    }
    await refresh();
  });
  return /* @__PURE__ */ React4.createElement(
    Sheet,
    {
      name: "Start automation",
      close,
      wide: true,
      quiet: true,
      footer: running ? /* @__PURE__ */ React4.createElement("div", { className: "gl-row gl-start-footer" }, /* @__PURE__ */ React4.createElement("span", { className: "gl-grow", role: "status" }, attempt.steps[attempt.index], "\u2026"), /* @__PURE__ */ React4.createElement(LogLink, { action: "startup", trace: attempt.trace })) : /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement(Button, { onClick: close }, done ? "Done" : current?.paused ? "Keep paused" : "Close"), done ? /* @__PURE__ */ React4.createElement(Button, { tone: "primary", onClick: () => go("Stats", { tab: "Runs and skips", project }) }, "View runs") : !!current?.paused && /* @__PURE__ */ React4.createElement(Button, { tone: "primary", icon: "play", disabled: state.hermes_paused, onClick: activate }, attempt ? "Retry startup" : scheduler ? "Start project" : "Enable scheduler and start"))
    },
    !config ? /* @__PURE__ */ React4.createElement("p", { role: "status" }, "Opening the saved project\u2026") : /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React4.createElement("h3", null, config.name), /* @__PURE__ */ React4.createElement(Tag, { tone: current.paused ? "amber" : "good" }, current.paused ? "Paused" : "Running"), created && !attempt && /* @__PURE__ */ React4.createElement("span", null, restore ? "Backup restored" : "Project created")), state.hermes_paused && /* @__PURE__ */ React4.createElement(Problem, null, "Hermes is paused for this installation. Resume Hermes before starting the project."), attempt && /* @__PURE__ */ React4.createElement(
      StartupProgress,
      {
        attempt,
        review: () => go(
          attempt.target === "Team" ? "Workflow" : ["System", "Services"].includes(attempt.target) ? "Settings" : "Project",
          attempt.target
        )
      }
    ), attempt?.state === "failed" && current.paused && /* @__PURE__ */ React4.createElement("p", null, "This project is paused. Completed setup steps are kept.", " ", scheduler ? "The shared scheduler is enabled." : "The shared scheduler is off."), !running && !done && /* @__PURE__ */ React4.createElement(React4.Fragment, null, /* @__PURE__ */ React4.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React4.createElement("h4", null, "Check which issues are eligible"), /* @__PURE__ */ React4.createElement("p", null, "Open issues labeled ", /* @__PURE__ */ React4.createElement("b", null, config.label), " can enter the queue. Issues also labeled", " ", /* @__PURE__ */ React4.createElement("b", null, "umbrella"), " become ", /* @__PURE__ */ React4.createElement(Doc, { topic: "planning" }, "project plans"), ".", " ", /* @__PURE__ */ React4.createElement(Doc, { topic: "workers" }, "Workers"), " run code on this machine, post comments and open pull requests. The merge queue waits for ", /* @__PURE__ */ React4.createElement("b", null, "@", config.operator), " to approve."), !hasIntake(config) && /* @__PURE__ */ React4.createElement("div", { className: "gl-advice" }, /* @__PURE__ */ React4.createElement(IntakeOff, null)), /* @__PURE__ */ React4.createElement("div", { className: "gl-row" }, config.resources.map((r) => /* @__PURE__ */ React4.createElement(IssueList, { key: r.name, repository: r.name, intake: config.label })))), /* @__PURE__ */ React4.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React4.createElement("h4", null, "What starts on this machine"), Object.values(config.schedules).some(
      (j) => j.enabled && config.workers[j.agent]?.role === "Architect"
    ) && /* @__PURE__ */ React4.createElement("p", null, "The Architect can publish plans, prioritize work and open follow-up issues. It runs on schedule and when new evidence arrives or the queue becomes idle."), /* @__PURE__ */ React4.createElement("p", null, enabled.length ? "Scheduled agents in this project include " + enabled.join(", ") + "." : "No project schedules are enabled.", " ", "Staff and Worker runs can incur charges, including after you close this page."), !!commands.length && /* @__PURE__ */ React4.createElement("div", { className: "gl-advice" }, /* @__PURE__ */ React4.createElement("b", null, "Review merge commands before starting"), /* @__PURE__ */ React4.createElement("p", null, "These commands run on approved code with the Hermes account\u2019s file and network access. A generator can publish rebuilt files directly to an unprotected destination."), commands.map((r) => /* @__PURE__ */ React4.createElement("details", { key: r.name, open: restore }, /* @__PURE__ */ React4.createElement("summary", null, r.name, " \u2192 ", r.branch), /* @__PURE__ */ React4.createElement("pre", null, JSON.stringify(r.merge, null, 2))))), !!harnesses.length && /* @__PURE__ */ React4.createElement("p", null, cliNames, " can run commands without asking, with the Hermes account\u2019s", " ", /* @__PURE__ */ React4.createElement(HarnessGuide, { harness: harnesses.length === 1 ? harnesses[0] : null }, accessLabel), ". Start only with repositories you trust."), workers.some((w) => w.harness === "ollama" && !w.ollama_shell) && /* @__PURE__ */ React4.createElement("p", null, "Read-only ", /* @__PURE__ */ React4.createElement(Doc, { topic: "ollama" }, "Ollama Workers"), " can analyze text and recent commits. They cannot publish or merge changes."), scheduler ? /* @__PURE__ */ React4.createElement("p", null, "Gal\xE8re will use the existing ", /* @__PURE__ */ React4.createElement(Doc, { topic: "scheduler" }, "shared scheduler"), ". Other projects keep their current state.") : /* @__PURE__ */ React4.createElement("p", null, "Gal\xE8re will enable one ", /* @__PURE__ */ React4.createElement(Doc, { topic: "scheduler" }, "shared Hermes cron job"), " every minute.", " ", affected.length ? "Scheduling will also restart for " + affected.map((x) => x.name).join(", ") + "." : "Other paused projects stay paused."), /* @__PURE__ */ React4.createElement("p", null, "Gal\xE8re checks the selected tools and GitHub, then prepares the", " ", /* @__PURE__ */ React4.createElement(Doc, { topic: "staff" }, "Staff profiles"), " that manage this workflow. If your provider needs a key per profile, ", /* @__PURE__ */ React4.createElement(Doc, { topic: "profiles" }, "check model access in Team"), ".")), /* @__PURE__ */ React4.createElement("p", null, "Keep this project paused to edit its team and schedules. Start it later from Overview.")))
  );
}

// instruction-preview.jsx
import React5, { useEffect as useEffect5, useRef as useRef4, useState as useState5 } from "react";

// pipeline-draft.mjs
var inputOf = (pipe) => pipe?.input || "task";
var routeName = (r) => r.to ? "to." + r.to : r.pipeline ? "pipeline." + r.pipeline : r.complete ? "complete" : r.wait ? "wait." + r.wait : "";
var sequenceOf = (p) => [p.entry, ...Object.keys(p.states).filter((k) => k !== p.entry)];
var own = (map, key) => map && Object.hasOwn(map, key) ? map[key] : void 0;
var duties = { worklist: "assessment", gaps: "findings" };
var publicationDuty = (output) => own(duties, output) || output;
var trimmed = (list) => list.map((v) => v.trim()).filter(Boolean);
var entries = Object.entries;
var slot = "{{choices}}";
var countSlots = (prompt) => prompt.match(/(?<!\\)\{\{choices\}\}/g)?.length || 0;
function linkedOperation(p, route) {
  return route?.to && p.states[route.to]?.operation;
}
function connects(d, p, node, key, route) {
  if (!routeName(route)) return false;
  const output = d.steps[node.step]?.choices[key]?.publish;
  if (node.operation === "merge" && key === "blocked") return route.wait === "resolution";
  if (node.operation === "merge" && key === "ready") return linkedOperation(p, route) === "close";
  if (output === "plan") return linkedOperation(p, route) === "close";
  if (output === "report") return !!route.pipeline && inputOf(d.pipelines[route.pipeline]) === "report";
  if (output === "worklist" || output === "gaps") {
    const target = route.pipeline ? d.pipelines[route.pipeline] : p;
    const next = target?.states[route.pipeline ? target.entry : route.to];
    if (next?.wait === "objective" || next?.operation === "close") return false;
    const choices2 = d.steps[next?.step]?.choices || {};
    if (Object.values(choices2).some((choice) => publicationDuty(choice.publish) === "findings")) return false;
  }
  if (route.pipeline) return inputOf(d.pipelines[route.pipeline]) === inputOf(p);
  return !output || !route.wait;
}
function resolve(node, steps) {
  if (!node?.step || !steps?.[node.step]) return node;
  return { ...steps[node.step], ...node };
}
var requirements = (node, key, catalog) => {
  if (!node.worker) return [];
  const choice = own(node.choices, key);
  const publication = own(catalog.publications, choice?.publish);
  const fields = [...trimmed(choice?.require || []), ...publication?.require || []];
  const external = publication?.external;
  for (const k of external || []) if (!fields.includes(k)) fields.push(k + " on GitHub");
  return Array.from(new Set(fields));
};
function conditions(node, key, catalog) {
  const fields = requirements(node, key, catalog);
  const kind = node.choices?.[key]?.publish;
  const label2 = own(catalog.publications, kind)?.title;
  const publication = label2 && "Signed " + label2.toLowerCase();
  return [publication, fields.length ? "Needs " + fields.join(", ") : ""].filter(Boolean).join(" \xB7 ");
}
function chosen(value) {
  if (value === "complete") return { complete: true };
  const dot = value.indexOf(".");
  return dot >= 0 ? { [value.slice(0, dot)]: value.slice(dot + 1) } : {};
}
var named = (map, extend = () => ({})) => Object.fromEntries(entries(map).map(([id2, value]) => [id2, { ...value, name: id2, ...extend(value) }]));
function draftFor(cfg) {
  return {
    pipelines: named(structuredClone(cfg.pipelines), (pipe) => ({ states: named(pipe.states) })),
    steps: named(structuredClone(cfg.steps), (step) => ({ choices: named(step.choices) })),
    loop_limit: cfg.loop_limit,
    default_pipeline: cfg.default_pipeline,
    umbrella_pipeline: cfg.umbrella_pipeline
  };
}
function compatibleRevision(base, latest, before, after) {
  const roles2 = (cfg) => entries(cfg.workers).map(([id2, worker]) => [id2, worker.role]);
  return JSON.stringify(base) === JSON.stringify(latest) && JSON.stringify(roles2(before)) === JSON.stringify(roles2(after));
}
var display = (row) => row.name.trim() || "Unnamed";
var references = (d, kind, key) => entries(d.pipelines).flatMap(
  ([pipe, p]) => entries(p.states).filter(([, n]) => n[kind] === key).map(([step, n]) => ({ pipe, step, label: display(p) + " / " + display(n) }))
);
function setChoice(d, id2, key, choice) {
  const choices2 = d.steps[id2].choices;
  if (choice) choices2[key] = choice;
  else delete choices2[key];
  for (const { pipe, step } of references(d, "step", id2)) {
    const routes = d.pipelines[pipe].states[step].on;
    if (!choice) delete routes[key];
    else if (!Object.hasOwn(routes, key)) routes[key] = {};
  }
}
var choiceLabel = (d, n, k) => n.step ? display(d.steps[n.step].choices[k]) : k;
var incoming = (pipe, step) => entries(pipe.states).flatMap(
  ([s, n]) => entries(n.on).filter(([, r]) => r.to === step && s !== step).map(([k]) => ({ step: s, result: k }))
);
var uses = (d, key) => [
  ...d.default_pipeline === key ? ["Default pipeline"] : [],
  ...d.umbrella_pipeline === key ? ["Umbrella label"] : [],
  ...entries(d.pipelines).flatMap(
    ([other, p]) => other === key ? [] : Object.values(p.states).flatMap(
      (n) => entries(n.on).filter(([, r]) => r.pipeline === key).map(([k]) => "From " + display(p) + " / " + display(n) + " \xB7 " + choiceLabel(d, n, k))
    )
  )
];
function fresh(map, base, reserved = {}) {
  const prefix = base.replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^[^a-zA-Z]+/, "").slice(0, 43) || "copy";
  let key = prefix;
  const taken = /* @__PURE__ */ new Set([...Object.keys(map), ...Object.keys(reserved), ...Object.values(map).map(display)]);
  for (let index = 2; taken.has(key); index++) key = prefix + index;
  return key;
}
function duplicate(draft, base, id2) {
  const pipe = structuredClone(draft.pipelines[base]);
  pipe.name = id2;
  for (const n of Object.values(pipe.states))
    for (const r of Object.values(n.on)) if (r.pipeline === base) r.pipeline = id2;
  draft.pipelines[id2] = pipe;
}
function outcomes2(kind, id2, d, catalog) {
  if (kind === "step") return Object.keys(d.steps[id2].choices);
  return (kind === "wait" ? catalog.waits : catalog.operations)[id2];
}
function fixedRoute(kind, key) {
  if (kind !== "operation") return null;
  if (key === "blocked") return { wait: "resolution" };
  if (key === "pending") return { wait: "event" };
  if (key === "closed") return { complete: true };
  return null;
}
function placement(name, kind, id2, d, catalog, old = {}) {
  const node = { name, [kind]: id2, on: {} };
  for (const key of ["stackable", "requires_closed"]) if (old[key]) node[key] = true;
  const keep = new Map(entries(old.on || {}).map(([key, route]) => [choiceLabel(d, old, key), route]));
  for (const key of outcomes2(kind, id2, d, catalog)) {
    const label2 = choiceLabel(d, node, key);
    const previous = keep.get(label2);
    const fixed = fixedRoute(kind, key);
    const retry = kind === "step" && label2 === "blocked";
    node.on[key] = fixed || (previous?.to || previous?.pipeline || previous?.wait === "resolution" && kind === "step" ? previous : retry ? { wait: "resolution" } : {});
  }
  return node;
}
function insert(pipe, node, continuation, from, result) {
  const previous = from ? pipe.states[from].on[result] : { to: pipe.entry };
  const id2 = node.name;
  if (continuation) node.on[continuation] = previous;
  const list = entries(pipe.states);
  if (from) pipe.states[from].on[result] = { to: id2 };
  else pipe.entry = id2;
  list.splice(from ? list.findIndex(([k]) => k === from) + 1 : 0, 0, [id2, node]);
  pipe.states = Object.fromEntries(list);
}
function remove(pipe, id2, target) {
  if (pipe.entry === id2) pipe.entry = target;
  delete pipe.states[id2];
  for (const n of Object.values(pipe.states))
    for (const r of Object.values(n.on)) if (r.to === id2) r.to = target;
}
var normalize = (value) => value.require ? { ...value, require: trimmed(value.require) } : value;
var clean = ({ name, ...value }) => normalize(value);
var renamed = (map, fn) => Object.fromEntries(Object.values(map).map((row) => [display(row), fn(row)]));
var definitionOf = (s) => ({ ...clean(s), choices: renamed(s.choices, clean) });
function materialize(d, cfg) {
  const name = (k) => display(d.pipelines[k]);
  const pipelines = renamed(d.pipelines, (p) => ({
    ...clean(p),
    entry: display(p.states[p.entry]),
    states: renamed(p.states, (n) => ({
      ...clean(n),
      ...n.step ? { step: display(d.steps[n.step]) } : {},
      ...n.operation === "merge" ? { requires_closed: true } : {},
      on: Object.fromEntries(
        entries(n.on).map(([k, r]) => [
          choiceLabel(d, n, k),
          normalize(
            r.to ? { ...r, to: display(p.states[r.to]) } : r.pipeline ? { ...r, pipeline: name(r.pipeline) } : r
          )
        ])
      )
    }))
  }));
  const changes = entries(d.pipelines).filter(([id2, p]) => Object.hasOwn(cfg.pipelines, id2) && id2 !== display(p)).map(([id2, p]) => [id2, display(p)]);
  return {
    ...changes.length ? { rename_pipelines: Object.fromEntries(changes) } : {},
    config: {
      ...cfg,
      pipelines,
      steps: renamed(d.steps, definitionOf),
      loop_limit: d.loop_limit,
      default_pipeline: name(d.default_pipeline),
      umbrella_pipeline: name(d.umbrella_pipeline)
    }
  };
}
var nameHelp = "Start with a letter. Use up to 48 letters, digits, underscores or hyphens.";
var validName = (name) => /^[a-zA-Z][a-zA-Z0-9_-]{0,47}$/.test(name);
function nameError(rows, key, what, original = {}) {
  const value = rows[key].name.trim();
  if (!validName(value)) return nameHelp;
  if (key !== value && entries(rows).some(([k, r]) => k !== key && r.name.trim() === value))
    return "Choose a unique " + what + " name.";
  if (key !== value && Object.hasOwn(original, value))
    return "This name belongs to a saved " + what + ". Save your changes before reusing it.";
}
function stepError(d, cfg, id2) {
  const step = d.steps[id2];
  const error = nameError(d.steps, id2, "step", cfg.steps);
  if (error) return { field: "name", message: error };
  if (!step.worker) return { field: "worker", message: "Choose a Worker." };
  if (countSlots(step.prompt) !== 1)
    return { field: "prompt", message: "Include " + slot + " exactly once to show the choices." };
  for (const [key, choice] of entries(step.choices)) {
    const bad = nameError(step.choices, key, "choice");
    if (bad) return { field: "name", choice: key, message: bad };
    if (!choice.prompt.trim())
      return { field: "prompt", choice: key, message: "Describe when to return " + display(choice) + "." };
    const fields = trimmed(choice.require || []);
    if (fields.filter((f) => f !== "reason").length > 64 || new Set(fields).size !== fields.length || fields.some((f) => !/^(reason|links\.[A-Za-z][A-Za-z0-9_-]{0,63})$/.test(f)))
      return {
        field: "require",
        choice: key,
        message: "Use reason or up to 64 unique named links such as links.report."
      };
  }
}
var validLimit = (n) => Number.isInteger(n) && n >= 1 && n <= 100;
function firstError(d, cfg) {
  for (const id2 of Object.keys(d.steps)) {
    const problem = stepError(d, cfg, id2);
    if (problem) return { page: "steps", kind: "step", id: id2, ...problem };
  }
  if (!validLimit(d.loop_limit))
    return { page: "defaults", field: "limit", message: "Allow 1\u2013100 visits to a Worker step." };
  for (const [pipe, p] of entries(d.pipelines)) {
    const error = nameError(d.pipelines, pipe, "pipeline", cfg.pipelines);
    if (error) return { pipe, editor: "name", message: error };
    for (const step of Object.keys(p.states)) {
      const error2 = nameError(p.states, step, "position");
      if (error2) return { pipe, step, editor: "step", message: error2 };
      const node = p.states[step];
      const missing = entries(node.on).find(([key, route]) => !connects(d, p, node, key, route));
      if (missing) {
        const result = missing[0];
        const label2 = choiceLabel(d, node, result);
        return {
          pipe,
          step,
          result,
          editor: "step",
          message: "Choose exactly one destination for " + label2 + " on " + display(node) + "."
        };
      }
    }
  }
}
function locate(d, message) {
  const find = (rows, label2) => entries(rows).find(([, row]) => display(row) === label2)?.[0];
  const definition2 = message.match(/^Operation ([\w-]+)(?: \/ ([\w-]+))?/);
  const id2 = definition2 && find(d.steps, definition2[1]);
  if (id2)
    return { page: "steps", kind: "step", id: id2, choice: find(d.steps[id2].choices, definition2[2]), message };
  const path = message.match(/^([\w-]+) \/ ([\w-]+)(?: \/ ([\w-]+))?/);
  if (!path) return { message };
  const pipe = find(d.pipelines, path[1]);
  const step = pipe && find(d.pipelines[pipe].states, path[2]);
  if (!step) return { message };
  const node = d.pipelines[pipe].states[step];
  const result = node.step ? find(d.steps[node.step].choices, path[3]) : path[3];
  return { pipe, step, result, editor: "step", message };
}

// instruction-preview.jsx
var modes = {
  step: "Ordinary Worker turn",
  conflict: "Conflict review \xB7 compare corrected heads",
  fresh_review: "Fresh review of an existing delivery",
  restart_review: "Review after restart",
  retry: "Retry after a rejected reply",
  recovery: "Recover a delivery after provider rejection",
  rework: "Rework after merge checks",
  approval_changed: "Revisit a report after its evidence changes",
  reassess: "Reassess an umbrella after its evidence changes",
  quiet_resume: "Resume after a quiet host wait",
  dialogue: "Worker dialogue",
  schedule: "Scheduled Worker or planning",
  staff_schedule: "Scheduled Staff",
  chat: "Staff chat",
  mention: "Staff Forum mention",
  repair: "Automatic repair reassessment",
  proposal: "YAML merge proposal",
  standalone: "Standalone Ollama task"
};
var scopes = {
  draft: "Editable project draft",
  saved: "Saved project version",
  captured: "Captured card instructions",
  installation: "Installation resources"
};
var staffModes = ["chat", "mention", "repair", "proposal", "standalone"];
var cardModes = [
  "step",
  "conflict",
  "fresh_review",
  "restart_review",
  "retry",
  "recovery",
  "rework",
  "approval_changed",
  "reassess",
  "quiet_resume",
  "dialogue"
];
var managers = [["ProjectManager", "Project Manager"], ["GitHubManager", "GitHub Manager"]];
var services = [["Technician", "Technician"], ["RepairService", "Repair Service"]];
var detail = (value) => typeof value === "string" ? value : JSON.stringify(value, null, 2);
function Sources({ result, open }) {
  const sources = Object.entries(result.sources || {});
  const groups = Object.groupBy(Object.entries(result.templates || {}), ([, source]) => source);
  return /* @__PURE__ */ React5.createElement("details", { className: "gl-instruction-details" }, /* @__PURE__ */ React5.createElement("summary", null, "Instruction sources"), /* @__PURE__ */ React5.createElement("ul", { className: "gl-instruction-sources" }, sources.map(([group, names3]) => /* @__PURE__ */ React5.createElement("li", { key: group }, /* @__PURE__ */ React5.createElement("b", null, group), /* @__PURE__ */ React5.createElement("div", { className: "gl-row" }, names3.map((name) => open ? /* @__PURE__ */ React5.createElement(Button, { key: name, tone: "small", onClick: () => open(group, name) }, name) : /* @__PURE__ */ React5.createElement("code", { key: name }, name))))), Object.entries(groups).map(([group, names3]) => /* @__PURE__ */ React5.createElement("li", { key: group }, /* @__PURE__ */ React5.createElement("b", null, { project: "Workflow \u2192 Team \u2192 Conditional prompts", installation: "Settings \u2192 Services \u2192 Installation instructions", "packaged fallback": "Packaged fallback" }[group]), /* @__PURE__ */ React5.createElement("div", { className: "gl-row" }, names3.map(([name]) => open && group !== "packaged fallback" ? /* @__PURE__ */ React5.createElement(Button, { key: name, tone: "small", onClick: () => open(group, name) }, name) : /* @__PURE__ */ React5.createElement("code", { key: name }, name)))))));
}
function InstructionPreview({
  draft,
  draftRevision,
  stale,
  operation,
  captured,
  card,
  installation = false,
  open,
  refreshKey
}) {
  const { project, read, state } = useApp();
  const [pickedScope, chooseScope] = useState5();
  const [modeChoice, chooseMode] = useState5();
  const [location, locate2] = useState5();
  const [schedule, chooseSchedule] = useState5();
  const [staffRole, chooseRole] = useState5();
  const [backend, chooseBackend] = useState5("http");
  const [selectedCorrection, chooseCorrection] = useState5();
  const [response, set] = useState5();
  const scope = installation ? "installation" : captured ? "captured" : pickedScope || "draft";
  const cfg = installation ? state.settings : captured || (scope === "draft" ? draft : project.config);
  const nodes = Object.entries(cfg?.pipelines || {}).flatMap(
    ([pipeline, pipe]) => Object.entries(pipe.states).flatMap(
      ([position, placement2]) => placement2.step && cfg.steps[placement2.step] ? [{ pipeline, position, placement: placement2, node: cfg.steps[placement2.step] }] : []
    )
  );
  const pathKey = (entry) => entry.pipeline + " / " + entry.position;
  const path = nodes.find((entry) => pathKey(entry) === location) || nodes.find((entry) => captured && entry.pipeline === captured.active && entry.position === captured.state) || nodes.find((entry) => entry.pipeline === cfg?.default_pipeline) || nodes[0];
  const standaloneOperation = operation && cfg?.steps[operation];
  const node = standaloneOperation || path?.node;
  const duty = new Set(Object.values(node?.choices || {}).map((choice) => publicationDuty(choice.publish)));
  const quiet = Object.entries(node?.choices || {}).some(
    ([key, choice]) => !choice.publish && choice.require?.length === 1 && choice.require[0] === "reason" && (standaloneOperation || path?.placement.on[key]?.wait === "resolution")
  );
  const workerModes = node ? cardModes.filter((key) => {
    if (["conflict", "fresh_review", "restart_review"].includes(key)) return duty.has("review") && !card?.local;
    if (["recovery", "rework"].includes(key)) return duty.has("delivery") && !card?.local;
    if (key === "approval_changed") return duty.has("proposal") || duty.has("plan");
    if (key === "reassess") return duty.has("assessment");
    return key !== "quiet_resume" || quiet;
  }) : [];
  const jobs = installation ? { technician: cfg.technician } : cfg?.schedules || {};
  const workers = Object.entries(jobs).filter(([, job2]) => cfg?.workers?.[job2.agent]).map(([key]) => key);
  const staff = Object.keys(jobs).filter((key) => !workers.includes(key));
  const options = installation ? [...staffModes, "staff_schedule"] : captured || operation ? workerModes : [...workerModes, ...workers.length ? ["schedule"] : [], ...staff.length ? ["staff_schedule"] : [], "chat", "mention"];
  const mode = options.includes(modeChoice) ? modeChoice : options[0];
  const isCard = cardModes.includes(mode);
  const isStaffJob = mode === "staff_schedule";
  const isJob = mode === "schedule" || isStaffJob;
  const scheduleOptions = isStaffJob ? staff : workers;
  const job = scheduleOptions.includes(schedule) ? schedule : scheduleOptions[0];
  const roleOptions = installation ? services : managers;
  const role = ["repair", "proposal"].includes(mode) ? "RepairService" : staffRole || roleOptions[0][0];
  const localWorker = cfg?.workers?.[mode === "schedule" ? jobs[job]?.agent : node?.worker]?.harness === "ollama";
  const local = mode === "standalone" || (isCard || mode === "schedule") && localWorker;
  const sample = mode && cfg && !(scope === "draft" && stale) ? {
    scope,
    mode,
    ...installation ? {} : { project: project.id },
    ...scope === "draft" ? { config: cfg, revision: draftRevision } : {},
    ...captured ? { card: card.id, capture: captured.revision } : {},
    ...isCard ? operation ? { operation } : { pipeline: path?.pipeline, position: path?.position } : {},
    ...isJob ? { job } : { role },
    ...local ? { backend } : {}
  } : null;
  const sampleKey = sample && JSON.stringify([sample, project?.revision, captured?.version, refreshKey]);
  const correction = selectedCorrection?.key === sampleKey ? selectedCorrection.code : "status";
  const requested = sample && (mode === "retry" ? { ...sample, correction } : sample);
  const fingerprint = requested && JSON.stringify([sampleKey, mode === "retry" ? correction : null]);
  useEffect5(() => {
    if (!requested) return;
    let cancelled = false;
    const handle = setTimeout(() => {
      read("instructions", requested).then(
        (result2) => {
          if (!cancelled) set({ fingerprint, sampleKey, result: result2 });
        },
        (error2) => {
          if (!cancelled) set({ fingerprint, error: error2.message });
        }
      );
    }, 200);
    return () => {
      cancelled = true;
      clearTimeout(handle);
    };
  }, [fingerprint]);
  const result = response?.fingerprint === fingerprint ? response.result : void 0;
  const error = response?.fingerprint === fingerprint ? response.error : void 0;
  const corrections = response?.sampleKey === sampleKey ? response.result?.corrections : void 0;
  return /* @__PURE__ */ React5.createElement("section", { className: "gl-preview gl-instruction-preview gl-stack", "aria-label": "Prompt preview" }, /* @__PURE__ */ React5.createElement("div", { className: "gl-instruction-fields" }, !installation && !captured && /* @__PURE__ */ React5.createElement(
    Input,
    {
      label: "Instruction version",
      value: scope,
      onChange: chooseScope,
      options: Object.entries(scopes).slice(0, 2)
    }
  ), installation || captured ? /* @__PURE__ */ React5.createElement("p", null, /* @__PURE__ */ React5.createElement("b", null, scopes[scope])) : null, nodes.length > 0 && !operation && !installation && /* @__PURE__ */ React5.createElement(
    Input,
    {
      label: "Worker position",
      value: pathKey(path),
      onChange: (value) => {
        locate2(value);
        chooseMode("step");
      },
      options: nodes.map((entry) => [pathKey(entry), pathKey(entry) + " \xB7 " + entry.node.worker])
    }
  ), options.length > 0 && /* @__PURE__ */ React5.createElement(
    Input,
    {
      label: "Turn example",
      value: mode,
      onChange: (value) => {
        chooseMode(value);
        chooseCorrection();
      },
      options: options.map((key) => [key, modes[key]])
    }
  ), isJob && /* @__PURE__ */ React5.createElement(
    Input,
    {
      label: "Schedule",
      value: job,
      onChange: chooseSchedule,
      options: scheduleOptions.map((key) => [key, key + " \xB7 " + title(jobs[key].agent)])
    }
  ), ["chat", "mention"].includes(mode) && /* @__PURE__ */ React5.createElement(Input, { label: "Staff role", value: role, onChange: chooseRole, options: roleOptions }), local && /* @__PURE__ */ React5.createElement(
    Input,
    {
      label: "Ollama backend",
      value: backend,
      onChange: chooseBackend,
      options: mode === "standalone" ? [["http", "HTTP"]] : [["http", "HTTP"], ["cpu", "CPU runner"]]
    }
  ), mode === "retry" && corrections && /* @__PURE__ */ React5.createElement(
    Input,
    {
      label: "Reply correction",
      value: correction,
      onChange: (code) => chooseCorrection({ key: sampleKey, code }),
      options: corrections.map((code) => [code, title(code)])
    }
  )), operation && /* @__PURE__ */ React5.createElement("p", null, "This operation example assumes eligible choices wait for resolution. Choose a Worker position in Instructions to use its actual routes."), /* @__PURE__ */ React5.createElement("p", null, "Examples use placeholders for live data. Opening a preview never starts a run."), scope === "draft" && stale ? /* @__PURE__ */ React5.createElement(Problem, null, "Project settings changed. Review the saved version or reload the draft.") : error ? /* @__PURE__ */ React5.createElement(Problem, null, error) : !requested ? /* @__PURE__ */ React5.createElement("p", null, "Choose an available example in this version.") : !result ? /* @__PURE__ */ React5.createElement("p", { role: "status" }, "Rendering instructions\u2026") : /* @__PURE__ */ React5.createElement(React5.Fragment, null, result.revision && /* @__PURE__ */ React5.createElement("p", null, scopes[result.scope], " \xB7 ", result.revision.slice(0, 12)), result.runtime.length > 0 && /* @__PURE__ */ React5.createElement("details", { className: "gl-instruction-details" }, /* @__PURE__ */ React5.createElement("summary", null, "Runtime inputs shown as examples"), /* @__PURE__ */ React5.createElement("ul", null, result.runtime.map((item) => /* @__PURE__ */ React5.createElement("li", { key: item }, item)))), /* @__PURE__ */ React5.createElement(Sources, { result, open }), result.notice && /* @__PURE__ */ React5.createElement("p", { role: "status" }, result.notice), result.messages.map((message, index) => /* @__PURE__ */ React5.createElement("div", { className: "gl-stack", key: index }, /* @__PURE__ */ React5.createElement("h4", null, { system: "System message", user: "User message", context: "Hermes chat context" }[message.role]), /* @__PURE__ */ React5.createElement("pre", { tabIndex: 0, "aria-label": title(message.role) + " instructions" }, message.content))), result.reply_schema && /* @__PURE__ */ React5.createElement("details", { className: "gl-instruction-details" }, /* @__PURE__ */ React5.createElement("summary", null, "Structured reply requirements"), /* @__PURE__ */ React5.createElement("pre", { tabIndex: 0 }, detail(result.reply_schema))), !!result.tools?.length && /* @__PURE__ */ React5.createElement("details", { className: "gl-instruction-details" }, /* @__PURE__ */ React5.createElement("summary", null, "Tool definitions"), /* @__PURE__ */ React5.createElement("pre", { tabIndex: 0 }, detail(result.tools))), result.help && /* @__PURE__ */ React5.createElement("details", { className: "gl-instruction-details" }, /* @__PURE__ */ React5.createElement("summary", null, "Tool help and first read"), /* @__PURE__ */ React5.createElement("pre", { tabIndex: 0 }, detail({ first_read: result.first_read, actions: result.help }))), result.restrictions && /* @__PURE__ */ React5.createElement("details", { className: "gl-instruction-details" }, /* @__PURE__ */ React5.createElement("summary", null, "Tool restriction"), /* @__PURE__ */ React5.createElement("pre", { tabIndex: 0 }, result.restrictions)), result.followup && /* @__PURE__ */ React5.createElement("details", { className: "gl-instruction-details" }, /* @__PURE__ */ React5.createElement("summary", null, result.followup_when), result.final_system && /* @__PURE__ */ React5.createElement(React5.Fragment, null, /* @__PURE__ */ React5.createElement("h4", null, "Replacement system message"), /* @__PURE__ */ React5.createElement("pre", { tabIndex: 0 }, result.final_system.content)), /* @__PURE__ */ React5.createElement("h4", null, "Follow-up user message"), /* @__PURE__ */ React5.createElement("pre", { tabIndex: 0 }, result.followup.content), result.followup_schema && /* @__PURE__ */ React5.createElement("pre", { tabIndex: 0, "aria-label": "Follow-up reply requirements" }, detail(result.followup_schema)))));
}
function InstallationInstructions({ destination }) {
  const { read, write, ask, pending, perform } = useApp();
  const [kind, chooseKind] = useState5(destination === "ollama" ? "standalone" : "staff");
  const [key, chooseKey] = useState5(destination || "RepairService");
  const [view, setView] = useState5();
  const [draft, change] = useState5();
  const [error, fail] = useState5();
  const [refresh, reload] = useState5(0);
  const editor = useRef4();
  const version = view?.kind === kind ? view.value : void 0;
  const names3 = Object.keys(version?.entries || {}).sort();
  const name = names3.includes(key) ? key : names3[0];
  const entry = version?.entries[name];
  const dirty = draft != null && draft !== entry?.text;
  useDirty(dirty);
  useEffect5(() => {
    let current = true;
    read("installation_instructions", { kind }).then(
      (value) => {
        if (current) {
          setView({ kind, value });
          fail();
        }
      },
      (err) => {
        if (current) fail(err.message);
      }
    );
    return () => {
      current = false;
    };
  }, [kind, refresh]);
  const select = (next, key2) => {
    const apply = () => {
      chooseKind(next);
      chooseKey(key2);
      change();
      fail();
    };
    if (dirty) ask("Discard this instruction edit?", "The draft has not been saved.", apply);
    else apply();
  };
  const save = (text) => perform(async () => {
    try {
      const value = await write("installation_instructions", { kind, name, revision: version.revision, text });
      setView({ kind, value });
      change();
      fail();
    } catch (err) {
      fail(err.message);
    }
  });
  const refreshEditor = () => {
    const apply = () => {
      change();
      reload((n) => n + 1);
    };
    if (dirty) ask("Discard this instruction edit?", "Reloading replaces the draft with the current wording.", apply);
    else apply();
  };
  const openSource = (group, name2) => {
    if (group === "installation") select(name2 === "ollama" ? "standalone" : "staff", name2);
    editor.current?.scrollIntoView({ block: "nearest" });
    editor.current?.focus({ preventScroll: true });
  };
  return /* @__PURE__ */ React5.createElement(React5.Fragment, null, /* @__PURE__ */ React5.createElement(Panel, { name: "Installation instructions", sub: "These overrides apply across projects. Reserved turns keep their captured wording. Reload a Staff profile to update its registered tool descriptions." }, /* @__PURE__ */ React5.createElement("div", { className: "gl-pad gl-stack", ref: editor, tabIndex: -1 }, /* @__PURE__ */ React5.createElement("div", { className: "gl-instruction-fields" }, /* @__PURE__ */ React5.createElement(
    Input,
    {
      label: "Instruction resource",
      value: kind,
      onChange: (value) => select(value),
      options: [["staff", "Staff and shared tools"], ["standalone", "Standalone Ollama"]]
    }
  ), !!names3.length && /* @__PURE__ */ React5.createElement(
    Input,
    {
      label: "Installation template",
      value: name,
      onChange: (value) => select(kind, value),
      options: names3.map((key2) => [key2, key2])
    }
  )), error && /* @__PURE__ */ React5.createElement(Problem, null, error), entry && /* @__PURE__ */ React5.createElement(React5.Fragment, null, /* @__PURE__ */ React5.createElement(
    Input,
    {
      label: "Installation prompt",
      value: draft ?? entry.text,
      onChange: change,
      rows: 7,
      maxLength: 32e3,
      disabled: pending,
      note: version.file + " \xB7 " + (entry.overridden ? "Local override" : "Packaged default") + (version.slots[name].length ? " \xB7 Keep " + version.slots[name].map((s) => "{{" + s + "}}").join(", ") : "")
    }
  ), /* @__PURE__ */ React5.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React5.createElement(Button, { tone: "primary", disabled: !dirty || !draft?.trim() || pending, onClick: () => save(draft) }, "Save instruction"), entry.overridden && /* @__PURE__ */ React5.createElement(Button, { disabled: dirty || pending, onClick: () => save(null) }, "Restore packaged default"), dirty && /* @__PURE__ */ React5.createElement(Button, { onClick: () => change() }, "Discard edit"), /* @__PURE__ */ React5.createElement(Button, { disabled: pending, onClick: refreshEditor }, "Reload instructions"))), !entry && error && /* @__PURE__ */ React5.createElement(Button, { onClick: refreshEditor }, "Reload instructions"))), /* @__PURE__ */ React5.createElement(Panel, { name: "Preview installation turns" }, /* @__PURE__ */ React5.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React5.createElement(InstructionPreview, { installation: true, open: openSource, refreshKey: version?.revision || kind }))));
}

// work.jsx
import React10, { useEffect as useEffect7, useRef as useRef7, useState as useState8 } from "react";

// lists.jsx
import React6 from "react";
var projectOptions = (state) => state.projects.map(({ id: id2 }) => [id2, projectName(state, id2)]);
function FilterFields({ fields, values, change }) {
  return fields.map(({ key, patch, ...field }) => /* @__PURE__ */ React6.createElement(
    Input,
    {
      key,
      ...field,
      value: values[key] ?? "",
      onChange: (value) => change({ ...values, ...patch ? patch(value) : { [key]: value } })
    }
  ));
}
function SearchFilter({ label: label2, placeholder, value, change, summary }) {
  return /* @__PURE__ */ React6.createElement(ListDialog, { active: value, summary, clear: () => change("") }, /* @__PURE__ */ React6.createElement(Input, { type: "search", label: label2, placeholder, value, onChange: change }));
}
function ListPages({ noun, pages: pages3, move, next }) {
  return /* @__PURE__ */ React6.createElement("div", { className: "gl-row gl-list-pages" }, !!pages3.length && /* @__PURE__ */ React6.createElement(Button, { onClick: () => move(pages3.slice(0, -1)) }, "Newer ", noun), next && /* @__PURE__ */ React6.createElement("span", { className: "gl-spacer" }), next && /* @__PURE__ */ React6.createElement(Button, { onClick: () => move([...pages3, next]) }, "Earlier ", noun));
}
function ListTable({ name, region = name, columns, rows, rowKey, activate, after, rowStyle, ...table }) {
  return /* @__PURE__ */ React6.createElement("div", { className: "gl-scroll", tabIndex: 0, role: "region", "aria-label": region }, /* @__PURE__ */ React6.createElement("table", { "aria-label": name, ...table }, /* @__PURE__ */ React6.createElement("thead", null, /* @__PURE__ */ React6.createElement("tr", null, columns.map(({ key, label: label2 }) => /* @__PURE__ */ React6.createElement("th", { key: key ?? label2, scope: "col" }, label2)))), /* @__PURE__ */ React6.createElement("tbody", null, rows.map((row, i) => /* @__PURE__ */ React6.createElement(React6.Fragment, { key: rowKey(row, i) }, /* @__PURE__ */ React6.createElement(
    "tr",
    {
      style: rowStyle?.(row),
      onClick: activate && ((e) => {
        if (!e.target.closest("button, a, input, select, summary")) activate(row);
      })
    },
    columns.map(({ key, label: label2, render, narrow }) => /* @__PURE__ */ React6.createElement("td", { key: key ?? label2 }, narrow && /* @__PURE__ */ React6.createElement("small", { className: "gl-narrow-only" }, label2, " "), render(row, i)))
  ), after?.(row))))));
}

// search.mjs
function matchesSearch(query, ...values) {
  return values.join(" ").toLowerCase().includes(query.trim().toLowerCase());
}

// projects.jsx
import React7, { useLayoutEffect as useLayoutEffect3, useRef as useRef5, useState as useState6 } from "react";

// card-board.mjs
var currentCard = (r) => !r.closed && r.hold !== "parked";
function dependency(r) {
  const subtasks = r.destination?.operation === "subtasks" && r.unfinished.length > 0;
  if (subtasks || r.waiting.length) return r.plan ? "umbrella" : "task";
}
function intervention(r) {
  if (r.hold === "controlled") return r.hold;
  if (r.stop) return r.stop;
  if (r.run_state === "verifying") return "verifying";
  const { wait, operation } = r.destination || {};
  if (operation === "merge" && !r.in_project_queue) return "outsideQueue";
  if (r.run) return;
  if (wait) return "Decisions";
  if (operation === "close") return "close";
  if ((operation === "subtasks" || operation === "prerequisites") && !dependency(r)) return "checks";
}
function split(label2, classify, labels) {
  return {
    label: label2,
    shortcut: label2,
    match: (r) => currentCard(r) && !!classify(r),
    parts: Object.entries(labels).map(([shortcut, name]) => ({
      label: name,
      shortcut,
      match: (r) => currentCard(r) && classify(r) === shortcut
    }))
  };
}
var processing = (r) => currentCard(r) && r.run && r.run_purpose !== "merge" && r.run_state !== "verifying";
var metrics = [
  { label: "Open cards", match: currentCard, shortcut: "Current" },
  { label: "Processing", match: processing, shortcut: "Processing", slots: true },
  { label: "Ready to start", match: (r) => currentCard(r) && r.eligible, shortcut: "Ready to start" },
  { ...split("Dependencies", dependency, { task: "Tasks", umbrella: "Umbrellas" }), showEmpty: true },
  // The queue also shows parked cards with a hold reason.
  { label: "Merging", match: (r) => r.in_project_queue },
  split("Blocked or waiting", intervention, {
    blocked: "Blocked",
    stalled: "Stalled",
    invalid: "Invalid pipeline",
    Decisions: "Awaiting approval",
    controlled: "Operator control",
    quiet_host: "Waiting for quiet host",
    verifying: "Verifying reply",
    close: "Awaiting closure",
    outsideQueue: "Outside project queue",
    checks: "Pending checks"
  })
];
var priorityOrder = (a, b) => b.effective - a.effective || a.position - b.position || a.created - b.created || a.id.localeCompare(b.id);
var shortcuts = metrics.flatMap((m) => m.shortcut ? [m, ...m.parts || []] : []);
var defaultFilters = { scope: ["open"], hold: "unparked" };
var allFilters = { scope: ["open", "closed"] };
var byFact = {
  pipeline: (r) => r.active_pipeline,
  step: (r) => r.node,
  worker: (r) => r.destination?.worker,
  decision: (r) => r.destination?.wait,
  check: (r) => r.destination?.operation,
  run: (r) => r.run_state,
  runner: (r) => r.run_worker,
  outcome: (r) => r.last_outcome,
  hold: (r) => r.hold,
  stop: (r) => r.stop
};
function waitingFor(cards, selected) {
  if (!selected?.startsWith("https://")) return (id2) => id2 === selected;
  const issue = selected.toLowerCase();
  const local = new Set(cards.filter((row) => row.source?.toLowerCase() === issue).map((row) => row.id));
  return (id2) => local.has(id2) || id2.toLowerCase() === issue;
}
function prerequisiteOptions(cards, { project, prerequisite }) {
  const sources = new Map(cards.map((row) => [row.id, row.source]));
  const groups = /* @__PURE__ */ new Map();
  for (const row of cards) {
    if (project && row.project !== project) continue;
    for (const p of row.unmet) {
      const url = p.url || sources.get(p.id);
      const key = url?.toLowerCase() || p.id;
      if (!groups.has(key)) groups.set(key, { url, waits: /* @__PURE__ */ new Map() });
      groups.get(key).waits.set(p.url ? key : p.id, p);
    }
  }
  const options = /* @__PURE__ */ new Map();
  for (const [key, { url, waits }] of groups) {
    const saved = url && prerequisite?.toLowerCase() === key;
    if (waits.size === 1) {
      const [p] = waits.values();
      options.set(saved ? prerequisite : p.id, p);
    } else {
      const issue = saved ? prerequisite : url;
      const name = issue.replace("https://github.com/", "").replace("/issues/", "#");
      options.set(issue, { name, title: "All projects" });
      for (const p of waits.values()) if (!p.url) options.set(p.id, p);
    }
  }
  return options;
}
function matchesFacts(row, filters, matchesWait) {
  if (!filters.scope.includes(row.closed ? "closed" : "open")) return false;
  if (filters.unmet === "none" && row.waiting.length) return false;
  if (filters.unmet === "some" && !row.waiting.length) return false;
  if (filters.prerequisite && !row.waiting.some(matchesWait)) return false;
  return Object.entries(byFact).every(([key, read]) => {
    const value = filters[key];
    if (key === "hold" && value === "unparked") return row.hold !== "parked";
    return !value || value === (read(row) || "-");
  });
}
function cardBoard(cards, saved, { project, shortcut, query = "", boardQuery = "" } = {}) {
  const filters = shortcut?.key === "All" ? allFilters : shortcut ? defaultFilters : saved;
  const special = shortcuts.find((metric) => metric.shortcut === shortcut?.key)?.match;
  const matchesWait = waitingFor(cards, filters.prerequisite);
  const customFilters = filters.scope.join() !== "open" || filters.hold !== "unparked" || Object.keys(filters).some((k) => !["scope", "hold"].includes(k) && filters[k]);
  const searching = !!boardQuery.trim();
  const term = searching ? boardQuery : query;
  const rows = cards.filter(
    (r) => (searching || (!project || r.project === project) && (!special || special(r)) && matchesFacts(r, filters, matchesWait)) && matchesSearch(term, r.name, r.title, r.id, r.source, ...Object.values(r.links))
  ).sort(priorityOrder);
  return { rows, filters, searching, active: !!(query || special || customFilters) };
}

// projects.jsx
function Metric({ metric, project, cards, compact: compact2 }) {
  const { state, go } = useApp();
  const { label: label2, match, shortcut, slots, parts } = metric;
  const limit = state.settings.global_slots;
  const rows = cards.filter(match);
  const owner = compact2 && projectName(state, project.id);
  const detail2 = (title2, count2) => compact2 ? title2 + " " + count2 + " \xB7 " + owner : void 0;
  const showCards = (key) => go("Cards", { project: project.id, key });
  const usage = slots && project.used + " / " + (project.slots ?? project.config.slots);
  return /* @__PURE__ */ React7.createElement("div", { className: "gl-metric" }, /* @__PURE__ */ React7.createElement(
    "button",
    {
      className: "gl-metric-count",
      "aria-label": compact2 ? label2 + " \xB7 " + owner + " \xB7 " + rows.length : void 0,
      onClick: () => shortcut ? showCards(shortcut) : go("Merge Queues", { project: project.id })
    },
    !compact2 && /* @__PURE__ */ React7.createElement("span", null, label2),
    /* @__PURE__ */ React7.createElement("strong", null, rows.length)
  ), slots && /* @__PURE__ */ React7.createElement(React7.Fragment, null, /* @__PURE__ */ React7.createElement(
    "button",
    {
      className: "gl-text-btn",
      "aria-label": detail2("Stats \xB7 Worker slots", usage),
      onClick: () => go("Stats", { project: project.id, running: true })
    },
    /* @__PURE__ */ React7.createElement("span", null, "Stats \xB7 Worker slots ", /* @__PURE__ */ React7.createElement("span", { className: "gl-slot-usage" }, usage))
  ), !compact2 && limit > 0 && /* @__PURE__ */ React7.createElement("span", null, "Global \xB7 ", state.global_used, " / ", limit)), parts?.map((part) => {
    const count2 = rows.filter(part.match).length;
    if (!count2 && !metric.showEmpty) return null;
    return /* @__PURE__ */ React7.createElement(
      "button",
      {
        key: part.shortcut,
        className: "gl-text-btn",
        "aria-label": detail2(part.label, count2),
        onClick: () => showCards(part.shortcut)
      },
      part.label,
      " ",
      count2
    );
  }));
}
function Resources({ items }) {
  return items.map(({ name, branch }, index) => /* @__PURE__ */ React7.createElement(React7.Fragment, { key: name }, index > 0 && " / ", /* @__PURE__ */ React7.createElement(Link, { url: "https://github.com/" + name }, name), " \xB7 ", branch));
}
function Automation({ project }) {
  const { act, open, live } = useApp();
  const button = useRef5();
  useLayoutEffect3(() => {
    if (button.current.matches(":focus-visible")) button.current.scrollIntoView({ block: "nearest" });
  }, [project.paused]);
  return /* @__PURE__ */ React7.createElement(React7.Fragment, null, /* @__PURE__ */ React7.createElement(Tag, { tone: project.paused || !live ? "amber" : "good" }, project.paused ? "Paused" : live ? "Active" : "Waiting for scheduler"), project.paused ? /* @__PURE__ */ React7.createElement(Button, { ref: button, tone: "primary", icon: "play", onClick: () => open("activation", { project: project.id }) }, "Start automation") : /* @__PURE__ */ React7.createElement(
    Button,
    {
      ref: button,
      icon: "pause",
      onClick: () => act("pause", { project: project.id }),
      title: "Stop new work on this project and let active turns finish"
    },
    "Pause project"
  ));
}
function ChooseProject() {
  const { state, open, close } = useApp();
  const [project, select] = useState6("");
  return /* @__PURE__ */ React7.createElement(
    Sheet,
    {
      name: "New card",
      close,
      footer: /* @__PURE__ */ React7.createElement(React7.Fragment, null, /* @__PURE__ */ React7.createElement(Button, { onClick: close }, "Cancel"), /* @__PURE__ */ React7.createElement(Button, { tone: "primary", disabled: !project, onClick: () => {
        close();
        open("edit", { project });
      } }, "Continue"))
    },
    /* @__PURE__ */ React7.createElement(
      Input,
      {
        label: "Project",
        options: [["", "Choose a project"], ...projectOptions(state)],
        value: project,
        onChange: select
      }
    )
  );
}
function Projects() {
  const { state, go, open } = useApp();
  const [filters, change] = useState6({});
  const filterButton = useRef5();
  const onListFocus = useFocusFallback(filterButton);
  const rows = state.projects.filter(
    (p) => (!filters.status || filters.status === (p.paused ? "paused" : "enabled")) && matchesSearch(filters.query || "", p.name, ...state.boards[p.id].resources.flatMap((r) => [r.name, r.branch]))
  );
  const visit = (p) => go("Overview", "", p.id);
  const columns = [
    {
      label: "Project",
      render: (p) => /* @__PURE__ */ React7.createElement(React7.Fragment, null, /* @__PURE__ */ React7.createElement("button", { className: "gl-name", onClick: () => visit(p) }, projectName(state, p.id)), /* @__PURE__ */ React7.createElement("p", null, /* @__PURE__ */ React7.createElement(Resources, { items: state.boards[p.id].resources })))
    },
    ...metrics.map((metric) => ({
      label: metric.label,
      narrow: true,
      render: (p) => /* @__PURE__ */ React7.createElement(Metric, { metric, project: p, cards: state.boards[p.id].cards, compact: true })
    })),
    { label: "Automation", render: (p) => /* @__PURE__ */ React7.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React7.createElement(Automation, { project: p })) }
  ];
  const limit = state.settings.global_slots;
  return /* @__PURE__ */ React7.createElement(React7.Fragment, null, /* @__PURE__ */ React7.createElement(Heading, { name: "Projects", note: limit > 0 && "Global Worker slots \xB7 " + state.global_used + " / " + limit }, /* @__PURE__ */ React7.createElement(
    ListDialog,
    {
      buttonRef: filterButton,
      active: Object.values(filters).some(Boolean),
      summary: rows.length + " of " + state.projects.length + " projects",
      clear: () => change({})
    },
    /* @__PURE__ */ React7.createElement(FilterFields, { values: filters, change, fields: [
      { key: "query", label: "Search projects", type: "search", placeholder: "Name, repository or branch" },
      { key: "status", label: "Automation", options: [
        ["", "All projects"],
        ["enabled", "Not paused"],
        ["paused", "Paused"]
      ] }
    ] })
  ), /* @__PURE__ */ React7.createElement(Button, { onClick: () => open("wizard", { restore: true }) }, "Restore backup"), /* @__PURE__ */ React7.createElement(Button, { tone: "primary", icon: "plus", onClick: () => open("wizard") }, "Add project")), /* @__PURE__ */ React7.createElement(Panel, null, rows.length ? /* @__PURE__ */ React7.createElement(
    ListTable,
    {
      className: "gl-card-table gl-projects",
      name: "Projects",
      onFocus: onListFocus,
      rows,
      rowKey: (p) => p.id,
      columns,
      activate: visit
    }
  ) : /* @__PURE__ */ React7.createElement(Empty, null, "No projects match these filters.")), state.notices.length > 0 && /* @__PURE__ */ React7.createElement(Decisions, { onFocus: onListFocus }));
}
function Decisions({ scoped = false, onFocus }) {
  const { state, project, select, open, go } = useApp();
  return /* @__PURE__ */ React7.createElement(Panel, { name: "Needs your decision", sub: "Across all projects", onFocus }, state.notices.map((n) => {
    const other = state.projects.find((x) => x.id === n.project);
    return /* @__PURE__ */ React7.createElement("div", { className: "gl-line", key: n.id }, /* @__PURE__ */ React7.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React7.createElement("span", { className: "gl-eyebrow" }, projectName(state, n.project), " \xB7 ", n.kind, n.card_name && " \xB7 " + n.card_name, n.decision_read != null && (n.decision_read ? " \xB7 Read" : " \xB7 Unread")), /* @__PURE__ */ React7.createElement("h4", null, n.title), /* @__PURE__ */ React7.createElement(DeliveryChecks, { results: n.ci, compact: true }), n.kind === "proposal" && /* @__PURE__ */ React7.createElement("p", null, "Reply on the issue to approve the plan, ask a question or suggest changes."), n.kind === "GitHub permissions" && /* @__PURE__ */ React7.createElement("p", null, "Update the App\u2019s permissions and accept them on its installation in GitHub. Then run Verify access."), /* @__PURE__ */ React7.createElement("div", { className: "gl-row" }, n.kind === "GitHub permissions" && /* @__PURE__ */ React7.createElement("button", { className: "gl-text-btn", onClick: () => go("Project", "GitHub access", n.project) }, "Open GitHub access"), n.url && /* @__PURE__ */ React7.createElement(Link, { url: n.url }, n.kind === "proposal" ? "Read proposal and reply" : n.kind === "approval" ? "Review result" : "Open source"), n.card && /* @__PURE__ */ React7.createElement(
      "button",
      {
        className: "gl-text-btn",
        onClick: () => {
          if (scoped && other && other.id !== project.id) select(other.id);
          open("card", { card: n.card });
        }
      },
      "View card"
    ))));
  }), !state.notices.length && /* @__PURE__ */ React7.createElement(Empty, null, /* @__PURE__ */ React7.createElement(Icon, { name: "check", size: 22 }), "No decisions pending."));
}

// token-usage.mjs
function tokenReport(run) {
  if ((run.agent_type ?? run.kind) === "merge") return null;
  const { tokens, token_status } = run.metrics || {};
  const pending = run.finish == null && run.metrics?.worker_finished == null && tokens == null;
  return { tokens, token_status: token_status ?? (pending ? "pending" : "unknown") };
}
function laneTokens(events) {
  let total = null;
  for (const event of events) {
    if (event.kind !== "run") continue;
    const report = tokenReport(event);
    if (!report) continue;
    if (!total) total = report;
    else {
      if (report.tokens != null) total.tokens = (total.tokens ?? 0) + report.tokens;
      if (report.token_status !== total.token_status) total.token_status = "partial";
    }
  }
  return total;
}
var number = new Intl.NumberFormat();
function tokenText(report, unit = "") {
  if (!report?.token_status) return "\u2014";
  const { tokens, token_status: status } = report;
  if (tokens == null) {
    const reason = status === "partial" ? "partial \xB7 no total" : status;
    return unit ? "Tokens " + reason : reason[0].toUpperCase() + reason.slice(1);
  }
  return number.format(tokens) + unit + (status === "complete" ? "" : " \xB7 " + status);
}
function incompleteTokens(usage) {
  return usage.some((row) => row.token_status && row.token_status !== "complete");
}
function tokenUsage({ timeline, start, end, now }, bins = end - start < 3600 ? 300 : 360) {
  const width = (end - start) / bins;
  const series = /* @__PURE__ */ new Map();
  const points = Array.from({ length: bins }, (_, i) => [start + (i + 0.5) * width, 0]);
  for (const run of timeline) {
    const tokens = run.metrics?.tokens;
    if (run.kind !== "run" || !Number.isFinite(tokens) || tokens < 0) continue;
    const finish = run.finish ?? now;
    const duration2 = finish - run.start;
    if (duration2 < 0 || run.start >= end || (duration2 ? finish <= start : finish < start)) continue;
    if (!series.has(run.worker)) series.set(run.worker, new Float64Array(bins));
    const values = series.get(run.worker);
    const first2 = Math.max(0, Math.floor((run.start - start) / width));
    const last = duration2 ? Math.min(bins - 1, Math.ceil((finish - start) / width) - 1) : first2;
    for (let i = first2; i <= last; i++) {
      const left = start + i * width;
      const overlap = Math.min(finish, left + width) - Math.max(run.start, left);
      const amount = duration2 ? tokens * Math.max(0, overlap) / duration2 : tokens;
      values[i] += amount;
      points[i][1] += amount;
    }
  }
  return { points: series.size ? points : [], series, width };
}

// card-tree.mjs
function cardReferences(cards, rank) {
  const refs = /* @__PURE__ */ new Map();
  const issues = /* @__PURE__ */ new Map();
  const sources = /* @__PURE__ */ new Map();
  for (const row of cards) {
    const ref2 = { row, hidden: !rank.has(row.id) };
    if (row.source) {
      if (!sources.has(row.project)) sources.set(row.project, /* @__PURE__ */ new Map());
      sources.get(row.project).set(row.source, ref2);
    }
    const issue = row.source?.match(/^https:\/\/github\.com\/(.+)\/issues\/(\d+)$/);
    if (issue) {
      const [, repo, number2] = issue;
      const previous = issues.get(number2);
      if (previous) previous.label = previous.repo + "#" + number2;
      ref2.repo = repo;
      ref2.label = (previous ? repo : "") + "#" + number2;
      issues.set(number2, ref2);
    }
    refs.set(row.id, ref2);
  }
  return { refs, sources };
}
function branchRoot(roots, id2) {
  while (roots.has(id2)) {
    const parent = roots.get(id2);
    if (roots.has(parent)) roots.set(id2, roots.get(parent));
    id2 = parent;
  }
  return id2;
}
function cardTree(cards, visible) {
  const rank = new Map(visible.map((row, i) => [row.id, i]));
  const { refs, sources } = cardReferences(cards, rank);
  const nodes = /* @__PURE__ */ new Map();
  for (const row of visible) {
    const needs = row.dependencies.map((key) => refs.get(key)).filter(Boolean);
    nodes.set(row.id, {
      row,
      label: refs.get(row.id).label,
      needs,
      umbrellas: [],
      sharedItems: [],
      filteredItems: [],
      children: [],
      shared: [],
      filtered: [],
      depth: 0,
      guides: []
    });
  }
  const roots = /* @__PURE__ */ new Map();
  function attach(parent, child) {
    if (roots.has(child.row.id)) return false;
    const root = branchRoot(roots, parent.row.id);
    if (root === child.row.id) return false;
    roots.set(child.row.id, root);
    parent.children.push(child);
    return true;
  }
  const plans = cards.filter((row) => row.plan?.children?.length);
  const priority = (row) => row.closed || row.hold ? 0 : row.plan.priority;
  const order = (row) => rank.get(row.id) ?? cards.length;
  plans.sort((a, b) => priority(b) - priority(a) || order(a) - order(b));
  for (const umbrella of plans) {
    const parent = nodes.get(umbrella.id);
    for (const [index, url] of umbrella.plan.children.entries()) {
      const item = sources.get(umbrella.project)?.get(url);
      if (!item) continue;
      const child = nodes.get(item.row.id);
      child?.umbrellas.push(refs.get(umbrella.id));
      if (!parent) continue;
      if (!child) parent.filteredItems.push(item);
      else if (attach(parent, child)) child.planItem = { position: index + 1, umbrella };
      else parent.sharedItems.push(item);
    }
  }
  for (const node of nodes.values()) {
    const parents = node.needs.filter((ref2) => !ref2.hidden).sort((a, b) => rank.get(a.row.id) - rank.get(b.row.id));
    for (const ref2 of parents) {
      const parent = nodes.get(ref2.row.id);
      if (!attach(parent, node)) parent.shared.push(refs.get(node.row.id));
    }
  }
  for (const ref2 of refs.values()) {
    if (!ref2.hidden) continue;
    for (const key of ref2.row.dependencies) nodes.get(key)?.filtered.push(ref2);
  }
  const result = [];
  const stack = [...nodes.values()].filter((node) => !roots.has(node.row.id)).reverse();
  while (stack.length) {
    const node = stack.pop();
    result.push(node);
    for (let i = node.children.length - 1; i >= 0; i--) {
      const child = node.children[i];
      child.depth = node.depth + 1;
      child.guides = i === node.children.length - 1 ? node.guides : [...node.guides, child.depth];
      stack.push(child);
    }
  }
  return result;
}

// forum.jsx
import React8, { useEffect as useEffect6, useId as useId4, useRef as useRef6, useState as useState7 } from "react";
var staffNames = ["GitHubManager", "ProjectManager", "Technician", "RepairService"];
var byName = (name) => name === "Operator" ? "You" : label(name);
var handles = /(?<![\p{L}\p{N}_@/])@(GitHubManager|ProjectManager|Technician|RepairService|Operator)(?![\p{L}\p{N}_-])/giu;
var tips = {
  GitHubManager: "Issues, approvals and card progress",
  ProjectManager: "Project configuration and workflows",
  Technician: "Stalled work and failed runs",
  RepairService: "Gal\xE8re faults and local patches"
};
function Person({ name }) {
  return /* @__PURE__ */ React8.createElement("span", { className: "gl-worker" }, /* @__PURE__ */ React8.createElement("i", { style: { background: paint(name) } }), byName(name));
}
function Topics({ rows, compact: compact2 = false, choose }) {
  const { state, project, go, open, select, guard: guard2 } = useApp();
  return rows.map((r) => /* @__PURE__ */ React8.createElement("div", { key: r.id, className: "gl-topic-row" + (compact2 ? " compact" : "") }, /* @__PURE__ */ React8.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React8.createElement("div", { className: "gl-row" }, r.unread ? /* @__PURE__ */ React8.createElement(Tag, { tone: "teal" }, "Unread") : null, r.closed != null && /* @__PURE__ */ React8.createElement(Tag, null, "Closed"), /* @__PURE__ */ React8.createElement(
    "button",
    {
      type: "button",
      className: "gl-topic-title",
      onClick: () => choose ? choose(r.id) : go("Forum", { topic: r.id })
    },
    r.title
  )), /* @__PURE__ */ React8.createElement("div", { className: "gl-row gl-topic-meta" }, /* @__PURE__ */ React8.createElement("span", null, projectName(state, r.project)), !compact2 && r.card_name && /* @__PURE__ */ React8.createElement("span", null, r.card_name), compact2 ? /* @__PURE__ */ React8.createElement("span", null, byName(r.author), " \xB7 ", format(r.at, true)) : /* @__PURE__ */ React8.createElement("span", null, r.participants.map(byName).join(", ")))), compact2 ? r.has_card && state.projects.some((p) => p.id === r.project) && /* @__PURE__ */ React8.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React8.createElement(CardRef, { name: r.card_name }), /* @__PURE__ */ React8.createElement(
    Button,
    {
      tone: "small",
      "aria-label": "Open card " + r.card_name,
      onClick: () => guard2(() => {
        if (project?.id !== r.project) select(r.project);
        open("card", { card: r.card });
      })
    },
    "Open card"
  )) : /* @__PURE__ */ React8.createElement(React8.Fragment, null, /* @__PURE__ */ React8.createElement("span", { className: "gl-topic-count" }, r.posts, " ", /* @__PURE__ */ React8.createElement("span", null, r.posts === 1 ? "post" : "posts")), /* @__PURE__ */ React8.createElement("div", { className: "gl-topic-when" }, /* @__PURE__ */ React8.createElement("span", null, byName(r.author)), /* @__PURE__ */ React8.createElement("time", { dateTime: new Date(r.at * 1e3).toISOString() }, format(r.at, true))))));
}
function Inbox({ params, change, choose, create, pages: pages3, page }) {
  const { state, project, destination } = useApp();
  const before = pages3.at(-1);
  const data = useQuery(
    "forum.list",
    { ...params, before, limit: 30 },
    before ? 0 : 5e3,
    params.query ? 200 : 0
  );
  const link = params.card || params.repair;
  const cardName = params.card && (state.cards.find((c) => c.id === params.card)?.name || data?.rows[0]?.card_name || destination.cardName);
  const audience = params.unread ? "unread" : params.mine ? "mine" : "all";
  const filtered = link || params.project !== void 0 || params.query || params.status !== "open" || audience !== "all";
  return /* @__PURE__ */ React8.createElement(React8.Fragment, null, /* @__PURE__ */ React8.createElement(Heading, { name: "Forum" }, /* @__PURE__ */ React8.createElement(Doc, { topic: "forum" }, "How mentions work"), /* @__PURE__ */ React8.createElement(
    ListDialog,
    {
      active: filtered,
      summary: data ? data.rows.length + (data.rows.length === 1 ? " topic" : " topics") : "Loading topics\u2026",
      clear: () => {
        page([]);
        change({ status: "open" });
      }
    },
    /* @__PURE__ */ React8.createElement(
      FilterFields,
      {
        values: { ...params, audience, project: params.project ?? "*" },
        change: ({ audience: audience2, project: project2, ...filters }) => {
          page([]);
          change({
            ...filters,
            unread: audience2 === "unread",
            mine: audience2 === "mine",
            project: project2 === "*" ? void 0 : project2
          });
        },
        fields: [
          { key: "query", label: "Search topics", type: "search", maxLength: 200, placeholder: "Title or message" },
          {
            key: "project",
            label: "Project",
            patch: (project2) => ({ project: project2, card: void 0, repair: void 0 }),
            options: [["*", "All projects and installation"], ["", "Installation only"], ...projectOptions(state)]
          },
          {
            key: "audience",
            label: "Participants",
            patch: (audience2) => ({ audience: audience2, status: audience2 === "unread" ? "all" : params.status }),
            options: [["all", "Everyone"], ["mine", "My topics"], ["unread", "Unread for me"]]
          },
          {
            key: "status",
            label: "Status",
            options: [["open", "Open"], ["closed", "Closed"], ["all", "All topics"]]
          }
        ]
      }
    )
  ), before && /* @__PURE__ */ React8.createElement(Button, { onClick: () => page([]) }, "Latest topics"), /* @__PURE__ */ React8.createElement(
    Button,
    {
      tone: "primary",
      icon: "plus",
      onClick: () => create({ project: params.project ?? project?.id ?? "", card: params.card, repair: params.repair })
    },
    "New topic"
  )), link && /* @__PURE__ */ React8.createElement("div", { className: "gl-row" }, params.card && /* @__PURE__ */ React8.createElement(Tag, null, "Card ", /* @__PURE__ */ React8.createElement(CardRef, { name: cardName })), params.repair && /* @__PURE__ */ React8.createElement(Tag, null, "Repair ", id(params.repair))), /* @__PURE__ */ React8.createElement(Panel, null, !data ? /* @__PURE__ */ React8.createElement(Empty, null, "Loading topics\u2026") : data.rows.length ? /* @__PURE__ */ React8.createElement(React8.Fragment, null, /* @__PURE__ */ React8.createElement("div", { className: "gl-topic-row gl-topic-head", "aria-hidden": "true" }, /* @__PURE__ */ React8.createElement("span", null, "Topic"), /* @__PURE__ */ React8.createElement("span", null, "Posts"), /* @__PURE__ */ React8.createElement("span", null, "Last post")), /* @__PURE__ */ React8.createElement(Topics, { rows: data.rows, choose })) : /* @__PURE__ */ React8.createElement(Empty, null, filtered || before ? "No topics match these filters." : /* @__PURE__ */ React8.createElement(React8.Fragment, null, "No open topics. Choose New topic to ask Staff about a card, a run or your installation."))), /* @__PURE__ */ React8.createElement(ListPages, { noun: "topics", pages: pages3, move: page, next: data?.before }));
}
function delayReason(state, project, member) {
  const local = member.endsWith("Manager");
  const owner = local ? project : "";
  if (!state.profiles.some((p) => p.managed && p.role === member && p.project === owner))
    return "Create this profile in " + (local ? "Workflow \u2192 Team." : "Settings \u2192 Services.");
  if (state.hermes_paused) return "Hermes is paused.";
  if (!state.cron.enabled) return "Enable scheduling in Settings \u2192 System.";
  if (local && state.projects.find((p) => p.id === project)?.paused)
    return "Start automation for this project.";
  if (state.active.some((r) => r.worker === member && r.project === owner))
    return "Waiting for the current turn to finish.";
  return "";
}
function CardPicker({ cards, card, locked, choose }) {
  const { destination } = useApp();
  const linkedName = card === destination.card && destination.cardName;
  return /* @__PURE__ */ React8.createElement(
    Input,
    {
      label: "Link a card (optional)",
      value: card,
      disabled: locked || !cards,
      onChange: choose,
      options: [
        ["", cards ? "No linked card" : "Loading cards\u2026"],
        ...(cards || []).map((c) => [c.id, cardLabel(c)]),
        ...card && !cards?.some((c) => c.id === card) ? [[card, linkedName || "Linked card"]] : []
      ]
    }
  );
}
function OtherProjectCards({ scope, ...props }) {
  const data = useQuery("overview", { project: scope, compact: true });
  return /* @__PURE__ */ React8.createElement(CardPicker, { ...props, cards: data?.cards.filter((c) => c.project === scope) });
}
function MessageField({ reply, value, onChange, choices: choices2, disabled }) {
  const list = useId4();
  const [menu, setMenu] = useState7(null);
  const options = useRef6();
  useEffect6(() => {
    options.current?.scrollIntoView({ block: "nearest" });
  }, [!!menu]);
  const suggest = ({ currentTarget: field }) => {
    const pos = field.selectionStart;
    const prefix = field.value.slice(0, pos).match(/(?<![\p{L}\p{N}_@/])@([a-z]*)$/iu);
    if (!prefix || field.readOnly || pos !== field.selectionEnd || /^[\p{L}\p{N}_-]/u.test(field.value.slice(pos)))
      return setMenu(null);
    const start = pos - prefix[1].length;
    const available = field.maxLength - field.value.length + prefix[1].length;
    const matches = choices2.filter(
      (name) => name.toLowerCase().startsWith(prefix[1].toLowerCase()) && name.length > prefix[1].length && name.length <= available
    );
    setMenu(matches.length ? { field, start, pos, available, matches, index: 0 } : null);
  };
  const insert2 = (name) => {
    const { field, start, pos, available } = menu;
    setMenu(null);
    const space = pos === value.length && name.length < available;
    field.setRangeText(name + (space ? " " : ""), start, pos, "end");
    onChange(field.value);
    field.focus();
  };
  const navigate = (e) => {
    if (!menu || e.nativeEvent.isComposing) return;
    const { index, matches } = menu;
    if (e.key === "Escape") {
      e.preventDefault();
      setMenu(null);
    } else if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      insert2(matches[index]);
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const delta = e.key === "ArrowDown" ? 1 : -1;
      setMenu({ ...menu, index: (index + delta + matches.length) % matches.length });
    }
  };
  return /* @__PURE__ */ React8.createElement("div", null, /* @__PURE__ */ React8.createElement(
    Input,
    {
      label: reply ? "Your reply" : "Message",
      rows: reply ? 3 : 5,
      maxLength: 8e3,
      value,
      disabled,
      onChange,
      placeholder: "Type @ to address Staff\u2026",
      "aria-autocomplete": "list",
      "aria-controls": menu ? list : void 0,
      "aria-activedescendant": menu ? list + menu.index : void 0,
      onInput: suggest,
      onKeyDown: navigate,
      onSelect: ({ currentTarget: field }) => {
        if (menu && (field.selectionStart !== menu.pos || field.selectionEnd !== menu.pos)) setMenu(null);
      },
      onBlur: () => setMenu(null)
    }
  ), menu && /* @__PURE__ */ React8.createElement("div", { className: "gl-mentions", ref: options, id: list, role: "listbox", "aria-label": "Mention Staff" }, menu.matches.map((name, i) => /* @__PURE__ */ React8.createElement(
    "div",
    {
      key: name,
      role: "option",
      id: list + i,
      "aria-selected": i === menu.index,
      onMouseDown: (e) => e.preventDefault(),
      onClick: () => insert2(name)
    },
    /* @__PURE__ */ React8.createElement(Person, { name }),
    /* @__PURE__ */ React8.createElement("small", null, tips[name])
  ))));
}
function Composer({ thread, context = {}, back, show }) {
  const { state, project, act, guard: guard2 } = useApp();
  const [chosen2, setScope] = useState7(context.project ?? (thread ? "" : project?.id ?? ""));
  const scope = thread?.project || chosen2;
  const [subject, setSubject] = useState7("");
  const [body, setBody] = useState7("");
  const [card, setCard] = useState7(context.card || "");
  const [includeTarget, setIncludeTarget] = useState7();
  const [error, setError] = useState7("");
  const closed2 = thread?.closed != null;
  const editing = !!(body.trim() || subject.trim() || includeTarget);
  useDirty(editing);
  const choices2 = staffNames.filter((name) => scope || !name.endsWith("Manager"));
  const mentioned = [...body.matchAll(handles)].map((m) => staffNames.find((n) => n.toLowerCase() === m[1].toLowerCase())).filter(Boolean);
  const last = thread?.posts.at(-1);
  const others = thread?.participants.filter((n) => staffNames.includes(n)) || [];
  const suggested = choices2.includes(context.to) && context.to || (context.repair ? "RepairService" : last?.mentions.includes("Operator") && staffNames.includes(last.author) ? last.author : others.length === 1 ? others[0] : null);
  const [draftTarget, freezeTarget] = useState7();
  const target = draftTarget === void 0 ? suggested : draftTarget;
  const offerTarget = target && choices2.includes(target) && !mentioned.includes(target);
  const selected = offerTarget && (includeTarget ?? !mentioned.length) ? [target] : [];
  const notify = [.../* @__PURE__ */ new Set([...selected, ...mentioned])];
  const warning = notify.find((n) => !choices2.includes(n));
  const invite = thread && notify.filter((n) => !thread.participants.includes(n));
  const delayed = notify.map((n) => [n, delayReason(state, scope, n)]).filter(([, message]) => message);
  const attach = state.repairs.find((r) => r.id === context.repair);
  const reset = () => {
    setBody("");
    freezeTarget(void 0);
    setSubject("");
    setIncludeTarget(void 0);
    setError("");
  };
  const submit = () => {
    if (!body.trim()) return setError("Write a message.");
    if (!thread && !notify.length) return setError("Type @ in your message to choose a recipient.");
    if (warning) return setError("Select a project to mention its managers.");
    const data = { body, mentions: selected, project: scope };
    if (thread) {
      data.topic = thread.id;
      if (!thread.project && scope && notify.some((n) => n.endsWith("Manager"))) data.invite_project = scope;
    } else {
      if (subject.trim()) data.title = subject;
      if (card) data.card = card;
      if (context.repair) data.repair = context.repair;
      if (context.run) data.run = context.run;
    }
    act(thread ? "forum.reply" : "forum.create", data, (topic) => {
      reset();
      if (!thread) show(topic);
    });
  };
  if (closed2 && !editing) return null;
  return /* @__PURE__ */ React8.createElement(Panel, { name: thread ? void 0 : "New topic" }, /* @__PURE__ */ React8.createElement("div", { className: "gl-pad gl-forum-form", onChange: () => setError("") }, thread && !thread.project && !!state.projects.length && /* @__PURE__ */ React8.createElement(
    Input,
    {
      label: "Invite a project manager (optional)",
      value: scope,
      options: [
        ["", "Installation Staff only"],
        ...projectOptions(state)
      ],
      note: scope ? "Mention a manager to link this discussion to the selected project. The project is then fixed." : void 0,
      onChange: setScope
    }
  ), !thread && /* @__PURE__ */ React8.createElement(React8.Fragment, null, /* @__PURE__ */ React8.createElement("div", { className: "gl-forum-scope" }, /* @__PURE__ */ React8.createElement(
    Input,
    {
      label: "Project",
      disabled: !!(context.card || context.repair || context.run),
      value: scope,
      options: [
        ["", "Installation"],
        ...projectOptions(state)
      ],
      onChange: (v) => {
        setScope(v);
        setCard("");
      }
    }
  ), scope && !context.repair && !context.run && (scope === project?.id ? /* @__PURE__ */ React8.createElement(CardPicker, { card, locked: !!context.card, choose: setCard, cards: state.cards }) : /* @__PURE__ */ React8.createElement(OtherProjectCards, { scope, card, locked: !!context.card, choose: setCard }))), context.repair && /* @__PURE__ */ React8.createElement("strong", null, "Repair \xB7 ", attach?.title || id(context.repair)), context.run && /* @__PURE__ */ React8.createElement("strong", null, "Run \xB7 ", id(context.run)), /* @__PURE__ */ React8.createElement(
    Input,
    {
      label: "Topic title (optional)",
      maxLength: 180,
      value: subject,
      onChange: setSubject,
      placeholder: "Defaults to the first line"
    }
  )), /* @__PURE__ */ React8.createElement(
    MessageField,
    {
      reply: !!thread,
      value: body,
      choices: choices2,
      disabled: closed2,
      onChange: (v) => {
        if (!body) freezeTarget(target);
        setBody(v);
        setError("");
      }
    }
  ), offerTarget && /* @__PURE__ */ React8.createElement(
    Check,
    {
      checked: selected.includes(target),
      onChange: (v) => {
        freezeTarget(target);
        setIncludeTarget(v);
      },
      disabled: closed2
    },
    "Notify ",
    label(target)
  ), invite?.length > 0 && /* @__PURE__ */ React8.createElement("p", { className: "gl-forum-hint" }, "You\u2019ll share the full conversation with ", invite.map(label).join(", "), "."), warning && /* @__PURE__ */ React8.createElement(ProblemText, null, "Select a project to mention its managers."), !closed2 && !warning && delayed.length > 0 && /* @__PURE__ */ React8.createElement("div", { className: "gl-forum-hint" }, /* @__PURE__ */ React8.createElement("strong", null, "You can post now. Delivery will wait."), delayed.map(([name, reason]) => /* @__PURE__ */ React8.createElement("p", { key: name }, label(name), " \xB7 ", reason))), !closed2 && !warning && notify.length > 0 && /* @__PURE__ */ React8.createElement("small", null, mentioned.length > 0 && /* @__PURE__ */ React8.createElement(React8.Fragment, null, "Mentions ", notify.map(label).join(", "), " \xB7 "), "Staff turns may incur charges. Keep secrets out of Forum."), thread && !notify.length && !closed2 && /* @__PURE__ */ React8.createElement("small", null, "This reply won\u2019t start a Staff turn. Type @ to request an answer."), error && /* @__PURE__ */ React8.createElement(ProblemText, null, error), closed2 ? /* @__PURE__ */ React8.createElement(ProblemText, null, "This topic closed while you were writing. Copy your draft before leaving.") : /* @__PURE__ */ React8.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React8.createElement(Button, { tone: "primary", disabled: !!warning, onClick: submit }, thread ? "Send reply" : "Create topic"), !thread && /* @__PURE__ */ React8.createElement(Button, { onClick: () => guard2(back) }, "Cancel"), thread && editing && /* @__PURE__ */ React8.createElement(Button, { onClick: () => guard2(reset) }, "Discard reply"))));
}
function ProblemText({ children }) {
  return /* @__PURE__ */ React8.createElement("p", { role: "alert", className: "gl-invalid" }, children);
}
function MessageText({ text }) {
  const links = /(https?:\/\/[^\s<>"']+)/gi;
  return /* @__PURE__ */ React8.createElement("div", { className: "gl-post-body" }, text.split(links).map((part, i) => {
    if (i % 2 !== 1) return part;
    const href = part.replace(/[.,;:!?)\]]+$/, "");
    try {
      const url = new URL(href);
      if (url.username || url.password) return part;
      return /* @__PURE__ */ React8.createElement(React8.Fragment, { key: i }, /* @__PURE__ */ React8.createElement(Link, { url: href }, href), part.slice(href.length));
    } catch {
      return part;
    }
  }));
}
function ReadStatus({ reads }) {
  const hint = useId4();
  const [visible, show] = useState7(false);
  if (!reads.length) return /* @__PURE__ */ React8.createElement(Tag, null, "No Staff reads");
  return /* @__PURE__ */ React8.createElement("span", { className: "gl-read-status", onMouseEnter: () => show(true), onMouseLeave: () => show(false) }, /* @__PURE__ */ React8.createElement(
    "button",
    {
      type: "button",
      "aria-describedby": hint,
      onFocus: () => show(true),
      onClick: () => show(true),
      onBlur: () => show(false),
      onKeyDown: (e) => {
        if (e.key === "Escape") show(false);
      }
    },
    /* @__PURE__ */ React8.createElement(Tag, { tone: "teal" }, "Read by ", reads.length)
  ), /* @__PURE__ */ React8.createElement("span", { id: hint, role: "tooltip", className: "gl-read-times", hidden: !visible }, reads.map(({ member, at: at2 }) => /* @__PURE__ */ React8.createElement("span", { key: member }, byName(member), " \xB7 ", new Date(at2 * 1e3).toLocaleString()))));
}
function Post({ post, scope, latest }) {
  const { state } = useApp();
  return /* @__PURE__ */ React8.createElement("li", { className: "gl-forum-post", ref: latest }, /* @__PURE__ */ React8.createElement("div", { className: "gl-row gl-post-header" }, /* @__PURE__ */ React8.createElement(Person, { name: post.author }), /* @__PURE__ */ React8.createElement(ReadStatus, { reads: post.reads }), post.closing ? /* @__PURE__ */ React8.createElement(Tag, null, "Closed topic") : null, /* @__PURE__ */ React8.createElement("time", { dateTime: new Date(post.at * 1e3).toISOString() }, format(post.at, true))), post.body && /* @__PURE__ */ React8.createElement(MessageText, { text: post.body }), post.mentions.length > 0 && /* @__PURE__ */ React8.createElement("div", { className: "gl-row gl-forum-delivery" }, post.mentions.map((name) => {
    const turn = post.deliveries.find((d) => d.member === name);
    const waiting = turn?.state === "queued";
    return /* @__PURE__ */ React8.createElement("span", { key: name }, /* @__PURE__ */ React8.createElement("span", null, "@", name), turn && /* @__PURE__ */ React8.createElement(React8.Fragment, null, " ", "\xB7 ", /* @__PURE__ */ React8.createElement("span", { className: turn.state === "failed" ? "gl-invalid" : "" }, turn.state)), waiting && /* @__PURE__ */ React8.createElement("small", null, delayReason(state, scope, name) || "Waiting for an available turn."), turn?.run && /* @__PURE__ */ React8.createElement(RunLink, { run: turn.run }, "View run log"));
  })));
}
function Conversation({ topic }) {
  const { state, project, guard: guard2, open, go, act, ask, read, write, refresh, select, drafts, fail, retryRead } = useApp();
  const t = useQuery("forum.read", { topic }, 3500);
  const [older, setOlder] = useState7([]);
  const [closedHere, setClosedHere] = useState7(false);
  const [loading, setLoading] = useState7(false);
  const last = useRef6();
  const marked = useRef6(0);
  const latest = t?.latest;
  const mine = t?.participants.includes("Operator");
  const seen = t?.seen;
  const unread = mine && seen < latest;
  useEffect6(() => {
    if (!unread || !last.current || marked.current >= latest) return;
    let disposed = false;
    const node = last.current;
    const mark = async () => {
      if (disposed || document.hidden || marked.current >= latest) return;
      const rect = node.getBoundingClientRect();
      if (rect.top > window.innerHeight || rect.bottom < 0) return;
      marked.current = latest;
      try {
        await write("forum.seen", { topic, through: latest });
        if (!disposed) refresh();
      } catch (e) {
        marked.current = 0;
        if (!disposed) fail(e, retryRead);
      }
    };
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) mark();
    });
    observer.observe(node);
    document.addEventListener("visibilitychange", mark);
    return () => {
      disposed = true;
      observer.disconnect();
      document.removeEventListener("visibilitychange", mark);
    };
  }, [topic, unread, latest]);
  if (!t) return /* @__PURE__ */ React8.createElement("p", { role: "status" }, "Opening Forum topic\u2026");
  const ended = t.closed != null;
  const posts = [...new Map([...older, ...t.posts].map((p) => [p.seq, p])).values()];
  const earlier = posts[0]?.seq && posts[0].seq !== 1 && (older.length ? older[0].more : t.before);
  const loadEarlier = async () => {
    setLoading(true);
    try {
      const data = await read("forum.read", { topic, before: earlier });
      if (data.posts.length) data.posts[0].more = data.before;
      setOlder([...data.posts, ...posts]);
    } catch (e) {
      fail(e, retryRead);
    } finally {
      setLoading(false);
    }
  };
  const jump2 = () => last.current?.scrollIntoView({ block: "start" });
  const close = () => ask(
    "Close topic",
    "This ends the discussion and cancels queued mentions. Running turns can finish. Cards, approvals and installed code stay unchanged." + (drafts.current.size ? " Your unsent reply will be discarded." : ""),
    () => act("forum.close", { topic, through: t.latest }, () => setClosedHere(true)),
    "primary"
  );
  return /* @__PURE__ */ React8.createElement(React8.Fragment, null, /* @__PURE__ */ React8.createElement(
    Heading,
    {
      name: t.title,
      note: /* @__PURE__ */ React8.createElement(React8.Fragment, null, projectName(state, t.project), " \xB7 Opened ", format(t.created, true))
    },
    ended && /* @__PURE__ */ React8.createElement(Tag, null, "Closed"),
    !ended && mine && /* @__PURE__ */ React8.createElement(Button, { onClick: close }, "Close topic"),
    posts.length > 3 && /* @__PURE__ */ React8.createElement(Button, { tone: "small", onClick: jump2 }, "Latest post")
  ), /* @__PURE__ */ React8.createElement(Panel, null, /* @__PURE__ */ React8.createElement("div", { className: "gl-pad gl-forum-info" }, /* @__PURE__ */ React8.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React8.createElement("strong", null, "Participants"), t.participants.map((n) => /* @__PURE__ */ React8.createElement(Person, { key: n, name: n }))), (t.card || t.url || t.run || t.repair) && /* @__PURE__ */ React8.createElement("div", { className: "gl-row" }, t.card && /* @__PURE__ */ React8.createElement(CardRef, { name: t.card_name }), t.linked_card ? /* @__PURE__ */ React8.createElement(
    Button,
    {
      tone: "small",
      onClick: () => {
        const show = () => {
          if (project?.id !== t.project) select(t.project);
          open("card", { card: t.card });
        };
        if (project?.id !== t.project) guard2(show);
        else show();
      }
    },
    "Card \xB7 ",
    t.linked_card.title
  ) : t.card && /* @__PURE__ */ React8.createElement("small", null, "Former card"), t.url && /* @__PURE__ */ React8.createElement(Link, { url: t.url }, "Open source"), t.run && /* @__PURE__ */ React8.createElement(RunLink, { run: t.run }, "Original run log"), t.repair && /* @__PURE__ */ React8.createElement(Button, { tone: "small", onClick: () => go("Settings", { repair: t.repair }) }, "View repair record"))), earlier && /* @__PURE__ */ React8.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React8.createElement(Button, { tone: "small", disabled: loading, onClick: loadEarlier }, "Load earlier posts")), /* @__PURE__ */ React8.createElement("ol", { "aria-label": "Conversation", className: "gl-forum-posts" }, posts.map((post) => /* @__PURE__ */ React8.createElement(
    Post,
    {
      key: post.seq,
      scope: t.project,
      post,
      latest: post.seq === latest ? last : void 0
    }
  )))), mine ? !closedHere && /* @__PURE__ */ React8.createElement(Composer, { thread: t }) : !ended && /* @__PURE__ */ React8.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React8.createElement(Button, { onClick: () => act("forum.join", { topic }) }, "Join topic"), /* @__PURE__ */ React8.createElement("small", null, "You can follow Staff discussions here. Join to reply or close the topic.")), ended && /* @__PURE__ */ React8.createElement("p", null, "Closed ", format(t.closed, true), ". This conversation is read-only."));
}
function Forum() {
  const { destination, guard: guard2, project, state } = useApp();
  const [mode, change] = useState7(destination || {});
  const [params, filter] = useState7(() => {
    if (destination?.filters) return destination.filters;
    const { card, repair } = destination || {};
    return {
      status: card || repair || state.forum.closed_unread ? "all" : "open",
      card,
      repair,
      project: card ? destination.project : state.repairs.find((r) => r.id === repair)?.project
    };
  });
  const [pages3, page] = useState7([]);
  const top = useRef6();
  const show = (topic2) => change({ topic: topic2 });
  const back = () => change({});
  const creating = mode.create;
  const topic = mode.topic;
  useEffect6(() => {
    top.current?.closest(".gl-frame")?.scrollTo(0, 0);
  }, [topic, creating, pages3]);
  return /* @__PURE__ */ React8.createElement("div", { className: "gl-forum", ref: top }, creating || topic ? /* @__PURE__ */ React8.createElement(React8.Fragment, null, /* @__PURE__ */ React8.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React8.createElement("button", { type: "button", className: "gl-text-btn", onClick: () => guard2(back) }, "\u2190 Forum topics"), /* @__PURE__ */ React8.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React8.createElement(Doc, { topic: "forum" }, "Forum guide")), creating ? /* @__PURE__ */ React8.createElement(Composer, { context: mode, back, show }) : /* @__PURE__ */ React8.createElement(Conversation, { key: topic, topic })) : /* @__PURE__ */ React8.createElement(
    Inbox,
    {
      params,
      change: filter,
      choose: show,
      pages: pages3,
      page,
      create: (context) => change({ create: true, project: project?.id, ...context })
    }
  ));
}

// pipelines.jsx
import React9 from "react";
function boundPipe(p, steps) {
  if (!p || !steps) return p;
  return {
    ...p,
    states: Object.fromEntries(Object.entries(p.states).map(([k, node]) => [k, resolve(node, steps)]))
  };
}
var definition = (row, cfg) => row.snapshot ? boundPipe(row.snapshot.pipelines?.[row.snapshot.active], row.snapshot.steps) : boundPipe(cfg.pipelines[row.active_pipeline || row.pipeline], cfg.steps);
var publishes = (node, ...kinds) => Object.values(node?.choices || {}).some(({ publish }) => kinds.includes(publicationDuty(publish)));
var currentNode = (row, cfg) => {
  const p = definition(row, cfg);
  return p?.states?.[row.node || p.entry];
};
var isGoal = (row) => !row?.snapshot && row?.selection?.input === "objective" || inputOf(row?.snapshot?.pipelines?.[row.snapshot.active]) === "objective";
var isReport = (row) => inputOf(row?.snapshot?.pipelines?.[row.snapshot.active]) === "report";
var rekey = (map, original, name) => Object.fromEntries(Object.entries(map).map(([k, v]) => [k === original ? name : k, v]));
function refactorWorker(cfg, old, name, agent) {
  cfg.workers = rekey(cfg.workers, old, name);
  cfg.workers[name] = agent;
  for (const node of Object.values(cfg.steps)) if (node.worker === old) node.worker = name;
  for (const job of Object.values(cfg.schedules)) if (job.agent === old) job.agent = name;
  for (const repo of [...cfg.resources, cfg.backup].filter(Boolean)) {
    if (!Object.hasOwn(repo.identities, old)) continue;
    repo.identities = rekey(repo.identities, old, name);
  }
}
var where = (r, id2) => r.to || (r.pipeline ? "Pipeline " + r.pipeline : r.complete ? "Complete" : r.wait === "resolution" ? "Wait for resolution, then retry " + id2 : r.wait === "event" ? "Wait for a change" : "Choose destination");
function stepTitle(node, catalog) {
  if (!node) return "Unavailable step";
  return node.worker || catalog.checks[node.operation || node.wait]?.title || title(node.operation || node.wait);
}
function destinationTitle(row, catalog) {
  if (row.closed) return "Closed";
  return row.destination ? stepTitle(row.destination, catalog) : "Missing step";
}
function routeStep(row, cfg, pipeline, step) {
  const workflow = row.snapshot || (row.closed ? null : cfg);
  return workflow && resolve(workflow.pipelines?.[pipeline]?.states[step], workflow.steps);
}
var cardRoute = (row) => [row.active_pipeline, row.node].filter(Boolean).join(" / ");
function outcomeTitle(row) {
  const { last_outcome: result, last_outcome_pipeline: pipeline, last_outcome_step: step } = row;
  if (!result || !step) return result;
  const source = pipeline && pipeline !== row.active_pipeline ? pipeline + " / " + step : step;
  return result + " from " + source;
}
function runTitle(row) {
  if (!row.run_state) return "No active run";
  return [row.run_worker, row.run_purpose === "dialogue" && "Operator chat", tagLabel(row.run_state)].filter(Boolean).join(" \xB7 ");
}
function cardSummary(row, catalog) {
  return [
    (outcomeTitle(row) || "No outcome") + " \u2192 " + destinationTitle(row, catalog),
    row.run_worker && row.run_worker === row.destination?.worker && row.run_purpose !== "dialogue" ? tagLabel(row.run_state) : !row.closed && runTitle(row),
    row.hold && tagLabel(row.hold),
    row.stop && tagLabel(row.stop),
    row.unmet.length > 0 && "Waiting for " + row.unmet.map((p) => p.name + " \xB7 " + p.title).join(", "),
    cardRoute(row)
  ].filter(Boolean).join(" \xB7 ");
}
function Diagram({ pipe, steps, workers, active, past = [], name, target }) {
  const selected = React9.useRef();
  React9.useEffect(() => {
    const item = selected.current;
    if (!item) return;
    item.closest("details").open = true;
    const instructions = item.querySelector("details");
    if (instructions) instructions.open = true;
    item.focus({ preventScroll: true });
    item.scrollIntoView({ block: "start", behavior: "instant" });
  }, [target]);
  const {
    state: { catalog }
  } = useApp();
  const sequence = sequenceOf(pipe);
  return /* @__PURE__ */ React9.createElement("ol", { className: "gl-map", "aria-label": name + " steps" }, sequence.map((id2, i) => {
    const s = resolve(pipe.states[id2], steps);
    const agent = workers?.[s.worker];
    const done = past.filter((e) => e.step === id2);
    const now = active === id2;
    const linked = target?.pipeline === name && target.step === id2;
    const info = catalog.checks[s.wait || s.operation];
    const heading = /* @__PURE__ */ React9.createElement(React9.Fragment, null, /* @__PURE__ */ React9.createElement("b", null, stepTitle(s, catalog)), " ", /* @__PURE__ */ React9.createElement("code", null, id2));
    return /* @__PURE__ */ React9.createElement(
      "li",
      {
        key: id2,
        ref: linked ? selected : void 0,
        tabIndex: linked ? -1 : void 0,
        className: (now ? "current" : done.length ? "visited" : "") + (s.worker ? " worker" : s.wait ? " decision" : " check"),
        "aria-current": now ? "step" : void 0
      },
      /* @__PURE__ */ React9.createElement("div", { className: "gl-map-node" }, /* @__PURE__ */ React9.createElement("div", { className: "gl-map-id" }, /* @__PURE__ */ React9.createElement("span", null, heading), now && /* @__PURE__ */ React9.createElement(Tag, { tone: "good" }, "Current")), /* @__PURE__ */ React9.createElement("small", null, !i && "Start \xB7 ", s.worker ? s.step ? "Step \xB7 " + s.step : "Captured Worker instructions" : s.wait ? "Wait for a decision" : "Automatic check", s.stackable && " \xB7 Stacking allowed", s.requires_closed && " \xB7 Needs closed prerequisites"), (info || s.prompt || agent) && /* @__PURE__ */ React9.createElement("details", null, /* @__PURE__ */ React9.createElement("summary", null, info ? "Inputs and identity" : "Instructions"), info && /* @__PURE__ */ React9.createElement("p", null, info.inputs, " ", /* @__PURE__ */ React9.createElement("b", null, info.actor)), agent && /* @__PURE__ */ React9.createElement(React9.Fragment, null, /* @__PURE__ */ React9.createElement("p", null, /* @__PURE__ */ React9.createElement("b", null, agent.role), " \xB7 ", agent.harness, " \xB7 ", agent.model || "Harness default", " \xB7", " ", agent.effort), /* @__PURE__ */ React9.createElement("p", { className: "gl-map-copy" }, /* @__PURE__ */ React9.createElement("b", null, "Role prompt"), /* @__PURE__ */ React9.createElement("br", null), agent.prompt)), s.prompt && /* @__PURE__ */ React9.createElement("p", { className: "gl-map-copy" }, /* @__PURE__ */ React9.createElement("b", null, "Operation prompt"), /* @__PURE__ */ React9.createElement("br", null), s.prompt), s.choices && Object.entries(s.choices).map(([k, choice]) => /* @__PURE__ */ React9.createElement("p", { className: "gl-map-copy", key: k }, /* @__PURE__ */ React9.createElement("code", null, k), " \xB7 ", choice.prompt)))),
      /* @__PURE__ */ React9.createElement("div", { className: "gl-map-links" }, Object.entries(s.on).map(([signal, r]) => {
        const hint = conditions(s, signal, catalog);
        const loop = r.to && sequence.indexOf(r.to) <= i;
        const used = done.some((x) => x.result === signal);
        return /* @__PURE__ */ React9.createElement(
          "div",
          {
            key: signal,
            className: "gl-transition" + (r.pipeline ? " transfer" : "") + (used ? " taken" : "")
          },
          /* @__PURE__ */ React9.createElement("div", null, /* @__PURE__ */ React9.createElement("code", null, signal), /* @__PURE__ */ React9.createElement("span", { "aria-hidden": "true" }, loop ? "\u21A9" : "\u2192"), /* @__PURE__ */ React9.createElement("b", null, where(r, id2))),
          hint && /* @__PURE__ */ React9.createElement("small", null, hint)
        );
      }))
    );
  }));
}

// work.jsx
var activityNames = {
  "card.tracking": "Task converted to an umbrella",
  "plan.updated": "Plan updated",
  "plan.reconsider": "New assessment needed",
  "plan.evidence": "New planning evidence",
  "plan.verification": "Integrated result ready for review",
  "plan.cycle": "Circular subtask link rejected",
  "pipeline.captured": "Workflow captured",
  "pipeline.transition": "Pipeline advanced",
  "pipeline.invalid": "Invalid pipeline",
  "pipeline.stalled": "Card stalled",
  "pipeline.reselected": "Queued step changed",
  "pipeline.review_restored": "Workspace check failed",
  "host.wait": "Waiting for a quiet host",
  "host.resumed": "Resumed on a quiet host",
  "pipeline.loop": "Repeated route paused",
  "pipeline.preflight": "Evidence changed before a turn",
  "pipeline.renamed": "Pipeline renamed for future starts",
  "template.requested": "Requested template merge help",
  "template.proposed": "Repair Service proposal ready",
  "template.failed": "Template proposal failed",
  "verification.pending": "Reply saved for another GitHub check",
  "verification.resumed": "Rechecking the saved reply",
  "result.invalid": "Worker reply rejected",
  "plan.triggered": "Project planning requested",
  "report.review": "Report sent for discussion",
  "report.proposed": "Proposal ready for your decision",
  "card.edit": "Card edited",
  "card.dependencies": "Prerequisites updated",
  "card.take": "Operator took control",
  "card.release": "Card returned to workflow",
  "card.park": "Card parked",
  "card.unpark": "Card unparked",
  "card.restart": "Card restarted",
  "workspace.evidence": "Review evidence saved on disk",
  "workspace.saved": "Card scratch directory saved on restart",
  "card.delete": "Card deleted",
  "card.terminate": "Stop requested",
  "card.retry": "Retry requested",
  "card.route": "Card returned to a Worker",
  "card.repair": "Pipeline repaired",
  "card.accept": "Operator approval recorded",
  "merge.publishing": "Publishing approved revision",
  "merge.landed": "Merge verified",
  "merge.returned": "Merge returned for rework",
  "merge.deferred": "Merge deferred",
  "merge.paused": "Merge queue paused",
  "merge.resumed": "Merge queue resumed",
  "card.close": "Card closed",
  "card.question": "Question for the operator",
  "session.input": "Message queued",
  "session.discard": "Queued message discarded",
  "session.terminal": "Opening the Worker terminal",
  "session.detached": "Worker terminal disconnected",
  "admission.refused": "Launch refused",
  "schedule.skipped": "Scheduled run skipped",
  "sync.completed": "Backup synchronized",
  "sync.failed": "Backup sync failed",
  "profile.refreshed": "Profile reloaded",
  "project.label": "Issue labeled",
  "run.terminate": "Stop requested"
};
function eventName({ kind, card }) {
  if (kind === "workspace.cleaned" || kind === "workspace.cleanup_failed") {
    const directory = card ? "Card scratch directory" : "Scheduled job directory";
    return directory + (kind === "workspace.cleaned" ? " cleaned" : " cleanup failed");
  }
  return Object.hasOwn(activityNames, kind) ? activityNames[kind] : title(kind);
}
var eventReason = (event) => {
  const reason = event.details.reason;
  return reason && ["admission.refused", "schedule.skipped", "project.paused"].includes(event.kind) ? skipReason(reason) : reason;
};
function EventList({ events, cards = null, all = false }) {
  const { state, open, showLogs } = useApp();
  return events.length ? /* @__PURE__ */ React10.createElement("div", null, events.map((x) => {
    const row = (cards || state.cards).find((c) => c.id === x.card);
    return /* @__PURE__ */ React10.createElement("div", { key: x.seq, className: "gl-event" }, /* @__PURE__ */ React10.createElement("time", { dateTime: new Date(x.at * 1e3).toISOString() }, format(x.at, true)), /* @__PURE__ */ React10.createElement("span", { className: "gl-dot", style: { background: paint(x.details.worker || x.actor) } }), /* @__PURE__ */ React10.createElement("div", null, /* @__PURE__ */ React10.createElement("b", null, eventName(x)), " ", (x.details.worker || x.details.role) && /* @__PURE__ */ React10.createElement("span", null, " \xB7 ", label(x.details.worker || x.details.role)), /* @__PURE__ */ React10.createElement("p", null, label(x.actor), all || !x.project ? " \xB7 " + projectName(state, x.project) : "", x.details.job ? " \xB7 " + x.details.job : "", x.details.pipeline && " \xB7 " + x.details.pipeline + (x.details.step ? " / " + x.details.step : ""), x.kind === "result.invalid" && " \xB7 " + x.details.category + " \xB7 " + x.details.field + " \xB7 Attempt " + x.details.attempt, x.card && !row && /* @__PURE__ */ React10.createElement(React10.Fragment, null, " \xB7 Previous card ", /* @__PURE__ */ React10.createElement(CardRef, { name: x.card_name })), x.details.reason ? " \xB7 " + eventReason(x) : "", x.details.result ? " \xB7 " + x.details.result : "", x.kind === "pipeline.loop" && " \xB7 Limit " + x.details.limit + " \xB7 " + x.details.path.map((s) => s.at + " (" + s.choice + ")").join(" \u2192 "), x.kind === "pipeline.transition" && " \u2192 " + (x.details.target || x.details.destination + " / " + x.details.state), x.details.revision ? " \xB7 " + id(x.details.revision) : "", x.kind === "workspace.saved" || x.kind === "workspace.evidence" ? row && " \xB7 See card details for the recovery location." : x.details.message && " \xB7 " + x.details.message, x.kind === "plan.updated" && x.details.url && /* @__PURE__ */ React10.createElement(React10.Fragment, null, " ", "\xB7 Priority ", x.details.priority, " \xB7 ", /* @__PURE__ */ React10.createElement(Link, { url: x.details.url }, "Read plan")), x.kind === "card.tracking" && x.details.report && /* @__PURE__ */ React10.createElement(React10.Fragment, null, " ", "\xB7 ", /* @__PURE__ */ React10.createElement(Link, { url: x.details.report }, "Earlier report")))), row && /* @__PURE__ */ React10.createElement("button", { className: "gl-text-btn gl-truncate", onClick: () => open("card", { card: row.id }) }, cardLabel(row)), x.run && /* @__PURE__ */ React10.createElement(
      Button,
      {
        tone: "ghost",
        title: "View session output",
        "aria-label": "View log for " + (x.details.worker || row?.title || eventName(x)),
        onClick: () => open("session", { run: x.run, project: x.project, card: row?.id })
      },
      "Log"
    ), !x.run && x.log_id && /* @__PURE__ */ React10.createElement(
      "button",
      {
        type: "button",
        className: "gl-btn ghost",
        "aria-label": "View diagnostic log for " + eventName(x),
        onClick: () => showLogs({ filter: x.log_action, entry: x.log_id })
      },
      "Log"
    ));
  })) : /* @__PURE__ */ React10.createElement(Empty, null, "No events in this view.");
}
function Events({ scope, search: [filter, set], windowSize: [limit, more] }) {
  const { state, go } = useApp();
  const events = useQuery("activity", { project: scope, limit }, 8e3);
  const cards = new Map(state.allCards.map((c) => [c.id, c.title]));
  const rows = events?.filter(
    (e) => matchesSearch(
      filter,
      projectName(state, e.project),
      eventName(e),
      eventReason(e),
      label(e.actor),
      label(e.details.worker),
      cards.get(e.card),
      JSON.stringify(e)
    )
  );
  return /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement("div", { className: "gl-row gl-history-tools" }, /* @__PURE__ */ React10.createElement(
    SearchFilter,
    {
      label: "Filter activity",
      placeholder: "Card, agent, event or reason",
      summary: events && rows.length + " of " + events.length + " loaded events",
      value: filter,
      change: set
    }
  ), /* @__PURE__ */ React10.createElement(LogLink, null), scope && /* @__PURE__ */ React10.createElement(Button, { onClick: () => go("Workflow", "Schedules", scope) }, "Check schedules"), /* @__PURE__ */ React10.createElement("div", { className: "gl-row gl-toolbar-links" }, /* @__PURE__ */ React10.createElement(Doc, { topic: "stats" }, "Event guide"))), /* @__PURE__ */ React10.createElement(Panel, null, !events ? /* @__PURE__ */ React10.createElement(Empty, null, /* @__PURE__ */ React10.createElement("span", { role: "status" }, "Loading activity\u2026")) : !rows.length && filter ? /* @__PURE__ */ React10.createElement(Empty, null, "Nothing matches this filter.", " ", events.length >= limit && limit < 500 ? "Clear it or load earlier events." : "Clear it or try a different term.") : /* @__PURE__ */ React10.createElement(EventList, { events: rows, cards: state.allCards, all: !scope })), /* @__PURE__ */ React10.createElement("div", { className: "gl-stack gl-list-pages" }, events?.length >= limit && limit < 500 && /* @__PURE__ */ React10.createElement(Button, { onClick: () => more(Math.min(500, limit + 80)) }, "Show earlier events")), /* @__PURE__ */ React10.createElement("p", null, "Events for ", scope ? projectName(state, scope) : "all projects", " and this installation appear newest first in local time.", " ", "Open a card by its title. Choose Log on a run to read its session. A skipped job waits for the next scheduled time. See Stats \u2192 Runs and skips for the reason. Run now in Workflow \u2192 Schedules requests a new turn."));
}
function WorkerCommand({ session }) {
  const field = useRef7();
  const [notice, setNotice] = useState8("");
  const name = label(session.worker);
  async function copyCommand() {
    try {
      await navigator.clipboard.writeText(session.command);
      setNotice("Copied. Paste into your terminal on the Hermes host.");
    } catch {
      field.current?.focus();
      if (field.current) window.getSelection()?.selectAllChildren(field.current);
      setNotice("Command selected. Press Ctrl+C or \u2318C to copy.");
    }
  }
  return /* @__PURE__ */ React10.createElement("div", null, /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement("b", { className: "gl-worker" }, /* @__PURE__ */ React10.createElement("i", { style: { background: paint(session.worker) } }), name, " \xB7 ", harnessNames[session.harness]), /* @__PURE__ */ React10.createElement(
    "code",
    {
      ref: field,
      tabIndex: 0,
      "aria-label": harnessNames[session.harness] + " command for " + name,
      onFocus: (e) => window.getSelection()?.selectAllChildren(e.currentTarget)
    },
    session.command
  ), /* @__PURE__ */ React10.createElement(Button, { tone: "small", "aria-label": "Copy command for " + name, onClick: copyCommand }, "Copy command")), /* @__PURE__ */ React10.createElement("small", { role: "status" }, notice));
}
function WorkerTerminal({ detail: detail2, selected }) {
  if (detail2.terminal)
    return /* @__PURE__ */ React10.createElement("div", { className: "gl-terminal", role: "status" }, /* @__PURE__ */ React10.createElement("h4", null, label(detail2.terminal), " \xB7 Terminal in control"), /* @__PURE__ */ React10.createElement("p", null, detail2.card.run ? "Waiting for the current turn to finish." : "Continue the conversation in the terminal.", " ", "Exit the terminal session before using WebApp chat or returning this card to the workflow."));
  const sessions = (selected ? [selected] : detail2.sessions).filter((s) => s.command);
  if (!sessions.length) return null;
  return /* @__PURE__ */ React10.createElement("div", { className: "gl-terminal" }, /* @__PURE__ */ React10.createElement("h4", null, "Connect in a terminal"), detail2.queued.length ? /* @__PURE__ */ React10.createElement("p", null, "Wait for queued messages or discard them before opening a terminal session.") : /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement("p", null, "Run the command in a terminal on the ", /* @__PURE__ */ React10.createElement(Doc, { topic: "gateway" }, "computer running Hermes"), ". It holds this card, waits for its current turn to finish and opens the same conversation and local checkouts. The CLI can change files and use the Worker\u2019s GitHub App."), sessions.map((s) => /* @__PURE__ */ React10.createElement(WorkerCommand, { key: s.id, session: s })), /* @__PURE__ */ React10.createElement("p", null, "After exiting the CLI, choose ", /* @__PURE__ */ React10.createElement("b", null, "Return to workflow"), " to resume automation.", " ", /* @__PURE__ */ React10.createElement(Doc, { topic: "conversation" }, "Session guide"))));
}
function Runs({ runs, row }) {
  const { state, open, go } = useApp();
  return runs.map((r) => {
    const card = row || state.cards.find((c) => c.id === r.card);
    const status = card?.run === r.id && card.run_state === "verifying" ? tagLabel("verifying") : r.result || r.state;
    return /* @__PURE__ */ React10.createElement("div", { className: "gl-line", key: r.id }, /* @__PURE__ */ React10.createElement("div", { className: "gl-worker" }, /* @__PURE__ */ React10.createElement("i", { style: { background: paint(r.worker) } }), label(r.worker)), /* @__PURE__ */ React10.createElement("div", { className: "gl-grow gl-truncate" }, r.config?.topic ? /* @__PURE__ */ React10.createElement("button", { className: "gl-text-btn", onClick: () => go("Forum", { topic: r.config.topic }) }, "Forum topic \xB7 ", id(r.config.topic)) : cardLabel(card) || r.job || r.card_name, /* @__PURE__ */ React10.createElement("p", null, format(r.start), " \xB7 ", runDuration(r, state.now), " \xB7", " ", r.awaiting_collection ? "Reply received \xB7 awaiting scheduler" : status)), /* @__PURE__ */ React10.createElement(
      Button,
      {
        tone: "small",
        "aria-label": "View session \xB7 " + label(r.worker) + " \xB7 " + format(r.start, true) + " \xB7 View log",
        onClick: () => open("session", { run: r.id, card: card?.id, info: r })
      },
      "View log"
    ));
  });
}
function Intake() {
  const { state, project, go, live } = useApp();
  const p = project.config;
  const scans = state.schedules.filter(
    (s) => s.project === project.id && p.schedules[s.job]?.agent === "GitHubManager"
  );
  const scanning = state.active.find((r) => r.project === project.id && r.worker === "GitHubManager");
  return /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("h3", null, state.cards.length ? "GitHub intake" : "Bring in your first issue"), /* @__PURE__ */ React10.createElement("p", null, "On GitHub, open an issue as ", /* @__PURE__ */ React10.createElement("b", null, "@", p.operator), " and add the ", /* @__PURE__ */ React10.createElement("b", null, p.label), " label. The GitHub Manager creates a ", /* @__PURE__ */ React10.createElement(Doc, { topic: "cards" }, "card"), " on its next scan. Removing the label later leaves the card in place. ", /* @__PURE__ */ React10.createElement(Doc, { topic: "first" }, "Follow your first issue")), /* @__PURE__ */ React10.createElement("p", null, "For a larger goal, add ", /* @__PURE__ */ React10.createElement("b", null, "umbrella"), " along with ", /* @__PURE__ */ React10.createElement("b", null, p.label), ". The Architect creates and orders the work. ", /* @__PURE__ */ React10.createElement(Doc, { topic: "planning" }, "Follow a project plan")), /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, p.resources.map((r) => /* @__PURE__ */ React10.createElement(IssueList, { key: r.name, repository: r.name, intake: p.label }))), !scans.length && /* @__PURE__ */ React10.createElement(IntakeOff, null), /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement("small", null, scanning ? "GitHub Manager is scanning now." : !scans.length ? null : project.paused ? "Scans begin after you start this project." : !live ? "Automatic scans require an active scheduler." : scans[0].due <= state.now ? "Scan due \xB7 waiting for the gateway." : "Next scan \xB7 " + format(scans[0].due, true) + " local time"), scanning && /* @__PURE__ */ React10.createElement(RunLink, { run: scanning.id }, "View scan log"), /* @__PURE__ */ React10.createElement("button", { className: "gl-text-btn", onClick: () => go("Workflow", "Schedules") }, "View schedules")));
}
function ProjectStatus() {
  const { state, project, go, live } = useApp();
  const gm = state.profiles.find((x) => x.project === project.id && x.role === "GitHubManager" && x.managed);
  const scheduled = hasIntake(project.config);
  const message = state.hermes_paused ? "Hermes is paused for the entire installation." : project.paused ? "No new work starts while this project is paused. Review the team and schedules, then start automation when ready." : !state.cron.enabled ? "The shared scheduler is off. Enable it to check GitHub and dispatch work for unpaused projects." : !live ? "Waiting for the Hermes gateway. Check that the gateway and the Gal\xE8re cron job are running." : !gm ? "The GitHub Manager profile is missing. Prepare it in Team to scan for issues." : "";
  const first2 = !state.cards.length;
  if (!message && !first2 && scheduled) return null;
  return /* @__PURE__ */ React10.createElement("div", { className: "gl-panel" }, message && /* @__PURE__ */ React10.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React10.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React10.createElement("p", null, message)), state.hermes_paused || !project.paused && !live ? /* @__PURE__ */ React10.createElement(Button, { onClick: () => go("Settings", "System") }, "View system settings") : /* @__PURE__ */ React10.createElement(Button, { onClick: () => go("Workflow", "Team") }, "Review team")), !first2 && !scheduled && /* @__PURE__ */ React10.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React10.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React10.createElement(IntakeOff, null)), /* @__PURE__ */ React10.createElement(Button, { onClick: () => go("Workflow", "Schedules") }, "View schedules")), first2 && /* @__PURE__ */ React10.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React10.createElement(Intake, null)));
}
function SubtaskIntake({ row, summary = false }) {
  const { project } = useApp();
  const statuses = Object.values(row.subtasks || {});
  const unselected = statuses.filter((s) => s === "not selected").length;
  const failures = statuses.filter((s) => s === "lookup failed").length;
  const pending = statuses.includes("awaiting intake");
  if (row.closed || !(unselected || failures || pending)) return null;
  if (summary)
    return /* @__PURE__ */ React10.createElement(React10.Fragment, null, unselected > 0 && /* @__PURE__ */ React10.createElement("span", null, " \xB7 ", unselected, " missing the intake label"), failures > 0 && /* @__PURE__ */ React10.createElement("span", null, " \xB7 ", failures, " could not be checked"));
  return /* @__PURE__ */ React10.createElement(React10.Fragment, null, unselected > 0 && /* @__PURE__ */ React10.createElement("p", null, /* @__PURE__ */ React10.createElement("strong", null, "Not selected"), " means the issue is part of the plan and has no card. To start work here, open the issue and add ", /* @__PURE__ */ React10.createElement("code", null, project.config.label), ". Skip the label if you\u2019ll handle it elsewhere. The goal waits until this task is resolved.", " ", /* @__PURE__ */ React10.createElement(Doc, { topic: "intake" }, "How to select issues")), pending && /* @__PURE__ */ React10.createElement("p", null, /* @__PURE__ */ React10.createElement("strong", null, "Awaiting intake"), " means the issue has no card yet. Check its labels and any required authorization.", " ", hasIntake(project.config) ? "The GitHub Manager checks eligibility on each scan." : "Automatic GitHub checks are off.", " ", /* @__PURE__ */ React10.createElement(Doc, { topic: "scheduler" }, "Check the schedule")), failures > 0 && /* @__PURE__ */ React10.createElement("p", null, /* @__PURE__ */ React10.createElement("strong", null, "Lookup failed"), " means GitHub could not confirm the issue\u2019s status. Check the link and repository access. This goal waits until the status is known.", " ", /* @__PURE__ */ React10.createElement(Doc, { topic: "repositories" }, "Check repository access")));
}
function Objectives() {
  const { state, project, go, open } = useApp();
  const objectives = state.cards.filter((r) => currentCard(r) && isGoal(r)).sort(priorityOrder);
  if (!objectives.length) return null;
  const ranked = objectives.filter((r) => !r.hold && r.plan?.priority);
  const tied = ranked.some(
    (r, index) => ranked.slice(0, index).some((o) => o.plan.priority === r.plan.priority)
  );
  const scheduled = Object.entries(project.config.schedules).filter(([, j]) => j.assignment === "plan");
  const latest = state.occurrences.find(
    (r) => r.project === project.id && r.run && scheduled.some(([n]) => r.job === n)
  );
  return /* @__PURE__ */ React10.createElement(
    Panel,
    {
      name: "Project direction",
      sub: /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(Doc, { topic: "planning" }, "Umbrella issues"), " in priority order. Open a plan to see its required tasks."),
      action: /* @__PURE__ */ React10.createElement(Button, { tone: "small", onClick: () => go("Workflow", "Schedules") }, "Planning schedule")
    },
    tied && /* @__PURE__ */ React10.createElement("p", { className: "gl-line" }, "Some goals share a priority. Review their order or run the project planning schedule."),
    objectives.map((r) => /* @__PURE__ */ React10.createElement("div", { className: "gl-line", key: r.id }, /* @__PURE__ */ React10.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React10.createElement("button", { type: "button", className: "gl-name", onClick: () => open("card", { card: r.id }) }, r.title), " ", /* @__PURE__ */ React10.createElement(CardRef, { name: r.name }), /* @__PURE__ */ React10.createElement("p", null, r.plan?.url ? /* @__PURE__ */ React10.createElement(React10.Fragment, null, "Priority ", r.effective, " \xB7 ", r.unfinished.length, " of ", r.plan.children.length, " open", /* @__PURE__ */ React10.createElement(SubtaskIntake, { row: r, summary: true }), " \xB7 ", /* @__PURE__ */ React10.createElement(Link, { url: r.plan.url }, "Read plan")) : "Awaiting the first assessment"), r.reason && /* @__PURE__ */ React10.createElement("small", null, r.reason)), /* @__PURE__ */ React10.createElement("small", null, cardSummary(r, state.catalog)))),
    /* @__PURE__ */ React10.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React10.createElement("span", { className: "gl-grow" }, scheduled.some(([, j]) => j.enabled) ? "Project planning is scheduled. Each umbrella moves to assessment when its last subtask finishes." : "Project-wide planning is off. Each umbrella still progresses through its own pipeline."), latest && /* @__PURE__ */ React10.createElement(RunLink, { run: latest.run }, "Latest planning log"))
  );
}
function Overview() {
  const { state, project, open, go } = useApp();
  const timeline = useRef7();
  const onDecisionFocus = useFocusFallback(timeline);
  const cards = state.cards;
  const forum = state.project_forum;
  const showForum = (topic) => go("Forum", {
    topic,
    filters: { mine: true, project: project.id, status: forum.closed_unread ? "all" : "open" }
  });
  const p = project.config;
  const active = state.active.filter((r) => !r.project || r.project === project.id);
  const background = (state.background || []).filter((x) => !x.project || x.project === project.id);
  return /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(Heading, { name: p.name, note: /* @__PURE__ */ React10.createElement(Resources, { items: p.resources }) }, /* @__PURE__ */ React10.createElement(Automation, { project }), /* @__PURE__ */ React10.createElement(Button, { icon: "plus", onClick: () => open("edit") }, "New card")), /* @__PURE__ */ React10.createElement(ProjectStatus, null), /* @__PURE__ */ React10.createElement("div", { className: "gl-metrics" }, metrics.map((metric) => /* @__PURE__ */ React10.createElement(Metric, { key: metric.label, metric, project, cards }))), forum.rows.length > 0 && /* @__PURE__ */ React10.createElement(
    Panel,
    {
      name: "Your Forum topics",
      sub: "Open or unread in this project",
      action: /* @__PURE__ */ React10.createElement(Button, { tone: "small", onClick: () => showForum() }, "View in Forum \xB7 ", forum.open + forum.closed_unread)
    },
    /* @__PURE__ */ React10.createElement(Topics, { rows: forum.rows, compact: true, choose: showForum })
  ), /* @__PURE__ */ React10.createElement(Objectives, null), /* @__PURE__ */ React10.createElement("div", { className: "gl-two" }, /* @__PURE__ */ React10.createElement(Decisions, { scoped: true, onFocus: onDecisionFocus }), /* @__PURE__ */ React10.createElement(
    Panel,
    {
      name: "In progress",
      action: /* @__PURE__ */ React10.createElement(
        "button",
        {
          ref: timeline,
          className: "gl-text-btn",
          onClick: () => go("Stats", { project: project.id })
        },
        "Timeline \u2192"
      )
    },
    /* @__PURE__ */ React10.createElement(Runs, { runs: active }),
    background.map((op) => /* @__PURE__ */ React10.createElement("div", { className: "gl-line", key: op.id }, /* @__PURE__ */ React10.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React10.createElement("strong", null, operationName(op.action, op.role)), /* @__PURE__ */ React10.createElement("p", null, op.steps.at(-1)?.name, " \xB7 ", age(state.now - op.start))), /* @__PURE__ */ React10.createElement(LogLink, { action: op.action, trace: op.trace }))),
    !active.length && !background.length && /* @__PURE__ */ React10.createElement(Empty, null, project.paused ? "Project paused. No active runs." : "No active runs.")
  )), /* @__PURE__ */ React10.createElement(
    Panel,
    {
      name: "Latest activity",
      action: /* @__PURE__ */ React10.createElement("button", { className: "gl-text-btn", onClick: () => go("Stats", { project: project.id, tab: "Event journal" }) }, "View all \u2192")
    },
    /* @__PURE__ */ React10.createElement(EventList, { events: state.events.slice(0, 6) })
  ));
}
function CardStep({ row, outcome = false, onStep }) {
  const { state, project, open } = useApp();
  if (outcome && !row.last_outcome) return "\u2014";
  const pipeline = outcome ? row.last_outcome_pipeline : row.active_pipeline;
  const step = outcome ? row.last_outcome_step : row.node;
  const route = [pipeline, step].filter(Boolean).join(" / ");
  const node = row.step_links ? row.step_links[outcome ? "outcome" : "current"] : routeStep(row, project.config, pipeline, step);
  const assignment = outcome ? node : row.destination;
  const label2 = outcome ? node && stepTitle(node, state.catalog) : destinationTitle(row, state.catalog);
  const badge = outcome ? row.last_outcome : row.stop;
  function visit(event) {
    event.stopPropagation();
    const target = { pipeline, step, generation: row.generation };
    if (onStep) onStep(target);
    else open("card", { card: row.id, target });
  }
  return /* @__PURE__ */ React10.createElement("div", { className: "gl-current-step" }, label2 && /* @__PURE__ */ React10.createElement("span", null, /* @__PURE__ */ React10.createElement("i", { className: "gl-dot", style: { background: paint(assignment?.worker) } }), label2), route && /* @__PURE__ */ React10.createElement("small", null, node ? /* @__PURE__ */ React10.createElement(
    "button",
    {
      type: "button",
      className: "gl-text-btn",
      title: "Open route / step \xB7 " + route,
      onClick: visit
    },
    route
  ) : route), badge && /* @__PURE__ */ React10.createElement("div", null, /* @__PURE__ */ React10.createElement(Tag, { value: badge }, outcome ? badge : null)));
}
function Captured({ row, events, target }) {
  const { project, go } = useApp();
  const snapshot = row.snapshot;
  if (!snapshot) {
    if (row.closed) return null;
    const active = row.active_pipeline || row.pipeline;
    const source = row.last_outcome_pipeline;
    const previews = [active];
    if (source && source !== active && routeStep(row, project.config, source, row.last_outcome_step))
      previews.push(source);
    return /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("p", null, /* @__PURE__ */ React10.createElement("b", null, "Waiting to start"), " \xB7 Gal\xE8re will capture the latest saved ", /* @__PURE__ */ React10.createElement(Doc, { topic: "snapshot" }, "workflow"), " ", "when this card starts.", row.selection?.manual ? " This card uses the selected pipeline." : isGoal(row) ? " This card follows the umbrella pipeline." : " This card follows the project default."), previews.map((name) => /* @__PURE__ */ React10.createElement("details", { className: "gl-graph-details", key: name }, /* @__PURE__ */ React10.createElement("summary", null, name, " \xB7 Preview"), /* @__PURE__ */ React10.createElement(
      Diagram,
      {
        name,
        pipe: project.config.pipelines[name],
        steps: project.config.steps,
        workers: project.config.workers,
        active: name === active ? row.node : void 0,
        target
      }
    ))));
  }
  const path = events.filter((e) => e.kind === "pipeline.transition" && e.details.generation === row.generation).map((e) => e.details);
  const current = snapshot.active;
  const origin = snapshot.origin;
  const configured = current === origin ? row.pipeline : current;
  const visible = [current, ...Object.keys(snapshot.pipelines).filter((name) => name !== current)];
  return /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("p", null, origin !== current && /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement("b", null, origin, " \u2192 ", current), " ", "\xB7", " "), " ", "Execution ", row.generation, " \xB7 ", /* @__PURE__ */ React10.createElement(Doc, { topic: "snapshot" }, "Captured pipeline"), " ", id(snapshot.revision), " ", snapshot.loop_limit && " \xB7 Pause after " + snapshot.loop_limit + " visits to a Worker step", Object.hasOwn(project.config.pipelines, configured) && /* @__PURE__ */ React10.createElement(Button, { tone: "small ghost", onClick: () => go("Workflow", { pipeline: configured }) }, "Open project pipeline \xB7 ", configured)), snapshot.workers && /* @__PURE__ */ React10.createElement(CapturedInstructions, { row, snapshot }), snapshot.instructions && /* @__PURE__ */ React10.createElement("details", { className: "gl-graph-details" }, /* @__PURE__ */ React10.createElement("summary", null, "Project instructions"), /* @__PURE__ */ React10.createElement("p", { className: "gl-map-copy" }, snapshot.instructions)), visible.map((name) => /* @__PURE__ */ React10.createElement("details", { className: "gl-graph-details", key: name }, /* @__PURE__ */ React10.createElement("summary", null, name, " \xB7", " ", name === current ? row.closed ? "Completed route" : "Current route" : name === origin ? "Original route" : "Available transfer"), /* @__PURE__ */ React10.createElement(
    Diagram,
    {
      name,
      pipe: snapshot.pipelines[name],
      steps: snapshot.steps,
      workers: snapshot.workers,
      active: name === current && !row.closed ? row.node : void 0,
      target,
      past: path.filter((e) => e.pipeline === name)
    }
  ))));
}
function CapturedInstructions({ row, snapshot }) {
  const { go } = useApp();
  const [visible, show] = useState8(false);
  const open = (group, key) => {
    if (group === "Project settings") go("Project", "General");
    else if (group === "installation") go("Settings", { instruction: key });
    else go("Workflow", { instructionSource: { group, key } });
  };
  return /* @__PURE__ */ React10.createElement("details", { className: "gl-graph-details", onToggle: (event) => show(event.currentTarget.open) }, /* @__PURE__ */ React10.createElement("summary", null, "Review captured instructions"), visible && /* @__PURE__ */ React10.createElement(InstructionPreview, { captured: snapshot, card: { id: row.id, local: !row.source }, open }));
}
var cardColumns = {
  destination: "Current step",
  run: "Run",
  outcome: "Last outcome",
  hold: "Hold",
  unmet: "Unmet prerequisites"
};
function columnTitle(key) {
  return key === "destination" || key === "outcome" ? /* @__PURE__ */ React10.createElement(React10.Fragment, null, cardColumns[key], " ", /* @__PURE__ */ React10.createElement("span", { className: "gl-route-label" }, "Route / step")) : cardColumns[key];
}
var columnKeys = Object.keys(cardColumns);
var defaultView = { hidden: [], filters: defaultFilters };
function CardChoices({ options, selected, change }) {
  return /* @__PURE__ */ React10.createElement("div", { className: "gl-list-options" }, options.map(([key, name]) => /* @__PURE__ */ React10.createElement(
    Check,
    {
      key,
      checked: selected.includes(key),
      onChange: (on) => change(on ? [...selected, key] : selected.filter((k) => k !== key))
    },
    name
  )));
}
function TreeLines({ depth, guides }) {
  if (!depth) return null;
  return /* @__PURE__ */ React10.createElement("span", { "aria-hidden": "true", className: "gl-tree-lines" }, guides.map((level) => /* @__PURE__ */ React10.createElement("span", { key: level, style: { "--level": level } })), /* @__PURE__ */ React10.createElement("span", { className: guides.at(-1) === depth ? "gl-tree-join" : "gl-tree-elbow" }));
}
function relationshipDescription(row, umbrellas, needs) {
  const count2 = row.plan?.children?.length;
  const names3 = (refs) => refs.map((ref2) => cardLabel(ref2.row)).join(", ");
  return [
    count2 && "Umbrella with " + count2 + (count2 === 1 ? " plan item" : " plan items"),
    umbrellas.length && "In the plan for " + names3(umbrellas),
    needs.length && "Depends on " + names3(needs)
  ].filter(Boolean).join(". ") || void 0;
}
function CardReferences({
  row,
  depth,
  guides,
  umbrellas,
  sharedItems,
  filteredItems,
  needs,
  shared,
  filtered,
  hasChildren,
  span
}) {
  const { open } = useApp();
  const level = depth + 1;
  const lines = [
    { relation: "Umbrellas", link: "Umbrella for", refs: umbrellas.filter((ref2) => ref2.hidden), plan: true },
    { relation: "Also includes", link: "Plan item of", refs: sharedItems, visible: true },
    { relation: "Plan items", link: "Plan item of", refs: filteredItems, plan: true },
    { relation: "Prerequisites", link: "Prerequisite for", refs: needs.filter((ref2) => ref2.hidden) },
    { relation: "Also needed by", link: "Depends on", refs: shared, visible: true },
    { relation: "Dependents", link: "Depends on", refs: filtered }
  ].filter(({ refs }) => refs.length);
  function links(refs, description2) {
    return refs.map(({ row: row2 }, i) => /* @__PURE__ */ React10.createElement(React10.Fragment, { key: row2.id }, i > 0 && ", ", /* @__PURE__ */ React10.createElement(
      "button",
      {
        className: "gl-text-btn",
        title: row2.title,
        "aria-label": "Open " + row2.name + " \xB7 " + row2.title,
        "aria-description": description2,
        onClick: () => open("card", { card: row2.id })
      },
      row2.name
    )));
  }
  function filteredLinks(refs, description2) {
    const active = refs.filter(({ row: row2 }) => !row2.closed);
    const closed2 = refs.filter(({ row: row2 }) => row2.closed);
    return /* @__PURE__ */ React10.createElement(React10.Fragment, null, "Filtered ", active.length > 0 && /* @__PURE__ */ React10.createElement(React10.Fragment, null, "open ", links(active, description2 + " \xB7 Filtered open")), active.length > 0 && closed2.length > 0 && ", ", closed2.length > 0 && /* @__PURE__ */ React10.createElement(React10.Fragment, null, "closed ", links(closed2, description2 + " \xB7 Filtered closed")));
  }
  return lines.map(({ relation, link, refs, visible, plan }, i) => {
    const description2 = link + " " + row.name;
    const more = i < lines.length - 1 || hasChildren;
    return /* @__PURE__ */ React10.createElement(
      "tr",
      {
        key: relation,
        className: "gl-card-references",
        style: { "--depth": level },
        title: relation,
        "aria-description": relation
      },
      /* @__PURE__ */ React10.createElement("td", { colSpan: span }, /* @__PURE__ */ React10.createElement(TreeLines, { depth: level, guides: more ? [...guides, level] : guides }), /* @__PURE__ */ React10.createElement("p", null, plan && /* @__PURE__ */ React10.createElement(React10.Fragment, null, relation, " \xB7 "), visible ? /* @__PURE__ */ React10.createElement(React10.Fragment, null, relation, " ", links(refs, description2)) : filteredLinks(refs, description2)))
    );
  });
}
function FactFilters({ filters, change, cards }) {
  const { state, projectScope } = useApp();
  const boards = Object.values(state.boards);
  const names3 = (key) => boards.flatMap((b) => b[key]);
  function choices2(key, names4 = [], describe2 = (v) => v) {
    const values = /* @__PURE__ */ new Set([...names4, ...cards.map(byFact[key]), filters[key]]);
    return [...values].filter((v) => v && v !== "-").sort().map((v) => [v, describe2(v)]);
  }
  const check = (v) => state.catalog.checks[v]?.title || v;
  const pipelines = state.projects.flatMap((p) => p.pipelines);
  const prerequisites = prerequisiteOptions(cards, { ...filters, project: projectScope });
  if (filters.prerequisite && !prerequisites.has(filters.prerequisite))
    prerequisites.set(filters.prerequisite, null);
  return /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(
    CardChoices,
    {
      options: [["open", "Open"], ["closed", "Closed"]],
      selected: filters.scope,
      change: (scope) => change({ ...filters, scope })
    }
  ), /* @__PURE__ */ React10.createElement("div", { className: "gl-list-options gl-card-filters" }, /* @__PURE__ */ React10.createElement(FilterFields, { values: filters, change, fields: [
    { key: "pipeline", label: "Pipeline", options: [
      ["", "All pipelines"],
      ...choices2("pipeline", pipelines)
    ] },
    { key: "step", label: "Step", options: [
      ["", "All steps"],
      ...choices2("step", names3("steps"))
    ] },
    { key: "worker", label: "Assigned Worker", options: [
      ["", "All assignments"],
      ["-", "No Worker"],
      ...choices2("worker", names3("workers"))
    ] },
    { key: "decision", label: "Pending decision", options: [
      ["", "All decisions"],
      ["-", "No decision"],
      ...choices2("decision", Object.keys(state.catalog.waits), check)
    ] },
    { key: "check", label: "Automatic check", options: [
      ["", "All checks"],
      ["-", "No check"],
      ...choices2("check", Object.keys(state.catalog.operations), check)
    ] },
    { key: "outcome", label: "Last outcome", options: [
      ["", "All outcomes"],
      ["-", "No outcome"],
      ...choices2("outcome", [...names3("outcomes"), "failed", "cancelled"])
    ] },
    { key: "run", label: "Run state", options: [
      ["", "All run states"],
      ["-", "No active run"],
      ...choices2("run", ["reserved", "running", "verifying"], tagLabel)
    ] },
    { key: "runner", label: "Worker on run", options: [
      ["", "All Workers"],
      ...choices2("runner", names3("workers"))
    ] },
    { key: "hold", label: "Hold", options: [
      ["", "All holds"],
      ["unparked", "Except parked"],
      ["-", "No hold"],
      ["controlled", "Operator control"],
      ["parked", "Parked"]
    ] },
    { key: "stop", label: "Step interruption", options: [
      ["", "All steps"],
      ["-", "None"],
      ...choices2("stop", ["blocked", "quiet_host", "invalid", "stalled"], tagLabel)
    ] },
    { key: "unmet", label: "Unmet prerequisites", options: [
      ["", "All cards"],
      ["some", "One or more"],
      ["none", "None"]
    ] },
    { key: "prerequisite", label: "Waiting for", options: [
      ["", "Any prerequisite"],
      ...Array.from(prerequisites, ([key, p]) => [key, p ? cardLabel(p) : "No longer waiting"])
    ] }
  ] })));
}
function Cards() {
  const { state, open, projectScope, destination, ctx, cardQuery, setCardQuery } = useApp();
  const cards = state.allCards;
  const disk = useQuery("workspace_usage", { project: "" }, 6e4);
  const [boardQuery, setBoardQuery] = useState8("");
  const toolbarSearch = useRef7();
  const filterButton = useRef7();
  const filterSearch = useRef7();
  const storageKey = "cardFacts.all";
  const [view, setView] = useState8(() => {
    const saved = ctx.storage.get(storageKey, defaultView);
    const { project, ...filters2 } = saved.filters;
    return { ...saved, filters: filters2 };
  });
  const [shortcut, choose] = useState8(destination);
  const query = shortcut ? shortcut.query || "" : cardQuery;
  function search(value) {
    if (shortcut) choose({ ...shortcut, query: value });
    else setCardQuery(value);
  }
  const visibleShortcuts = shortcuts.filter((m) => metrics.includes(m) || m.shortcut === "Decisions" || m.shortcut === destination?.key);
  const { rows, filters, active, searching } = cardBoard(cards, view.filters, {
    project: projectScope,
    shortcut,
    query,
    boardQuery
  });
  const onListFocus = useFocusFallback(searching ? toolbarSearch : filterButton);
  const columns = columnKeys.filter((key) => !view.hidden.includes(key));
  function applyToolbarSearch(value, target = toolbarSearch) {
    target.current.focus();
    setBoardQuery(value);
  }
  function update(patch) {
    const next = { ...view, ...patch };
    setView(next);
    ctx.storage.set(storageKey, next);
  }
  function selectFacts(filters2, text = query) {
    setCardQuery(text);
    choose(null);
    update({ filters: filters2 });
  }
  const newCard = () => {
    const project = state.projects.length === 1 ? state.project.id : projectScope;
    if (project && state.boards[project]) open("edit", { project });
    else open("chooseProject");
  };
  const tree = !!view.tree;
  const span = columns.length + 3;
  const entries2 = tree ? cardTree(cards, rows) : rows.map((row) => ({ row }));
  const levels2 = tree ? entries2.reduce((max, entry) => Math.max(max, entry.depth + 1), 1) : 1;
  return /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(
    Heading,
    {
      name: "Cards",
      note: /* @__PURE__ */ React10.createElement(React10.Fragment, null, "Open a card to check its ", /* @__PURE__ */ React10.createElement(Doc, { topic: "status" }, "workflow"), " or", " ", /* @__PURE__ */ React10.createElement(Doc, { topic: "conversation" }, "talk to a Worker"), ".", " ", tree ? "Branches show plan items under umbrellas and dependents under prerequisites." : "Higher priorities run first.")
    },
    /* @__PURE__ */ React10.createElement("div", { className: "gl-switch", role: "group", "aria-label": "Cards view" }, /* @__PURE__ */ React10.createElement("button", { autoFocus: !!destination && !tree, "aria-pressed": !tree, onClick: () => update({ tree: false }) }, "List"), /* @__PURE__ */ React10.createElement("button", { autoFocus: !!destination && tree, "aria-pressed": tree, onClick: () => update({ tree: true }) }, "Tree")),
    /* @__PURE__ */ React10.createElement(
      "input",
      {
        type: "search",
        ref: toolbarSearch,
        size: 17,
        "aria-label": "Search all cards",
        placeholder: "Search all cards",
        title: "Search this board by name, issue number, title, ID or link, ignoring filters",
        value: boardQuery,
        onChange: (event) => setBoardQuery(event.target.value)
      }
    ),
    /* @__PURE__ */ React10.createElement(
      ListDialog,
      {
        buttonRef: filterButton,
        active,
        summary: /* @__PURE__ */ React10.createElement(React10.Fragment, null, rows.length, " of ", cards.length, " cards", searching && /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement("br", null), "Filters paused")),
        clear: () => selectFacts({ scope: [] }, ""),
        selectAll: () => selectFacts(allFilters),
        restore: () => selectFacts(defaultFilters, "")
      },
      searching && /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement("p", null, "Clear the toolbar search to apply these filters."), /* @__PURE__ */ React10.createElement(Button, { onClick: () => applyToolbarSearch("", filterSearch) }, "Clear toolbar search")),
      /* @__PURE__ */ React10.createElement(
        Input,
        {
          type: "search",
          ref: filterSearch,
          label: "Search cards",
          placeholder: "Name, title, ID or link",
          value: query,
          onChange: search
        }
      ),
      /* @__PURE__ */ React10.createElement("div", { className: "gl-row gl-list-shortcuts" }, visibleShortcuts.map(({ shortcut: key, label: name }) => /* @__PURE__ */ React10.createElement(
        Button,
        {
          key,
          "aria-pressed": shortcut?.key === key,
          onClick: () => choose(shortcut?.key === key ? null : { key, query })
        },
        name
      ))),
      /* @__PURE__ */ React10.createElement("p", null, "Press a shortcut again to return to saved filters. Changing a filter replaces the shortcut and saves your choices on this device."),
      /* @__PURE__ */ React10.createElement(FactFilters, { filters, change: selectFacts, cards })
    ),
    /* @__PURE__ */ React10.createElement(
      ListDialog,
      {
        name: "Columns",
        active: columnKeys.some((key) => view.hidden.includes(key)),
        clear: () => update({ hidden: columnKeys }),
        selectAll: () => update({ hidden: [] }),
        restore: () => update({ hidden: defaultView.hidden })
      },
      /* @__PURE__ */ React10.createElement("p", null, "Choose optional columns for this view on this device."),
      /* @__PURE__ */ React10.createElement(
        CardChoices,
        {
          options: Object.entries(cardColumns),
          selected: columns,
          change: (shown) => update({ hidden: columnKeys.filter((key) => !shown.includes(key)) })
        }
      )
    ),
    /* @__PURE__ */ React10.createElement(Button, { tone: "primary", icon: "plus", onClick: newCard }, "New card")
  ), /* @__PURE__ */ React10.createElement(Panel, null, rows.length ? /* @__PURE__ */ React10.createElement(
    ListTable,
    {
      name: "Cards",
      onFocus: onListFocus,
      region: tree ? "Cards by dependency" : "Cards by priority",
      className: tree ? "gl-card-table gl-card-tree" : "gl-card-table",
      style: tree ? { "--columns": span - 1, "--levels": levels2 } : void 0,
      rows: entries2,
      rowKey: ({ row }) => row.id,
      activate: ({ row }) => open("card", { card: row.id }),
      rowStyle: ({ depth }) => tree ? { "--depth": depth } : void 0,
      after: tree ? ({ children, ...entry }) => /* @__PURE__ */ React10.createElement(CardReferences, { ...entry, span, hasChildren: children.length > 0 }) : void 0,
      columns: [
        { label: "Card", render: ({ row, label: label2, depth, needs, guides, umbrellas, planItem }) => /* @__PURE__ */ React10.createElement(React10.Fragment, null, tree && /* @__PURE__ */ React10.createElement(TreeLines, { depth, guides }), /* @__PURE__ */ React10.createElement(
          "button",
          {
            className: "gl-name",
            onClick: () => open("card", { card: row.id }),
            "aria-label": "Open card " + (label2 ? label2 + " " : "") + row.title,
            "aria-description": tree ? relationshipDescription(row, umbrellas, needs) : void 0
          },
          label2 && /* @__PURE__ */ React10.createElement("span", { className: "gl-issue-number" }, label2, " "),
          row.title
        ), /* @__PURE__ */ React10.createElement("p", null, row.decision_read != null && /* @__PURE__ */ React10.createElement("b", null, row.decision_read ? "Read \xB7 " : "Unread \xB7 "), projectName(state, row.project), " \xB7 ", /* @__PURE__ */ React10.createElement(CardRef, { name: row.name }), " \xB7 Disk ", cardDisk(disk, row.id), isGoal(row) ? " \xB7 Umbrella" : !tree && row.position ? " \xB7 Plan item " + row.position : "", planItem && /* @__PURE__ */ React10.createElement(React10.Fragment, null, " \xB7 Plan item ", planItem.position, " of ", planItem.umbrella.name), tree && needs.length > 0 && /* @__PURE__ */ React10.createElement(React10.Fragment, null, " \xB7 Depends on ", needs.map((ref2) => ref2.row.name).join(", ")), !tree && row.dependencies.length ? " \xB7 " + row.dependencies.length + (row.dependencies.length === 1 ? " prerequisite" : " prerequisites") : "")) },
        ...columns.map((key) => ({
          key,
          label: columnTitle(key),
          narrow: true,
          render: ({ row }) => /* @__PURE__ */ React10.createElement(React10.Fragment, null, key === "run" && (row.run_state ? /* @__PURE__ */ React10.createElement(Tag, { value: row.run_state }, runTitle(row)) : /* @__PURE__ */ React10.createElement("small", null, "No active run")), key === "outcome" && /* @__PURE__ */ React10.createElement(CardStep, { row, outcome: true }), key === "destination" && /* @__PURE__ */ React10.createElement(CardStep, { row }), key === "hold" && (row.hold ? /* @__PURE__ */ React10.createElement(Tag, { value: row.hold }) : "\u2014"), key === "unmet" && (row.unmet.length ? row.unmet.map((p) => /* @__PURE__ */ React10.createElement("div", { key: p.id }, p.url ? /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(Link, { url: p.url }, p.name), " \xB7 ", p.title) : /* @__PURE__ */ React10.createElement("button", { className: "gl-text-btn", onClick: (event) => {
            event.stopPropagation();
            open("card", { card: p.id });
          } }, p.title, " \xB7 ", p.name))) : "\u2014"))
        })),
        { label: "Priority", narrow: true, render: ({ row }) => /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(
          Button,
          {
            tone: "small",
            icon: "edit",
            "aria-label": `Edit priority for ${row.title}, effective priority ${row.effective}`,
            title: "Edit priority",
            onClick: (event) => {
              event.stopPropagation();
              open("priority", { row });
            }
          },
          row.effective
        ), hasPlanPriority(row) ? /* @__PURE__ */ React10.createElement("small", null, " \xB7 plan") : row.effective !== row.priority ? /* @__PURE__ */ React10.createElement("small", null, " (base ", row.priority, ")") : null) },
        { label: "Updated", narrow: true, render: ({ row }) => /* @__PURE__ */ React10.createElement("small", null, format(row.changed, true)) }
      ]
    }
  ) : !cards.length ? /* @__PURE__ */ React10.createElement("div", { className: "gl-pad" }, state.projects.length === 1 && /* @__PURE__ */ React10.createElement(Intake, null), /* @__PURE__ */ React10.createElement("p", null, "For work outside GitHub, create a card manually with one or more links to the task.")) : searching ? /* @__PURE__ */ React10.createElement(Empty, null, /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("b", null, "No cards match this search."), /* @__PURE__ */ React10.createElement(Button, { onClick: () => applyToolbarSearch("") }, "Clear search"))) : /* @__PURE__ */ React10.createElement(Empty, null, /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("b", null, "No cards match this view."), query.trim() && /* @__PURE__ */ React10.createElement(Button, { onClick: () => applyToolbarSearch(query) }, "Search without filters"), /* @__PURE__ */ React10.createElement(Button, { onClick: () => choose({ key: "All" }) }, "Show all cards")))), !!cards.length && /* @__PURE__ */ React10.createElement(Help, { title: "How do priority and dependencies work?" }, /* @__PURE__ */ React10.createElement("p", null, "Open cards exclude parked and closed work. A ", /* @__PURE__ */ React10.createElement(Doc, { topic: "priority" }, "prerequisite"), " inherits the highest priority of cards that need it. Work normally starts when the prerequisite reaches approval. Choose ", /* @__PURE__ */ React10.createElement("b", null, "Wait for closure"), " if you need its integrated result. Delivery always waits for closure."), state.projects.length === 1 && /* @__PURE__ */ React10.createElement(Intake, null)));
}
var hasPlanPriority = (row) => row?.plan?.priority != null || !!row?.parents?.length;
var validPriority = (value) => Number.isInteger(value) && Math.abs(value) <= 9999;
var priorityError = "Use a whole number from \u22129999 to 9999.";
function PriorityField({ row, ...props }) {
  return /* @__PURE__ */ React10.createElement(
    Input,
    {
      label: "Priority",
      type: "number",
      min: -9999,
      max: 9999,
      note: /* @__PURE__ */ React10.createElement(React10.Fragment, null, "Higher runs first. Zero is normal. ", /* @__PURE__ */ React10.createElement(Doc, { topic: "priority" }, "Effective priority"), row && /* @__PURE__ */ React10.createElement(React10.Fragment, null, " ", "is currently ", row.effective, ".", " ", hasPlanPriority(row) ? "The plan sets the order. Changing the base priority leaves the plan in place." : "A prerequisite can inherit a higher priority from cards that need it.")),
      ...props
    }
  );
}
function PriorityEditor({ row }) {
  const { state, act, close, focusInvalid } = useApp();
  const [priority, setPriority] = useState8(row.priority);
  const [error, setError] = useState8("");
  const dirty = priority !== row.priority;
  const save = () => {
    if (!validPriority(priority)) {
      setError(priorityError);
      focusInvalid();
      return;
    }
    act("card.edit", { project: row.project, card: row.id, priority }, close);
  };
  return /* @__PURE__ */ React10.createElement(
    EditSheet,
    {
      name: "Edit priority",
      action: "Save priority",
      dirty,
      close,
      disabled: !dirty,
      save
    },
    /* @__PURE__ */ React10.createElement("h3", null, cardLabel(row)),
    /* @__PURE__ */ React10.createElement(
      PriorityField,
      {
        row: state.cards.find((card) => card.id === row.id) || row,
        value: priority,
        error,
        onChange: (value) => {
          setPriority(value);
          setError("");
        }
      }
    )
  );
}
function CardEditor({ row }) {
  const { project, close, act, state, open, focusInvalid } = useApp();
  const [base] = useState8(
    () => row ? { ...row, pipeline: row.selection?.manual === false ? "" : row.pipeline } : {
      title: "",
      name: "",
      priority: 0,
      links: { task: "" },
      pipeline: "",
      dependencies: [],
      require_closed: []
    }
  );
  const [data, set] = useState8(base);
  const [refs, edit] = useState8(Object.entries(base.links));
  const [errors, mark] = useState8({});
  const [query, filter] = useState8("");
  const dirty = JSON.stringify(data) !== JSON.stringify(base) || JSON.stringify(refs) !== JSON.stringify(Object.entries(base.links));
  const bind = (key) => ({
    value: data[key],
    error: errors[key],
    onChange: (v) => {
      mark({ ...errors, [key]: null });
      set({ ...data, [key]: v });
    }
  });
  const latest = state.cards.find((c) => c.id === row?.id) || row;
  const locked = !!(latest?.run || latest?.acceptance || isReport(latest));
  const reference = refs.find(([key]) => key.trim() === "task")?.[1].trim().split("#")[0].replace(/\/$/, "");
  const existing = reference && state.cards.find(
    (c) => c.id !== row?.id && c.source && c.source.toLowerCase() === reference.toLowerCase()
  );
  const choices2 = state.cards.filter((c) => c.id !== row?.id);
  for (const [url, edge] of Object.entries(row?.issue_dependencies || {}))
    choices2.push({ id: url, name: url, title: edge.status, external: true, dependencies: [] });
  const available = choices2.filter((c) => (cardLabel(c) + " " + c.id).toLowerCase().includes(query.toLowerCase()));
  const blocked = new Set(row ? [row.id] : []);
  const children = /* @__PURE__ */ new Map();
  for (const c of choices2)
    for (const dep of c.dependencies) {
      if (!children.has(dep)) children.set(dep, []);
      children.get(dep).push(c.id);
    }
  for (const id2 of blocked) for (const child of children.get(id2) || []) blocked.add(child);
  const update = (i, j, value) => {
    const entries2 = copy(refs);
    entries2[i][j] = value;
    edit(entries2);
    mark({ ...errors, ["name" + i]: null, ["value" + i]: null });
  };
  const save = () => {
    const problems = {};
    if (!data.title.trim() || data.title.trim().length > 250)
      problems.title = "Give the card a title of 1\u2013250 characters.";
    if (!validPriority(data.priority)) problems.priority = priorityError;
    const links = /* @__PURE__ */ Object.create(null);
    refs.forEach(([key, url], i) => {
      const name = key.trim();
      if (!/^[\p{L}\p{N}_ .:/-]{1,100}$/u.test(name))
        problems["name" + i] = "Use up to 100 letters, digits, spaces or _ . : / -";
      else if (Object.hasOwn(links, name)) problems["name" + i] = "Each link needs its own name.";
      if (!url.trim() || url.trim().length > 2048)
        problems["value" + i] = "Enter a link or reference of up to 2,048 characters.";
      links[name] = url.trim();
    });
    if (Object.keys(problems).length) {
      mark(problems);
      focusInvalid();
      return;
    }
    const fields = {
      title: data.title.trim(),
      ...row || data.name.trim() ? { name: data.name.trim() } : {},
      priority: data.priority,
      links,
      pipeline: data.pipeline,
      dependencies: data.dependencies,
      require_closed: data.require_closed
    };
    if (row) {
      for (const field of Object.keys(fields))
        if (JSON.stringify(fields[field]) === JSON.stringify(base[field])) delete fields[field];
    }
    act(row ? "card.edit" : "card.create", { project: project.id, card: row?.id, ...fields }, (created) => {
      close();
      if (!row) open("card", { card: created, project: project.id });
    });
  };
  const pipelines = Object.keys(project.config.pipelines).filter(
    (key) => inputOf(project.config.pipelines[key]) === (isGoal(row) ? "objective" : "task")
  );
  const automatic = latest?.automatic_pipeline || project.config.default_pipeline;
  const method = isGoal(row) ? "Umbrella pipeline" : "Project default";
  return /* @__PURE__ */ React10.createElement(
    EditSheet,
    {
      name: row ? "Edit card" : "New card",
      action: "Save card",
      dirty,
      close,
      disabled: !!existing || !!row && !dirty,
      save,
      wide: true
    },
    !row && /* @__PURE__ */ React10.createElement("p", null, /* @__PURE__ */ React10.createElement("b", null, projectName(state, project.id)), " \xB7 Give the Worker links to the original instructions. A GitHub issue marked with", " ", /* @__PURE__ */ React10.createElement("b", null, project.config.label), " normally gets a card automatically. Manual work can start as soon as the project is running."),
    /* @__PURE__ */ React10.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React10.createElement(Input, { label: "Title", note: "A short description for the board.", ...bind("title") }), /* @__PURE__ */ React10.createElement(
      Input,
      {
        label: "Card name",
        ...bind("name"),
        note: /* @__PURE__ */ React10.createElement(React10.Fragment, null, row ? "Renaming keeps the same ID and history." : "Leave blank for the issue or local number.", " ", "Gal\xE8re adds ", /* @__PURE__ */ React10.createElement("b", null, state.project.card_prefix, "-"), " if missing.")
      }
    )),
    /* @__PURE__ */ React10.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React10.createElement(PriorityField, { row: latest, ...bind("priority") }), /* @__PURE__ */ React10.createElement(
      Input,
      {
        label: "Pipeline",
        note: /* @__PURE__ */ React10.createElement(React10.Fragment, null, data.pipeline ? "Keep this pipeline name. " : "Use the current default. ", row?.snapshot ? /* @__PURE__ */ React10.createElement(React10.Fragment, null, "Changes apply on ", /* @__PURE__ */ React10.createElement(Doc, { topic: "snapshot" }, "restart"), ".") : /* @__PURE__ */ React10.createElement(React10.Fragment, null, "Gal\xE8re captures the latest ", /* @__PURE__ */ React10.createElement(Doc, { topic: "pipeline" }, "workflow"), " when work starts.")),
        options: [
          ["", method + " \xB7 " + automatic],
          ...data.pipeline && !pipelines.includes(data.pipeline) ? [[data.pipeline, data.pipeline + " \xB7 removed"]] : [],
          ...pipelines
        ],
        ...bind("pipeline")
      }
    )),
    /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("h3", null, "Task and reference links"), /* @__PURE__ */ React10.createElement("p", null, "Use ", /* @__PURE__ */ React10.createElement(Doc, { topic: "links" }, "task"), " for the primary source. A GitHub issue here binds this card to that issue and moves approval to GitHub. Give additional links distinct names like ", /* @__PURE__ */ React10.createElement("b", null, "design"), " or", " ", /* @__PURE__ */ React10.createElement("b", null, "notes"), "."), row?.source && /* @__PURE__ */ React10.createElement("p", null, "Keep the original issue link. The GitHub Manager can restore details from the issue on its next scan."), locked && /* @__PURE__ */ React10.createElement("p", null, isReport(latest) ? "The report and its discussion links are kept with the card. Reply on the issue to change the proposal." : "Links are locked during a turn and after approval.")),
    refs.map(([name, url], i) => {
      const fixed = locked || !!(row?.source && name === "task" && url === row.source);
      return /* @__PURE__ */ React10.createElement("div", { className: "gl-row gl-filters gl-references", key: i }, /* @__PURE__ */ React10.createElement(
        Input,
        {
          label: "Link name " + (i + 1),
          value: name,
          disabled: fixed,
          onChange: (v) => update(i, 0, v),
          error: errors["name" + i]
        }
      ), /* @__PURE__ */ React10.createElement(
        Input,
        {
          label: "Link " + (i + 1),
          value: url,
          placeholder: "https://\u2026",
          disabled: fixed,
          onChange: (v) => update(i, 1, v),
          error: errors["value" + i]
        }
      ), refs.length > 1 && !fixed && /* @__PURE__ */ React10.createElement(
        Button,
        {
          tone: "ghost",
          "aria-label": "Remove link " + (i + 1),
          title: "Remove link",
          icon: "close",
          onClick: () => {
            edit(refs.filter((_, k) => i !== k));
            mark({});
          }
        }
      ));
    }),
    existing && /* @__PURE__ */ React10.createElement(Problem, null, "This issue already has a card.", " ", /* @__PURE__ */ React10.createElement(
      Button,
      {
        onClick: () => {
          close();
          open("card", { card: existing.id });
        }
      },
      "Open ",
      cardLabel(existing)
    )),
    !locked && refs.length < 64 && /* @__PURE__ */ React10.createElement("div", null, /* @__PURE__ */ React10.createElement(Button, { icon: "plus", tone: "small", onClick: () => edit([...refs, ["", ""]]) }, "Add link")),
    /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("h3", null, "Prerequisites \xB7 ", data.dependencies.length, " selected"), choices2.length ? /* @__PURE__ */ React10.createElement("p", null, "Select the ", /* @__PURE__ */ React10.createElement(Doc, { topic: "priority" }, "prerequisites"), " for this card. Work can build on a reviewed change while it awaits approval. Choose ", /* @__PURE__ */ React10.createElement("b", null, "Wait for closure"), " to require the merged result first, for example to measure performance on the target branch. Delivery always waits for closure.") : /* @__PURE__ */ React10.createElement("p", null, "You can add prerequisites once another card exists in this project."), choices2.length > 7 && /* @__PURE__ */ React10.createElement(Input, { type: "search", label: "Find a prerequisite", value: query, onChange: filter }), available.map((c) => /* @__PURE__ */ React10.createElement("div", { key: c.id }, /* @__PURE__ */ React10.createElement(
      Check,
      {
        disabled: blocked.has(c.id),
        checked: data.dependencies.includes(c.id),
        onChange: (v) => set({
          ...data,
          dependencies: v ? [...data.dependencies, c.id] : data.dependencies.filter((x) => x !== c.id),
          require_closed: v ? data.require_closed : data.require_closed.filter((x) => x !== c.id)
        })
      },
      cardLabel(c),
      !c.external && " \xB7 " + (blocked.has(c.id) ? "Would create a cycle" : cardSummary(c, state.catalog))
    ), data.dependencies.includes(c.id) && /* @__PURE__ */ React10.createElement("div", { className: "gl-prerequisite-rule" }, /* @__PURE__ */ React10.createElement(
      Check,
      {
        checked: data.require_closed.includes(c.id),
        onChange: (v) => bind("require_closed").onChange(
          v ? [...data.require_closed, c.id] : data.require_closed.filter((x) => x !== c.id)
        )
      },
      c.external ? "Wait for merge" : "Wait for closure",
      /* @__PURE__ */ React10.createElement("span", { className: "gl-sr" }, " of ", c.external ? c.name : c.title)
    )))), !!choices2.length && !available.length && /* @__PURE__ */ React10.createElement("p", null, "No matching cards. Try another name, title or ID."))
  );
}
function assigned(row, cfg, publication, signal) {
  const pipe = definition(row, cfg);
  const current = currentNode(row, cfg);
  if (publishes(current, publication)) return current.worker;
  const route = current?.on[signal];
  const transfer = boundPipe(row.snapshot?.pipelines?.[route?.pipeline], row.snapshot?.steps);
  const next = transfer ? transfer.states[transfer.entry] : pipe?.states[route?.to];
  if (publishes(next, publication)) return next.worker;
  const names3 = new Set(
    Object.values(pipe?.states || {}).filter((s) => publishes(s, publication)).map((s) => s.worker)
  );
  return names3.size === 1 ? [...names3][0] : "the assigned Worker";
}
function ApprovalReply({ url, text, pull }) {
  const { announce } = useApp();
  const field = useRef7();
  async function copyApproval() {
    try {
      await navigator.clipboard.writeText(text);
      announce({ text: "Approval copied. Post it as a new comment on GitHub." });
    } catch {
      field.current.focus();
      window.getSelection()?.selectAllChildren(field.current);
      announce({ text: "Approval selected. Press Ctrl+C or \u2318C to copy." });
    }
  }
  return /* @__PURE__ */ React10.createElement("div", { className: "gl-stack gl-approval-reply" }, /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement(Button, { tone: "small", onClick: copyApproval }, "Copy approval"), /* @__PURE__ */ React10.createElement("span", null, "Post as a new comment on ", /* @__PURE__ */ React10.createElement(Link, { url }, pull ? url.split("github.com/")[1] : "the issue"), ".")), /* @__PURE__ */ React10.createElement("code", { ref: field, tabIndex: 0 }, text));
}
function NextAction({ row, queued, terminal }) {
  const { project, state, live } = useApp();
  const owner = state.projects.find((p) => p.id === row.project);
  const node = currentNode(row, project.config);
  const step = node?.worker || row.active_pipeline || row.pipeline;
  const report = isReport(row);
  const proposer = assigned(row, project.config, "proposal", "revise");
  const applying = assigned(row, project.config, "plan", "approve");
  const assessor = assigned(row, project.config, "assessment", "done");
  const { wait, operation } = row.destination || {};
  const proposing = publishes(node, "proposal");
  const integrating = operation === "merge";
  function advice() {
    if (row.closed)
      return report ? "After " + applying + " recorded your decision in the linked plans, Gal\xE8re closed this investigation. Each umbrella stays open for its own verification." : "Work is complete and local working directories are released. Restart only if you intend to run this card again.";
    if (row.hold === "parked")
      return "The card keeps its issue and available harness history. Unpark to rebuild clean checkouts when work resumes.";
    if (row.hold === "controlled") {
      if (terminal) return label(terminal) + " has a terminal open. Exit the CLI before choosing Return to workflow.";
      if (row.run || queued)
        return "Wait for this turn and any queued messages to finish. Open a session to check the conversation.";
      if (report)
        return "Automation is frozen. Return the card to the workflow to " + (proposing ? "let " + proposer + " review the report and propose a plan." : "resume the discussion of this report.");
      return "Automation is frozen. Open a session to talk to a Worker or return the card to the workflow.";
    }
    if (row.run_state === "verifying")
      return "Gal\xE8re saved the Worker\u2019s reply. It will check the evidence again automatically when GitHub is available. The Worker slot is free. See the run log for details.";
    if (integrating && row.run) return "The merge queue is checking the approved delivery. Open the run log to follow its progress.";
    if (row.run_state === "reserved") return "A slot has been reserved for " + row.run_worker + ".";
    if (row.run) return "A turn is in progress. View the session to follow the work without interrupting it.";
    if (row.stop === "invalid")
      return "This step cannot run. Check its evidence and Worker instructions. The Technician can repair the route, or you can select a valid pipeline and restart.";
    if (row.stop === "stalled" && row.provider_rejection)
      return "Only the operator can resume this card. Leave it stalled while the provider restriction applies.";
    if (row.stop === "stalled")
      return row.loop ? /* @__PURE__ */ React10.createElement(React10.Fragment, null, "Inspect the repeated route and latest replies. After resolving the cause, choose Retry step to reset the count. If you edited the workflow, use Restart card to apply it.", " ", /* @__PURE__ */ React10.createElement(Doc, { topic: "loops" }, "Visit limits")) : "Automatic retries stopped. Inspect the last run. Retry keeps the saved workflow. Restart to pick up changed Worker settings, or have the Technician repair this card.";
    if (row.quiet_host) {
      const { limits: limits2, reading } = row.quiet_host;
      const selected = limits2.per_cpu;
      return /* @__PURE__ */ React10.createElement(React10.Fragment, null, "The Worker slot is free. Gal\xE8re checks CPU use for two seconds before resuming ", step, ".", " ", "Host limit \xB7 ", limits2.max_busy_cpus, " busy ", limits2.max_busy_cpus === 1 ? "CPU" : "CPUs", ".", selected && /* @__PURE__ */ React10.createElement(React10.Fragment, null, " Logical CPUs ", selected.ids.join(", "), " \xB7 at most ", selected.max_percent, "% each."), reading && /* @__PURE__ */ React10.createElement(React10.Fragment, null, " Last sample \xB7 ", reading, "."), " ", "Retry step skips this wait. The benchmark still has to verify its own conditions.");
    }
    if (row.stop === "blocked")
      return "Review the reason and any linked question. Resolve it at the source, then choose Retry step to resume with " + step + ".";
    if (wait === "proposal")
      return "Reply on the original issue as @" + project.config.operator + ". Approve the proposed plan, reject it or explain what to change. Send questions and corrections to " + proposer + " there. Final approval authorizes the plan updates and closes this investigation once they are recorded.";
    if (wait === "objective") {
      const closure = row.objective_closure;
      const operator = "@" + project.config.operator;
      if (closure?.reason)
        return closure.reason + " To approve the whole goal, read the latest review and post a fresh approval comment as " + operator + ". You can leave the issue closed.";
      if (closure)
        return "@" + closure.closed_by + " closed the umbrella as completed after the latest review. The GitHub Manager will verify the result and closure. No comment is needed.";
      return "Read the latest independent review. To approve the whole goal as " + operator + ", close the umbrella as completed on GitHub or post an approval comment on the issue.";
    }
    if (wait === "delivery")
      return row.source ? "On GitHub, approve the current pull request or confirm agreement in the linked discussion as @" + project.config.operator + ". The GitHub Manager checks for that decision." : "Review the linked result. A local approval cannot authorize a remote merge.";
    if (row.waiting.some((id2) => row.issue_dependencies?.[id2]))
      return "Check the GitHub prerequisites below. The Manager rechecks them on each scan. This wait uses no Worker slot.";
    if (operation === "subtasks")
      return row.unfinished.length ? "This card uses no Worker slot while waiting. After the last subtask closes or is deleted, " + assessor + " checks the whole goal." : "The list is complete. Assessment starts automatically on the next scheduler pass and uses no Worker slot while waiting.";
    if (operation === "prerequisites")
      return (row.acceptance ? "Approval is recorded. " : "") + "Work will continue when the last prerequisite closes.";
    if (operation === "close")
      return isGoal(row) ? "The GitHub Manager will confirm that the goal, review, integrated revisions and your agreement are still current." : row.source ? "The GitHub Manager will check delivery and your approval before closing this card." : "Check the linked result and close this card when satisfied.";
    if (row.waiting.length)
      return node?.requires_closed ? "Delivery waits until every prerequisite is closed." : row.waiting.some((id2) => row.require_closed.includes(id2)) ? "Work resumes automatically when the marked prerequisites close and the others reach approval." : "Check the waiting prerequisites below. Work can build on them once they reach approval.";
    if (proposing)
      return step + " will review the report and propose what to change in the project plan. Wait for a comment on the issue.";
    if (publishes(node, "plan"))
      return "You approved the proposal. " + step + " will update the affected plans and return links to the signed comments. Gal\xE8re checks those links and your approval before closing this investigation.";
    if (integrating) return "Approval recorded. See Merge Queues for the destination order and current checks.";
    if (publishes(node, "findings"))
      return step + " will independently verify the entire goal against the integrated project, including requirements shared by several subtasks.";
    if (publishes(node, "assessment"))
      return step + " will check the integrated goal, add missing work or submit evidence for independent review.";
    return row.destination?.worker ? "Assigned to " + step + ". Eligible work starts automatically as capacity becomes available." : "Check the current pipeline and its step definition.";
  }
  return /* @__PURE__ */ React10.createElement("div", { className: "gl-stack gl-advice" }, /* @__PURE__ */ React10.createElement("h4", null, "What happens next"), /* @__PURE__ */ React10.createElement("div", null, advice(), " ", (wait === "delivery" || wait === "objective" || integrating || operation === "close") && /* @__PURE__ */ React10.createElement(Doc, { topic: "approval" }, "Approval and delivery rules"), (row.stop || row.hold === "parked" || row.closed) && /* @__PURE__ */ React10.createElement(Doc, { topic: "restart" }, "When to retry, park or restart"), row.waiting.length > 0 && /* @__PURE__ */ React10.createElement(Doc, { topic: "priority" }, "How dependencies work"), operation === "subtasks" && /* @__PURE__ */ React10.createElement(Doc, { topic: "planning" }, "Planning and independent review"), report && /* @__PURE__ */ React10.createElement(Doc, { topic: "reports" }, "How report decisions work")), (!row.objective_closure || row.objective_closure.reason) && Object.entries(row.approval_replies || {}).map(([url, text]) => /* @__PURE__ */ React10.createElement(ApprovalReply, { key: url, url, text, pull: wait === "delivery" })), wait === "objective" && /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement(Link, { url: row.source }, "Open umbrella issue"), /* @__PURE__ */ React10.createElement(Link, { url: row.links.report }, "Read latest review"), /* @__PURE__ */ React10.createElement(Link, { url: row.links.plan }, "Read plan")), report && /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement(Link, { url: row.links.report }, "Read report"), row.links.proposal && /* @__PURE__ */ React10.createElement(Link, { url: row.links.proposal }, wait === "proposal" ? "Read proposal and reply" : "Read proposal"), row.links.approval && /* @__PURE__ */ React10.createElement(Link, { url: row.links.approval }, "Your approval"), row.closed && Object.entries(row.links).filter(([name]) => name.startsWith("plan")).map(([name, url]) => /* @__PURE__ */ React10.createElement(Link, { key: name, url }, "Read updated ", name.replace("-", " ")))), row.waiting.length > 0 && (wait || operation || row.hold || row.stop || row.run) && !row.closed && /* @__PURE__ */ React10.createElement("p", null, "Some prerequisites are still unresolved. Check them below before delivery or closure."), row.eligible && (owner?.paused || !live) && /* @__PURE__ */ React10.createElement("p", null, owner?.paused ? "Start this project from Overview to run new work." : "Check the shared scheduler in Settings \u2192 System."), row.reason && /* @__PURE__ */ React10.createElement("div", null, /* @__PURE__ */ React10.createElement("b", null, "Last result"), " \xB7 ", row.reason));
}
function QuietHost({ row, run }) {
  const { act, close } = useApp();
  const [busy, setBusy] = useState8("");
  const [pinned, setPinned] = useState8(false);
  const [cpus, setCpus] = useState8("");
  const [peak, setPeak] = useState8("");
  const ids = cpus.split(",").map((part) => part.trim());
  const validIds = ids.length <= 64 && ids.every((id2) => /^\d+$/.test(id2) && Number(id2) <= 65535);
  const validBusy = busy > 0 && busy <= 65536;
  const validPeak = peak !== "" && peak >= 0 && peak < 100;
  const submit = () => {
    const limits2 = { max_busy_cpus: busy };
    if (pinned) limits2.per_cpu = { ids: ids.map(Number), max_percent: peak };
    act("card.quiet_host", { project: row.project, card: row.id, run, limits: limits2 }, close);
  };
  return /* @__PURE__ */ React10.createElement(
    Sheet,
    {
      name: "Wait for a quiet host",
      close,
      footer: /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(Button, { onClick: close }, "Cancel"), /* @__PURE__ */ React10.createElement(Button, { tone: "primary", disabled: !validBusy || pinned && (!validIds || !validPeak), onClick: submit }, "Start waiting"))
    },
    /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("b", null, cardLabel(row)), /* @__PURE__ */ React10.createElement("p", null, row.reason), /* @__PURE__ */ React10.createElement("p", null, "Use this only when CPU load is the sole blocker. After a quiet two-second sample, Gal\xE8re resumes the same session with its saved work. The original benchmark rules still apply."), /* @__PURE__ */ React10.createElement(
      Input,
      {
        label: "Maximum busy CPUs",
        note: "Use the total across the host. For example, 1 means 12.5% overall on eight logical CPUs.",
        type: "number",
        step: "any",
        min: 0,
        max: 65536,
        value: busy,
        onChange: setBusy,
        error: busy !== "" && !validBusy && "Enter a value above 0 and at most 65536."
      }
    ), /* @__PURE__ */ React10.createElement(Check, { checked: pinned, onChange: setPinned }, "Also check individual CPUs"), pinned && /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(
      Input,
      {
        label: "Logical CPU IDs",
        note: "Enter up to 64 IDs separated by commas.",
        value: cpus,
        onChange: setCpus,
        error: cpus && !validIds && "Use up to 64 whole numbers from 0 to 65535."
      }
    ), /* @__PURE__ */ React10.createElement(
      Input,
      {
        label: "Maximum use per selected CPU (%)",
        type: "number",
        step: "any",
        min: 0,
        max: 100,
        value: peak,
        onChange: setPeak,
        error: peak !== "" && !validPeak && "Enter a percentage from 0 up to but excluding 100."
      }
    )))
  );
}
function RestartCard({ row, restart }) {
  const { act, close } = useApp();
  const [step, setStep] = useState8("");
  const { pipeline, entry, steps } = restart;
  const options = Object.keys(steps).filter((key) => key !== entry).map((key) => [key, key + " \xB7 " + steps[key]]);
  const submit = () => {
    const target = step ? { pipeline, step } : {};
    act("card.restart", { project: row.project, card: row.id, ...target }, close);
  };
  return /* @__PURE__ */ React10.createElement(
    Sheet,
    {
      name: "Restart card",
      close,
      footer: /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(Button, { onClick: close }, "Cancel"), /* @__PURE__ */ React10.createElement(Button, { tone: "danger", disabled: !steps[entry], onClick: submit }, "Restart card"))
    },
    /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("p", null, "Stop work on ", /* @__PURE__ */ React10.createElement("b", null, cardLabel(row)), " and return it to the queue. When work starts, Gal\xE8re loads the latest version of ", /* @__PURE__ */ React10.createElement("b", null, pipeline), row.selection?.manual === false && " (project default)", "."), steps[entry] ? /* @__PURE__ */ React10.createElement(
      Input,
      {
        label: "Starting step",
        options: [["", entry + " \xB7 " + steps[entry] + " (default)"], ...options],
        value: step,
        onChange: setStep,
        note: "Steps that require prior approval or evidence are unavailable."
      }
    ) : /* @__PURE__ */ React10.createElement("p", null, "Edit the card to select an existing pipeline before restarting."), /* @__PURE__ */ React10.createElement("p", null, "Restart clears approval, queued messages, operator control and sessions.", " ", row.source ? "Only the task link stays on the card. GitHub history is preserved." : "The card keeps its links."), /* @__PURE__ */ React10.createElement("p", null, "Gal\xE8re saves the entire card scratch directory on disk, including clean checkouts. Review the saved folder on the card and remove it when safe."))
  );
}
function decisionFields(data) {
  return { generation: data.card.generation, decision_revision: data.decision_revision };
}
function CardLinks({ data, send }) {
  const { ask } = useApp();
  const row = data.card;
  const entries2 = Object.entries(row.links);
  const isPull = ([name, url]) => !["feedback", "question"].includes(name) && /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/pull\/[1-9]\d*\/?(?:#.*)?$/.test(url);
  const pulls = entries2.filter(isPull);
  const others = entries2.filter((entry) => !isPull(entry));
  const results = useQuery(pulls.length ? "delivery_ci" : null, { card: row.id, ...decisionFields(data), pulls }, 6e4);
  const policy = data.project_ignore_failed_ci ? "Ignore failures" : "Require passing CI";
  const merging = !!row.run && row.destination?.operation === "merge";
  function markSuite(result, problem) {
    if (!data.ci_choice || !problem.empty_suite || problem.marked_dormant || result.state === "Unknown") return null;
    const { url, head, branch } = result;
    const label2 = "Mark suite dormant";
    const submit = () => send("dormant_suite", { ...decisionFields(data), url, head, branch, suite: problem.empty_suite, dormant: true });
    return /* @__PURE__ */ React10.createElement(React10.Fragment, null, " ", /* @__PURE__ */ React10.createElement(Button, { disabled: merging, "aria-label": label2 + " \xB7 " + problem.name, onClick: () => ask(label2, `Confirm that ${problem.name} is from an inactive integration and you expect it to run no jobs for ${result.pull} at ${head.slice(0, 8)}. Gal\xE8re will check the suite and the ${branch} branch rules again before merging.`, submit, "primary") }, label2));
  }
  return /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, !!pulls.length && /* @__PURE__ */ React10.createElement("div", { className: "gl-card-pulls" }, /* @__PURE__ */ React10.createElement("h3", null, "Pull requests"), !results?.length && pulls.map(([key, url]) => /* @__PURE__ */ React10.createElement(Link, { key, url })), /* @__PURE__ */ React10.createElement(DeliveryChecks, { results, suiteControl: markSuite }), !!data.dormant_suites?.length && /* @__PURE__ */ React10.createElement("ul", null, data.dormant_suites.map(({ url, head, branch, id: id2, app, updated_at }) => /* @__PURE__ */ React10.createElement("li", { key: url + "#" + id2 }, /* @__PURE__ */ React10.createElement(Link, { inline: true, url }, url.slice("https://github.com/".length).replace("/pull/", "#")), " \xB7 ", /* @__PURE__ */ React10.createElement(Link, { inline: true, url: url + "/checks" }, "Suite #", id2), " \xB7 ", /* @__PURE__ */ React10.createElement("code", null, head.slice(0, 8)), " ", /* @__PURE__ */ React10.createElement(
    Button,
    {
      disabled: merging,
      "aria-label": "Wait for suite \xB7 Suite #" + id2,
      onClick: () => send("dormant_suite", {
        ...decisionFields(data),
        url,
        head,
        branch,
        suite: { id: id2, app, updated_at },
        dormant: false
      })
    },
    "Wait for suite"
  )))), data.ci_choice && /* @__PURE__ */ React10.createElement(
    Input,
    {
      label: "Failed CI at merge",
      value: data.ignore_failed_ci == null ? "default" : String(data.ignore_failed_ci),
      options: [["default", "Project default \xB7 " + policy], ["false", "Require passing CI"], ["true", "Ignore failures"]],
      disabled: merging,
      onChange: (v) => send("ci", { ...decisionFields(data), ignore_failed_ci: v === "default" ? null : v === "true" }),
      note: "Applies to this delivery. Pending checks, required approvals and branch protection still apply."
    }
  )), !!others.length && /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement("h3", null, "Task and results"), /* @__PURE__ */ React10.createElement(Pairs, { items: others.map(([k, url]) => [k, /* @__PURE__ */ React10.createElement(Link, { url })]) })));
}
function CardSheet({ card, target }) {
  const [selected, selectStep] = useState8(target);
  const { state, open, close, act, ask, go } = useApp();
  const sessions = useRef7();
  const data = useQuery("detail", { card }, 3500);
  const disk = useQuery("workspace_usage", { card }, 15e3);
  const opened = useRef7();
  useEffect7(() => {
    if (!data || opened.current === card) return;
    opened.current = card;
    if (data.card.decision_read) {
      act("card.read", { project: data.card.project, card, ...decisionFields(data), read: false });
    }
  }, [card, data]);
  if (!data) return /* @__PURE__ */ React10.createElement(Sheet, { name: "Loading card", close });
  const row = data.card;
  const forumLink = { card, project: row.project, cardName: row.name };
  const saved = data.saved_workspaces || [];
  const evidence = data.saved_evidence || [];
  const send = (action, extra = {}, done) => act("card." + action, { project: row.project, card, ...extra }, done);
  const confirm = (name, note, action) => ask(name, note, () => send(action, {}, action === "delete" ? close : void 0));
  const live = row.hold === "controlled";
  const held = !!row.hold;
  return /* @__PURE__ */ React10.createElement(
    Sheet,
    {
      name: "Card " + row.name,
      heading: /* @__PURE__ */ React10.createElement(React10.Fragment, null, "Card ", /* @__PURE__ */ React10.createElement(CardRef, { name: row.name })),
      close,
      wide: true,
      footer: /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(
        Button,
        {
          tone: "dangerText",
          disabled: !!data.terminal,
          onClick: () => confirm(
            "Delete card",
            "Stop any work and remove this card, its dependencies, local sessions and local checkouts. A labeled open issue may return as a new card. To prevent that, park the card instead.",
            "delete"
          )
        },
        "Delete"
      ), /* @__PURE__ */ React10.createElement("span", { className: "gl-spacer" }), row.hold === "parked" ? /* @__PURE__ */ React10.createElement(Button, { onClick: () => send("unpark") }, "Unpark") : !row.closed && /* @__PURE__ */ React10.createElement(
        Button,
        {
          disabled: !!data.terminal,
          onClick: () => confirm(
            "Park card",
            "Stop work, discard queued messages and remove the entire card scratch directory, including unpublished files. The card still reserves the issue. Unpark to rebuild clean directories and reuse any available harness history.",
            "park"
          )
        },
        "Park"
      ), /* @__PURE__ */ React10.createElement(
        Button,
        {
          disabled: !!data.terminal,
          onClick: () => open("restart", { row, restart: data.restart })
        },
        "Restart card"
      ), /* @__PURE__ */ React10.createElement(Button, { tone: "primary", icon: "edit", onClick: () => open("edit", { row }) }, "Edit"))
    },
    /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement("span", null, "Priority ", row.priority, " \xB7 ", /* @__PURE__ */ React10.createElement(Doc, { topic: "priority" }, "effective priority"), " ", row.effective, hasPlanPriority(row) && /* @__PURE__ */ React10.createElement(React10.Fragment, null, " ", "\xB7 ", /* @__PURE__ */ React10.createElement(Doc, { topic: "planning" }, "Plan priority"))), /* @__PURE__ */ React10.createElement(Button, { tone: "small", icon: "edit", onClick: () => open("priority", { row }) }, "Edit priority"), data.runs.length > 0 && /* @__PURE__ */ React10.createElement(
      Button,
      {
        tone: "small",
        onClick: () => {
          sessions.current?.focus({ preventScroll: true });
          sessions.current?.scrollIntoView({ block: "start" });
        }
      },
      "Sessions and runs \u2193"
    )),
    /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement("h2", { className: "gl-grow" }, row.title), row.decision_read != null && /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(Tag, null, row.decision_read ? "Read" : "Unread"), /* @__PURE__ */ React10.createElement(Button, { tone: "small", onClick: () => send("read", { ...decisionFields(data), read: !row.decision_read }) }, row.decision_read ? "Mark unread" : "Mark read"))),
    /* @__PURE__ */ React10.createElement(CardLinks, { data, send }),
    /* @__PURE__ */ React10.createElement("p", null, "Card ID \xB7 ", /* @__PURE__ */ React10.createElement(CardRef, { id: row.id })),
    /* @__PURE__ */ React10.createElement("p", null, projectName(state, row.project), " \xB7 Card disk now \xB7 ", cardDisk(disk, card), data.cleanup_pending && " \xB7 Cleanup pending. Gal\xE8re retries after work stops on the next scheduler check."),
    evidence.length > 0 && /* @__PURE__ */ React10.createElement("details", null, /* @__PURE__ */ React10.createElement("summary", null, "Saved review evidence (", evidence.length, ")"), evidence.map(({ seq, at: at2, details }) => /* @__PURE__ */ React10.createElement("p", { key: seq }, format(at2, true), " \xB7 ", details.worker, " \xB7 ", details.files, " ", details.files === 1 ? "file" : "files", " \xB7", " ", formatBytes(details.size), /* @__PURE__ */ React10.createElement("br", null), /* @__PURE__ */ React10.createElement("code", null, details.folder))), /* @__PURE__ */ React10.createElement("p", null, "Find each folder under the project scratch directory used for that review. These files stay on disk after card cleanup. Remove them when you no longer need them.")),
    saved.length > 0 && /* @__PURE__ */ React10.createElement("details", null, /* @__PURE__ */ React10.createElement("summary", null, "Card scratch directories saved on restart (", saved.length, ")"), saved.map((event) => /* @__PURE__ */ React10.createElement("p", { key: event.seq }, event.message)), /* @__PURE__ */ React10.createElement("p", null, "Saved folders are separate from the disk usage above. Check for unpublished work before removing them. ", /* @__PURE__ */ React10.createElement(Doc, { topic: "restart" }, "Recover local work"))),
    /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement("div", null, /* @__PURE__ */ React10.createElement("small", null, "Current step \xB7 Route / step"), /* @__PURE__ */ React10.createElement(CardStep, { row, onStep: selectStep })), row.run_state ? /* @__PURE__ */ React10.createElement(Tag, { value: row.run_state }, runTitle(row)) : /* @__PURE__ */ React10.createElement("small", null, "No active run"), /* @__PURE__ */ React10.createElement("div", null, /* @__PURE__ */ React10.createElement("small", null, "Last outcome \xB7 Route / step"), /* @__PURE__ */ React10.createElement(CardStep, { row, outcome: true, onStep: selectStep })), row.hold && /* @__PURE__ */ React10.createElement(Tag, { value: row.hold })),
    /* @__PURE__ */ React10.createElement(
      Captured,
      {
        row,
        events: data.events,
        target: selected?.generation === row.generation ? selected : void 0
      }
    ),
    /* @__PURE__ */ React10.createElement(NextAction, { row, queued: data.queued.length, terminal: data.terminal }),
    !!row.plan?.children?.length && /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("h3", null, "Required work in priority order"), /* @__PURE__ */ React10.createElement("p", null, "Each item shows its current workflow details. Check the latest ", /* @__PURE__ */ React10.createElement(Doc, { topic: "planning" }, "plan"), " after reassessment."), /* @__PURE__ */ React10.createElement(SubtaskIntake, { row }), /* @__PURE__ */ React10.createElement("ol", { className: "gl-stack" }, row.plan.children.map((url) => {
      const child = state.cards.find((r) => r.source === url);
      return /* @__PURE__ */ React10.createElement("li", { key: url }, child ? /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement("button", { className: "gl-text-btn", onClick: () => open("card", { card: child.id }) }, cardLabel(child)), " ", /* @__PURE__ */ React10.createElement("small", null, cardSummary(child, state.catalog))) : /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(Link, { url }), " ", /* @__PURE__ */ React10.createElement(Tag, null, title(row.subtasks[url] || "awaiting intake"))));
    }))),
    row.parents?.map((key) => /* @__PURE__ */ React10.createElement("div", { key, className: "gl-row" }, /* @__PURE__ */ React10.createElement(CardRef, { name: state.cards.find((r) => r.id === key)?.name }), /* @__PURE__ */ React10.createElement("button", { className: "gl-text-btn", onClick: () => open("card", { card: key }) }, "Umbrella \xB7 ", state.cards.find((r) => r.id === key)?.title || "Open umbrella"))),
    row.dependencies.length > 0 && /* @__PURE__ */ React10.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React10.createElement("h3", null, "Prerequisites"), Object.entries(row.issue_dependencies || {}).map(([url, edge]) => /* @__PURE__ */ React10.createElement("div", { key: url }, /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement(Link, { url }), /* @__PURE__ */ React10.createElement(Tag, { tone: edge.verified ? "good" : "dim" }, edge.merge ? "Wait for merge" : "Issue")), /* @__PURE__ */ React10.createElement("p", null, edge.status), edge.pulls.map((link) => /* @__PURE__ */ React10.createElement("div", { key: link }, /* @__PURE__ */ React10.createElement(Link, { url: link }), edge.obstacle === link && " \xB7 needs attention")))), row.dependencies.filter((d) => !row.issue_dependencies?.[d]).map((d) => /* @__PURE__ */ React10.createElement("div", { key: d, className: "gl-row" }, /* @__PURE__ */ React10.createElement(CardRef, { name: state.cards.find((c) => c.id === d)?.name }), /* @__PURE__ */ React10.createElement("button", { className: "gl-text-btn", onClick: () => open("card", { card: d }) }, state.cards.find((c) => c.id === d)?.title || "Open prerequisite", row.waiting.includes(d) ? row.require_closed.includes(d) || currentNode(row, state.project.config)?.requires_closed ? " \xB7 waiting for closure" : " \xB7 waiting" : row.require_closed.includes(d) ? " \xB7 closed" : "")))),
    /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, live ? /* @__PURE__ */ React10.createElement(
      Button,
      {
        disabled: !!data.terminal || !!row.run || data.queued.length > 0,
        onClick: () => send("release")
      },
      "Return to workflow"
    ) : !held && !row.closed && data.sessions.length > 0 && /* @__PURE__ */ React10.createElement(Button, { onClick: () => send("take") }, "Take control"), !held && !row.run && row.stop && /* @__PURE__ */ React10.createElement(Button, { onClick: () => send("retry") }, "Retry step"), data.quiet_host_run && /* @__PURE__ */ React10.createElement(Button, { onClick: () => open("quietHost", { row, run: data.quiet_host_run }) }, "Wait for a quiet host"), !held && !row.source && !row.stop && row.destination?.wait === "delivery" && /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement(
      Button,
      {
        onClick: () => ask(
          "Approve without delivery",
          "Record your approval without merging. You\u2019ll still need to close the card after checking the result.",
          () => send("accept", { delivery: false }),
          "primary"
        )
      },
      "Approve without delivery"
    )), !held && !row.source && !row.stop && row.destination?.operation === "close" && /* @__PURE__ */ React10.createElement(
      Button,
      {
        disabled: !!row.waiting.length,
        onClick: () => ask(
          "Close card",
          "Confirm the result and release local working directories. Starting again requires a full restart.",
          () => send("close")
        )
      },
      "Close card"
    ), !held && !row.run && !row.closed && row.source && !row.acceptance && !isGoal(row) && !isReport(row) && /* @__PURE__ */ React10.createElement(
      Button,
      {
        onClick: () => confirm(
          "Track as umbrella",
          "Add the umbrella label on GitHub first. This converts the existing card to a project plan, clears the previous approval request and releases checkouts. Run history is kept.",
          "track"
        )
      },
      "Track as umbrella"
    ), !held && !row.run && !row.closed && isGoal(row) && /* @__PURE__ */ React10.createElement(
      Button,
      {
        onClick: () => confirm(
          "Request reassessment",
          "Clear the current closure decision and reassess this objective after outstanding subtasks finish. This works even if project-wide planning is off.",
          "route"
        )
      },
      "Request reassessment"
    )),
    /* @__PURE__ */ React10.createElement(
      Panel,
      {
        name: "Forum",
        sub: "Discuss this card with Staff. Keep delivery approvals on GitHub.",
        action: /* @__PURE__ */ React10.createElement(
          Button,
          {
            tone: "small",
            icon: "plus",
            onClick: () => go("Forum", { ...forumLink, create: true })
          },
          "New topic"
        )
      },
      /* @__PURE__ */ React10.createElement(Topics, { rows: data.topics.rows, compact: true }),
      data.topics.before && /* @__PURE__ */ React10.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React10.createElement(Button, { tone: "small", onClick: () => go("Forum", forumLink) }, "All topics for this card"))
    ),
    /* @__PURE__ */ React10.createElement("div", { ref: sessions, tabIndex: -1, "aria-label": "Sessions and runs", role: "region" }, /* @__PURE__ */ React10.createElement(
      Panel,
      {
        name: "Sessions and runs",
        sub: row.closed || row.hold === "parked" ? "Available history is read-only." : data.terminal ? "You can still read previous run logs here." : live ? "The card is on hold. Open a session to chat here or open the Worker\u2019s CLI in a terminal." : "View a run without pausing. Take control to freeze this card after the current turn."
      },
      /* @__PURE__ */ React10.createElement(WorkerTerminal, { detail: data }),
      data.runs.length ? /* @__PURE__ */ React10.createElement(Runs, { runs: data.runs, row }) : /* @__PURE__ */ React10.createElement(Empty, null, "No Worker has started.")
    )),
    /* @__PURE__ */ React10.createElement(Panel, { name: "History" }, /* @__PURE__ */ React10.createElement(EventList, { events: data.events }))
  );
}
function Session({ run, card, info }) {
  const { state, project, close, act, read, ask, live, go, open } = useApp();
  const [lines, show] = useState8([]);
  const [text, set] = useState8("");
  const [meta, update] = useState8(info);
  const [active, follow] = useState8(run);
  const [disconnected, offline] = useState8(false);
  const [following, auto] = useState8(true);
  const dismiss = useDismiss(
    !!text.trim(),
    close,
    "This message hasn\u2019t been queued. Discard the draft and close this session?"
  );
  const detail2 = useQuery(card ? "detail" : null, { card }, 2400);
  const disk = useQuery(card ? "workspace_usage" : null, { card }, 6e4);
  const row = detail2?.card;
  const base = detail2?.runs?.find((x) => x.id === run) || info;
  const latest = detail2?.runs?.find((x) => x.session === base?.session);
  const [watch, setWatch] = useState8(info?.purpose === "dialogue" || !info?.finish);
  const held = row?.hold === "controlled";
  const end = useRef7();
  useEffect7(() => {
    if (held && watch && latest && latest.id !== active) {
      follow(latest.id);
      update(latest);
    }
  }, [held, watch, latest?.id]);
  useEffect7(() => {
    let timer, alive = true, offset = 0;
    const refresh = async () => {
      try {
        const data = await read("session", { run: active, offset });
        if (!alive) return;
        offline(false);
        update((old) => ({ ...old, ...data.run, events: data.events }));
        const delta = data.offset - offset;
        offset = data.offset;
        if (data.items.length)
          show((old) => [...old, ...data.items.map((item) => ({ ...item, run: active }))].slice(-1500));
        if (!data.done || delta >= 128e3) timer = setTimeout(refresh, delta >= 128e3 ? 10 : 1200);
      } catch {
        if (alive) {
          offline(true);
          timer = setTimeout(refresh, 4e3);
        }
      }
    };
    refresh();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [active]);
  useEffect7(() => {
    if (following && end.current) end.current.scrollTop = end.current.scrollHeight;
  }, [lines, following]);
  const session = detail2?.sessions?.find((s) => s.id === base?.session);
  const message = () => act("say", { card, project: row.project, session: session.id, text }, () => {
    set("");
    setWatch(true);
  });
  const cfg = meta?.config;
  const owner = state.projects.find((p) => p.id === meta?.project);
  const prompt = lines.filter((x) => x.run === active && x.kind === "prompt").map((x) => x.text).join("");
  const output = lines.filter((x) => x.kind !== "prompt");
  return /* @__PURE__ */ React10.createElement(Sheet, { name: label(meta?.worker || "Session") + " \xB7 " + id(active), close: dismiss, wide: true }, row ? /* @__PURE__ */ React10.createElement("h3", null, cardLabel(row)) : meta?.card_name && /* @__PURE__ */ React10.createElement("h3", null, meta.card_name), session && /* @__PURE__ */ React10.createElement(WorkerTerminal, { detail: detail2, selected: session }), meta && /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement(Tag, { value: runState(meta) }), !!meta.awaiting_collection && /* @__PURE__ */ React10.createElement("span", null, "Reply received \xB7 awaiting scheduler"), meta.result && /* @__PURE__ */ React10.createElement("b", null, meta.result), format(meta.start, true), /* @__PURE__ */ React10.createElement("small", null, runDuration(meta, state.now))), cfg && /* @__PURE__ */ React10.createElement(
    Pairs,
    {
      items: [
        [
          "Trigger",
          meta.purpose === "dialogue" ? "Operator chat" : meta.card ? "Card \xB7 " + (meta.purpose === "resend" ? "Retry" : "Pipeline") : cfg.topic ? "Forum mention" : cfg.trigger || "Job"
        ],
        ["Scheduled job", !cfg.topic && meta.job],
        ["Due", !cfg.topic && meta.due && format(meta.due, true)],
        ["Project", projectName(state, meta.project)],
        ["Pipeline", cfg.pipeline],
        ["Position", cfg.step],
        ["Operation", cfg.definition || cfg.assignment || cfg.template_file],
        ["Captured revision", cfg.graph_revision],
        ["Harness", harnessNames[cfg.harness] || cfg.harness],
        ["Provider", cfg.provider || null],
        [
          "Model",
          meta.kind === "merge" ? null : (cfg.model || (cfg.harness === "hermes" ? "Model not recorded" : "CLI default")) + " \xB7 " + cfg.effort
        ],
        ["Revision", cfg.version],
        ["Identity", Object.values(cfg.identity || {}).join(", ") || "Hermes profile"],
        ["Session", session?.thread || meta.session],
        ["Tokens", tokenText(tokenReport(meta))],
        ["Card disk now", card ? cardDisk(disk, card) : null]
      ].filter(([, v]) => v != null)
    }
  ), (meta.message || meta.metrics?.detail) && /* @__PURE__ */ React10.createElement("div", { className: "gl-callout" }, meta.message || meta.metrics.detail), /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, row && /* @__PURE__ */ React10.createElement(Button, { tone: "small", onClick: () => open("card", { card }) }, "Open card"), cfg?.pipeline && owner?.pipelines.includes(cfg.pipeline) && /* @__PURE__ */ React10.createElement(Button, { tone: "small", onClick: () => go("Workflow", { pipeline: cfg.pipeline }, owner.id) }, "Current pipeline"), meta.job && project && Object.hasOwn(project.config.schedules, meta.job) && meta.project === project.id && /* @__PURE__ */ React10.createElement(Button, { tone: "small", onClick: () => go("Workflow", "Schedules") }, "Current schedule")), prompt && /* @__PURE__ */ React10.createElement(Help, { title: "Prompt sent to the agent" }, /* @__PURE__ */ React10.createElement("pre", { className: "gl-run-prompt", tabIndex: 0 }, prompt)), meta.events?.length > 0 && /* @__PURE__ */ React10.createElement(Help, { title: "Run events" }, /* @__PURE__ */ React10.createElement(EventList, { events: meta.events.map((x) => ({ ...x, run: null })) }))), /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement("h3", null, "Session output"), /* @__PURE__ */ React10.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React10.createElement(Check, { checked: following, onChange: auto }, "Follow latest output")), /* @__PURE__ */ React10.createElement(
    "div",
    {
      className: "gl-transcript",
      ref: end,
      role: "log",
      tabIndex: 0,
      "aria-label": "Session output",
      "aria-live": following ? "polite" : "off",
      onScroll: (e) => {
        const el = e.currentTarget;
        if (el.scrollHeight - el.scrollTop - el.clientHeight > 32) auto(false);
      }
    },
    output.length ? output.map((x, i) => /* @__PURE__ */ React10.createElement("div", { key: i }, /* @__PURE__ */ React10.createElement("span", null, format(x.at), " \xB7 ", x.kind, " \xB7 ", id(x.run)), /* @__PURE__ */ React10.createElement("pre", null, x.text))) : /* @__PURE__ */ React10.createElement("span", null, meta?.finish ? "No saved output for this run. Check the result and the card history." : "Waiting for the first output\u2026")
  ), disconnected && /* @__PURE__ */ React10.createElement("p", { role: "status" }, "Connection lost. Retrying in four seconds. Check Hermes if this continues."), meta?.config?.topic ? /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement(Button, { onClick: () => go("Forum", { topic: meta.config.topic }) }, "Open Forum topic"), /* @__PURE__ */ React10.createElement(Doc, { topic: "retention" }, "How long logs are kept")) : !card && /* @__PURE__ */ React10.createElement("p", null, meta?.job && "Scheduled runs start a new session each time. ", "This view is read-only.", " ", /* @__PURE__ */ React10.createElement(Doc, { topic: "retention" }, "How long logs are kept")), meta && !cfg?.topic && !text.trim() && (!meta.project || owner) && /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement(
    Button,
    {
      tone: "small",
      icon: "Forum",
      onClick: () => go("Forum", {
        create: true,
        to: "Technician",
        run: meta.id,
        card: row?.id,
        cardName: row?.name,
        project: meta.project
      })
    },
    "Ask Technician about this run"
  )), row && (!session || row.closed || row.hold === "parked") && /* @__PURE__ */ React10.createElement("p", null, row.hold === "parked" ? "Unpark the card before taking control." : "This run belongs to a closed or previous session. Its output is read-only."), session && !row.closed && !detail2.terminal && row.hold !== "parked" && (held ? /* @__PURE__ */ React10.createElement(React10.Fragment, null, /* @__PURE__ */ React10.createElement("p", null, /* @__PURE__ */ React10.createElement(Doc, { topic: "conversation" }, "Operator control"), " freezes automatic progression.", " ", !live ? "Check Settings \u2192 System. An active scheduler delivers queued messages." : state.projects.find((p) => p.id === row.project)?.paused ? "Resume the project to deliver messages." : "Messages run in this session after the active turn finishes and a slot is available."), detail2.queued.map((entry) => /* @__PURE__ */ React10.createElement("div", { className: "gl-row", key: entry.id }, /* @__PURE__ */ React10.createElement("small", null, "Queued for ", label(detail2.sessions.find((s) => s.id === entry.session)?.worker || "Worker"), " ", "\xB7 ", format(entry.at)), /* @__PURE__ */ React10.createElement(
    Button,
    {
      tone: "small",
      onClick: () => ask(
        "Discard message",
        "Remove the message queued at " + format(entry.at) + " before the Worker reads it? The card will stay under your control.",
        () => act("discard", { project: row.project, card, message: entry.id })
      )
    },
    "Discard message"
  ))), /* @__PURE__ */ React10.createElement(
    Input,
    {
      rows: 3,
      label: "Message this Worker",
      note: "The Worker uses the same local checkouts and can make changes. Keep credentials out of messages.",
      maxLength: 32e3,
      value: text,
      onChange: set
    }
  ), /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement(Button, { tone: "primary", onClick: message, disabled: !text.trim() }, "Queue message"), /* @__PURE__ */ React10.createElement(
    Button,
    {
      disabled: !!row.run || !!detail2.queued.length || !!text.trim(),
      onClick: () => act("card.release", { project: row.project, card })
    },
    "Return to workflow"
  ), /* @__PURE__ */ React10.createElement("small", null, text.trim() ? "Send or clear your draft before returning." : row.run || detail2.queued.length ? "Wait for all turns and messages to finish before returning." : "Closing this window leaves the card under your control."))) : /* @__PURE__ */ React10.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React10.createElement(Button, { onClick: () => act("card.take", { project: row.project, card }, () => setWatch(true)) }, "Take control"), /* @__PURE__ */ React10.createElement("small", null, "Viewing leaves the workflow running. Take control to chat with this Worker and hold the next step until you return the card."))));
}

// stats.jsx
import React12, { useRef as useRef8, useState as useState10 } from "react";

// runs.jsx
import React11, { useState as useState9, useEffect as useEffect8 } from "react";
function Runs2({ scope, journal }) {
  const { runFilters } = useApp();
  const previous = runFilters.current.get(scope);
  const filters = useState9(previous?.filters || {});
  const pages3 = useState9(previous?.pages || []);
  const eventFilter = useState9(previous?.eventFilter || "");
  const eventLimit = useState9(previous?.eventLimit || 80);
  useEffect8(() => {
    runFilters.current.set(scope, {
      filters: filters[0],
      pages: pages3[0],
      eventFilter: eventFilter[0],
      eventLimit: eventLimit[0]
    });
  }, [scope, filters[0], pages3[0], eventFilter[0], eventLimit[0]]);
  return journal ? /* @__PURE__ */ React11.createElement(Events, { scope, search: eventFilter, windowSize: eventLimit }) : /* @__PURE__ */ React11.createElement(RunHistory, { scope, search: filters, pagination: pages3 });
}
var causes = {
  card: "Card",
  dialogue: "Operator chat",
  schedule: "Schedule",
  manual: "Run now",
  idle: "Idle queue",
  evidence: "New evidence",
  incident: "Incident",
  forum: "Forum mention",
  repair: "Repair reassessment",
  template: "Template merge",
  job: "Earlier job"
};
function RunHistory({ scope, search: [filters, set], pagination: [pages3, page] }) {
  const { state, go, showLogs, open } = useApp();
  const before = pages3.at(-1);
  const result = useQuery(
    "runs",
    { project: scope, ...filters, before, limit: 60 },
    before ? 0 : 6e3,
    filters.query ? 180 : 0
  );
  const update = (patch) => {
    set(patch);
    page([]);
  };
  const boards = scope ? [state.boards[scope]] : Object.values(state.boards);
  const agents = [.../* @__PURE__ */ new Set([
    ...boards.flatMap((b) => [...b.workers, ...b.staff]),
    ...Object.keys(state.settings.staff)
  ])];
  const jobs = [...new Set(boards.flatMap((b) => b.jobs))];
  const active = new Set(state.allCards.map((c) => c.id));
  const filtering = Object.values(filters).some(Boolean);
  const move = (next) => {
    page(next);
    document.querySelector(".gl-run-feed")?.scrollIntoView({ block: "start" });
  };
  return /* @__PURE__ */ React11.createElement("div", { className: "gl-run-feed gl-stack" }, /* @__PURE__ */ React11.createElement("div", { className: "gl-row gl-history-tools" }, /* @__PURE__ */ React11.createElement(
    ListDialog,
    {
      active: filtering,
      summary: !result ? "Loading runs\u2026" : result.rows.length + (result.rows.length === 1 ? " entry \xB7 " : " entries \xB7 ") + (before ? "earlier history" : "latest first"),
      clear: () => update({})
    },
    /* @__PURE__ */ React11.createElement(FilterFields, { values: filters, change: update, fields: [
      { key: "query", label: "Find runs", type: "search", maxLength: 200, placeholder: "Card, result, job or reason" },
      { key: "worker", label: "Agent", options: [["", "All agents"], ...agents.map((k) => [k, label(k)])] },
      { key: "cause", label: "Trigger", options: [["", "All triggers"], ...Object.entries(causes)] },
      { key: "state", label: "Status", options: [
        ["", "All statuses"],
        ["active", "Active"],
        ["finished", "Finished"],
        ["failed", "Failed"],
        ["cancelled", "Cancelled"],
        ["skipped", "Skipped"]
      ] },
      { key: "scope", label: "Scope", options: [
        ["", "All scopes"],
        ["project", scope ? "This project" : "Project jobs"],
        ["installation", "Installation jobs"]
      ] },
      { key: "job", label: "Scheduled job", options: [["", "All work"], ...jobs] }
    ] })
  ), before && /* @__PURE__ */ React11.createElement(Button, { onClick: () => move([]) }, "Latest"), /* @__PURE__ */ React11.createElement(LogLink, { action: "pulse" }, "View scheduler log"), scope && /* @__PURE__ */ React11.createElement(Button, { onClick: () => go("Workflow", "Schedules", scope) }, "Check schedules"), /* @__PURE__ */ React11.createElement("div", { className: "gl-row gl-toolbar-links" }, /* @__PURE__ */ React11.createElement(Doc, { topic: "runs" }, "Find a run"), /* @__PURE__ */ React11.createElement(Doc, { topic: "retention" }, "Log retention"))), /* @__PURE__ */ React11.createElement(Panel, null, result?.rows.length > 0 ? /* @__PURE__ */ React11.createElement(
    ListTable,
    {
      region: "Run history",
      name: "Runs and skipped starts",
      className: "gl-history-table",
      rows: result.rows.map((r) => ({
        ...r,
        available: active.has(r.card) ? r.card : void 0,
        skipped: r.state === "skipped",
        explanation: r.state === "skipped" ? skipReason(r.reason) : r.reason
      })),
      rowKey: (r) => r.cursor,
      columns: [
        { label: "Time", render: (r) => /* @__PURE__ */ React11.createElement(React11.Fragment, null, /* @__PURE__ */ React11.createElement("time", { dateTime: new Date(r.at * 1e3).toISOString() }, format(r.at)), /* @__PURE__ */ React11.createElement("small", null, new Date(r.at * 1e3).toLocaleDateString())) },
        { label: "Agent", render: (r) => /* @__PURE__ */ React11.createElement(React11.Fragment, null, /* @__PURE__ */ React11.createElement("div", { className: "gl-worker" }, r.worker && /* @__PURE__ */ React11.createElement("i", { style: { background: paint(r.worker) } }), label(r.worker) || "Unknown"), /* @__PURE__ */ React11.createElement("small", null, causes[r.cause] || r.cause, !scope || !r.project ? " \xB7 " + projectName(state, r.project) : "")) },
        { label: "Card or job", render: (r) => /* @__PURE__ */ React11.createElement(React11.Fragment, null, r.card_name && /* @__PURE__ */ React11.createElement(React11.Fragment, null, /* @__PURE__ */ React11.createElement(CardRef, { name: r.card_name }), " "), r.topic ? /* @__PURE__ */ React11.createElement("button", { className: "gl-text-btn", onClick: () => go("Forum", { topic: r.topic }) }, r.title || "Open topic") : r.available ? /* @__PURE__ */ React11.createElement("button", { className: "gl-text-btn", onClick: () => open("card", { card: r.card }) }, r.title) : r.title || r.job, r.operation && (r.pipeline || r.operation !== r.job) && /* @__PURE__ */ React11.createElement("small", null, r.pipeline ? "Pipeline " + r.pipeline + " \xB7 Operation " : "", r.operation, r.step && r.step !== r.operation ? " \xB7 Step " + r.step : "")) },
        { label: "Duration", render: (r) => /* @__PURE__ */ React11.createElement(React11.Fragment, null, r.skipped ? "\u2014" : age((r.finish || state.now) - r.at)) },
        { label: "Outcome", render: (r) => /* @__PURE__ */ React11.createElement(React11.Fragment, null, /* @__PURE__ */ React11.createElement(
          Tag,
          {
            value: r.state,
            tone: r.state === "finished" && ["blocked", "decline", "stale", "more_work", "held"].includes(r.result) ? "amber" : void 0
          },
          r.awaiting_collection ? "Reply received" : r.result && r.state === "finished" ? r.result : null
        ), r.explanation && /* @__PURE__ */ React11.createElement("small", null, r.explanation)) },
        { label: "Details", render: (r) => /* @__PURE__ */ React11.createElement(React11.Fragment, null, r.id ? /* @__PURE__ */ React11.createElement(Button, { tone: "small", onClick: () => open("session", { run: r.id, project: r.project, card: r.available }) }, "View run") : r.log_id ? /* @__PURE__ */ React11.createElement(
          "button",
          {
            className: "gl-text-btn",
            onClick: () => showLogs({ entry: r.log_id, filter: r.log_action })
          },
          "View log"
        ) : /* @__PURE__ */ React11.createElement("small", null, "Log unavailable")) }
      ]
    }
  ) : /* @__PURE__ */ React11.createElement(Empty, null, !result ? "Loading history\u2026" : filtering ? "No runs match these filters." : "No runs yet. Scheduled jobs and card turns will appear here.")), /* @__PURE__ */ React11.createElement("p", null, "Times are local. The latest page updates automatically."), /* @__PURE__ */ React11.createElement(ListPages, { noun: "runs", pages: pages3, move, next: result?.before }));
}

// stats.jsx
var pct = (n) => Math.min(100, Math.max(0, n)) + "%";
var shortCount = new Intl.NumberFormat(void 0, { notation: "compact", maximumFractionDigits: 1 });
var compact = {
  Developer: "Dev",
  Reviewer: "Rev",
  GitHubManager: "GM",
  Architect: "Arch",
  Technician: "Tech",
  RepairService: "Repair"
};
var titles = {
  reason: "Reason",
  job: "Job",
  floor_mib: "Available memory floor (MiB)",
  disk_floor_mib: "Free disk floor (MiB)",
  ceiling: "CPU ceiling (%)",
  quota_window: "Codex window",
  used_percent: "Quota used (%)",
  threshold_percent: "Allowed so far (%)",
  pickup_at: "Expected pickup",
  cpu_percent: "CPU usage (%)",
  hottest_cpu_c: "Hottest CPU sensor (\xB0C)",
  temperature_limit_c: "CPU temperature limit (\xB0C)",
  disk_mib: "Hermes free disk (MiB)",
  workspace_mib: "Scratch disk free space (MiB)",
  available_mib: "Available memory (MiB)"
};
function reasonLabel(reason) {
  if (reason === "codex_quota") return "Codex quota allowance reached";
  if (reason === "codex_priority") return "Codex Workers had priority";
  if (reason === "workspace_disk") return "Low free space on the project scratch disk";
  if (reason === "workspace_unavailable") return "Project scratch directory unavailable";
  return reason === "cpu" ? "CPU" : String(reason);
}
var hours = [
  ["15m", 900],
  ["1h", 3600],
  ["6h", 21600],
  ["24h", 86400],
  ["7d", 604800],
  ["30d", 2592e3]
];
var readings = [
  ["available_mib", "Available memory", "MiB", "var(--gl-teal)", "memory_mib"],
  ["cpu_percent", "CPU", "%", "var(--gl-orange)", "cpu_percent"],
  ["disk_mib", "Free disk", "MiB", "var(--gl-purple)", "disk_mib"]
];
function runOutcome(run, detail2 = false) {
  if (runState(run) === "verifying") return tagLabel("verifying");
  return run.result || detail2 && run.message || run.state;
}
function runUsage(run, disk) {
  const usage = tokenText(tokenReport(run), " tokens");
  return run.card ? usage + " \xB7 Card disk now " + cardDisk(disk, run.card) : usage;
}
function taskHint(card, report, disk) {
  const lines = [card.name + " " + card.title, age(card.working) + " work", age(card.waiting) + " wait"];
  if (!card.deleted) lines.push(cardDisk(disk, card.id) + " disk usage");
  if (report) lines.push(tokenText(report, " tokens"));
  return lines.join("\n");
}
function Chart({ stats, points, min = 0, max, threshold = 0, caption, unit, color, areas, describe: describe2, lines, forecast }) {
  const [selected, select] = useState10();
  const span = stats.end - stats.start;
  const width = forecast ? 660 : 1e3;
  const x = (at2) => (at2 - stats.start) * width / span;
  const scale = max ?? Math.max(1, threshold, ...points.map(([, value]) => value));
  const height = 46;
  const y = (v) => 40 - 35 * (v - min) / (scale - min);
  const limit = threshold > 0 ? count(threshold) + " " + unit : null;
  const limitY = y(threshold);
  const paths = React12.useMemo(() => {
    if (areas) return areas;
    return (lines || [{ color }]).map(({ name, color: color2, dashed }) => {
      let d = "";
      let previous;
      for (const [at2, value, gapBefore, channels, maxGap = 180] of points) {
        const v = name ? channels[name] : value;
        if (v == null) {
          previous = void 0;
          continue;
        }
        if (previous == null || gapBefore || at2 - previous > maxGap) d += "M" + x(at2) + " " + y(v) + "h0.3";
        else d += "L" + x(at2) + " " + y(v);
        previous = at2;
      }
      return /* @__PURE__ */ React12.createElement(
        "path",
        {
          key: name || caption,
          d,
          fill: "none",
          stroke: color2,
          strokeWidth: "1.8",
          strokeDasharray: dashed ? "5 3" : void 0,
          vectorEffect: "non-scaling-stroke",
          strokeLinejoin: "round",
          strokeLinecap: "round"
        }
      );
    });
  }, [areas, lines, color, caption, points, stats.start, span, min, scale, width]);
  const cursor = selected == null ? -1 : Math.min(points.length - 1, selected);
  const last = points[cursor] || points.at(-1);
  const reading = describe2 ? describe2(cursor) : last ? count(Math.round(last[1] * 10) / 10) + " " + unit : "No sample";
  const stamp = last && format(last[0], !areas || span >= 86400);
  const legend = lines?.map(({ name, color: color2 }) => {
    const value = last[3][name];
    return { name, color: color2, text: name + " \xB7 " + (value == null ? "\u2014" : count(value) + " " + unit) };
  });
  const point = (e) => {
    if (!points.length) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const at2 = stats.start + (e.clientX - rect.x) * span * 1e3 / (rect.width * width);
    let best = 0;
    for (let i = 1; i < points.length; i++) {
      if (Math.abs(points[i][0] - at2) < Math.abs(points[best][0] - at2)) best = i;
    }
    select(best);
  };
  return /* @__PURE__ */ React12.createElement("div", { className: forecast ? "gl-axis-row gl-quota-forecast" : "gl-axis-row" }, /* @__PURE__ */ React12.createElement("div", null, /* @__PURE__ */ React12.createElement("b", null, caption), /* @__PURE__ */ React12.createElement("p", null, lines && !describe2 ? "Max " + reading : reading), forecast && /* @__PURE__ */ React12.createElement("div", { className: "gl-pickup-time" }, /* @__PURE__ */ React12.createElement("small", null, "Expected pickup"), /* @__PURE__ */ React12.createElement("b", null, forecast.label), /* @__PURE__ */ React12.createElement("small", null, forecast.check))), /* @__PURE__ */ React12.createElement(
    "div",
    {
      className: lines ? "gl-track gl-sensor-track" : "gl-track",
      ...points.length ? {
        role: "slider",
        tabIndex: 0,
        "aria-label": caption + " readings",
        "aria-description": forecast ? "Expected pickup " + forecast.label : limit ? "Current limit " + limit : void 0,
        "aria-valuemin": 1,
        "aria-valuemax": points.length,
        "aria-valuenow": cursor < 0 ? points.length : cursor + 1,
        "aria-valuetext": [reading, stamp, ...(legend || []).map((s) => s.text)].join(" \xB7 "),
        onPointerMove: point,
        onPointerDown: point,
        onMouseLeave: () => select(),
        onBlur: () => select(),
        onFocus: () => select((v) => v ?? points.length - 1),
        onKeyDown: (e) => {
          const i = cursor < 0 ? points.length - 1 : cursor;
          const index = {
            Home: 0,
            End: points.length - 1,
            ArrowLeft: i - 1,
            ArrowDown: i - 1,
            ArrowRight: i + 1,
            ArrowUp: i + 1,
            PageDown: i - 10,
            PageUp: i + 10
          }[e.key];
          if (index !== void 0) {
            e.preventDefault();
            select(Math.max(0, Math.min(points.length - 1, index)));
          }
        }
      } : {}
    },
    /* @__PURE__ */ React12.createElement("svg", { viewBox: `0 0 1000 ${height}`, preserveAspectRatio: "none", height, width: "100%", "aria-hidden": "true" }, limit && /* @__PURE__ */ React12.createElement(
      "line",
      {
        x1: "0",
        x2: "1000",
        y1: limitY,
        y2: limitY,
        strokeDasharray: "4 3",
        stroke: "var(--gl-red)",
        strokeOpacity: "0.6",
        strokeWidth: "1",
        vectorEffect: "non-scaling-stroke"
      }
    ), paths, forecast && /* @__PURE__ */ React12.createElement(QuotaProjection, { forecast, left: width, height, y, color })),
    forecast && /* @__PURE__ */ React12.createElement("div", { "aria-hidden": "true", className: "gl-projection-axis" }, /* @__PURE__ */ React12.createElement("span", null, "\u2212", interval(span)), /* @__PURE__ */ React12.createElement("span", { style: { left: pct(width / 10) } }, "Now"), /* @__PURE__ */ React12.createElement("span", null, "+", interval(forecast.span))),
    limit && /* @__PURE__ */ React12.createElement("span", { className: "gl-chart-limit", "aria-hidden": "true", style: { top: pct(limitY * 100 / height) } }, limit),
    cursor >= 0 && last && /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement("span", { className: "gl-marker-line", style: { left: pct(x(last[0]) / 10) } }), /* @__PURE__ */ React12.createElement(
      "span",
      {
        className: "gl-marker-note",
        style: { left: "clamp(74px," + pct(x(last[0]) / 10) + ",calc(100% - 74px))" }
      },
      stamp
    ))
  ), legend && /* @__PURE__ */ React12.createElement("div", { className: "gl-legend gl-sensors" }, legend.map(({ name, color: color2, text }) => /* @__PURE__ */ React12.createElement("span", { key: name }, /* @__PURE__ */ React12.createElement("i", { style: { background: color2 } }), text)), forecast && /* @__PURE__ */ React12.createElement("span", null, /* @__PURE__ */ React12.createElement("i", { className: "gl-pickup-key" }), "Expected pickup \xB7 in ", age(forecast.wait))));
}
function slotTracks(events) {
  const tracks = [];
  for (const run of events) {
    if (run.kind !== "run" || run.agent_type !== "worker") continue;
    const free = tracks.find((track) => (track.at(-1).finish ?? Infinity) <= run.start);
    if (free) free.push(run);
    else tracks.push([run]);
  }
  return tracks;
}
var eventClock = new Intl.DateTimeFormat(void 0, { dateStyle: "medium", timeStyle: "medium" });
var eventTime = (r) => eventClock.format(r.at * 1e3);
function actorName(actor) {
  if (!actor) return "Unknown";
  return ["operator", "scheduler", "supervisor"].includes(actor) ? title(actor) : label(actor);
}
function statusChange(r) {
  const { pipeline, step, result, destination, state, target } = r.details;
  const position = (route, node, status) => [status, [route, node].filter(Boolean).join(" / ")].filter(Boolean).join(" \xB7 ");
  return {
    change: result || r.details.cause || eventName({ kind: r.event, card: r.card }),
    from: position(pipeline, step, r.details.from_status),
    to: target || position(destination, state, r.details.to_status),
    initiator: actorName(r.initiator)
  };
}
function statusSummary(r) {
  const { change, from, to, initiator } = statusChange(r);
  const steps = [from, to].filter(Boolean).join(" \u2192 ");
  return ["Status change", change, steps, initiator].filter(Boolean).join(" \xB7 ");
}
function StatusDetails({ event }) {
  const { change, from, to, initiator } = statusChange(event);
  return /* @__PURE__ */ React12.createElement(
    Pairs,
    {
      items: [
        ["Change", change],
        ...from ? [[to ? "From" : "Step", from]] : [],
        ...to ? [["To", to]] : [],
        ["Initiated by", initiator],
        ...event.actor && event.actor !== event.initiator ? [["Recorded by", actorName(event.actor)]] : [],
        ...event.run ? [["Run", event.run]] : []
      ]
    }
  );
}
function standaloneRun(r) {
  return r.kind === "run" && !r.project && r.agent_type === "worker" && !r.card && !r.job;
}
function TimelineList({ stats, projects, select }) {
  const [q, set] = useState10("");
  const [limit, more] = useState10(40);
  const cards = new Map(stats.lanes.map((c) => [c.id, c]));
  const projectNames = new Map(projects.map((p) => [p.id, p.name]));
  const rows = stats.timeline.map((r) => {
    const source = standaloneRun(r) ? "Standalone Ollama" : cardLabel(cards.get(r.card)) || r.job || label(r.worker) || "Installation";
    const project = r.project ? projectNames.get(r.project) || "Previous project" : "Installation";
    const summary = r.kind === "run" ? [label(r.worker), runOutcome(r), runDuration(r, stats.now), runUsage(r, stats.disk)].join(" \xB7 ") : r.kind === "status" ? statusSummary(r) : (r.kind === "skip" ? "Skipped" : "Launch refused") + " \xB7 " + skipReason(r.reason);
    return { r, source, project, summary };
  }).sort((a, b) => b.r.at - a.r.at).filter(
    (row) => matchesSearch(q, row.source, row.r.card, row.project, row.summary)
  );
  return /* @__PURE__ */ React12.createElement(
    Panel,
    {
      name: "Timeline events",
      sub: "Newest first. Inspect a status change, a run and its session, or a reason work did not start.",
      action: /* @__PURE__ */ React12.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React12.createElement(
        SearchFilter,
        {
          label: "Find a timeline event",
          placeholder: "Agent, card, change or reason",
          summary: rows.length + " events",
          value: q,
          change: (value) => {
            set(value);
            more(40);
          }
        }
      ))
    },
    /* @__PURE__ */ React12.createElement("div", { className: "gl-timeline-events" }, rows.slice(0, limit).map(({ r, source, project, summary }, i) => /* @__PURE__ */ React12.createElement("div", { key: r.id || r.at + "-" + i, className: "gl-line" }, /* @__PURE__ */ React12.createElement("time", null, eventTime(r)), /* @__PURE__ */ React12.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React12.createElement("b", null, source), /* @__PURE__ */ React12.createElement("p", null, project, " \xB7 ", summary)), /* @__PURE__ */ React12.createElement(
      Button,
      {
        "aria-label": "Inspect " + source + " \xB7 " + summary + " \xB7 " + eventTime(r),
        onClick: () => select(r)
      },
      "Inspect"
    ))), !rows.length && /* @__PURE__ */ React12.createElement(Empty, null, q ? "Clear the filter or try a different term." : "No events here. Choose a longer interval or check Schedules."), rows.length > limit && /* @__PURE__ */ React12.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React12.createElement(Button, { onClick: () => more(limit + 40) }, "Show more events")))
  );
}
function interval(seconds) {
  if (seconds % 86400 === 0) return seconds / 86400 + "d";
  if (seconds % 3600 === 0) return seconds / 3600 + "h";
  if (seconds % 60 === 0) return seconds / 60 + "m";
  return age(seconds);
}
function TokenChart({ stats, color }) {
  const { points, series, width } = tokenUsage(stats);
  const gap = incompleteTokens(stats.usage) ? " \xB7 incomplete" : "";
  const max = Math.max(1, ...points.map(([, total]) => total));
  const baseline = new Float64Array(points.length);
  const areas = [];
  for (const [agent, values] of series) {
    let path = "";
    const dx = 1e3 / points.length;
    values.forEach((value, i) => {
      if (!value) return;
      const height = 35 * value / max;
      path += "M" + i * dx + " " + (40 - baseline[i]) + "v-" + height + "h" + dx + "v" + height + "Z";
      baseline[i] += height;
    });
    areas.push(/* @__PURE__ */ React12.createElement("path", { key: agent, fill: color(agent), d: path }));
  }
  const amount = (n) => count(Math.round(n * 10) / 10);
  function describe2(i) {
    if (!points.length) return "No token totals" + gap;
    if (i < 0) return "\u2248 " + amount(points.reduce((sum, p) => sum + p[1], 0)) + " tokens in view" + gap;
    const parts = [...series].filter(([, values]) => values[i] > 0).map(([agent, values]) => label(agent) + " " + amount(values[i]));
    return [amount(points[i][1]) + " tokens", ...parts].join(" \xB7 ") + gap;
  }
  return /* @__PURE__ */ React12.createElement(
    Chart,
    {
      stats,
      points,
      caption: "Estimated tokens per " + interval(width),
      describe: describe2,
      areas
    }
  );
}
var pickupTime = new Intl.DateTimeFormat(void 0, {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit"
});
function quotaForecast(stats, key, window2, allowance) {
  const schedule = stats.codex_schedule;
  if (!allowance || schedule?.quota_window !== key || schedule.pickup_at <= stats.now) return;
  const wait = schedule.pickup_at - stats.now;
  const span = [300, 900, 1800, 3600, 7200, 14400, 21600, 43200, 86400, 172800, 345600, 604800].find((seconds) => seconds >= wait * 1.05) ?? Math.ceil(wait * 1.05 / 86400) * 86400;
  const label2 = pickupTime.format(schedule.pickup_at * 1e3);
  const check = schedule.next_check_at <= stats.now ? "Recheck due" : "Next check " + format(schedule.next_check_at);
  const duration2 = window2?.minutes * 60;
  const reset = window2?.resets_at - stats.now;
  const allowed = (seconds) => allowance * (1 + (seconds - reset) / duration2);
  const projection = window2?.threshold != null && reset > 0 ? { used: 100 - window2.remaining, end: Math.min(reset, span), allowed } : null;
  return { wait, span, label: label2, check, projection };
}
function QuotaProjection({ forecast, left, height, y, color }) {
  const { span, wait, projection } = forecast;
  const x = (seconds) => left + seconds * (1e3 - left) / span;
  const bar = x(wait);
  return /* @__PURE__ */ React12.createElement("g", null, /* @__PURE__ */ React12.createElement("rect", { x: left, y: "0", width: 1e3 - left, height, fill: "var(--tint)" }), projection && /* @__PURE__ */ React12.createElement("g", { strokeWidth: "1.5", strokeDasharray: "3 4" }, /* @__PURE__ */ React12.createElement(
    "line",
    {
      x1: left,
      x2: x(projection.end),
      y1: y(projection.used),
      y2: y(projection.used),
      stroke: color,
      vectorEffect: "non-scaling-stroke"
    }
  ), /* @__PURE__ */ React12.createElement(
    "line",
    {
      x1: left,
      x2: x(projection.end),
      y1: y(projection.allowed(0)),
      y2: y(projection.allowed(projection.end)),
      stroke: "var(--gl-red)",
      vectorEffect: "non-scaling-stroke"
    }
  )), /* @__PURE__ */ React12.createElement(
    "line",
    {
      className: "gl-pickup-bar",
      x1: bar,
      x2: bar,
      y1: "0",
      y2: height,
      stroke: "var(--accent)",
      strokeWidth: "3",
      vectorEffect: "non-scaling-stroke"
    }
  ));
}
function QuotaCharts({ stats, allowance, pollMinutes }) {
  const samples = stats.samples;
  if (!stats.codex_schedule && !samples.some((s) => s.quotas?.codex)) return null;
  return /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement("div", { className: "gl-group" }, allowance ? "Codex quota used \xB7 shared \xB7 " + count(allowance) + "% allowance" : "Codex quota remaining \xB7 shared"), ["primary", "secondary"].map((key) => {
    const points = [];
    let minutes, reset, latest;
    let max = 100;
    let missing = false;
    for (const sample of samples) {
      if (!sample.quotas?.codex) continue;
      const window2 = sample.quotas?.codex?.[key];
      latest = window2;
      if (window2?.remaining == null) {
        missing = true;
        continue;
      }
      const gap = missing || minutes !== window2.minutes || reset !== window2.resets_at;
      const values = { Used: 100 - window2.remaining, "Allowed so far": window2.threshold };
      const cadence = sample.poll_seconds ?? (pollMinutes || 1) * 60;
      points.push([sample.at, window2.remaining, gap, values, cadence + 15]);
      max = Math.max(max, window2.threshold ?? 0);
      reset = window2.resets_at;
      minutes = window2.minutes;
      missing = false;
    }
    const forecast = quotaForecast(stats, key, latest, allowance);
    if (!points.length && key === "secondary" && !forecast) return null;
    const duration2 = minutes && interval(minutes * 60);
    const color = key === "primary" ? "var(--gl-blue)" : "var(--gl-green)";
    const paced = allowance > 0 && points.length > 0;
    const projected = forecast?.projection;
    if (projected) max = Math.max(max, projected.allowed(projected.end));
    return /* @__PURE__ */ React12.createElement(
      Chart,
      {
        key,
        stats,
        points,
        caption: "Codex " + key + (duration2 ? " \xB7 " + duration2 : ""),
        forecast,
        unit: "%",
        color,
        max,
        lines: paced ? [
          { name: "Used", color },
          { name: "Allowed so far", color: "var(--gl-red)", dashed: true }
        ] : void 0,
        describe: paced ? (i) => count(points.at(i)[1]) + " % remaining" : void 0
      }
    );
  }));
}
function TemperatureChart({ stats, threshold }) {
  const sensors = /* @__PURE__ */ new Map();
  const points = [];
  let min = 0;
  let missing = false;
  for (const { at: at2, cpu_temperatures_c: readings2 } of stats.samples) {
    if (!readings2 || !Object.keys(readings2).length) {
      missing = true;
      continue;
    }
    const values = Object.values(readings2);
    min = Math.min(min, ...values);
    points.push([at2, Math.max(...values), missing, readings2]);
    missing = false;
    for (const name of Object.keys(readings2)) {
      if (!sensors.has(name)) {
        const color = "hsl(" + (sensors.size * 137.5 + 205) % 360 + " 65% 45%)";
        sensors.set(name, { name, color });
      }
    }
  }
  if (!points.length) return null;
  return /* @__PURE__ */ React12.createElement(
    Chart,
    {
      stats,
      points,
      min,
      lines: [...sensors.values()],
      caption: "CPU temperature",
      unit: "\xB0C",
      threshold
    }
  );
}
function HealthCharts({ stats, projects, limits: limits2 }) {
  const disks = /* @__PURE__ */ new Map();
  for (const sample of stats.samples) {
    for (const [device, disk] of Object.entries(sample.workspace_disks || {})) {
      const owners = projects.filter((p) => disk.projects.includes(p.id));
      if (!owners.length) continue;
      if (!disks.has(device)) disks.set(device, { names: /* @__PURE__ */ new Set(), points: [] });
      const series = disks.get(device);
      owners.forEach((p) => series.names.add(p.name));
      series.points.push([sample.at, disk.free_mib]);
    }
  }
  return /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement("div", { className: "gl-group" }, "Machine health \xB7 shared"), !stats.samples.length && /* @__PURE__ */ React12.createElement("p", null, "No measurements in this interval. Look at Settings \u2192 System for the scheduler and retention limits."), readings.map(([key, name, unit, color, limit]) => {
    const points = stats.samples.map((r) => [r.at, r[key]]).filter((r) => r[1] != null);
    return /* @__PURE__ */ React12.createElement(
      Chart,
      {
        key,
        stats,
        points,
        caption: disks.size && key === "disk_mib" ? "Hermes free disk" : name,
        unit,
        color,
        threshold: limits2[limit],
        max: key === "cpu_percent" ? 100 : void 0
      }
    );
  }), [...disks].map(([device, { names: names3, points }]) => /* @__PURE__ */ React12.createElement(
    Chart,
    {
      key: device,
      stats,
      points,
      caption: "Scratch disk free space \xB7 " + [...names3].join(", ") + (disks.size > 1 ? " \xB7 " + device : ""),
      unit: "MiB",
      color: "var(--gl-teal)",
      threshold: limits2.disk_mib
    }
  )), /* @__PURE__ */ React12.createElement(TemperatureChart, { stats, threshold: limits2.cpu_temperature_c }));
}
function TimelineGroup({ name, project, folded, onToggle, children }) {
  const Heading2 = project ? "h5" : "h4";
  const label2 = project ? name + " \xB7 " + project : name;
  return /* @__PURE__ */ React12.createElement("div", { className: project ? "gl-timeline-section" : "gl-timeline-group" }, /* @__PURE__ */ React12.createElement(Heading2, null, /* @__PURE__ */ React12.createElement(
    "button",
    {
      type: "button",
      className: "gl-text-btn gl-fold",
      "aria-label": label2,
      title: label2,
      "aria-expanded": !folded,
      onClick: onToggle
    },
    /* @__PURE__ */ React12.createElement(Icon, { name: "right" }),
    /* @__PURE__ */ React12.createElement("span", { className: "gl-truncate" }, name)
  )), !folded && children());
}
function TimelineProject({ project, stats, folded, onFold, lane, track }) {
  const events = stats.timeline.filter((r) => r.project === project.id);
  function toggle(section2) {
    onFold({ ...folded, [section2]: !folded[section2] });
  }
  function section(name, rows) {
    return /* @__PURE__ */ React12.createElement(TimelineGroup, { name, project: project.name, folded: folded[name], onToggle: () => toggle(name) }, rows);
  }
  function taskRows() {
    const tasks = stats.lanes.filter((r) => r.project === project.id && (!stats.runningOnly || r.running_worker));
    if (!tasks.length) {
      return /* @__PURE__ */ React12.createElement("p", null, stats.runningOnly ? "No cards in this interval are running now." : "No cards in this interval.");
    }
    return tasks.map((row) => lane(events.filter((r) => r.card === row.id), row.title, row));
  }
  function runRows() {
    const jobs = /* @__PURE__ */ new Set();
    for (const row of [...stats.jobs, ...events]) {
      if (row.project === project.id && row.job) jobs.add(row.job);
    }
    if (!jobs.size) {
      return project.id ? /* @__PURE__ */ React12.createElement("p", null, "No scheduled runs in this interval.") : /* @__PURE__ */ React12.createElement("p", null, "No installation Staff activity in this interval.");
    }
    return [...jobs].map((name) => {
      const rows = events.filter((r) => r.job === name);
      return lane(rows, name, null, rows.some((r) => r.config?.topic) ? null : "Schedule");
    });
  }
  function slotRows() {
    const slots = slotTracks(events);
    return /* @__PURE__ */ React12.createElement("div", { className: "gl-axis-row" }, /* @__PURE__ */ React12.createElement("div", null, /* @__PURE__ */ React12.createElement("b", null, "Worker slots"), /* @__PURE__ */ React12.createElement("p", null, "Peak ", slots.length, " \xB7 Limit ", project.slots), slots.map((runs, i) => /* @__PURE__ */ React12.createElement("small", { key: i }, slots.length > 1 && "Track " + (i + 1) + " \xB7 ", tokenText(laneTokens(runs), " tokens")))), /* @__PURE__ */ React12.createElement("div", { className: "gl-slot-tracks" }, slots.map((runs, i) => track("Worker slots \xB7 " + (i + 1), runs, { slot: true })), !slots.length && /* @__PURE__ */ React12.createElement("div", { className: "gl-track" })));
  }
  return /* @__PURE__ */ React12.createElement(TimelineGroup, { name: project.name, folded: folded.project, onToggle: () => toggle("project") }, () => project.id ? /* @__PURE__ */ React12.createElement(React12.Fragment, null, section("Tasks", taskRows), section("Runs", runRows), section("Stats", slotRows)) : runRows());
}
function agentColors(usage) {
  const colors = /* @__PURE__ */ new Map();
  let custom = 0;
  for (const { worker } of usage) {
    if (colors.has(worker)) continue;
    const color = Object.hasOwn(names, worker) ? paint(worker) : "hsl(" + (custom++ * 137.5 + 325) % 360 + " 60% 41%)";
    colors.set(worker, color);
  }
  return colors;
}
function TimelineGraph({ stats, projects, folded, setFolded, select, showGroup, onTaskFocus }) {
  const { open, state } = useApp();
  const colors = agentColors(stats.usage);
  const color = (agent) => colors.get(agent);
  const standalone = stats.timeline.filter(standaloneRun);
  const titlesByCard = new Map(stats.lanes.map((c) => [c.id, cardLabel(c)]));
  const span = stats.end - stats.start;
  const x = (at2) => (at2 - stats.start) * 100 / span;
  const position = (start, end) => ({
    left: pct(x(start)),
    width: pct(x(Math.min(stats.end, end)) - x(Math.max(stats.start, start)))
  });
  const tick = (at2) => new Date(at2 * 1e3).toLocaleString(
    void 0,
    span >= 604800 ? { month: "short", day: "numeric" } : { hour: "2-digit", minute: "2-digit" }
  );
  const axis = [0, 0.25, 0.5, 0.75, 1];
  function inspect(e, name, events) {
    const rect = e.currentTarget.getBoundingClientRect();
    const time = stats.start + (e.clientX - rect.left) * span / rect.width;
    const radius = 14 * span / rect.width;
    const near = e.detail === 0 ? events : events.filter((r) => {
      const end = r.kind === "run" ? r.finish ?? stats.now : r.at;
      return time + radius >= r.at && time - radius <= end;
    });
    const choices2 = near.length ? near : events;
    if (choices2.length === 1) select(choices2[0]);
    else showGroup({ name, events: choices2 });
  }
  function track(name, events, { card, slot: slot2 } = {}) {
    return /* @__PURE__ */ React12.createElement("div", { className: "gl-track", key: name }, card && /* @__PURE__ */ React12.createElement("div", { className: "gl-wait", style: position(card.from, card.to) }), !!events.length && /* @__PURE__ */ React12.createElement(
      "button",
      {
        type: "button",
        className: "gl-lane-events",
        title: "Inspect " + name,
        onClick: (e) => inspect(e, name, events)
      },
      /* @__PURE__ */ React12.createElement("span", { className: "gl-sr" }, "Inspect lane ", name, " \xB7 ", events.length, " ", events.length === 1 ? "event" : "events"),
      events.map((r, i) => {
        if (r.kind === "status") {
          return /* @__PURE__ */ React12.createElement(
            "span",
            {
              key: "status-" + r.seq,
              className: "gl-block status",
              title: statusSummary(r) + " \xB7 " + eventTime(r),
              style: { left: pct(x(r.at)) }
            }
          );
        }
        const run = r.kind === "run";
        const source = slot2 && (titlesByCard.get(r.card) || r.job || "Previous card");
        const short = Object.hasOwn(compact, r.worker) ? compact[r.worker] : r.worker;
        const report = run && tokenReport(r);
        const measured = report && report.tokens != null;
        const text = (source ? source + " \xB7 " : "") + (run ? label(r.worker) + " \xB7 " + runDuration(r, stats.now) + " \xB7 " + runUsage(r, stats.disk) : title(r.kind) + " \xB7 " + reasonLabel(r.reason)) + " \xB7 " + eventTime(r);
        return /* @__PURE__ */ React12.createElement(
          "span",
          {
            key: r.id || i,
            className: "gl-block " + r.kind + (r.finish != null ? "" : " live") + (measured ? " measured" : ""),
            title: text,
            style: run ? { ...position(r.start, r.finish ?? stats.now), "--agent": color(r.worker) } : { left: pct(x(r.at)) }
          },
          run && /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement("span", null, measured && tokenText(report, " tokens") + " \xB7 ", label(r.worker), source && " \xB7 " + source, r.card && " \xB7 Disk now " + cardDisk(stats.disk, r.card)), /* @__PURE__ */ React12.createElement("span", { className: "gl-short-role" }, measured ? /* @__PURE__ */ React12.createElement(React12.Fragment, null, shortCount.format(report.tokens), report.token_status !== "complete" && "?", /* @__PURE__ */ React12.createElement("b", null, " ", short)) : source || short))
        );
      })
    ));
  }
  function lane(events, name, card, source = "Schedule") {
    const report = laneTokens(events);
    const hint = card && taskHint(card, report, stats.disk);
    const progress = card && !card.deleted && cardSummary(card, state.catalog);
    return /* @__PURE__ */ React12.createElement(
      "div",
      {
        className: card ? "gl-axis-row gl-task-row" : "gl-axis-row",
        key: card ? card.id : "job-" + name,
        onFocus: card && stats.runningOnly ? onTaskFocus : void 0
      },
      /* @__PURE__ */ React12.createElement("div", { className: "gl-lane-name" }, card ? /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement("div", { className: "gl-task-label" }, /* @__PURE__ */ React12.createElement(CardRef, { name: card.name }), card.deleted ? /* @__PURE__ */ React12.createElement("b", { className: "gl-truncate", title: hint }, name) : /* @__PURE__ */ React12.createElement(
        "button",
        {
          className: "gl-text-btn gl-truncate",
          title: hint,
          onClick: () => open("card", { card: card.id, project: card.project })
        },
        name
      )), progress && /* @__PURE__ */ React12.createElement("p", { className: "gl-truncate", title: progress }, progress)) : /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement("b", { title: name }, name), source && /* @__PURE__ */ React12.createElement("p", null, source)), report && /* @__PURE__ */ React12.createElement("small", null, tokenText(report, " tokens"))),
      track(cardLabel(card) || name, events, { card })
    );
  }
  return /* @__PURE__ */ React12.createElement(
    Panel,
    {
      name: "Timeline",
      sub: "Select a block or mark for details. Focus a lane and press Enter to inspect its events."
    },
    /* @__PURE__ */ React12.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React12.createElement(Help, { title: "How do I read this timeline?" }, /* @__PURE__ */ React12.createElement("p", null, "Select a project name on the left to fold or expand it. Within each project, use Tasks for cards, Runs for scheduled jobs and Stats for Worker slots. Press Enter or Space to toggle a heading. Use Shared statistics to hide or show token estimates, remaining quota and machine health together. Folding leaves token totals unchanged."), /* @__PURE__ */ React12.createElement("p", null, "Thin lines on a task mark status changes. Inspect one to see what changed and who initiated it. Stripes mark waiting time, diamonds mark refused starts and orange lines mark skipped schedules. Overlapping Workers appear on separate tracks. Folding Tasks or Runs keeps their runs in Stats. Staff use no slots."), /* @__PURE__ */ React12.createElement("p", null, "The second line shows the latest outcome, destination and status, even in a past interval. Select the card name to copy it. Hover over the title for work and wait times, disk usage and tokens for whole runs overlapping this interval. Card disk shows the latest size of the whole card scratch directory across all Workers, even when viewing an earlier run."), /* @__PURE__ */ React12.createElement("p", null, "Lane counts include whole overlapping runs. Press Enter on a lane to inspect each turn. A question mark flags an incomplete or uncertain count in a short block. Token areas estimate consumption by spreading each reported total evenly over its run. Colors stack when agents overlap. Runs without reports are omitted. Codex percentages show the quota left in each account window. With an allowance in Settings \u2192 System, compare usage with the dashed red line showing how much is allowed so far. While waiting, the shaded area has its own time scale starting now. The vertical bar marks the expected pickup across all windows if usage stays unchanged. Each check can move it."), /* @__PURE__ */ React12.createElement("p", null, "Machine charts show the latest value in the interval. Dashed red lines start with the current limits from Settings \u2192 System, even in earlier intervals. Point, tap or focus a chart and use the arrow keys to inspect readings. Home and End go to the first and last values. When CPU sensors are available, the temperature chart shows each sensor and reports the hottest reading at the selected time."))),
    !stats.timeline.length && /* @__PURE__ */ React12.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React12.createElement("p", null, "No events here yet. Try a longer interval or check the project\u2019s schedules.")),
    /* @__PURE__ */ React12.createElement("div", { className: "gl-legend" }, [...colors.keys()].map((name) => /* @__PURE__ */ React12.createElement("span", { key: name }, /* @__PURE__ */ React12.createElement("i", { style: { background: color(name) } }), label(name))), /* @__PURE__ */ React12.createElement("span", null, /* @__PURE__ */ React12.createElement("i", { className: "gl-stripe" }), "Waiting"), /* @__PURE__ */ React12.createElement("span", null, /* @__PURE__ */ React12.createElement("i", { className: "gl-status" }), "Status change"), /* @__PURE__ */ React12.createElement("span", null, /* @__PURE__ */ React12.createElement("i", { className: "gl-ref" }), "Refused"), /* @__PURE__ */ React12.createElement("span", null, /* @__PURE__ */ React12.createElement("i", { className: "gl-skip" }), "Skipped")),
    /* @__PURE__ */ React12.createElement("div", { className: "gl-scroll", tabIndex: 0, role: "region", "aria-label": "Timeline and resource charts" }, /* @__PURE__ */ React12.createElement("div", { className: "gl-timeline" }, /* @__PURE__ */ React12.createElement("div", { className: "gl-axis-row gl-axis" }, /* @__PURE__ */ React12.createElement("div", null, "Local time"), /* @__PURE__ */ React12.createElement("div", null, axis.map((n) => /* @__PURE__ */ React12.createElement("time", { key: n, style: { left: pct(100 * n), transform: "translateX(-" + 100 * n + "%)" } }, tick(stats.start + span * n))))), projects.map((proj) => /* @__PURE__ */ React12.createElement(
      TimelineProject,
      {
        key: proj.id,
        project: proj,
        stats,
        folded: folded[proj.id] || {},
        onFold: (next) => setFolded({ ...folded, [proj.id]: next }),
        lane,
        track
      }
    )), !!standalone.length && lane(standalone, "Standalone Ollama", null, "Installation"), /* @__PURE__ */ React12.createElement(
      TimelineGroup,
      {
        name: "Shared statistics",
        folded: folded.shared,
        onToggle: () => setFolded({ ...folded, shared: !folded.shared })
      },
      () => /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement(TokenChart, { stats, color }), /* @__PURE__ */ React12.createElement(
        QuotaCharts,
        {
          stats,
          allowance: state.settings.codex_allowance_percent,
          pollMinutes: state.cron.minutes
        }
      ), /* @__PURE__ */ React12.createElement(HealthCharts, { stats, projects, limits: state.settings }))
    )))
  );
}
function Timeline({ stats: data, projects, list, folded, setFolded, project, runningOnly, runningFilter }) {
  const { open } = useApp();
  const disk = useQuery("workspace_usage", { project }, 6e4);
  const stats = { ...data, disk, runningOnly };
  const [selected, select] = useState10();
  const [group, showGroup] = useState10();
  const onTaskFocus = useFocusFallback(runningFilter);
  return /* @__PURE__ */ React12.createElement(React12.Fragment, null, list ? /* @__PURE__ */ React12.createElement(TimelineList, { stats, projects, select }) : /* @__PURE__ */ React12.createElement(
    TimelineGraph,
    {
      stats,
      projects,
      folded,
      setFolded,
      select,
      showGroup,
      onTaskFocus
    }
  ), group && /* @__PURE__ */ React12.createElement(Sheet, { name: "Events \xB7 " + group.name, close: () => showGroup() }, /* @__PURE__ */ React12.createElement(TimelineList, { stats: { ...stats, timeline: group.events }, projects, select })), selected && /* @__PURE__ */ React12.createElement(
    Sheet,
    {
      name: selected.worker ? label(selected.worker) : selected.kind === "status" ? "Status change" : selected.kind === "refusal" ? "Launch refused" : "Occurrence skipped",
      close: () => select()
    },
    /* @__PURE__ */ React12.createElement("p", null, eventTime(selected), " \xB7", " ", standaloneRun(selected) ? "Installation \xB7 Standalone Ollama" : /* @__PURE__ */ React12.createElement(React12.Fragment, null, projects.find((p) => p.id === selected.project)?.name || "Previous project", " \xB7", " ", cardLabel(stats.lanes.find((c) => c.id === selected.card)) || selected.job || label(selected.worker))),
    (selected.kind === "refusal" || selected.kind === "skip") && /* @__PURE__ */ React12.createElement("div", { className: "gl-advice" }, skipReason(selected.reason), " ", selected.kind === "refusal" ? "Review machine limits in Settings \u2192 System." : "There is no backlog. Check Schedules to request a new run."),
    /* @__PURE__ */ React12.createElement("div", { className: "gl-pad" }, selected.kind === "run" ? /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement(
      Pairs,
      {
        items: [
          ["Run", selected.id],
          ["Outcome", runOutcome(selected, true)],
          ["Duration", runDuration(selected, stats.now)],
          ["Tokens", tokenText(tokenReport(selected))],
          ...selected.card ? [["Card disk now", cardDisk(disk, selected.card)]] : [],
          ["Purpose", title(selected.purpose)],
          ["Model", selected.config.model || "Default"],
          ["Reasoning", selected.config.effort],
          ["Harness", selected.config.harness],
          ["Revision", selected.config.version],
          [
            "Identity",
            Object.values(selected.config.identity || {}).join(", ") || "Hermes profile"
          ]
        ]
      }
    ), /* @__PURE__ */ React12.createElement("div", null, /* @__PURE__ */ React12.createElement(
      Button,
      {
        onClick: () => open("session", {
          run: selected.id,
          info: selected,
          project: selected.project,
          card: stats.lanes.find((x) => x.id === selected.card && !x.deleted)?.id
        })
      },
      "View session"
    ))) : selected.kind === "status" ? /* @__PURE__ */ React12.createElement(StatusDetails, { event: selected }) : /* @__PURE__ */ React12.createElement(
      Pairs,
      {
        items: Object.entries(selected.details || { reason: selected.reason, job: selected.job }).filter(([, v]) => v != null).map(([k, v]) => [
          titles[k] || k,
          k === "reason" ? reasonLabel(v) : k === "pickup_at" ? pickupTime.format(v * 1e3) : String(v)
        ])
      }
    ))
  ));
}
var usageMetrics = [
  ["runs", "Runs", count],
  ["seconds", "Working", age],
  ["tokens", "Tokens", count],
  ["cost", "Cost", (value) => value == null ? "\u2014" : value.toFixed(3)],
  ["changes", "Rework", count],
  ["retries", "Resends", count]
];
var percent = new Intl.NumberFormat(void 0, { style: "percent", maximumFractionDigits: 1 });
function shareLabel(share) {
  if (share < 1e-3) return "<" + percent.format(1e-3);
  if (share > 0.999 && share < 1) return ">" + percent.format(0.999);
  return percent.format(share);
}
function UsagePie({ usage, colors, metric, name, formatValue }) {
  const amounts = /* @__PURE__ */ new Map();
  for (const row of usage) {
    const value = row[metric];
    if (value > 0) amounts.set(row.worker, (amounts.get(row.worker) || 0) + value);
  }
  if (!amounts.size) return null;
  const total = [...amounts.values()].reduce((sum, value) => sum + value, 0);
  let offset = 0;
  const stops = [];
  const legend = [];
  for (const [worker, value] of amounts) {
    const color = colors.get(worker);
    const start = offset;
    offset += value;
    stops.push(`${color} ${pct(100 * start / total)} ${pct(100 * offset / total)}`);
    legend.push(
      /* @__PURE__ */ React12.createElement("li", { key: worker }, /* @__PURE__ */ React12.createElement("i", { style: { background: color } }), /* @__PURE__ */ React12.createElement("span", null, label(worker)), /* @__PURE__ */ React12.createElement("small", null, formatValue(value)), /* @__PURE__ */ React12.createElement("b", null, shareLabel(value / total)))
    );
  }
  return /* @__PURE__ */ React12.createElement("figure", { "aria-label": name }, /* @__PURE__ */ React12.createElement("figcaption", null, name, " \xB7 ", formatValue(total), metric === "tokens" && incompleteTokens(usage) && " \xB7 incomplete"), /* @__PURE__ */ React12.createElement(
    "div",
    {
      className: "gl-pie",
      "aria-hidden": "true",
      style: { background: `conic-gradient(${stops.join(",")})` }
    }
  ), /* @__PURE__ */ React12.createElement("ul", null, legend));
}
function Usage({ stats }) {
  const { state } = useApp();
  const colors = agentColors(stats.usage);
  const incomplete = incompleteTokens(stats.usage);
  const skipped = stats.occurrences.filter((x) => x.outcome === "skipped");
  const pn = (p) => projectName(state, p);
  return /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement(
    Panel,
    {
      name: "Agent usage",
      sub: "Charts combine agents with the same name across projects. Working time counts only the selected interval. Tokens and costs include available reports for entire runs that overlap it. A dash means cost was unavailable."
    },
    incomplete && /* @__PURE__ */ React12.createElement("div", { className: "gl-token-warning gl-advice", role: "status" }, /* @__PURE__ */ React12.createElement("b", null, "Token totals and shares are incomplete."), " Only available counts are included. Check Events for missing, partial, unknown or pending reports."),
    !!stats.usage.length && /* @__PURE__ */ React12.createElement("div", { className: "gl-usage-pies" }, usageMetrics.map(([metric, name, formatValue]) => /* @__PURE__ */ React12.createElement(
      UsagePie,
      {
        key: metric,
        usage: stats.usage,
        colors,
        metric,
        name,
        formatValue
      }
    ))),
    /* @__PURE__ */ React12.createElement(
      ListTable,
      {
        region: "Agent usage",
        name: "Agent usage by project",
        rows: stats.usage,
        rowKey: (x) => x.project + x.worker,
        columns: [
          { label: "Agent", render: (x) => /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement("b", null, label(x.worker)), /* @__PURE__ */ React12.createElement("p", null, pn(x.project))) },
          ...usageMetrics.map(([metric, label2, formatValue]) => ({
            label: label2,
            render: (row) => metric === "tokens" ? tokenText(row) : formatValue(row[metric])
          }))
        ]
      }
    ),
    stats.usage.length ? /* @__PURE__ */ React12.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React12.createElement("p", null, "Rework counts requests for changes. A resend is a retry after a missing or invalid response. An unmarked zero is a measured count.")) : /* @__PURE__ */ React12.createElement(Empty, null, "No agent runs here. Try a longer interval or check Schedules.")
  ), /* @__PURE__ */ React12.createElement(
    Panel,
    {
      name: "Time by card",
      sub: "Working time includes conversations with an operator. Waiting time is the rest of each card\u2019s life in this interval."
    },
    stats.lanes.map((c) => /* @__PURE__ */ React12.createElement("div", { key: c.id, className: "gl-line" }, /* @__PURE__ */ React12.createElement("span", { className: "gl-grow" }, cardLabel(c), /* @__PURE__ */ React12.createElement("small", null, " \xB7 ", pn(c.project))), /* @__PURE__ */ React12.createElement("div", { className: "gl-bar" }, /* @__PURE__ */ React12.createElement("i", { style: { width: pct(100 * c.working / Math.max(1, c.working + c.waiting)) } })), /* @__PURE__ */ React12.createElement("small", null, age(c.working), " work \xB7 ", age(c.waiting), " wait"))),
    !stats.lanes.length && /* @__PURE__ */ React12.createElement(Empty, null, "No cards in this interval.")
  ), /* @__PURE__ */ React12.createElement(
    Panel,
    {
      name: "Skipped occurrences \xB7 " + skipped.length,
      sub: "Showing the latest 50 skips. A skipped job waits for its next scheduled time."
    },
    !skipped.length && /* @__PURE__ */ React12.createElement(Empty, null, "No skipped jobs in this interval."),
    skipped.slice(-50).reverse().map((x) => /* @__PURE__ */ React12.createElement("div", { className: "gl-line", key: x.project + x.job + x.at }, /* @__PURE__ */ React12.createElement("span", { className: "gl-grow" }, pn(x.project), " \xB7 ", x.job), /* @__PURE__ */ React12.createElement(Tag, { value: "skipped" }), /* @__PURE__ */ React12.createElement("small", null, skipReason(x.reason)), /* @__PURE__ */ React12.createElement("small", null, format(x.at, true))))
  ));
}
function Replies({ stats, projects }) {
  const failures = stats.validation || [];
  return /* @__PURE__ */ React12.createElement(
    Panel,
    {
      name: "Invalid replies",
      sub: /* @__PURE__ */ React12.createElement(React12.Fragment, null, "Each rejected attempt is listed, including", " ", /* @__PURE__ */ React12.createElement(Doc, { topic: "preview" }, "replies corrected in the same session"), ". The outcome includes later retries. Raw replies and correction messages expire with the", " ", /* @__PURE__ */ React12.createElement(Doc, { topic: "retention" }, "diagnostic logs"), ".")
    },
    !failures.length ? /* @__PURE__ */ React12.createElement(Empty, null, "No invalid replies in this interval.") : /* @__PURE__ */ React12.createElement(
      ListTable,
      {
        region: "Invalid Worker replies",
        name: "Reply validation",
        rows: failures,
        rowKey: (r, i) => r.run + "-" + i,
        columns: [
          { label: "Attempt", render: (r) => /* @__PURE__ */ React12.createElement(React12.Fragment, null, "#", r.attempt, " \xB7 ", format(r.at, true), projects.length > 1 && /* @__PURE__ */ React12.createElement("p", null, projects.find((p) => p.id === r.project)?.name || id(r.project))) },
          { label: "Pipeline and step", render: (r) => /* @__PURE__ */ React12.createElement(React12.Fragment, null, r.pipeline ? r.pipeline + " / " + r.step : "Schedule", /* @__PURE__ */ React12.createElement("p", null, r.revision)) },
          { label: "Worker and prompt", render: (r) => /* @__PURE__ */ React12.createElement(React12.Fragment, null, r.worker, " \xB7 ", r.version, /* @__PURE__ */ React12.createElement("p", null, r.harness, " \xB7 ", r.model || "Default", " \xB7 ", r.effort)) },
          { label: "Problem", render: (r) => /* @__PURE__ */ React12.createElement(React12.Fragment, null, title(r.category), /* @__PURE__ */ React12.createElement("p", null, /* @__PURE__ */ React12.createElement("code", null, r.field))) },
          { label: "Outcome", render: (r) => /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement(Tag, { value: r.outcome }, r.outcome)) },
          { label: "Details", render: (r) => /* @__PURE__ */ React12.createElement(React12.Fragment, null, /* @__PURE__ */ React12.createElement(CardRef, { name: r.card_name }), /* @__PURE__ */ React12.createElement(RunLink, { run: r.run, card: r.card }, "View log")) }
        ]
      }
    )
  );
}
var timeWindow = new Intl.DateTimeFormat(void 0, { dateStyle: "short", timeStyle: "short" });
var tabs = ["Timeline", "Events", "Usage", "Replies", "Runs and skips", "Event journal"];
function Stats() {
  const { state, destination, projectScope: scope } = useApp();
  const [span, zoom] = useState10(21600);
  const [step, shift] = useState10(0);
  const [view, set] = useState10(destination?.tab || "Timeline");
  const [folded, setFolded] = useState10({});
  const runningFilter = useRef8();
  const [runningOnly, setRunningOnly] = useState10(!!destination?.running);
  const history = view === "Runs and skips" || view === "Event journal";
  const data = useQuery(history ? null : "stats", { project: scope, span, step }, 15e3);
  const projects = state.projects.filter((p) => !scope || scope === p.id).map((p) => ({ ...p, name: projectName(state, p.id) }));
  if (!scope) projects.push({ id: "", name: "Installation Staff" });
  return /* @__PURE__ */ React12.createElement(
    Tabs,
    {
      label: "Statistics",
      focusOnMount: !!destination?.running,
      items: tabs,
      selected: view,
      choose: set
    },
    /* @__PURE__ */ React12.createElement("h2", { className: "gl-sr" }, "Stats \xB7 ", view),
    !history && /* @__PURE__ */ React12.createElement("div", { className: "gl-row gl-time-window" }, /* @__PURE__ */ React12.createElement("div", { className: "gl-row gl-range" }, /* @__PURE__ */ React12.createElement(
      Button,
      {
        icon: "left",
        "aria-label": "Earlier",
        title: "Previous interval",
        onClick: () => shift(step + 1)
      }
    ), /* @__PURE__ */ React12.createElement(
      "select",
      {
        "aria-label": "Interval",
        value: span,
        onChange: (e) => {
          zoom(Number(e.target.value));
          shift(0);
        }
      },
      hours.map(([name, time]) => /* @__PURE__ */ React12.createElement("option", { key: time, value: time }, name))
    ), /* @__PURE__ */ React12.createElement(
      Button,
      {
        icon: "right",
        "aria-label": "Later",
        title: "Next interval",
        disabled: !step,
        onClick: () => shift(step - 1)
      }
    ), !!step && /* @__PURE__ */ React12.createElement(Button, { onClick: () => shift(0) }, "Now")), view === "Timeline" && /* @__PURE__ */ React12.createElement(Check, { inputRef: runningFilter, checked: runningOnly, onChange: setRunningOnly }, "Running tasks only"), data && /* @__PURE__ */ React12.createElement("small", null, timeWindow.formatRange(data.start * 1e3, data.end * 1e3), " \xB7 ", timeWindow.resolvedOptions().timeZone), /* @__PURE__ */ React12.createElement("div", { className: "gl-row gl-toolbar-links" }, /* @__PURE__ */ React12.createElement(Doc, { topic: "stats" }, "Guide"), /* @__PURE__ */ React12.createElement(Doc, { topic: "limits" }, "Limits"))),
    history ? /* @__PURE__ */ React12.createElement(Runs2, { key: scope, scope, journal: view === "Event journal" }) : data ? view === "Replies" ? /* @__PURE__ */ React12.createElement(Replies, { stats: data, projects }) : view !== "Usage" ? /* @__PURE__ */ React12.createElement(
      Timeline,
      {
        key: [scope, step, span].join(),
        project: scope,
        stats: data,
        projects,
        folded,
        setFolded,
        runningOnly,
        runningFilter,
        list: view === "Events"
      }
    ) : /* @__PURE__ */ React12.createElement(Usage, { stats: data }) : /* @__PURE__ */ React12.createElement(Empty, null, "Loading statistics\u2026")
  );
}

// pipeline-editor.jsx
import React20, { useEffect as useEffect13, useLayoutEffect as useLayoutEffect5, useRef as useRef12, useState as useState18 } from "react";

// document-draft.jsx
import React13, { useEffect as useEffect9, useMemo, useRef as useRef9, useState as useState11 } from "react";
var same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
var conflict = /^(?:<{7,}|={7,}|>{7,}|\|{7,})(?:[ \t].*)?\r?$/m;
function useDocument({ file, view, show, start, prepare, failure, afterSave, compatible, clear }) {
  const { project, read, perform, write, ask, announce, pending } = useApp();
  const [history, remember] = useState11();
  const [error, warn] = useState11("");
  const [task, working] = useState11("");
  const [log, diagnostic] = useState11();
  const focus = useRef9(0);
  const base = useMemo(() => start(project.config), [project.revision]);
  const empty = { form: base };
  const saving = history?.submitted === project.revision;
  const accepted = !!history?.submitted && !saving;
  const changed = history && history.revision !== project.revision;
  const initial2 = { revision: project.revision, base, entry: empty, past: [], future: [] };
  if (accepted && history.entry.raw) {
    initial2.entry = { form: base, raw: true, yaml: { ...history.entry.yaml, form: base } };
  }
  const canRefresh = changed && !accepted && !history.entry.yaml && compatible?.(history.base, base, history);
  const refreshed = canRefresh ? {
    ...history,
    base,
    revision: project.revision,
    entry: { ...history.entry, form: { ...history.entry.form, cfg: project.config } },
    past: history.past.map((v) => ({
      ...v,
      entry: { ...v.entry, form: { ...v.entry.form, cfg: project.config } }
    })),
    future: history.future.map((v) => ({
      ...v,
      entry: { ...v.entry, form: { ...v.entry.form, cfg: project.config } }
    }))
  } : null;
  const current = accepted || !history ? initial2 : refreshed || history;
  const { entry, revision, past, future } = current;
  const { form, yaml, raw } = entry;
  const merged = yaml?.merged;
  const dirty = !raw && !same(form, current.base) || !!merged || !!(yaml && !same(yaml.files, yaml.saved));
  const stale = project.revision !== revision && !saving;
  const conflictFound = !!raw && conflict.test(yaml.files[file]);
  useDirty(dirty && !saving);
  useEffect9(() => {
    if (accepted) remember(raw ? initial2 : void 0);
    else if (canRefresh) remember(refreshed);
    else if (stale && !dirty && !raw) remember();
  }, [accepted, canRefresh, stale, dirty, raw]);
  const resetError = () => {
    warn("");
    diagnostic();
    clear?.();
  };
  const problem = (e) => {
    if (!raw && failure?.(e)) return true;
    if (e.log && !e.fields && !raw) return false;
    diagnostic(e.log);
    warn(e.message);
    return true;
  };
  const cursor = { entry, view };
  const push = (next, group = true) => {
    if (saving || pending) return;
    const active = document.activeElement;
    const editing = group && active?.matches("input[type=text],input[type=number],textarea") ? active : null;
    const joined = editing && editing === current.editing && current.focus === focus.current;
    remember({
      ...current,
      entry: next,
      editing,
      focus: focus.current,
      past: joined ? past : [...past.slice(-39), cursor],
      future: []
    });
    resetError();
  };
  const travel = (redo) => {
    const dest = (redo ? future : past).at(-1);
    if (!dest || saving || pending) return;
    remember({
      ...current,
      entry: dest.entry,
      editing: null,
      past: redo ? [...past, cursor] : past.slice(0, -1),
      future: redo ? future.slice(0, -1) : [...future, cursor]
    });
    resetError();
    show(dest.view);
  };
  const command = (op, data = {}) => read("documents", { project: project.id, revision, op, ...data });
  const request = (label2, fn) => perform(async () => {
    working(label2);
    diagnostic();
    warn("");
    try {
      await fn();
    } finally {
      working("");
    }
  }, problem);
  const format2 = async (source, value) => {
    if (source.form === form || !source.form && same(form, current.base)) return source.files;
    const res = await command("format", { files: source.files, config: value.config });
    return res.files;
  };
  const changeView = (next, toYaml = false) => {
    if (pending || saving) return;
    if (!raw && !toYaml) {
      show(next);
      return;
    }
    if (toYaml && !raw) {
      const value = prepare(form);
      if (!value) return;
      request("Opening " + file + ".yaml\u2026", async () => {
        const source = yaml || await command("open");
        const files = await format2(source, value);
        const doc = {
          ...source,
          files,
          saved: source.saved || source.files,
          form,
          renames: combineRenames(source.renames, value.rename_pipelines)
        };
        remember({ ...current, entry: { form, yaml: doc, raw: true }, editing: null });
        show(next);
      });
    } else if (raw && !toYaml) {
      request("Checking both files\u2026", async () => {
        const { config } = await command("validate", { files: yaml.files });
        const form2 = start(config);
        remember({ ...current, entry: { form: form2, yaml: { ...yaml, form: form2 } }, editing: null });
        resetError();
        show(next);
      });
    }
  };
  const discard = () => {
    remember();
    resetError();
    show(null);
  };
  const reset = () => dirty ? ask(
    "Discard changes",
    "Reload from project Git and discard unsaved changes in all tabs of this editor? Imported keys and saved memory stay in Hermes.",
    discard
  ) : discard();
  const save = () => {
    if (!dirty || saving || stale || conflictFound) return;
    const value = raw ? {} : prepare(form);
    if (!value) return;
    request("Saving changes\u2026", async () => {
      const payload = {
        project: project.id,
        revision,
        rename_pipelines: combineRenames(yaml?.renames, value.rename_pipelines)
      };
      if (yaml) {
        payload.files = raw ? yaml.files : await format2(yaml, value);
        if (merged) payload.merged = { [file]: merged };
      } else payload.config = value.config;
      const next = await write("configure", payload);
      if (raw) {
        const source = {
          ...yaml,
          saved: payload.files,
          form: base,
          renames: void 0,
          merged: null,
          before: null,
          templates: {
            ...yaml.templates,
            [file]: {
              ...yaml.templates[file],
              base: merged || yaml.templates[file].base
            }
          }
        };
        remember({
          ...current,
          entry: { ...entry, form: base, yaml: source },
          past: [],
          future: [],
          submitted: next === revision ? void 0 : revision
        });
      } else remember(next === revision ? void 0 : { ...current, submitted: revision });
      afterSave?.();
      announce({ text: "Saved to project Git", log: { action: "configure" } });
    });
  };
  const shortcut = (e) => {
    if (!e.defaultPrevented && !e.isComposing && (e.metaKey || e.ctrlKey) && !e.altKey && !e.target.matches("input,textarea,[contenteditable=true]") && ["y", "z"].includes(e.key.toLowerCase())) {
      e.preventDefault();
      travel(e.shiftKey || e.key.toLowerCase() === "y");
    }
  };
  const bind = {
    onKeyDown: shortcut,
    onFocusCapture: (e) => {
      focus.current++;
      if (e.target.matches(":focus-visible") && !e.target.closest(".gl-save-bar"))
        e.target.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  };
  const change = (doc, group) => push({ ...entry, yaml: doc }, group);
  const update = (form2, group) => push({ ...entry, form: form2 }, group);
  return {
    file,
    form,
    yaml,
    raw,
    revision,
    dirty,
    stale,
    saving,
    error,
    task,
    bind,
    changeView,
    command,
    log,
    change,
    update,
    save,
    reset,
    travel,
    past,
    future,
    conflictFound,
    warn
  };
}
function combineRenames(previous = {}, current = {}) {
  const out = { ...current };
  for (const [a, b] of Object.entries(previous)) {
    if (Object.hasOwn(current, b)) delete out[b];
    const dest = Object.hasOwn(current, b) ? current[b] : b;
    if (a !== dest) out[a] = dest;
  }
  return Object.keys(out).length ? out : void 0;
}
function SaveBar({ editor, disabled = false, alsoProject = false }) {
  const { dirty, stale, saving, conflictFound, past, future, save, reset, travel, task, error, raw } = editor;
  return /* @__PURE__ */ React13.createElement(React13.Fragment, null, stale && /* @__PURE__ */ React13.createElement(Problem, null, "Project settings changed while you were editing. Copy changes you want to keep, then choose Reload to see the saved version."), error && !raw && /* @__PURE__ */ React13.createElement(Problem, null, error), task && /* @__PURE__ */ React13.createElement("span", { role: "status" }, task), (dirty || stale || saving || past.length > 0 || future.length > 0) && /* @__PURE__ */ React13.createElement("div", { className: "gl-save-bar" }, /* @__PURE__ */ React13.createElement("span", { role: "status" }, saving ? "Loading saved changes\u2026" : stale ? "Settings have changed" : conflictFound ? "Resolve conflicts" : dirty ? "Unsaved changes" : "No changes"), dirty && /* @__PURE__ */ React13.createElement("small", null, alsoProject ? "workflow.yaml + project.yaml" : editor.file + ".yaml"), /* @__PURE__ */ React13.createElement(
    Button,
    {
      tone: "small",
      icon: "undo",
      "aria-label": "Undo",
      title: "Undo",
      disabled: !past.length || saving,
      onClick: () => travel(false)
    },
    "Undo"
  ), /* @__PURE__ */ React13.createElement(
    Button,
    {
      tone: "small",
      icon: "redo",
      "aria-label": "Redo",
      title: "Redo",
      disabled: !future.length || saving,
      onClick: () => travel(true)
    },
    "Redo"
  ), /* @__PURE__ */ React13.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React13.createElement(Button, { tone: "small ghost", disabled: saving, onClick: reset }, stale ? "Reload" : "Discard"), /* @__PURE__ */ React13.createElement(
    Button,
    {
      tone: "primary",
      icon: "check",
      disabled: !dirty || stale || saving || disabled || conflictFound,
      onClick: save
    },
    "Save changes"
  )));
}

// yaml-editor.jsx
import React14, { useEffect as useEffect10, useLayoutEffect as useLayoutEffect4, useRef as useRef10, useState as useState12 } from "react";
function Diff({ text }) {
  if (!text) return /* @__PURE__ */ React14.createElement("p", null, "No differences.");
  return /* @__PURE__ */ React14.createElement("pre", { tabIndex: 0, className: "gl-diff" }, text.split("\n").map((line, i) => /* @__PURE__ */ React14.createElement(
    "span",
    {
      key: i,
      className: line.startsWith("+") ? "gl-plus" : line.startsWith("-") ? "gl-minus" : line.startsWith("@@") ? "gl-context" : ""
    },
    line + "\n"
  )));
}
function TextEditor({ text, onChange, editor, input }) {
  const gutter = useRef10();
  const [line, point] = useState12(1);
  const [wrap, setWrap] = useState12(false);
  const [copied, report] = useState12("");
  useEffect10(() => report(""), [text]);
  useLayoutEffect4(() => {
    if (!wrap) gutter.current.scrollTop = input.current.scrollTop;
    point(text.slice(0, input.current.selectionStart).split("\n").length);
  }, [text, wrap]);
  const copy2 = async () => {
    try {
      await navigator.clipboard.writeText(text);
      report("Copied " + editor.file + ".yaml");
    } catch {
      input.current?.select();
      report("Text selected. Press Ctrl+C or \u2318C to copy.");
    }
  };
  const { pending } = useApp();
  const lines = text.split("\n");
  return /* @__PURE__ */ React14.createElement(React14.Fragment, null, /* @__PURE__ */ React14.createElement("div", { className: "gl-row gl-yaml-tools" }, /* @__PURE__ */ React14.createElement("select", { "aria-label": "Go to section", value: "", onChange: (e) => jump(input, Number(e.target.value)) }, /* @__PURE__ */ React14.createElement("option", { value: "", disabled: true }, "Go to section\u2026"), lines.map((value, i) => {
    const key = value.match(/^([\w-]+):(?:\s|$)/)?.[1];
    return key && key !== "version" ? /* @__PURE__ */ React14.createElement("option", { key: i, value: i + 1 }, key) : null;
  })), /* @__PURE__ */ React14.createElement(Check, { checked: wrap, onChange: setWrap }, "Wrap long lines"), /* @__PURE__ */ React14.createElement("span", { className: "gl-spacer" }), copied && /* @__PURE__ */ React14.createElement("small", { role: "status" }, copied), /* @__PURE__ */ React14.createElement(Button, { tone: "small", onClick: copy2 }, "Copy YAML")), /* @__PURE__ */ React14.createElement("div", { className: "gl-yaml-code" }, /* @__PURE__ */ React14.createElement("pre", { ref: gutter, "aria-hidden": "true", hidden: wrap }, lines.map((_, i) => i + 1).join("\n")), /* @__PURE__ */ React14.createElement(
    "textarea",
    {
      ref: input,
      wrap: wrap ? "soft" : "off",
      autoCorrect: "off",
      autoCapitalize: "off",
      spellCheck: false,
      readOnly: pending || editor.saving,
      "aria-label": editor.file + ".yaml",
      "aria-invalid": !!editor.error || editor.conflictFound,
      onScroll: (e) => {
        gutter.current.scrollTop = e.currentTarget.scrollTop;
      },
      onSelect: (e) => point(text.slice(0, e.currentTarget.selectionStart).split("\n").length),
      value: text,
      onChange: (e) => onChange(e.target.value)
    }
  )), /* @__PURE__ */ React14.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React14.createElement("small", null, "Line ", line, " of ", lines.length, " \xB7 YAML 1.2 \xB7 Use spaces for indentation"), /* @__PURE__ */ React14.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React14.createElement("small", null, "Secrets stay in Hermes. ", /* @__PURE__ */ React14.createElement(Doc, { topic: "config" }, "Configuration reference"))));
}
var blocks = /^<<<<<<< Project\r?\n(.*?)^=======\r?\n(.*?)^>>>>>>> Installed Galère(?:\r?\n|$)/gms;
function jump(input, line, amount = 1) {
  const area = input.current;
  if (!area) return;
  const lines = area.value.split("\n");
  const start = lines.slice(0, line - 1).join("\n").length + (line > 1 ? 1 : 0);
  area.focus({ preventScroll: true });
  area.setSelectionRange(start, start + lines.slice(line - 1, line + amount - 1).join("\n").length);
  const height = parseFloat(getComputedStyle(area).lineHeight);
  if (area.wrap === "off") area.scrollTop = (line - 3) * height;
  else {
    const measure = document.createElement("div");
    const style = getComputedStyle(area);
    Object.assign(measure.style, {
      position: "absolute",
      visibility: "hidden",
      left: "0",
      top: "0",
      boxSizing: "border-box",
      whiteSpace: "pre-wrap",
      overflowWrap: "anywhere",
      font: style.font,
      lineHeight: style.lineHeight,
      width: area.clientWidth + "px",
      padding: style.padding,
      tabSize: style.tabSize
    });
    measure.textContent = area.value.slice(0, start) + "X";
    area.parentElement.append(measure);
    area.scrollTop = measure.offsetHeight - 4 * height - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
    measure.remove();
  }
  area.scrollLeft = 0;
  area.scrollIntoView({ block: "nearest" });
}
function YamlEditor({ editor }) {
  const { project, perform, write, read, ask, state, pending } = useApp();
  const { file, yaml, revision, change, error, warn, conflictFound, command, stale } = editor;
  const { files, templates, before, merged } = yaml;
  const text = files[file];
  const input = useRef10();
  const [comparing, compare] = useState12();
  const [status, tell] = useState12("");
  const [busy, wait] = useState12("");
  const [help2, request] = useState12();
  const label2 = file + ".yaml";
  const meta = templates[file];
  const unresolved = Array.from(text.matchAll(blocks));
  const line = error.match(/Line (\d+)/)?.[1];
  useEffect10(() => {
    compare();
    tell("");
    request((h) => h?.source === text ? h : void 0);
  }, [text]);
  useEffect10(() => {
    if (!help2?.run || help2.proposal || help2.error) return;
    let cancelled = false, timer;
    const poll = async () => {
      try {
        const answer = await read("merge_proposal", { project: project.id, run: help2.run, text });
        if (cancelled) return;
        if (answer.status === "running") timer = setTimeout(poll, 2300);
        else request({ ...help2, proposal: answer });
      } catch (e) {
        if (!cancelled) request({ ...help2, error: e.message });
      }
    };
    poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [help2?.run, text]);
  const replace = (body, group = false, other = {}) => {
    if (help2) request();
    compare();
    tell("");
    change({ ...yaml, files: { ...files, [file]: body }, ...other }, group);
  };
  const work = (message, fn) => perform(
    async () => {
      wait(message);
      tell("");
      warn("");
      try {
        await fn();
      } finally {
        wait("");
      }
    },
    (e) => {
      if (e.log) return false;
      warn(e.message);
      return true;
    }
  );
  const merge = () => work("Merging with the installed template\u2026", async () => {
    const result = await command("merge", { file, files });
    if (result.text === text && meta.base === result.template) {
      tell("This draft already includes the installed template.");
      return;
    }
    replace(result.text, false, {
      before: { ours: text, conflicted: result.text },
      merged: result.template
    });
  });
  const helpMerge = () => ask(
    "Ask Repair Service",
    "Send the previous template, your draft, the installed template and the conflict blocks to the Repair Service model for a proposal? This can incur model charges. Only you can save the result.",
    () => work("Starting Repair Service\u2026", async () => {
      const run = await write("request_merge", {
        project: project.id,
        revision,
        file,
        template: merged,
        ours: before.ours,
        text
      });
      request({ source: text, run });
    }),
    "primary"
  );
  return /* @__PURE__ */ React14.createElement("div", { className: "gl-yaml gl-stack" }, /* @__PURE__ */ React14.createElement("div", { className: "gl-heading" }, /* @__PURE__ */ React14.createElement("div", null, /* @__PURE__ */ React14.createElement("h2", null, label2), /* @__PURE__ */ React14.createElement("p", null, file === "workflow" ? "Team, Operations, Pipelines and Schedules edit this file." : "General, GitHub access and Backup edit this file.", " ", "Switching tabs validates the draft. Save changes commits it to project Git.")), /* @__PURE__ */ React14.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React14.createElement(
    Button,
    {
      onClick: () => work("Checking both files\u2026", async () => {
        await command("validate", { files });
        tell("Both files are valid. No changes were saved.");
      })
    },
    "Validate"
  ), /* @__PURE__ */ React14.createElement(
    Button,
    {
      disabled: stale,
      onClick: () => comparing ? compare() : work("Comparing files\u2026", async () => compare(await command("compare", { file, files })))
    },
    comparing ? "Close comparison" : "Compare"
  ), /* @__PURE__ */ React14.createElement(Button, { disabled: stale || conflictFound || !!merged, icon: "Workflow", onClick: merge }, "Merge"))), /* @__PURE__ */ React14.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React14.createElement("small", null, "Project Git \xB7 ", id(revision)), /* @__PURE__ */ React14.createElement("small", null, "Base \xB7 ", id(meta.base)), /* @__PURE__ */ React14.createElement("small", null, "Installed template \xB7 Gal\xE8re ", state.version, " \xB7 ", id(meta.installed)), merged ? /* @__PURE__ */ React14.createElement(Tag, { tone: "amber" }, "Merge in draft") : meta.base === meta.installed ? /* @__PURE__ */ React14.createElement(Tag, { tone: "dim" }, "Current template") : /* @__PURE__ */ React14.createElement(Tag, { tone: "blue" }, "Template update available"), merged && /* @__PURE__ */ React14.createElement(Button, { tone: "small", onClick: () => replace(before.ours, false, { before: null, merged: null }) }, "Undo merge")), /* @__PURE__ */ React14.createElement(Help, { title: "What does Merge do?" }, /* @__PURE__ */ React14.createElement("p", null, "Git compares your draft and the installed template with the last template you accepted. Review the result and save to accept it as your new base. The running project keeps its saved settings until then. Your Git backup syncs separately. ", /* @__PURE__ */ React14.createElement(Doc, { topic: "merge" }, "How to resolve conflicts"))), (busy || status) && /* @__PURE__ */ React14.createElement("p", { role: "status" }, busy || status), comparing && /* @__PURE__ */ React14.createElement("div", { className: "gl-panel gl-pad" }, /* @__PURE__ */ React14.createElement("h3", null, "Draft changes since the last save"), /* @__PURE__ */ React14.createElement(Diff, { text: comparing.changes }), /* @__PURE__ */ React14.createElement("h3", null, "Changes in the installed template"), /* @__PURE__ */ React14.createElement(Diff, { text: comparing.template }), /* @__PURE__ */ React14.createElement(Help, { title: "Compare draft with installed template" }, /* @__PURE__ */ React14.createElement(Diff, { text: comparing.local }))), error && /* @__PURE__ */ React14.createElement(Problem, null, error, " ", editor.log && /* @__PURE__ */ React14.createElement(LogLink, { ...editor.log }), " ", line && /* @__PURE__ */ React14.createElement(Button, { tone: "small", onClick: () => jump(input, Number(line)) }, "Go to line ", line)), conflictFound && /* @__PURE__ */ React14.createElement("div", { className: "gl-callout gl-stack" }, /* @__PURE__ */ React14.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React14.createElement("strong", null, "Resolve every conflict before saving"), /* @__PURE__ */ React14.createElement("span", { className: "gl-spacer" }), before?.conflicted === text && /* @__PURE__ */ React14.createElement(Button, { disabled: stale || !!(help2?.run && !help2.error), onClick: helpMerge }, "Ask Repair Service")), /* @__PURE__ */ React14.createElement("p", null, "Choose either version for each block or edit the YAML below. Remove all conflict markers, then validate the result."), help2 && /* @__PURE__ */ React14.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React14.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React14.createElement("span", { role: "status" }, help2.error || (help2.proposal ? "Proposal ready for review" : "Waiting for Repair Service and the next scheduler check\u2026")), /* @__PURE__ */ React14.createElement(RunLink, { run: help2.run })), help2.proposal && /* @__PURE__ */ React14.createElement(React14.Fragment, null, /* @__PURE__ */ React14.createElement("p", null, help2.proposal.reason), /* @__PURE__ */ React14.createElement(Help, { title: "Review proposed YAML" }, /* @__PURE__ */ React14.createElement("pre", { className: "gl-diff", tabIndex: 0 }, help2.proposal.text)), /* @__PURE__ */ React14.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React14.createElement(Button, { onClick: () => replace(help2.proposal.text) }, "Use proposal in draft"), /* @__PURE__ */ React14.createElement(Button, { onClick: () => request() }, "Dismiss proposal")))), unresolved.map((part, i) => {
    const at2 = text.slice(0, part.index).split("\n").length;
    return /* @__PURE__ */ React14.createElement("div", { key: i, className: "gl-conflict" }, /* @__PURE__ */ React14.createElement(
      Button,
      {
        tone: "small ghost",
        onClick: () => jump(input, at2, part[0].trimEnd().split("\n").length)
      },
      "Conflict ",
      i + 1,
      " \xB7 line ",
      at2
    ), /* @__PURE__ */ React14.createElement("div", { className: "gl-conflict-sides" }, [1, 2].map((n) => /* @__PURE__ */ React14.createElement("div", { key: n }, /* @__PURE__ */ React14.createElement("strong", null, n === 1 ? "Your project" : "Installed template"), /* @__PURE__ */ React14.createElement("pre", { tabIndex: 0 }, part[n] || "(deleted)"), /* @__PURE__ */ React14.createElement(
      Button,
      {
        tone: "small",
        onClick: () => replace(
          text.slice(0, part.index) + part[n] + text.slice(part.index + part[0].length)
        )
      },
      n === 1 ? "Accept ours" : "Accept theirs"
    )))));
  })), merged && !conflict.test(text) && /* @__PURE__ */ React14.createElement("p", { role: "status" }, "Review the merged draft. Save changes accepts the new template base."), /* @__PURE__ */ React14.createElement(TextEditor, { ...{ text, editor, input }, onChange: (body) => replace(body, true) }));
}

// configuration.jsx
import React16, { useEffect as useEffect11, useState as useState14 } from "react";
import { host } from "@hermes/plugin-sdk";

// staff-models.jsx
import React15, { useState as useState13 } from "react";
function describe(settings) {
  if (!settings) return "Settings unavailable";
  return [
    settings.provider || "Unknown provider",
    settings.model || "Unknown model",
    settings.effort || "Unspecified reasoning"
  ].join(" \xB7 ");
}
function defaults(data, profile) {
  return profile ? data?.profiles[profile.name] : data?.main;
}
function StaffSelection({ data, profile, value }) {
  const current = defaults(data, profile);
  const next = {
    provider: value.provider || current?.provider,
    model: value.model || current?.model,
    effort: value.effort
  };
  return /* @__PURE__ */ React15.createElement(React15.Fragment, null, /* @__PURE__ */ React15.createElement("p", null, profile?.name || "Profile not created"), /* @__PURE__ */ React15.createElement("p", null, profile ? "Gal\xE8re turns" : "On creation", " \xB7 ", describe(next)), profile && data && describe(current) !== describe(next) && /* @__PURE__ */ React15.createElement("small", null, "Hermes chat \xB7 ", describe(current)));
}
function choices(fallback, names3, selected, includeCurrent = true) {
  return [
    ["", "Keep \xB7 " + (fallback || "Unknown")],
    ...new Set([selected, includeCurrent && fallback, ...names3].filter(Boolean))
  ];
}
function StaffModels({ data, profile, bind, update }) {
  const { retryRead } = useApp();
  const [manual, setManual] = useState13(false);
  const provider = bind("provider");
  const model = bind("model");
  const current = defaults(data, profile);
  const main = data?.main;
  const catalog = { ...data?.catalog, ...current?.custom };
  const picked = provider.value || current?.provider;
  const models = Object.hasOwn(catalog, picked) ? catalog[picked] : [];
  const suggest = !!Object.keys(catalog).length;
  return /* @__PURE__ */ React15.createElement(React15.Fragment, null, /* @__PURE__ */ React15.createElement("div", { className: "gl-span gl-advice gl-stack" }, /* @__PURE__ */ React15.createElement("b", null, profile?.name || "Profile not created"), profile && /* @__PURE__ */ React15.createElement("div", null, "Hermes chat \xB7 ", data ? describe(current) : "Reading settings\u2026"), /* @__PURE__ */ React15.createElement("div", null, "Main profile \xB7 ", data ? describe(main) : "Reading settings\u2026"), /* @__PURE__ */ React15.createElement("div", { className: "gl-row" }, main?.provider && main.model && /* @__PURE__ */ React15.createElement(
    Button,
    {
      tone: "small",
      onClick: () => update({ provider: main.provider, model: main.model })
    },
    "Copy main provider and model"
  ), /* @__PURE__ */ React15.createElement(Button, { tone: "small", icon: "refresh", onClick: retryRead }, "Refresh profiles"))), /* @__PURE__ */ React15.createElement("div", { className: "gl-span gl-stack" }, /* @__PURE__ */ React15.createElement("small", null, profile ? "Keep uses this profile\u2019s current value. Saving overrides also updates Hermes chat." : "New profiles start with the main provider and model unless you override them.", " ", suggest ? "Hermes suggestions do not verify account access." : "Enter IDs from Hermes. Suggestions are unavailable."), suggest && /* @__PURE__ */ React15.createElement(Check, { checked: manual, onChange: setManual }, "Enter IDs manually")), /* @__PURE__ */ React15.createElement(
    Input,
    {
      label: "Hermes provider",
      ...provider,
      placeholder: current?.provider || "Keep current provider",
      options: !manual && suggest ? choices(current?.provider, Object.keys(catalog).sort(), provider.value) : void 0,
      onChange: (value) => update({ provider: value, ...!manual && suggest && { model: "" } })
    }
  ), /* @__PURE__ */ React15.createElement(
    Input,
    {
      label: "Model",
      ...model,
      placeholder: current?.model || "Keep current model",
      options: !manual && models.length ? choices(current?.model, models, model.value, picked === current?.provider) : void 0
    }
  ), picked && picked !== current?.provider && !model.value && /* @__PURE__ */ React15.createElement("small", { className: "gl-span", role: "status" }, "Choose a model for ", picked, " or check that it supports the current model."), /* @__PURE__ */ React15.createElement("small", { className: "gl-span" }, profile && data && Object.hasOwn(data.profiles, profile.name) ? /* @__PURE__ */ React15.createElement(React15.Fragment, null, "For ", /* @__PURE__ */ React15.createElement(Doc, { topic: "profiles" }, "sign-in, API keys or endpoints"), ", run this on the gateway and refresh profiles.", /* @__PURE__ */ React15.createElement("br", null), /* @__PURE__ */ React15.createElement("code", null, "hermes -p ", profile.name, " model")) : profile ? data ? "Check this profile\u2019s registration before running model setup." : "Checking profile\u2026" : /* @__PURE__ */ React15.createElement(React15.Fragment, null, "Choose Create profile first to get the terminal command for sign-in and endpoint setup.")));
}

// configuration.jsx
var description = {
  GitHubManager: "Checks issues, comments and approvals. Creates cards and keeps them aligned with GitHub.",
  ProjectManager: "Helps with team settings, prompts and pipelines on request. Has no scheduled turn.",
  Technician: "Checks system health, recovers stalled work and calls the Repair Service when needed.",
  RepairService: "Investigates failures and records local fixes for this installation.",
  Developer: "Publishes a change for review or sends a report to the Architect.",
  Reviewer: "Checks a delivery or challenges the Architect\u2019s assessment of the whole goal.",
  Architect: "Orders objectives, discusses reports with you and updates the project plan.",
  Custom: "Define the work in this Worker\u2019s prompt and assign it to an operation or schedule."
};
function useConfig(workflow) {
  const { project, state, read, perform } = useApp();
  const cfg = workflow?.cfg || project?.config;
  const [draft, setDraft] = useState14();
  const edit = (key, name, value, installation = false) => setDraft({
    name,
    key,
    existing: !!name,
    original: name,
    installation,
    value: copy(value),
    initial: value,
    cfg,
    revision: workflow?.revision || project?.revision,
    settings: state.settings
  });
  const close = () => setDraft();
  const changed = !!draft && (draft.original !== draft.name || JSON.stringify(draft.initial) !== JSON.stringify(draft.value));
  const dismiss = useDismiss(changed, close);
  const save = (value, done, revision, onError) => perform(async () => {
    if (project.revision !== revision)
      throw new Error(
        "Project settings changed while you were editing. Reopen this form and review the current version."
      );
    const normalized = await read("template", { config: value });
    workflow.apply(normalized);
    done();
  }, onError);
  return { cfg, draft, edit, save, close, setDraft, dismiss };
}
function useEditMap(model) {
  const { focusInvalid, state } = useApp();
  const { draft: d, setDraft, save } = model;
  const pinned = d.existing && d.key === "workers" ? state.cards.filter(
    (row) => !row.closed && Object.values(row.snapshot?.pipelines || {}).some(
      (p) => Object.values(p.states).some((s) => row.snapshot.steps[s.step]?.worker === d.original)
    )
  ) : [];
  const [error, setError] = useState14("");
  const [issues, mark] = useState14({});
  const update = (patch) => {
    mark({});
    setDraft({ ...d, value: { ...d.value, ...patch } });
  };
  const bind = (key) => ({ value: d.value[key], error: issues[key], onChange: (v) => update({ [key]: v }) });
  const showFields = (e) => {
    const prefix = d.key + "." + d.name.trim() + ".";
    const fields = Object.entries(e.fields || {}).filter(([k]) => k.startsWith(prefix));
    if (!fields.length) return false;
    mark(Object.fromEntries(fields.map(([k, v]) => [k.slice(prefix.length), v])));
    focusInvalid();
    return true;
  };
  const keyField = /* @__PURE__ */ React16.createElement(
    Input,
    {
      label: "Name",
      note: d.existing ? d.key === "workers" ? "Renaming updates operations, schedules and App assignments. Started cards and memory keep the previous name." : "Names are fixed because other settings refer to them." : nameHelp,
      value: d.name,
      disabled: d.existing && d.key !== "workers",
      onChange: (v) => {
        setError("");
        setDraft({ ...d, name: v });
      },
      error
    }
  );
  const commit = (remove2 = false) => {
    const name = d.name.trim();
    if ((!d.existing || name !== d.original) && !remove2) {
      const error2 = !validName(name) ? nameHelp : Object.hasOwn(d.cfg[d.key], name) ? "This name is in use. Choose a different name." : d.key === "workers" && Object.hasOwn(roles, name) ? "This name belongs to Staff. Choose a different Worker name." : "";
      if (error2) {
        setError(error2);
        focusInvalid();
        return;
      }
    }
    const cfg = copy(d.cfg);
    if (remove2) delete cfg[d.key][d.original];
    else if (d.key === "workers" && d.existing && name !== d.original)
      refactorWorker(cfg, d.original, name, d.value);
    else cfg[d.key] = { ...cfg[d.key], [name]: d.value };
    save(cfg, model.close, d.revision, showFields);
  };
  return { d, update, bind, keyField, commit, showFields, pinned };
}
function assignments(cfg, name) {
  return [
    ...Object.entries(cfg.steps).filter(([, s]) => s.worker === name).map(([k]) => "Operation " + k),
    ...Object.entries(cfg.schedules).filter(([, j]) => j.agent === name).map(([k, j]) => "Schedule " + k + (j.enabled ? "" : " (off)")),
    ...cfg.resources.filter((r) => Object.hasOwn(r.identities, name)).map((r) => "Identity on " + r.name)
  ];
}
function usedBy(d) {
  if (!d.existing) return [];
  if (d.key === "workers") return assignments(d.cfg, d.original);
  return [];
}
function References({ draft }) {
  const uses2 = usedBy(draft);
  return uses2.length ? /* @__PURE__ */ React16.createElement("div", { className: "gl-advice" }, /* @__PURE__ */ React16.createElement("b", null, "In use \xB7 ", uses2.join(" \xB7 ")), /* @__PURE__ */ React16.createElement("p", null, "Before deleting this Worker, change its assignments in Operations, Schedules or project Settings \u2192 General.")) : null;
}
function EditActions({ model, commit, allowDelete = true, invalid = false }) {
  const { ask } = useApp();
  const { draft: d, dismiss } = model;
  const warning = {
    workers: "Started cards keep this Worker\u2019s settings. Future cards and schedules will no longer use this name. Its saved memory remains in project Git.",
    schedules: "Stop future scheduled turns. This leaves any current run and its history in place."
  }[d.key];
  return /* @__PURE__ */ React16.createElement(React16.Fragment, null, d.existing && allowDelete && /* @__PURE__ */ React16.createElement(
    Button,
    {
      tone: "dangerText",
      disabled: !!usedBy(d).length,
      onClick: () => ask("Delete " + d.name, warning, () => commit(true))
    },
    "Delete"
  ), /* @__PURE__ */ React16.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React16.createElement(Button, { onClick: dismiss }, "Cancel"), /* @__PURE__ */ React16.createElement(Button, { tone: "primary", disabled: invalid, onClick: () => commit(false) }, d.installation ? "Save changes" : "Apply to draft"));
}
var defaultGoal = (cfg, catalog, role) => cfg?.prompt_templates?.["role_" + role.toLowerCase()]?.replaceAll("\\{{", "{{") ?? catalog.role_prompts[role];
function AgentForm({ model, data, profile }) {
  const { act, read, state } = useApp();
  const { d, bind, commit, keyField, update, showFields, pinned } = useEditMap(model);
  const isStaff = d.key === "staff";
  const [editingGoal, editGoal] = useState14(false);
  const [preferences, remember] = useState14({});
  const [catalog, setCatalog] = useState14();
  const [manual, setManual] = useState14(false);
  const [checkError, setCheckError] = useState14();
  const { harness, model: chosen2, effort } = d.value;
  const persistent = useQuery(
    isStaff && "staff_reasoning",
    {
      project: d.installation ? "" : state.project?.id,
      role: d.name,
      provider: d.value.provider,
      model: chosen2
    },
    0,
    150
  );
  const copilot = harness === "copilot";
  const ollama = harness === "ollama";
  const cli = harnessNames[harness];
  const lookingUp = !isStaff && !catalog;
  useEffect11(() => {
    if (!lookingUp) return;
    let active = true;
    read("worker_models", { harness }).then(
      (saved) => {
        if (active) setCatalog(saved ? { ...saved, cached: true } : {});
      },
      (e) => {
        if (active) setCatalog({ error: e.message });
      }
    );
    return () => {
      active = false;
    };
  }, [harness, lookingUp]);
  const list = catalog?.models ? catalog : null;
  const access = manual ? null : list;
  const efforts = (value) => {
    const name = value || access?.model;
    return access && Object.hasOwn(access.models, name) ? access.models[name] : void 0;
  };
  const available = efforts(chosen2);
  const unlisted = access && !!chosen2 && !available;
  const unsupported = unlisted && !access.cached;
  const levels2 = available ? available.length ? available : ["none"] : [
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
    ...isStaff ? ["max", "ultra"] : copilot ? ["max"] : [],
    ...persistent ? ["persistent"] : []
  ];
  const checkingEffort = isStaff && effort === "persistent" && persistent === void 0;
  const unlistedEffort = !ollama && !levels2.includes(effort);
  const invalidEffort = unlistedEffort && !checkingEffort && !access?.cached;
  const effortStatus = checkingEffort ? "checking\u2026" : invalidEffort ? "unsupported" : "not listed";
  const switchCli = (next) => {
    setManual(false);
    setCatalog();
    setCheckError();
    remember({ ...preferences, [harness]: { model: chosen2, effort } });
    update({
      harness: next,
      ollama_shell: false,
      ...preferences[next] || { model: "", effort: next === "ollama" ? "none" : "high" }
    });
  };
  const checkCatalog = () => {
    setCheckError();
    setCatalog({ ...catalog, loading: true });
    act("check_tools", { harness }, setCatalog, (e) => {
      setCheckError(e.message);
      setCatalog();
      return true;
    });
  };
  const chooseModel = (value) => {
    const supported = efforts(value);
    const patch = { model: value };
    if (supported && !supported.includes(effort))
      patch.effort = supported.includes("high") ? "high" : supported[0] || "none";
    update(patch);
  };
  const roleDefault = !isStaff && defaultGoal(d.cfg, state.catalog, d.value.role);
  const renaming = d.name.trim() !== d.original;
  const save = d.installation ? () => act(
    "settings",
    {
      settings: { ...d.settings, staff: { ...d.settings.staff, [d.name]: d.value } },
      expected: d.settings
    },
    model.close,
    showFields
  ) : commit;
  return /* @__PURE__ */ React16.createElement(
    Sheet,
    {
      name: d.existing ? label(d.name) : "Add Worker",
      close: model.dismiss,
      footer: /* @__PURE__ */ React16.createElement(
        EditActions,
        {
          model,
          commit: save,
          allowDelete: !isStaff,
          invalid: lookingUp || unsupported || invalidEffort || checkingEffort
        }
      )
    },
    /* @__PURE__ */ React16.createElement("div", { className: d.installation ? "gl-callout" : "gl-stack" }, d.installation ? "Shared across every project. " : "", description[isStaff ? d.name : d.value.role]),
    /* @__PURE__ */ React16.createElement(References, { draft: d }),
    /* @__PURE__ */ React16.createElement("div", { className: "gl-form" }, !isStaff && keyField, !!pinned.length && /* @__PURE__ */ React16.createElement("div", { className: "gl-advice", role: "status" }, /* @__PURE__ */ React16.createElement("strong", null, pinned.length, " open ", pinned.length === 1 ? "card uses" : "cards use", " ", d.original, "."), " ", "These cards keep their original role, CLI, model and prompts. Waiting cards use the new settings at first dispatch.", renaming && " After a rename the original Worker uses the repository\u2019s default GitHub App."), !isStaff && /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Role",
        note: "Sets the default goal and scheduled duties. Each operation defines the actions and possible replies for a card.",
        ...bind("role"),
        onChange: (role) => {
          editGoal(false);
          update({
            role,
            ...!d.value.prompt.trim() || d.value.prompt === roleDefault ? { prompt: "" } : {}
          });
        },
        options: ["Developer", "Reviewer", "Architect", "Custom"]
      }
    ), isStaff ? /* @__PURE__ */ React16.createElement(StaffModels, { data, profile, bind, update }) : /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Harness",
        note: /* @__PURE__ */ React16.createElement(React16.Fragment, null, "Choose how ", /* @__PURE__ */ React16.createElement(Doc, { topic: "workers" }, "this Worker"), " runs. Each harness has its own models."),
        options: Object.entries(harnessNames),
        ...bind("harness"),
        onChange: switchCli
      }
    ), !isStaff && /* @__PURE__ */ React16.createElement("div", { className: "gl-stack gl-span" }, /* @__PURE__ */ React16.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React16.createElement(Button, { tone: "small", onClick: checkCatalog, disabled: lookingUp || catalog?.loading }, lookingUp || catalog?.loading ? "Checking " + cli + "\u2026" : list ? "Check models again" : "Load " + cli + " models"), list && /* @__PURE__ */ React16.createElement(Button, { tone: "small", onClick: () => setManual(!manual) }, manual ? "Choose from list" : "Enter model ID"), /* @__PURE__ */ React16.createElement(HarnessGuide, { harness }, cli, " setup"), (checkError || list && !catalog.cached) && /* @__PURE__ */ React16.createElement(LogLink, { action: "check_tools" })), (checkError || catalog?.error) && /* @__PURE__ */ React16.createElement(Problem, null, checkError || catalog.error), !lookingUp && /* @__PURE__ */ React16.createElement("small", { role: "status" }, catalog.cached && "Saved list \xB7 ", list ? Object.keys(list.models).length + " models available. Default \xB7 " + list.model : ollama ? "List models already installed on the gateway. This sends no prompt." : "Check sign-in and list the models available on the gateway. This sends no prompt.")), !isStaff && /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Model",
        disabled: lookingUp,
        note: ollama ? /* @__PURE__ */ React16.createElement(React16.Fragment, null, "Use an installed tag such as qwen2.5-coder:7b. Inference stays on this computer.") : /* @__PURE__ */ React16.createElement(React16.Fragment, null, "Use a ", /* @__PURE__ */ React16.createElement(Doc, { topic: "model" }, "model ID"), " or leave blank for the default."),
        placeholder: harnessNames[harness] + " default",
        ...bind("model"),
        options: access ? [
          ["", "Default \xB7 " + access.model],
          ...unlisted ? [[chosen2, chosen2 + " (not listed)"]] : [],
          ...Object.keys(access.models)
        ] : void 0,
        onChange: chooseModel,
        error: unsupported ? "This model is unavailable on the gateway. Choose another model." : bind("model").error
      }
    ), ollama ? /* @__PURE__ */ React16.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React16.createElement(Check, { checked: !!d.value.ollama_shell, onChange: (v) => update({ ollama_shell: v }) }, "Allow shell commands"), /* @__PURE__ */ React16.createElement("small", null, d.value.ollama_shell ? "This Worker can change files and publish to GitHub without asking. Use trusted repositories only." : "Read-only. This Worker can summarize supplied text and recent commits. Publishing requires shell access.")) : /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Reasoning",
        disabled: lookingUp,
        note: available?.length === 0 ? "This model manages its own reasoning. Gal\xE8re sends no effort setting." : isStaff ? "Gal\xE8re requests this effort on every turn. Providers may limit the available levels." : "Choose an effort level supported by this model. More effort can cost more.",
        options: unlistedEffort ? [[effort, effort + " (" + effortStatus + ")"], ...levels2] : levels2,
        ...bind("effort"),
        error: invalidEffort ? "Choose a supported reasoning level." : bind("effort").error
      }
    )),
    isStaff ? /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Prompt override",
        rows: 10,
        ...bind("prompt"),
        note: "Added to the base instructions for this role. Keep secrets out of prompts.",
        maxLength: 32e3
      }
    ) : /* @__PURE__ */ React16.createElement(React16.Fragment, null, /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Role prompt",
        rows: 5,
        ...bind("prompt"),
        value: editingGoal || d.value.prompt.trim() ? d.value.prompt : roleDefault,
        onChange: (prompt) => {
          editGoal(true);
          update({ prompt });
        },
        note: /* @__PURE__ */ React16.createElement(React16.Fragment, null, "Describe this Worker\u2019s overall goals. Each operation and scheduled run uses this prompt. Set specific actions and outcomes in ", /* @__PURE__ */ React16.createElement(Doc, { topic: "steps" }, "Workflow \u2192 Operations"), ". Keep secrets out of prompts."),
        maxLength: 32e3
      }
    ), /* @__PURE__ */ React16.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React16.createElement(
      Button,
      {
        tone: "small",
        disabled: !editingGoal && !d.value.prompt.trim(),
        onClick: () => {
          editGoal(false);
          update({ prompt: "" });
        }
      },
      "Use default role prompt"
    ), /* @__PURE__ */ React16.createElement("small", null, d.value.prompt.trim() ? "Saved with this Worker" : editingGoal ? "An empty prompt restores the default on save." : "Using the project default"))),
    /* @__PURE__ */ React16.createElement("p", null, d.installation ? "Saved in this installation\u2019s settings. Existing turns keep their configuration." : "Apply to draft, then save the workflow. Future turns use the new settings.")
  );
}
function Memory({ name, close }) {
  const { project } = useApp();
  const text = useQuery("memory", { project: project.id, worker: name });
  return text === void 0 ? /* @__PURE__ */ React16.createElement(Sheet, { name: name + " memory", close }, /* @__PURE__ */ React16.createElement("p", { role: "status" }, "Loading notes\u2026")) : /* @__PURE__ */ React16.createElement(MemoryEdit, { name, close, text });
}
function MemoryEdit({ text, name, close }) {
  const { act } = useApp();
  const [base] = useState14(text);
  const [value, set] = useState14(text);
  const size = new TextEncoder().encode(value).length;
  return /* @__PURE__ */ React16.createElement(
    EditSheet,
    {
      name: name + " memory",
      action: "Save to Git",
      dirty: base !== value,
      disabled: base === value || size > 256e3,
      close,
      save: () => act("memory", { worker: name, text: value, expected: base }, close)
    },
    /* @__PURE__ */ React16.createElement("p", null, /* @__PURE__ */ React16.createElement(Doc, { topic: "memory" }, "Worker memory"), " follows ", name, " across tasks in this project. Saving replaces its current notes in project Git and any synced backup. Keep secrets out of memory."),
    /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Project notes",
        rows: 18,
        value,
        onChange: set,
        note: "Only the last 12,000 characters go into task and scheduled prompts. The file can hold up to 256 KB.",
        error: size > 256e3 ? "Shorten these notes to 256 KB or less." : void 0
      }
    )
  );
}
var promptLabels = {
  common: "All Workers",
  github: "Workers \xB7 GitHub publications",
  planning: "Workers \xB7 Scheduled planning",
  plan_format: "Workers \xB7 Plan format",
  GitHubManager: "Staff \xB7 GitHub Manager",
  ProjectManager: "Staff \xB7 Project Manager",
  forum: "Staff \xB7 Forum"
};
function BasePrompts({ workflow, initial: initial2 }) {
  const [key, select] = useState14(initial2 || "common");
  const prompts = workflow.cfg.base_prompts;
  return /* @__PURE__ */ React16.createElement(
    Panel,
    {
      name: "Project base prompts",
      sub: "Shared by role across this project. Save to apply to future starts, schedules and Staff conversations. Started cards keep their captured prompts."
    },
    /* @__PURE__ */ React16.createElement("div", { className: "gl-pad gl-stack", "data-prompt-source": "base" }, /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Instructions for",
        options: Object.keys(prompts).map((name) => [
          name,
          promptLabels[name] || name + " \xB7 Scheduled work and dialogue"
        ]),
        value: key,
        onChange: select
      }
    ), /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Base prompt",
        note: "Edit individual goals and extra Staff instructions on the agent above. Operations define card assignments. Keep secrets out of prompts.",
        rows: 10,
        maxLength: 32e3,
        value: prompts[key],
        onChange: (text) => workflow.setPrompt("base_prompts", key, text),
        error: !prompts[key].trim() ? "Write instructions before saving." : void 0
      }
    ))
  );
}
function PromptTemplates({ workflow, initial: initial2 }) {
  const { state } = useApp();
  const templates = workflow.cfg.prompt_templates;
  const [selected, select] = useState14(initial2 || "quiet_host");
  if (!templates)
    return /* @__PURE__ */ React16.createElement(
      Panel,
      {
        name: "Conditional prompts",
        sub: "This workflow predates conditional prompts. Review the installed template in workflow.yaml to add them."
      }
    );
  const names3 = Object.keys(templates);
  const key = names3.includes(selected) ? selected : names3[0];
  const slots = state.catalog.prompt_slots[key].map((slot2) => "{{" + slot2 + "}}");
  return /* @__PURE__ */ React16.createElement(
    Panel,
    {
      name: "Conditional prompts",
      sub: "Edit instructions for this project\u2019s Workers and managers. Started cards and reserved turns keep their saved text."
    },
    /* @__PURE__ */ React16.createElement("div", { className: "gl-pad gl-stack", "data-prompt-source": "project" }, /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Template",
        options: names3.map((name) => [
          name,
          name === "quiet_host" ? "Quiet host \xB7 Wait for resolution" : name.replaceAll("_", " ")
        ]),
        value: key,
        onChange: select
      }
    ), /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Conditional prompt",
        note: slots.length ? "Keep each slot exactly once \xB7 " + slots.join(", ") : "This template takes no slots.",
        rows: key === "conflict_review" ? 10 : 6,
        maxLength: state.catalog.prompt_limits[key] ?? 32e3,
        value: templates[key],
        onChange: (text) => workflow.setPrompt("prompt_templates", key, text),
        error: !templates[key].trim() ? "Write instructions before saving." : void 0
      }
    ), key.startsWith("new_") && /* @__PURE__ */ React16.createElement("small", null, "New operation copies this draft text. Existing operations keep their own prompts."), key.startsWith("role_") && key !== "role_prompt" && /* @__PURE__ */ React16.createElement("small", null, "Workers with a blank role prompt use this goal. Explicit Worker prompts take precedence."), key === "conflict_review" && /* @__PURE__ */ React16.createElement("small", null, "Only an eligible conflict review receives this instruction. Gal\xE8re checks the signed review and the operator\u2019s approval independently."), key === "quiet_host" && /* @__PURE__ */ React16.createElement("small", null, "Preview the draft in Operations. The example shows CPU limits for an optional automatic retry. Only a choice that requires a reason alone, publishes nothing and waits for resolution can use it."))
  );
}
function FocusInstruction({ instruction }) {
  const marker = React16.useRef();
  React16.useEffect(() => {
    const root = marker.current.closest(".gl-designer");
    const field = instruction.group === "project" ? root.querySelector('[data-prompt-source="project"] textarea') : root.querySelector('[data-prompt-source="base"] textarea');
    field?.scrollIntoView({ block: "center" });
    field?.focus({ preventScroll: true });
  }, [instruction]);
  return /* @__PURE__ */ React16.createElement("span", { hidden: true, ref: marker });
}
function Team({ workflow, installation = false, instruction }) {
  const { state, project, act, fail, go } = useApp();
  const model = useConfig(workflow);
  const { cfg, edit, draft } = model;
  const [memory, view] = useState14();
  const scope = installation ? "" : project.id;
  React16.useEffect(() => {
    const group = { Workers: "workers", "Project Staff": "staff" }[instruction?.group];
    const key = instruction?.key;
    if (group && Object.hasOwn(cfg[group], key)) edit(group, key, cfg[group][key]);
  }, [instruction]);
  const data = useQuery("staff_models", { project: scope });
  const profileFor = (role) => state.profiles.find((p) => p.role === role && p.project === scope && p.managed);
  const form = draft && /* @__PURE__ */ React16.createElement(AgentForm, { model, data, profile: profileFor(draft.name) });
  const tools2 = new Set(Object.values(cfg?.workers || {}).map((w) => w.harness));
  const preferred = tools2.size === 1 ? [...tools2][0] : Object.keys(harnessNames).find((key) => state.prerequisites?.[key]);
  const fresh2 = {
    harness: preferred || "codex",
    role: "Custom",
    model: "",
    effort: preferred === "ollama" ? "none" : "high",
    prompt: "",
    app: null
  };
  const agents = (group, staff, global = false) => Object.entries(group).map(([name, value]) => {
    const assigned2 = staff ? [] : assignments(cfg, name);
    const profile = staff && profileFor(name);
    return /* @__PURE__ */ React16.createElement("div", { key: name, className: "gl-line" }, /* @__PURE__ */ React16.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React16.createElement("div", { className: "gl-worker" }, /* @__PURE__ */ React16.createElement("i", { style: { background: paint(name) } }), label(name)), /* @__PURE__ */ React16.createElement("p", null, description[staff ? name : value.role]), staff ? /* @__PURE__ */ React16.createElement(StaffSelection, { data, profile, value }) : /* @__PURE__ */ React16.createElement("p", null, value.role, " \xB7 ", harnessNames[value.harness], " \xB7 ", value.model || "Default model", " \xB7 ", value.effort), !staff && /* @__PURE__ */ React16.createElement("small", null, assigned2.join(" \xB7 ") || "Unassigned \xB7 add to an operation or schedule"), !!value.prompt.trim() && (staff || value.prompt !== defaultGoal(cfg, state.catalog, value.role)) && /* @__PURE__ */ React16.createElement("div", null, /* @__PURE__ */ React16.createElement("small", null, "Custom instructions"))), !staff && Object.hasOwn(project.config.workers, name) && /* @__PURE__ */ React16.createElement(Button, { tone: "small", "aria-label": "Memory \xB7 " + label(name), onClick: () => view(name) }, "Memory"), staff && profile && /* @__PURE__ */ React16.createElement(
      Button,
      {
        tone: "small",
        icon: "Forum",
        "aria-label": "New topic for " + label(name),
        onClick: () => go("Forum", { create: true, to: name, project: global ? "" : project.id })
      },
      "New topic"
    ), staff && (profile ? /* @__PURE__ */ React16.createElement(
      Button,
      {
        tone: "small",
        "aria-label": "Chat with " + label(name),
        onClick: async () => {
          try {
            await host.newChat(profile.name);
          } catch {
            fail(
              new Error(
                "Could not open chat. Select the Hermes profile " + profile.name + " in Chats and try again."
              )
            );
          }
        }
      },
      "Chat"
    ) : /* @__PURE__ */ React16.createElement(
      Button,
      {
        tone: "small",
        "aria-label": "Create profile \xB7 " + label(name),
        onClick: () => act("profile", { role: name })
      },
      "Create profile"
    )), /* @__PURE__ */ React16.createElement(
      Button,
      {
        tone: "small",
        icon: "edit",
        "aria-label": "Edit " + label(name),
        onClick: () => edit(staff ? "staff" : "workers", name, value, global)
      },
      "Edit"
    ));
  });
  if (installation)
    return /* @__PURE__ */ React16.createElement(React16.Fragment, null, /* @__PURE__ */ React16.createElement(
      Panel,
      {
        name: "Installation Staff",
        sub: "These managed profiles serve all projects. The Technician checks machine health. Repair Service also helps with template conflicts."
      },
      agents(state.settings.staff, true, true)
    ), form);
  return /* @__PURE__ */ React16.createElement(React16.Fragment, null, /* @__PURE__ */ React16.createElement(
    Heading,
    {
      name: "Team",
      note: /* @__PURE__ */ React16.createElement(React16.Fragment, null, /* @__PURE__ */ React16.createElement(Doc, { topic: "workers" }, "Workers"), " can use Codex, Copilot or a local Ollama model.", " ", /* @__PURE__ */ React16.createElement(Doc, { topic: "staff" }, "Staff"), " are Hermes profiles that manage the workflow.")
    },
    /* @__PURE__ */ React16.createElement(Button, { tone: "primary", icon: "plus", onClick: () => edit("workers", "", fresh2) }, "Add Worker")
  ), /* @__PURE__ */ React16.createElement(
    Panel,
    {
      name: "Workers",
      sub: /* @__PURE__ */ React16.createElement(React16.Fragment, null, "Each Worker has separate checkouts in the ", /* @__PURE__ */ React16.createElement(Doc, { topic: "scratch" }, "card scratch directory"), ".", " ", /* @__PURE__ */ React16.createElement(Doc, { topic: "memory" }, "Memory"), " changes take effect next turn. Worker settings apply to new starts and scheduled runs.")
    },
    agents(cfg.workers, false)
  ), /* @__PURE__ */ React16.createElement(
    Panel,
    {
      name: "Project Staff",
      sub: /* @__PURE__ */ React16.createElement(React16.Fragment, null, "Starting automation creates these Hermes profiles. Use ", /* @__PURE__ */ React16.createElement(Doc, { topic: "forum" }, "Forum"), " for shared questions or Chat for a direct conversation. Check each profile\u2019s", " ", /* @__PURE__ */ React16.createElement(Doc, { topic: "profiles" }, "model access"), " in Hermes.")
    },
    agents(cfg.staff, true)
  ), /* @__PURE__ */ React16.createElement(BasePrompts, { workflow, initial: instruction?.group === "Project base prompts" && Object.hasOwn(cfg.base_prompts, instruction.key) ? instruction.key : void 0 }), /* @__PURE__ */ React16.createElement(PromptTemplates, { workflow, initial: instruction?.group === "project" ? instruction.key : void 0 }), ["project", "Project base prompts"].includes(instruction?.group) && /* @__PURE__ */ React16.createElement(FocusInstruction, { instruction }), form, memory && /* @__PURE__ */ React16.createElement(Memory, { name: memory, close: () => view() }));
}
function Cron({ value, onChange, error }) {
  const { read } = useApp();
  const [preview, set] = useState14();
  useEffect11(() => {
    let active = true;
    const update = setTimeout(async () => {
      try {
        const dates = await read("schedule_preview", { cron: value });
        if (active) set({ value, dates });
      } catch (e) {
        if (active) set({ value, error: e.message });
      }
    }, 280);
    return () => {
      active = false;
      clearTimeout(update);
    };
  }, [value]);
  const result = preview?.value === value ? preview : null;
  return /* @__PURE__ */ React16.createElement("div", { className: "gl-stack" }, /* @__PURE__ */ React16.createElement(
    Input,
    {
      label: "Cron in UTC",
      value,
      onChange,
      error: error || result?.error,
      note: /* @__PURE__ */ React16.createElement(React16.Fragment, null, /* @__PURE__ */ React16.createElement(Doc, { topic: "cron" }, "Cron expressions"), " use five fields in order \u2014 minute, hour, day of month, month, day of week. Use * for every value. The schedule stays in UTC when local clocks change.")
    }
  ), /* @__PURE__ */ React16.createElement("div", { className: "gl-row" }, [
    ["Every 10 minutes", "*/10 * * * *"],
    ["Hourly", "0 * * * *"],
    ["Weekdays at 08:00 UTC", "0 8 * * 1-5"]
  ].map(([label2, cron]) => /* @__PURE__ */ React16.createElement(Button, { key: cron, tone: "small", onClick: () => onChange(cron) }, label2))), /* @__PURE__ */ React16.createElement("div", { role: "status" }, result?.dates ? /* @__PURE__ */ React16.createElement("div", { className: "gl-advice gl-stack" }, /* @__PURE__ */ React16.createElement("b", null, "Next three times if enabled \xB7 ", Intl.DateTimeFormat().resolvedOptions().timeZone), result.dates.map((at2) => /* @__PURE__ */ React16.createElement("span", { key: at2 }, format(at2, true)))) : result?.error ? null : "Checking times\u2026"));
}
function JobEdit({ model }) {
  const { d, bind, commit, keyField, update } = useEditMap(model);
  return /* @__PURE__ */ React16.createElement(
    Sheet,
    {
      name: d.existing ? "Edit schedule" : "New schedule",
      close: model.dismiss,
      footer: /* @__PURE__ */ React16.createElement(EditActions, { model, commit })
    },
    keyField,
    /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Agent",
        note: description[d.value.agent === "GitHubManager" ? d.value.agent : d.cfg.workers[d.value.agent]?.role],
        ...bind("agent"),
        onChange: (agent) => update({ agent, assignment: d.cfg.workers[agent]?.role === "Architect" ? "plan" : "routine" }),
        options: [
          ["GitHubManager", "GitHub Manager"],
          ...Object.keys(d.cfg.workers)
        ]
      }
    ),
    d.value.agent !== "GitHubManager" && /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Scheduled assignment",
        value: d.value.assignment,
        onChange: (assignment) => update({ assignment }),
        options: [
          ["routine", "Run the scheduled prompt"],
          ["plan", "Review project plans and priorities"]
        ],
        note: "A project review compares all objectives and checks for integration problems. Card assessments run separately."
      }
    ),
    /* @__PURE__ */ React16.createElement(Cron, { ...bind("cron") }),
    /* @__PURE__ */ React16.createElement(
      Input,
      {
        label: "Scheduled prompt",
        note: "Extra instructions for this job only. Each run starts a new session. Keep secrets out of prompts.",
        rows: 4,
        maxLength: 32e3,
        ...bind("prompt")
      }
    ),
    /* @__PURE__ */ React16.createElement(Check, { checked: d.value.enabled, onChange: (v) => update({ enabled: v }) }, "Run automatically on this schedule"),
    d.value.assignment === "plan" && /* @__PURE__ */ React16.createElement(
      Panel,
      {
        name: "Extra planning triggers",
        sub: "These use the same job, limits and skip-if-running rule. Each umbrella still progresses through its own pipeline when this job is off."
      },
      /* @__PURE__ */ React16.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React16.createElement(
        Check,
        {
          checked: d.value.on_evidence ?? true,
          disabled: !d.value.enabled,
          onChange: (v) => update({ on_evidence: v })
        },
        "Revisit project priorities when new evidence arrives during active work"
      ), /* @__PURE__ */ React16.createElement(
        Check,
        {
          checked: d.value.on_idle ?? true,
          disabled: !d.value.enabled,
          onChange: (v) => update({ on_idle: v })
        },
        "Review the plan sooner when new evidence leaves the queue idle"
      ), /* @__PURE__ */ React16.createElement("p", null, "Each change triggers at most one pass. ", /* @__PURE__ */ React16.createElement(Doc, { topic: "planning" }, "How project planning works")))
    ),
    /* @__PURE__ */ React16.createElement("p", null, "Apply to draft, then save the workflow. Run now uses the saved schedule, even if automatic runs are off.")
  );
}
function Schedules({ workflow, instruction }) {
  const { state, project, act, ask, go, live } = useApp();
  const model = useConfig(workflow);
  const { cfg, draft, edit } = model;
  React16.useEffect(() => {
    if (instruction?.key && Object.hasOwn(cfg.schedules, instruction.key))
      edit("schedules", instruction.key, cfg.schedules[instruction.key]);
  }, [instruction]);
  const reason = workflow.dirty ? "Save or discard workflow changes before running a schedule." : state.hermes_paused ? "Hermes is paused. Resume it before running jobs." : project.paused ? "Start the project in Overview to run jobs." : !state.cron.enabled ? "Enable the scheduler in Settings \u2192 System to run jobs." : "";
  return /* @__PURE__ */ React16.createElement(React16.Fragment, null, /* @__PURE__ */ React16.createElement(
    Heading,
    {
      name: "Schedules",
      note: /* @__PURE__ */ React16.createElement(React16.Fragment, null, "Times are shown in your local time zone. The ", /* @__PURE__ */ React16.createElement(Doc, { topic: "scheduler" }, "scheduler"), " skips missed or overlapping runs without creating a backlog.")
    },
    /* @__PURE__ */ React16.createElement(
      Button,
      {
        tone: "primary",
        icon: "plus",
        onClick: () => edit("schedules", "", {
          agent: Object.values(cfg.schedules).find((j) => j.assignment === "plan")?.agent || Object.keys(cfg.workers).find((name) => cfg.workers[name].role === "Architect") || "GitHubManager",
          assignment: "routine",
          enabled: true,
          cron: "0 8 * * *",
          prompt: ""
        })
      },
      "New schedule"
    )
  ), (reason || !live) && /* @__PURE__ */ React16.createElement("div", { className: "gl-row gl-advice" }, reason || "The gateway hasn\u2019t checked in recently. Automatic runs may be delayed.", workflow.dirty ? null : project.paused && !state.hermes_paused ? /* @__PURE__ */ React16.createElement(Button, { onClick: () => go("Overview") }, "Open Overview") : /* @__PURE__ */ React16.createElement(Button, { onClick: () => go("Settings", "System") }, "View system settings")), !hasIntake(cfg) && !!Object.keys(cfg.schedules).length && /* @__PURE__ */ React16.createElement("div", { className: "gl-advice" }, /* @__PURE__ */ React16.createElement(IntakeOff, null)), /* @__PURE__ */ React16.createElement(
    Panel,
    {
      name: "Project jobs",
      sub: "Run now requests one turn. It leaves the schedule unchanged, even for jobs marked Off."
    },
    !Object.keys(cfg.schedules).length && /* @__PURE__ */ React16.createElement(Empty, null, "No project jobs. Add a GitHub Manager schedule to scan for issues and approvals."),
    Object.entries(cfg.schedules).map(([name, value]) => {
      const due = state.schedules.find((x) => x.job === name && x.project === project.id);
      const active = state.active.find((r) => r.project === project.id && r.job === name);
      const status = !value.enabled ? "Off" : project.paused ? "Paused" : !live ? "Waiting for scheduler" : "Enabled";
      return /* @__PURE__ */ React16.createElement("div", { key: name, className: "gl-line" }, /* @__PURE__ */ React16.createElement("div", { className: "gl-grow" }, /* @__PURE__ */ React16.createElement("h4", null, name, " \xB7 ", label(value.agent)), /* @__PURE__ */ React16.createElement("p", null, description[cfg.workers[value.agent]?.role || value.agent]), value.assignment === "plan" && /* @__PURE__ */ React16.createElement("p", null, value.enabled ? "New evidence " + (value.on_evidence ? "on" : "off") + " \xB7 Idle queue " + (value.on_idle ? "on" : "off") + ". " : "Automatic planning triggers are off. ", "Each umbrella has its own assessment. ", /* @__PURE__ */ React16.createElement(Doc, { topic: "planning" }, "Planning triggers")), /* @__PURE__ */ React16.createElement("p", null, /* @__PURE__ */ React16.createElement("code", null, value.cron), " UTC", status === "Enabled" && due && " \xB7 Next " + format(due.due, true) + " local time")), /* @__PURE__ */ React16.createElement(Tag, { tone: status === "Enabled" ? "good" : "dim" }, status), active && /* @__PURE__ */ React16.createElement(RunLink, { run: active.id }, active.awaiting_collection ? "Reply received \xB7 View log" : "Running \xB7 View log"), /* @__PURE__ */ React16.createElement(
        Button,
        {
          tone: "small ghost",
          "aria-label": "Run history \xB7 " + name,
          onClick: () => go("Stats", { tab: "Runs and skips", project: project.id, job: name })
        },
        "History"
      ), /* @__PURE__ */ React16.createElement(
        Button,
        {
          tone: "small",
          "aria-label": "Run now \xB7 " + name,
          disabled: !!reason,
          icon: "play",
          onClick: () => ask(
            "Run " + name,
            "Start one turn of " + label(value.agent) + " on " + cfg.name + " now. This can consume model credits and publish external changes. If busy, this run is skipped.",
            () => act("run", { job: name }),
            "primary"
          )
        },
        "Run now"
      ), /* @__PURE__ */ React16.createElement(
        Button,
        {
          tone: "small",
          icon: "edit",
          "aria-label": "Edit schedule " + name,
          onClick: () => edit("schedules", name, value)
        },
        "Edit"
      ));
    })
  ), /* @__PURE__ */ React16.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React16.createElement(Button, { tone: "ghost", onClick: () => go("Stats", { tab: "Runs and skips", project: project.id }) }, "View all runs and skips")), draft && /* @__PURE__ */ React16.createElement(JobEdit, { model }));
}

// pipeline-fields.jsx
import React17, { createContext as createContext2, useContext as useContext2, useRef as useRef11, useEffect as useEffect12, useState as useState15 } from "react";
var Designer = createContext2(null);
var useDesigner = () => useContext2(Designer);
function TestReply({ id: id2 }) {
  const { p, show, d, cfg, failure: showError } = useDesigner();
  const step = display(p.states[id2]);
  const pipeline = display(p);
  const [payload] = useState15(() => ({ config: materialize(d, cfg).config, pipeline, state: step }));
  const alive = useRef11(false);
  const { read } = useApp();
  const [test, set] = useState15();
  const [error, warn] = useState15("");
  const [busy, working] = useState15(false);
  const make = (meta, signal) => {
    const body = { request: "preview", status: signal, links: { ...meta.links } };
    for (const field of meta.contract[signal].require) {
      if (field === "reason") body.reason = "Example explanation";
      else if (field.startsWith("links.")) {
        const name = field.slice(6);
        body.links[name] ??= "work:" + name;
      }
    }
    return { meta, signal, body: JSON.stringify(body, null, 2) };
  };
  const sample = async () => {
    working(true);
    warn("");
    try {
      const data = await read("preview", payload);
      if (alive.current) set(make(data, Object.keys(data.contract)[0]));
    } catch (e) {
      if (alive.current && !showError(e)) warn(e.message);
    } finally {
      if (alive.current) working(false);
    }
  };
  const validate = async () => {
    working(true);
    warn("");
    try {
      const result = await read("preview", { ...payload, reply: test.body });
      if (!alive.current) return;
      if (result.error) warn(result.error);
      set({ ...test, destination: result.destination });
    } catch (e) {
      if (alive.current && !showError(e)) warn(e.message);
    } finally {
      if (alive.current) working(false);
    }
  };
  useEffect12(() => {
    alive.current = true;
    if (payload.config) sample();
    return () => {
      alive.current = false;
    };
  }, []);
  return /* @__PURE__ */ React17.createElement("section", { tabIndex: -1, className: "gl-test gl-stack" }, /* @__PURE__ */ React17.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React17.createElement("h4", null, "Test ", step), /* @__PURE__ */ React17.createElement(Button, { icon: "play", disabled: busy, onClick: sample }, test ? "Reset sample" : "Test reply"), /* @__PURE__ */ React17.createElement("small", null, "Try the unsaved rules. No Worker or GitHub request runs. ", /* @__PURE__ */ React17.createElement(Doc, { topic: "preview" }, "What this tests")), /* @__PURE__ */ React17.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React17.createElement(Button, { tone: "small", onClick: () => show({}, "[data-node=" + id2 + "] .gl-test-trigger") }, "Close test")), busy && /* @__PURE__ */ React17.createElement("p", { role: "status" }, "Checking the draft\u2026"), test && /* @__PURE__ */ React17.createElement(React17.Fragment, null, /* @__PURE__ */ React17.createElement(
    Input,
    {
      label: "Sample choice",
      disabled: busy,
      options: Object.keys(test.meta.contract),
      value: test.signal,
      onChange: (signal) => {
        warn("");
        set(make(test.meta, signal));
      }
    }
  ), /* @__PURE__ */ React17.createElement(
    Input,
    {
      label: "Sample JSON reply",
      disabled: busy,
      value: test.body,
      rows: 8,
      spellCheck: false,
      onChange: (body) => {
        warn("");
        set({ ...test, body, destination: null });
      },
      note: "Use preview as the request ID. Keep the sample task link. Try removing a required field."
    }
  ), /* @__PURE__ */ React17.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React17.createElement(Button, { tone: "primary", onClick: validate, disabled: busy }, "Check reply"), test.destination && !error && /* @__PURE__ */ React17.createElement("span", { role: "status" }, /* @__PURE__ */ React17.createElement("b", null, "Valid reply"), " \u2192 ", where(test.destination, step))), /* @__PURE__ */ React17.createElement("details", null, /* @__PURE__ */ React17.createElement("summary", null, "Rendered operation prompt"), /* @__PURE__ */ React17.createElement("pre", { tabIndex: 0 }, test.meta.prompt)), /* @__PURE__ */ React17.createElement("details", null, /* @__PURE__ */ React17.createElement("summary", null, "JSON Schema for this step"), /* @__PURE__ */ React17.createElement("pre", { tabIndex: 0 }, JSON.stringify(test.meta.schema, null, 2)))), error && /* @__PURE__ */ React17.createElement(Problem, null, error));
}

// pipeline-library.jsx
import React18, { useState as useState16 } from "react";
var builtin = (catalog, kind) => kind === "wait" ? catalog.waits : catalog.operations;
var ref = (kind, id2) => kind + "." + id2;
var labelOf = (d, catalog, kind, id2) => kind === "step" ? display(d.steps[id2]) : catalog.checks[id2].title;
var first = (d) => Object.keys(d.steps)[0];
function useLibrary() {
  const { d, view, cfg, action, catalog } = useDesigner();
  const requested = view.kind || "step";
  const valid = Object.hasOwn(requested === "step" ? d.steps : builtin(catalog, requested), view.id);
  const kind = valid ? requested : first(d) ? "step" : "wait";
  const id2 = valid ? view.id : first(d) || Object.keys(catalog.waits)[0];
  const create = (source) => {
    const original = source && d.steps[source];
    const key = fresh(d.steps, original ? display(original).slice(0, 39) + "Copy" : "operation", cfg.steps);
    const worker = Object.keys(cfg.workers).find((n) => cfg.workers[n].role === "Custom") || Object.keys(cfg.workers)[0];
    const defaults2 = cfg.prompt_templates?.new_operation != null ? cfg.prompt_templates : catalog.operation_defaults;
    const s = original ? copy(original) : {
      worker,
      // Keep escaped choice markers for the operation renderer.
      prompt: defaults2.new_operation.replace(/\\\{\{(?!choices\}\})/g, "{{"),
      choices: {
        ready: { name: "ready", prompt: defaults2.new_ready.replaceAll("\\{{", "{{") },
        blocked: {
          name: "blocked",
          prompt: defaults2.new_blocked.replaceAll("\\{{", "{{"),
          require: ["reason"]
        }
      }
    };
    action(
      (x) => {
        x.steps[key] = { ...s, name: key };
      },
      { page: "steps", kind: "step", id: key, copyOf: original ? display(original) : void 0 },
      ".gl-definition input",
      true
    );
  };
  return { kind, id: id2, create, full: Object.keys(d.steps).length >= 4096 };
}
function NewStep() {
  const { create, full } = useLibrary();
  return /* @__PURE__ */ React18.createElement(Button, { icon: "plus", onClick: () => create(), disabled: full }, "New operation");
}
function Index({ kind, id: id2 }) {
  const { d, show, catalog } = useDesigner();
  const [query, filter] = useState16("");
  const options = [
    ["Worker operations", "step", Object.keys(d.steps)],
    ["Operator decisions", "wait", Object.keys(catalog.waits)],
    ["Built-in operations", "operation", catalog.builtins]
  ];
  const jump2 = (group, key) => show({ page: "steps", kind: group, id: key }, ".gl-definition");
  const match = (group, k) => [k, labelOf(d, catalog, group, k), group === "step" ? d.steps[k].worker : catalog.checks[k].actor].join(" ").toLowerCase().includes(query.trim().toLowerCase());
  const filtered = options.map(([label2, group, keys]) => [label2, group, keys.filter((k) => match(group, k))]).filter(([, , keys]) => keys.length);
  return /* @__PURE__ */ React18.createElement("div", { className: "gl-index gl-panel" }, /* @__PURE__ */ React18.createElement(
    Input,
    {
      label: "Find an operation",
      placeholder: "Name or Worker",
      type: "search",
      value: query,
      onChange: filter
    }
  ), /* @__PURE__ */ React18.createElement("div", { className: "gl-index-list", role: "group", "aria-label": "All operations" }, !filtered.length && /* @__PURE__ */ React18.createElement("p", null, "No matching operations."), filtered.map(([label2, group, keys]) => /* @__PURE__ */ React18.createElement("div", { key: label2 }, /* @__PURE__ */ React18.createElement("h3", null, label2), keys.map((k) => /* @__PURE__ */ React18.createElement(
    Button,
    {
      key: k,
      tone: "ghost",
      "aria-pressed": kind === group && k === id2,
      "aria-label": "Operation " + labelOf(d, catalog, group, k) + (group === "step" ? " " + d.steps[k].worker : ""),
      onClick: () => jump2(group, k)
    },
    /* @__PURE__ */ React18.createElement("b", null, labelOf(d, catalog, group, k)),
    " ",
    group === "step" && /* @__PURE__ */ React18.createElement("small", null, d.steps[k].worker)
  ))))));
}
function Uses({ refs, kind }) {
  const { show } = useDesigner();
  return /* @__PURE__ */ React18.createElement("div", { className: "gl-uses" }, refs.length > 0 ? /* @__PURE__ */ React18.createElement(React18.Fragment, null, /* @__PURE__ */ React18.createElement("b", null, kind === "step" ? "Edits affect" : "Used in"), refs.map(({ pipe, step, label: label2 }) => /* @__PURE__ */ React18.createElement(
    Button,
    {
      tone: "small",
      key: pipe + "." + step,
      "aria-label": "Open " + label2,
      onClick: () => show({ pipe, step, editor: "step" }, '[data-node="' + step + '"] .gl-step-trigger')
    },
    label2
  ))) : /* @__PURE__ */ React18.createElement("p", null, "Unused. Select this operation in Pipelines to put it to work."));
}
var help = {
  ready: "All approved revisions landed on their destinations.",
  decline: "A source conflict or failed check needs development and fresh review.",
  blocked: "Wait for the operator to resolve a configuration or infrastructure problem.",
  approve: "The operator approved the current evidence.",
  approve_local: "The operator approved work that requires no integration.",
  revise: "The operator requested changes.",
  stale: "The evidence changed or the decision no longer applies.",
  done: "No required tasks remain open.",
  satisfied: "Every prerequisite is closed.",
  pending: "Wait here for a change and check again.",
  closed: "Finish this card."
};
var guard = {
  merge: "The queue rechecks approvals, destination branches and the exact PR heads before publishing.",
  close: "Gal\xE8re checks that the operator\u2019s agreement still applies before closing."
};
function Builtin({ id: id2, kind, refs }) {
  const { catalog } = useDesigner();
  const { title: title2, actor, inputs } = catalog.checks[id2];
  return /* @__PURE__ */ React18.createElement(React18.Fragment, null, /* @__PURE__ */ React18.createElement("div", { className: "gl-panel-title" }, /* @__PURE__ */ React18.createElement("h3", null, title2), /* @__PURE__ */ React18.createElement(Tag, null, "Built-in \xB7 read only")), /* @__PURE__ */ React18.createElement("div", { className: "gl-pad gl-stack" }, /* @__PURE__ */ React18.createElement(Uses, { refs, kind }), /* @__PURE__ */ React18.createElement("dl", { className: "gl-step-spec" }, /* @__PURE__ */ React18.createElement("dt", null, "Identity"), /* @__PURE__ */ React18.createElement("dd", null, actor), /* @__PURE__ */ React18.createElement("dt", null, "Inputs"), /* @__PURE__ */ React18.createElement("dd", null, inputs), /* @__PURE__ */ React18.createElement("dt", null, "When to use"), /* @__PURE__ */ React18.createElement("dd", null, kind === "wait" ? "Wait for a decision on the external task." : "Gal\xE8re runs this operation automatically.", catalog.kinds[id2] && " " + catalog.inputs[catalog.kinds[id2]] + "."), guard[id2] && /* @__PURE__ */ React18.createElement(React18.Fragment, null, /* @__PURE__ */ React18.createElement("dt", null, "Before writing"), /* @__PURE__ */ React18.createElement("dd", null, guard[id2]))), /* @__PURE__ */ React18.createElement("h4", null, "Outcomes"), /* @__PURE__ */ React18.createElement("p", null, "Set destinations in Pipelines.", " ", builtin(catalog, kind)[id2].includes("pending") ? "A pending check always waits for a change." : "", " ", id2 === "close" ? "Closing completes the card." : ""), /* @__PURE__ */ React18.createElement("dl", { className: "gl-step-spec" }, builtin(catalog, kind)[id2].map((k) => /* @__PURE__ */ React18.createElement(React18.Fragment, { key: k }, /* @__PURE__ */ React18.createElement("dt", null, /* @__PURE__ */ React18.createElement("code", null, k)), /* @__PURE__ */ React18.createElement("dd", null, help[k]))))));
}
function Preview({ id: id2 }) {
  const { d, cfg, draftConfig, revision, stale, openInstructionSource } = useDesigner();
  const problem = stepError(d, cfg, id2);
  return problem ? /* @__PURE__ */ React18.createElement(Problem, null, problem.message) : /* @__PURE__ */ React18.createElement(
    InstructionPreview,
    {
      operation: display(d.steps[id2]),
      draft: draftConfig,
      draftRevision: revision,
      stale,
      open: openInstructionSource
    }
  );
}
function Choices({ id: id2, refs }) {
  const { d, cfg, action, catalog, problem, show } = useDesigner();
  const choices2 = d.steps[id2].choices;
  const assign = (key, parts) => action((x) => Object.assign(x.steps[id2].choices[key], parts));
  const presets = entries(cfg.choice_presets || {});
  const [preset, pick] = useState16("");
  const limit = entries(choices2).length >= 64;
  const add = () => {
    const choice = fresh(choices2, preset || "choice");
    action(
      (x) => {
        setChoice(x, id2, choice, {
          name: choice,
          ...preset ? copy(cfg.choice_presets[preset]) : { prompt: "" }
        });
      },
      { page: "steps", kind: "step", id: id2 },
      '[data-choice="' + choice + '"] input',
      true
    );
  };
  return /* @__PURE__ */ React18.createElement("div", { className: "gl-stack gl-choices" }, /* @__PURE__ */ React18.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React18.createElement("h4", null, "Choices"), /* @__PURE__ */ React18.createElement("span", { className: "gl-spacer" }), presets.length > 0 && /* @__PURE__ */ React18.createElement(
    Input,
    {
      label: "Start from",
      disabled: limit,
      value: preset,
      onChange: pick,
      options: [["", "Blank choice"], ...presets.map(([k]) => [k, k])]
    }
  ), /* @__PURE__ */ React18.createElement(Button, { tone: "small gl-add-choice", icon: "plus", disabled: limit, onClick: add }, "Add choice")), /* @__PURE__ */ React18.createElement("p", null, "Explain when to return each choice. Select a publication if the Worker must publish on GitHub. Gal\xE8re checks authorship and adds the required links to the reply format. For extra required fields, enter a comma-separated list such as ", /* @__PURE__ */ React18.createElement("code", null, "reason, links.benchmark"), ".", " ", /* @__PURE__ */ React18.createElement(Doc, { topic: "results" }, "Choice guide")), !!refs.length && /* @__PURE__ */ React18.createElement("p", null, "Renaming keeps each destination. Removing a choice removes its routes from all uses above. New choices need a destination in each pipeline. Clone the operation to change just one use."), limit && /* @__PURE__ */ React18.createElement("small", null, "This operation has the maximum of 64 choices."), entries(choices2).map(([k, choice]) => {
    const output = catalog.publications[choice.publish];
    const fields = output ? [...output.require, ...output.external.map((f) => f + " on GitHub")] : [];
    const missing = refs.filter(({ pipe, step }) => {
      const p = d.pipelines[pipe];
      const node = p.states[step];
      return !connects(d, p, node, k, node.on[k]);
    });
    const issue = problem?.id === id2 && problem.choice === k ? problem : null;
    const label2 = display(choice);
    return /* @__PURE__ */ React18.createElement("div", { key: k, "data-choice": k, className: "gl-choice gl-stack" }, /* @__PURE__ */ React18.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React18.createElement(
      Input,
      {
        label: "Choice name",
        value: choice.name,
        maxLength: 48,
        error: nameError(choices2, k, "choice"),
        onChange: (name) => assign(k, { name })
      }
    ), /* @__PURE__ */ React18.createElement(
      Input,
      {
        label: "GitHub publication",
        value: choice.publish || "",
        options: [
          ["", "None"],
          ...entries(catalog.publications).filter(
            ([key, spec]) => key === choice.publish || refs.every(({ pipe }) => inputOf(d.pipelines[pipe]) === spec.input)
          ).map(([key, spec]) => [key, spec.title])
        ],
        onChange: (v) => action((x) => {
          const target = x.steps[id2].choices[k];
          if (v) target.publish = v;
          else delete target.publish;
        })
      }
    ), /* @__PURE__ */ React18.createElement(
      Input,
      {
        label: "Required fields",
        value: choice.require?.join(",") || "",
        error: issue?.field === "require" ? issue.message : null,
        placeholder: "Optional extras",
        onChange: (v) => assign(k, { require: v ? v.split(",") : [] })
      }
    ), /* @__PURE__ */ React18.createElement(
      Button,
      {
        tone: "small dangerText",
        disabled: entries(choices2).length === 1,
        "aria-label": "Remove choice " + label2,
        onClick: () => action(
          (x) => {
            setChoice(x, id2, k, null);
          },
          { page: "steps", kind: "step", id: id2 },
          ".gl-choices .gl-add-choice"
        )
      },
      "Remove"
    )), output && /* @__PURE__ */ React18.createElement("small", null, output.description, " ", !!fields.length && /* @__PURE__ */ React18.createElement(React18.Fragment, null, "Gal\xE8re requires ", /* @__PURE__ */ React18.createElement("code", null, fields.join(", ")), " for this choice.")), !!missing.length && /* @__PURE__ */ React18.createElement("div", { className: "gl-uses", role: "status" }, /* @__PURE__ */ React18.createElement("b", null, "Choose a destination"), missing.map(({ pipe, step, label: where2 }) => /* @__PURE__ */ React18.createElement(
      Button,
      {
        key: pipe + "." + step,
        tone: "small",
        "aria-label": "Route " + label2 + " in " + where2,
        onClick: () => show(
          { pipe, step, result: k, editor: "step" },
          '[data-node="' + step + '"] [data-route="' + k + '"] select'
        )
      },
      where2
    ))), /* @__PURE__ */ React18.createElement(
      Input,
      {
        label: "Prompt for " + label2,
        value: choice.prompt,
        rows: Math.min(8, Math.max(2, Math.ceil(choice.prompt.length / 87))),
        maxLength: 4096,
        error: issue?.field === "prompt" ? issue.message : null,
        placeholder: "Describe the outcome and the evidence to include.",
        onChange: (prompt) => assign(k, { prompt })
      }
    ));
  }));
}
function WorkerStep({ id: id2, kind, refs, create, full }) {
  const { d, cfg, view, action, problem } = useDesigner();
  const [preview, toggle] = useState16(false);
  const s = d.steps[id2];
  const lock = refs.length > 0;
  const set = (props) => action((x) => Object.assign(x.steps[id2], props));
  const slots = countSlots(s.prompt);
  const issue = problem?.id === id2 ? problem : null;
  const remove2 = () => action(
    (x) => {
      delete x.steps[id2];
    },
    { page: "steps" },
    ".gl-definition"
  );
  const name = display(s);
  return /* @__PURE__ */ React18.createElement(React18.Fragment, null, /* @__PURE__ */ React18.createElement("div", { className: "gl-panel-title" }, /* @__PURE__ */ React18.createElement("div", null, /* @__PURE__ */ React18.createElement("h3", null, name), /* @__PURE__ */ React18.createElement("p", null, view.copyOf ? "Copy of " + view.copyOf + " \xB7 " : "", "Worker operation")), /* @__PURE__ */ React18.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React18.createElement(
    Button,
    {
      tone: "small",
      onClick: () => create(id2),
      disabled: full,
      "aria-label": "Clone operation " + name
    },
    "Clone"
  ), /* @__PURE__ */ React18.createElement(
    Button,
    {
      tone: "small dangerText",
      disabled: lock,
      title: lock ? "Remove this operation from all pipelines first" : "Remove from the draft",
      "aria-label": "Delete operation " + name,
      onClick: remove2
    },
    "Delete"
  ))), /* @__PURE__ */ React18.createElement("div", { className: "gl-pad gl-stack" }, /* @__PURE__ */ React18.createElement(Uses, { refs, kind }), issue && !issue.field && /* @__PURE__ */ React18.createElement("div", { className: "gl-design-error", tabIndex: -1 }, /* @__PURE__ */ React18.createElement(Problem, null, issue.message)), /* @__PURE__ */ React18.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React18.createElement(
    Input,
    {
      label: "Operation name",
      maxLength: 48,
      value: s.name,
      error: nameError(d.steps, id2, "step", cfg.steps),
      note: nameHelp,
      onChange: (name2) => set({ name: name2 })
    }
  ), /* @__PURE__ */ React18.createElement(
    Input,
    {
      label: "Worker",
      options: Object.keys(cfg.workers),
      value: s.worker,
      onChange: (worker) => set({ worker }),
      note: "Edit this Worker\u2019s role prompt and model in Team. Preview prompt shows the role and operation together."
    }
  )), /* @__PURE__ */ React18.createElement(
    Input,
    {
      label: "Operation prompt",
      value: s.prompt,
      rows: Math.min(15, Math.max(5, Math.ceil(s.prompt.length / 87))),
      note: /* @__PURE__ */ React18.createElement(React18.Fragment, null, "Describe the task. Place ", /* @__PURE__ */ React18.createElement("code", null, slot), " once where the choices should appear."),
      maxLength: 65536,
      error: slots !== 1 ? "Include " + slot + " exactly once." : issue?.field === "prompt" && !issue.choice ? issue.message : null,
      onChange: (prompt) => set({ prompt })
    }
  ), /* @__PURE__ */ React18.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React18.createElement(Button, { tone: "small", "aria-expanded": preview, onClick: () => toggle(!preview) }, preview ? "Hide preview" : "Preview prompt"), !slots && /* @__PURE__ */ React18.createElement(Button, { tone: "small", onClick: () => set({ prompt: s.prompt.trimEnd() + "\n\n" + slot }) }, "Insert choices")), preview && /* @__PURE__ */ React18.createElement(Preview, { id: id2 }), /* @__PURE__ */ React18.createElement(Choices, { id: id2, refs })));
}
function Library() {
  const { d } = useDesigner();
  const selected = useLibrary();
  const { kind, id: id2 } = selected;
  const refs = references(d, kind, id2);
  return /* @__PURE__ */ React18.createElement("div", { className: "gl-library" }, /* @__PURE__ */ React18.createElement(Index, { kind, id: id2 }), /* @__PURE__ */ React18.createElement(
    "section",
    {
      className: "gl-definition gl-panel",
      tabIndex: -1,
      key: ref(kind, id2),
      "aria-label": kind === "step" ? "Worker operation" : "Built-in operation"
    },
    kind === "step" ? /* @__PURE__ */ React18.createElement(WorkerStep, { ...selected, refs }) : /* @__PURE__ */ React18.createElement(Builtin, { id: id2, kind, refs })
  ));
}

// pipeline-steps.jsx
import React19, { useState as useState17 } from "react";
var closed = (n) => ["prerequisites", "merge", "close"].includes(n.operation);
var at = (id2) => '[data-node="' + id2 + '"] ';
var routeAt = (id2, k) => at(id2) + '[data-route="' + k + '"] ';
var kindOf = (n) => n.step ? "step" : n.operation ? "operation" : "wait";
var codeOf = (n) => kindOf(n) + "." + n[kindOf(n)];
function useStep(id2) {
  const all = useDesigner();
  const { pipe, p, view, show, action, d } = all;
  const node = p.states[id2];
  const bound = resolve(node, d.steps);
  const set = (fields) => action((next) => Object.assign(next.pipelines[pipe].states[id2], fields));
  const change = (fn) => action((next) => fn(next.pipelines[pipe].states[id2]));
  const editing = view.step === id2 ? view.editor : "";
  const done = () => show({}, at(id2) + ".gl-step-trigger");
  return { ...all, node, bound, set, change, editing, done };
}
function Insert({ id: id2, result }) {
  const { p, show, view, d } = useDesigner();
  const disabled = Object.keys(p.states).length >= 64;
  const step = id2 && p.states[id2];
  const label2 = step ? "Insert step after " + display(step) + " \xB7 " + choiceLabel(d, step, result) : "Insert first step before " + display(p.states[p.entry]);
  const open = view.editor === "insert" && id2 === view.step && result === view.result;
  return /* @__PURE__ */ React19.createElement(
    Button,
    {
      icon: "plus",
      tone: "ghost small gl-insert",
      disabled,
      title: disabled ? "A pipeline supports up to 64 steps" : label2,
      "aria-label": label2,
      "aria-expanded": open,
      onClick: () => show(open ? {} : { editor: "insert", step: id2, result }, open ? null : ".gl-inserting select")
    },
    step ? "Step" : "First step"
  );
}
function Choose({ id: id2, result, replace = false }) {
  const { cfg, catalog, d, p, pipe, show, action, reject } = useDesigner();
  const old = replace ? p.states[id2] : void 0;
  const [picked, pick] = useState17();
  const [continuation, select] = useState17();
  const previous = replace ? null : id2 ? p.states[id2].on[result] : { to: p.entry };
  const value = picked ?? (old ? codeOf(old) : "");
  const [kind, key] = value.split(".");
  const worker = kind === "step";
  const name = worker ? display(d.steps[key]) : key;
  const step = key && placement(old?.name || fresh(p.states, name), kind, key, d, catalog, old);
  const current = old && codeOf(old) === value;
  const problem = worker && !current && stepError(d, cfg, key);
  const selected = id2 && p.states[id2];
  const builtins = (kind2, list) => Object.keys(list).filter((op) => (kind2 === "wait" || catalog.builtins.includes(op)) && (!catalog.kinds[op] || catalog.kinds[op] === inputOf(p))).map((op) => [kind2 + "." + op, catalog.checks[op].title]);
  const options = [
    ...old ? [] : [["", "Choose a step"]],
    ...entries(d.steps).map(([id3, s]) => ["step." + id3, display(s) + " \xB7 " + s.worker]),
    ...builtins("wait", catalog.waits),
    ...builtins("operation", catalog.operations)
  ];
  const outcomes3 = step ? entries(step.on).filter(([k]) => !fixedRoute(kind, k)).map(([k]) => [k, choiceLabel(d, step, k)]) : [];
  const onward = continuation ?? outcomes3.find(([k]) => !routeName(step.on[k]))?.[0] ?? outcomes3[0]?.[0];
  const dropped = old && step ? Object.keys(old.on).map((k) => choiceLabel(d, old, k)).filter((label2) => !Object.keys(step.on).some((k) => choiceLabel(d, step, k) === label2)) : [];
  const commit = () => {
    if (!step || current || problem) return;
    const target = old ? id2 : step.name;
    action(
      (next) => {
        const pipeline = next.pipelines[pipe];
        if (old) pipeline.states[id2] = step;
        else insert(pipeline, step, routeName(previous) ? onward : null, id2, result);
      },
      { editor: "step", step: target },
      at(target) + ".gl-step-fields input",
      !old
    );
    pick();
  };
  return /* @__PURE__ */ React19.createElement("div", { className: old ? "gl-stack" : "gl-inline gl-inserting gl-stack" }, !old && /* @__PURE__ */ React19.createElement("h4", null, selected ? "Insert after " + display(selected) + " \xB7 " + choiceLabel(d, selected, result) : "Insert before " + display(p.states[p.entry])), /* @__PURE__ */ React19.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React19.createElement(
    Input,
    {
      label: "Choose operation",
      value,
      options,
      onChange: (v) => {
        pick(v);
        select();
      }
    }
  ), step && previous && routeName(previous) && outcomes3.length > 1 && /* @__PURE__ */ React19.createElement(
    Input,
    {
      label: "Continue to " + (previous.to ? display(p.states[previous.to]) : display(d.pipelines[previous.pipeline])) + " on",
      value: onward,
      options: outcomes3,
      onChange: select
    }
  )), problem && /* @__PURE__ */ React19.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React19.createElement(Problem, null, problem.message), /* @__PURE__ */ React19.createElement(Button, { tone: "small", onClick: () => reject({ ...problem, page: "steps", kind: "step", id: key }) }, "Fix in Operations")), step && !current && !problem && /* @__PURE__ */ React19.createElement(React19.Fragment, null, /* @__PURE__ */ React19.createElement("p", null, worker ? "Worker \xB7 " + d.steps[key].worker : catalog.checks[key].inputs, " Outcomes \xB7", " ", Object.keys(step.on).map((k) => choiceLabel(d, step, k)).join(", ")), old && /* @__PURE__ */ React19.createElement("p", null, "Matching outcomes keep their destinations.", " ", dropped.length ? "Remove these routes \xB7 " + dropped.join(", ") : ""), /* @__PURE__ */ React19.createElement("p", null, "Choose the missing destinations on the diagram before saving.")), (!old || !current) && /* @__PURE__ */ React19.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React19.createElement(Button, { tone: "small primary", disabled: !step || !!problem, onClick: commit }, old ? "Replace step" : "Insert step"), /* @__PURE__ */ React19.createElement(
    Button,
    {
      tone: "small ghost",
      onClick: () => old ? pick() : show({}, id2 ? routeAt(id2, result) + ".gl-insert" : ".gl-design-labels button")
    },
    "Cancel"
  )));
}
function RemoveStep({ id: id2 }) {
  const { p, pipe, action, node, d, show } = useStep(id2);
  const routes = incoming(p, id2);
  const redirects = routes.map(
    ({ step, result }) => display(p.states[step]) + " \xB7 " + choiceLabel(d, p.states[step], result)
  );
  if (p.entry === id2) redirects.unshift("Entry step");
  const allowed = (k) => k !== id2;
  const options = Object.entries(p.states).filter(([k]) => allowed(k)).map(([k, n]) => [k, display(n)]);
  const choices2 = Array.from(
    new Set(
      Object.values(node.on).map((r) => r.to).filter((k) => k && allowed(k))
    )
  );
  const [target, select] = useState17(choices2.length === 1 ? choices2[0] : "");
  return /* @__PURE__ */ React19.createElement("div", { className: "gl-inline gl-stack" }, /* @__PURE__ */ React19.createElement("h4", null, "Remove ", display(node)), redirects.length > 0 ? /* @__PURE__ */ React19.createElement(
    Input,
    {
      label: "Send incoming routes to",
      options: [["", "Choose a replacement"], ...options],
      value: target,
      onChange: select,
      note: "This changes " + redirects.join(", ") + ". Other branches stay in place."
    }
  ) : /* @__PURE__ */ React19.createElement("p", null, "This position has no incoming routes."), /* @__PURE__ */ React19.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React19.createElement(Button, { tone: "small", onClick: () => show({ step: id2, editor: "step" }, at(id2) + ".gl-step-trigger") }, "Keep step"), /* @__PURE__ */ React19.createElement(
    Button,
    {
      tone: "small dangerText",
      disabled: !!redirects.length && !target,
      onClick: () => action(
        (next) => remove(next.pipelines[pipe], id2, target),
        {},
        at(target || p.entry) + ".gl-step-trigger"
      )
    },
    "Remove from pipeline"
  )));
}
function StepFields({ id: id2 }) {
  const { p, node, set, show, done, d, catalog } = useStep(id2);
  const from = incoming(p, id2).map(
    ({ step, result }) => display(p.states[step]) + " \xB7 " + choiceLabel(d, p.states[step], result)
  );
  const invalid = nameError(p.states, id2, "position");
  const contract = catalog.checks[node.operation || node.wait];
  const fixed = closed(node);
  return /* @__PURE__ */ React19.createElement("div", { className: "gl-inline gl-stack gl-step-fields" }, /* @__PURE__ */ React19.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React19.createElement(
    Input,
    {
      label: "Position name",
      value: node.name,
      maxLength: 48,
      error: invalid,
      onChange: (name) => set({ name }),
      note: "A local name for this step in the diagram."
    }
  ), /* @__PURE__ */ React19.createElement(Choose, { id: id2, replace: true })), from.length > 0 && /* @__PURE__ */ React19.createElement("p", null, "Reached from ", from.join(", ")), contract && /* @__PURE__ */ React19.createElement("p", null, /* @__PURE__ */ React19.createElement("b", null, contract.actor), " \xB7 ", contract.inputs), /* @__PURE__ */ React19.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React19.createElement(Check, { checked: node.stackable, onChange: (stackable) => set({ stackable }) }, "Allow dependent cards to stack on work at this step"), /* @__PURE__ */ React19.createElement(
    Check,
    {
      checked: !!node.requires_closed || fixed,
      disabled: fixed,
      onChange: (requires_closed) => set({ requires_closed })
    },
    "Wait for all prerequisites to close before proceeding"
  )), /* @__PURE__ */ React19.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React19.createElement(
    Button,
    {
      tone: "small dangerText",
      disabled: Object.keys(p.states).length === 1,
      onClick: () => show({ step: id2, editor: "remove" }, at(id2) + ".gl-inline :is(select,button:enabled)")
    },
    "Remove step"
  ), /* @__PURE__ */ React19.createElement("small", { className: "gl-grow" }, "Removing a position keeps its definition in Operations.", " ", /* @__PURE__ */ React19.createElement(Doc, { topic: "priority" }, "Dependencies and stacking")), /* @__PURE__ */ React19.createElement(Button, { tone: "small", disabled: !!invalid, onClick: done }, "Done")));
}
function Route({ id: id2, k, sequence }) {
  const { d, pipe, p, node, bound, catalog, change, editing, view, show, problem, open } = useStep(id2);
  const { pending } = useApp();
  const route = node.on[k];
  const key = choiceLabel(d, node, k);
  const label2 = display(node);
  const selected = view.result === k && editing === "result";
  const hint = conditions(bound, k, catalog);
  const value = routeName(route);
  const loop = route.to && sequence.indexOf(route.to) <= sequence.indexOf(id2);
  const fixed = node.operation && fixedRoute("operation", k);
  const invalid = problem?.pipe === pipe && problem.step === id2 && problem.result === k;
  const publication = bound?.choices?.[k]?.publish;
  const closes = node.operation === "merge" && k === "ready";
  const allowed = (r) => connects(d, p, node, k, r);
  const destinations = sequence.filter((to) => allowed({ to }));
  const transferrable = Object.entries(d.pipelines).filter(([pipeline]) => allowed({ pipeline }));
  const incompatible = value && !allowed(route);
  const redirect = (option) => change((n) => {
    n.on[k] = chosen(option);
  });
  return /* @__PURE__ */ React19.createElement(React19.Fragment, null, /* @__PURE__ */ React19.createElement(
    "div",
    {
      className: "gl-wire" + (selected ? " selected" : "") + (route.pipeline ? " transfer" : "") + (!value || incompatible ? " missing" : ""),
      "data-route": k
    },
    /* @__PURE__ */ React19.createElement("div", { className: "gl-return" }, node.step ? /* @__PURE__ */ React19.createElement(
      Button,
      {
        tone: "ghost small",
        "aria-expanded": selected,
        title: bound.choices[k].prompt,
        "aria-label": "Result " + key + " on " + label2,
        onClick: () => show(
          selected ? {} : { step: id2, editor: "result", result: k },
          selected ? void 0 : routeAt(id2, k) + "button"
        )
      },
      /* @__PURE__ */ React19.createElement("code", null, key),
      " ",
      /* @__PURE__ */ React19.createElement(Icon, { name: "right", size: 12 })
    ) : /* @__PURE__ */ React19.createElement("code", null, key)),
    /* @__PURE__ */ React19.createElement("div", { className: "gl-path", "aria-hidden": "true" }, loop ? "\u21A9" : "\u2192"),
    /* @__PURE__ */ React19.createElement("div", { className: "gl-go" }, fixed ? /* @__PURE__ */ React19.createElement("span", null, k === "blocked" ? "Wait for resolution" : k === "pending" ? "Wait for a change" : "Complete card") : /* @__PURE__ */ React19.createElement(
      "select",
      {
        "aria-label": "Destination for " + key + " on " + label2,
        value: incompatible ? "" : value,
        disabled: pending,
        "aria-invalid": invalid || void 0,
        title: incompatible ? "Choose a destination for this publication" : route.to ? "Continue to " + stepTitle(resolve(p.states[route.to], d.steps), catalog) : route.wait ? "Wait for resolution, then retry " + label2 : "Choose a step or transfer this card",
        onChange: (event) => redirect(event.target.value)
      },
      /* @__PURE__ */ React19.createElement("option", { value: "", disabled: true }, "Choose destination"),
      !!destinations.length && /* @__PURE__ */ React19.createElement("optgroup", { label: "Steps" }, destinations.map((step) => /* @__PURE__ */ React19.createElement("option", { key: step, value: "to." + step }, display(p.states[step]), step === id2 ? " (repeat)" : ""))),
      !!transferrable.length && /* @__PURE__ */ React19.createElement("optgroup", { label: "Transfer this card" }, transferrable.map(([name, target]) => /* @__PURE__ */ React19.createElement("option", { key: name, value: "pipeline." + name }, "Pipeline ", display(target)))),
      node.step && !publication && /* @__PURE__ */ React19.createElement("option", { value: "wait.resolution" }, "Wait for resolution")
    )),
    /* @__PURE__ */ React19.createElement("div", { className: "gl-wire-action" }, !fixed && !route.wait && !closes && !["report", "plan"].includes(publication) && /* @__PURE__ */ React19.createElement(Insert, { id: id2, result: k }), route.pipeline && !incompatible && /* @__PURE__ */ React19.createElement(
      Button,
      {
        tone: "small ghost",
        icon: "arrow",
        title: "Open pipeline " + display(d.pipelines[route.pipeline]),
        "aria-label": "Open pipeline " + display(d.pipelines[route.pipeline]) + " from " + label2,
        onClick: () => open({ pipe: route.pipeline })
      },
      "Open"
    )),
    /* @__PURE__ */ React19.createElement("small", null, [
      ...route.wait === "resolution" && !incompatible ? ["Retry " + label2] : [],
      ...hint ? [hint] : []
    ].join(" \xB7 "))
  ), invalid && /* @__PURE__ */ React19.createElement("div", { className: "gl-design-error", tabIndex: -1 }, /* @__PURE__ */ React19.createElement(Problem, null, problem.message)), selected && /* @__PURE__ */ React19.createElement("div", { className: "gl-inline gl-stack" }, /* @__PURE__ */ React19.createElement("p", { className: "gl-map-copy" }, bound.choices[k].prompt), /* @__PURE__ */ React19.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React19.createElement(
    Button,
    {
      tone: "small",
      onClick: () => show({ page: "steps", kind: "step", id: node.step }, '[data-choice="' + k + '"] textarea')
    },
    "Open choice in Operations"
  ))), editing === "insert" && view.result === k && /* @__PURE__ */ React19.createElement(Choose, { key: k, id: id2, result: k }));
}
function Step({ id: id2, sequence }) {
  const { d, p, pipe, show, node, bound, revision, editing, problem, catalog, prepare } = useStep(id2);
  const fields = editing === "step";
  const label2 = display(node);
  const activeError = problem?.pipe === pipe && problem.step === id2;
  const stepName = stepTitle(bound, catalog);
  const kind = kindOf(node);
  const expand = () => show(fields ? {} : { step: id2, editor: "step" }, fields ? void 0 : at(id2) + ".gl-step-fields input");
  const test = () => {
    if (editing === "test") show({});
    else if (prepare()) show({ step: id2, editor: "test" }, at(id2) + ".gl-test");
  };
  return /* @__PURE__ */ React19.createElement(
    "li",
    {
      "data-node": id2,
      className: (node.step ? "worker" : node.wait ? "decision" : "check") + (editing ? " gl-open" : "") + (activeError ? " gl-invalid-node" : "")
    },
    /* @__PURE__ */ React19.createElement("div", { className: "gl-map-node" }, /* @__PURE__ */ React19.createElement(
      Button,
      {
        tone: "ghost gl-step-trigger",
        "aria-label": stepName + " " + label2 + " step",
        "aria-expanded": fields,
        onClick: expand
      },
      /* @__PURE__ */ React19.createElement("b", null, stepName),
      " ",
      /* @__PURE__ */ React19.createElement("code", null, label2),
      /* @__PURE__ */ React19.createElement(Icon, { name: "right", size: 14 })
    ), /* @__PURE__ */ React19.createElement("small", null, p.entry === id2 && /* @__PURE__ */ React19.createElement("strong", null, "Start \xB7 "), node.step ? "Operation \xB7 " + display(d.steps[node.step]) : node.wait ? "Wait for a decision" : "Automatic check", node.stackable && " \xB7 Stacking allowed", (node.requires_closed || closed(node)) && " \xB7 Needs closed prerequisites"), /* @__PURE__ */ React19.createElement("div", { className: "gl-step-actions" }, /* @__PURE__ */ React19.createElement(
      Button,
      {
        tone: "ghost small",
        "aria-label": (node.step ? "Open operation for " : "Inputs & outcomes for ") + label2,
        onClick: () => show({ page: "steps", kind, id: node[kind] }, ".gl-definition")
      },
      node.step ? "Open operation" : "Inputs & outcomes"
    ), node.step && /* @__PURE__ */ React19.createElement(
      Button,
      {
        tone: "ghost small gl-test-trigger",
        icon: "play",
        "aria-label": "Test reply for " + label2,
        "aria-expanded": editing === "test",
        onClick: test
      },
      "Test reply"
    ))),
    /* @__PURE__ */ React19.createElement("div", { className: "gl-wires" }, Object.keys(node.on).map((k) => /* @__PURE__ */ React19.createElement(Route, { key: k, id: id2, k, sequence }))),
    activeError && !problem.result && !nameError(p.states, id2, "step") && /* @__PURE__ */ React19.createElement("div", { tabIndex: -1, className: "gl-design-error" }, /* @__PURE__ */ React19.createElement(Problem, null, problem.message)),
    fields && /* @__PURE__ */ React19.createElement(StepFields, { key: codeOf(node), id: id2 }),
    editing === "remove" && /* @__PURE__ */ React19.createElement(RemoveStep, { id: id2 }),
    editing === "test" && /* @__PURE__ */ React19.createElement(TestReply, { key: revision, id: id2 })
  );
}
function StepList() {
  const { p, view } = useDesigner();
  const sequence = sequenceOf(p);
  return /* @__PURE__ */ React19.createElement(React19.Fragment, null, /* @__PURE__ */ React19.createElement("div", { className: "gl-design-labels" }, /* @__PURE__ */ React19.createElement("div", null, "Step ", /* @__PURE__ */ React19.createElement(Insert, null)), /* @__PURE__ */ React19.createElement("div", null, /* @__PURE__ */ React19.createElement("span", null, "Outcome"), /* @__PURE__ */ React19.createElement("span", null, "Destination"), /* @__PURE__ */ React19.createElement("span", null, "Conditions"))), view.editor === "insert" && !view.step && /* @__PURE__ */ React19.createElement(Choose, null), /* @__PURE__ */ React19.createElement("ol", { className: "gl-map gl-editable", "aria-label": display(p) + " steps" }, sequence.map((id2) => /* @__PURE__ */ React19.createElement(Step, { key: id2, id: id2, sequence }))));
}

// pipeline-editor.jsx
var tabs2 = ["Team", "Operations", "Pipelines", "Schedules", "Instructions", "workflow.yaml"];
var pages = {
  Team: "team",
  Operations: "steps",
  Pipelines: "pipeline",
  Schedules: "schedules",
  Instructions: "instructions",
  "workflow.yaml": "yaml"
};
function identities(cfg) {
  return JSON.stringify([
    cfg.resources,
    cfg.backup,
    Object.entries(cfg.workers).filter(([, v]) => v.app).map(([k, v]) => [k, v.app])
  ]);
}
function UpdateNotice({ editor, open }) {
  const [updates, set] = useState18();
  useEffect13(() => {
    let current = true;
    set();
    editor.command("updates").then(
      (result) => current && set(result),
      () => current && set({ error: true })
    );
    return () => {
      current = false;
    };
  }, [editor.revision]);
  if (!updates || editor.yaml?.merged || editor.stale) return null;
  if (updates.error) return /* @__PURE__ */ React20.createElement(Problem, null, "Could not check for workflow updates. Open workflow.yaml to compare.");
  const describe2 = (keys) => keys.map((key) => key.replaceAll("_", " ").replaceAll(".", " \u2192 ")).join(", ");
  return /* @__PURE__ */ React20.createElement("div", { className: "gl-advice gl-stack" }, /* @__PURE__ */ React20.createElement("strong", null, "Gal\xE8re has a new workflow template"), !!updates.changed.length && /* @__PURE__ */ React20.createElement("span", null, "Changed in Gal\xE8re \xB7 ", describe2(updates.changed)), !!updates.edited.length && /* @__PURE__ */ React20.createElement("span", null, "Also edited in this project \xB7 ", describe2(updates.edited)), /* @__PURE__ */ React20.createElement("span", null, "Merge applies updates to your draft. Review local edits or ask Repair Service about conflicts. Only Save changes activates the update."), !editor.raw && /* @__PURE__ */ React20.createElement("div", null, /* @__PURE__ */ React20.createElement(Button, { onClick: open }, "Review workflow update")));
}
function Workflow() {
  const {
    project,
    go,
    state: { catalog, cards },
    destination,
    pipelineSelection,
    pending
  } = useApp();
  const [view, choose] = useState18(() => {
    const last = pipelineSelection.current.get(project.id);
    if (destination?.instructionSource) {
      const { group, key } = destination.instructionSource;
      if (group === "Operations") return { page: "steps", kind: "step", id: key };
      if (group === "Schedules") return { page: "schedules", instruction: { group, key } };
      return { page: "team", instruction: { group, key } };
    }
    if (destination?.pipeline) return { pipe: destination.pipeline };
    if (destination !== "workflow.yaml" && Object.hasOwn(pages, destination)) return { page: pages[destination] };
    return last || { page: "team" };
  });
  const savedStep = useRef12({ kind: view.kind, id: view.id });
  const [problem, warn] = useState18();
  const section = useRef12();
  const [target, focus] = useState18();
  const page = view.page || "pipeline";
  const library = page === "steps";
  const tab = Object.keys(pages).find((key) => pages[key] === page) || "Pipelines";
  const editor = useDocument({
    file: "workflow",
    view: view.editor === "test" ? { pipe: view.pipe } : view,
    show: (next) => choose(
      next || { page: page === "yaml" ? "team" : page, pipe: view.pipe, kind: view.kind, id: view.id }
    ),
    start: (cfg2) => ({ cfg: cfg2, d: draftFor(cfg2) }),
    prepare: () => prepare(),
    failure: (e) => failure(e),
    clear: () => warn(),
    compatible: (before, after, history) => [history, ...history.past, ...history.future].every(
      (x) => x.entry.form.cfg === before.cfg && !x.entry.yaml
    ) && compatibleRevision(before.d, after.d, before.cfg, after.cfg),
    afterSave: () => {
      warn();
      if (page === "yaml") return;
      const last = library ? view : savedStep.current;
      savedStep.current = {
        kind: last.kind,
        id: last.kind === "step" && d.steps[last.id] ? display(d.steps[last.id]) : last.id
      };
      choose({ page, pipe: display(p), ...library ? savedStep.current : {} });
    }
  });
  const {
    form: { cfg, d },
    revision,
    dirty,
    saving
  } = editor;
  const pipe = view.pipe && Object.hasOwn(d.pipelines, view.pipe) ? view.pipe : d.default_pipeline;
  const p = d.pipelines[pipe];
  useEffect13(() => {
    if (!dirty && !saving && page !== "yaml")
      pipelineSelection.current.set(project.id, { page, pipe, kind: view.kind, id: view.id });
  }, [dirty, saving, project.id, page, pipe, view.kind, view.id]);
  useLayoutEffect5(() => {
    if (!target || pending) return;
    const here = section.current;
    if (!here) return;
    const field = here.querySelector(target.selector) || here.querySelector("[aria-invalid=true]") || here.querySelector(".gl-design-error") || here;
    field.closest("details")?.setAttribute("open", "");
    field.focus({ preventScroll: true });
    if (target.select && field instanceof HTMLInputElement) field.select();
    if (field === here)
      here.parentElement.querySelector(".gl-design-tabs")?.scrollIntoView({ block: "nearest" });
    else if (field.matches(".gl-definition")) field.scrollIntoView({ block: "start", inline: "nearest" });
    else field.scrollIntoView({ block: "nearest", inline: "nearest" });
    focus();
  }, [target, pending]);
  const show = (next, selector, select = false) => {
    if (library) savedStep.current = { kind: view.kind, id: view.id };
    choose({ pipe, ...next });
    if (selector) focus({ selector, select });
  };
  const action = (mutate, next, selector, select) => {
    if (pending || saving) return;
    const draft = copy(d);
    mutate(draft);
    editor.update({ cfg, d: draft });
    if (next) show(next, selector, select);
    else if (view.editor === "test") show({});
  };
  const reject = (err) => {
    warn(err);
    const { message, ...path } = err;
    if (err.pipe || err.page) {
      show(path, "[aria-invalid=true]");
    } else focus({ selector: ".gl-design-error" });
    return true;
  };
  const failure = (e) => {
    const message = e.fields?.config || e.message;
    if (!message) return false;
    const issue = locate(d, message);
    if (!issue.step && !issue.id && !e.fields?.config) return false;
    return reject(issue);
  };
  const prepare = () => {
    const error = firstError(d, cfg);
    if (error) {
      reject(error);
      return;
    }
    return materialize(d, cfg);
  };
  const workflow = {
    dirty,
    revision,
    cfg: tab === "Team" || tab === "Schedules" ? materialize(d, cfg).config : cfg,
    setPrompt: (group, key, text) => editor.update({ d, cfg: { ...cfg, [group]: { ...cfg[group], [key]: text } } }),
    apply: (next) => {
      const { workers, staff, schedules, resources, backup } = next;
      const draft = copy(d);
      for (const op of Object.values(draft.steps)) op.worker = next.steps[display(op)].worker;
      editor.update({ cfg: { ...cfg, workers, staff, schedules, resources, backup }, d: draft }, false);
    }
  };
  const open = (dest) => show(dest, ".gl-design-section");
  const create = (from) => {
    const id2 = fresh(
      d.pipelines,
      from ? display(d.pipelines[from]).slice(0, 39) + "Copy" : "pipeline",
      cfg.pipelines
    );
    const src = from || d.default_pipeline;
    action(
      (next) => duplicate(next, src, id2),
      { pipe: id2, editor: "name", copyOf: display(d.pipelines[src]) },
      ".gl-rename input",
      true
    );
  };
  const canAdd = Object.keys(d.pipelines).length < 64;
  const draftConfig = (library || page === "instructions") && materialize(d, cfg).config;
  const openInstructionSource = (group, key) => {
    if (group === "Operations") {
      const entry = Object.keys(d.steps).find((id2) => display(d.steps[id2]) === key);
      show({ page: "steps", kind: "step", id: entry }, ".gl-definition textarea");
    } else if (group === "Schedules") {
      show({ page: "schedules", instruction: { group, key } });
    } else if (group === "Project settings") {
      go("Project", "General");
    } else if (group === "installation") {
      go("Settings", { instruction: key });
    } else {
      show({ page: "team", instruction: { group, key } });
    }
  };
  const model = {
    d,
    cfg,
    draftConfig,
    openInstructionSource,
    stale: editor.stale,
    revision,
    catalog,
    pipe,
    p,
    view,
    show,
    action,
    problem,
    prepare,
    failure,
    reject,
    warn,
    open
  };
  const switchTab = (key) => {
    if (library) savedStep.current = { kind: view.kind, id: view.id };
    const next = { pipe, page: pages[key], ...key === "Operations" ? savedStep.current : {} };
    if (!editor.raw && (key === "Team" || key === "Schedules") && !prepare()) return;
    editor.changeView(next, key === "workflow.yaml");
  };
  useEffect13(() => {
    if (destination === "workflow.yaml") switchTab(destination);
  }, []);
  const shortcut = (event) => {
    if (pending || saving || event.defaultPrevented || event.isComposing) return;
    const key = event.key.toLowerCase();
    if (key === "escape" && view.editor) {
      event.preventDefault();
      event.stopPropagation();
      const step = view.step ? '[data-node="' + view.step + '"] ' : "";
      const trigger = {
        insert: step ? step + '[data-route="' + view.result + '"] .gl-insert' : ".gl-design-labels button",
        result: step + '[data-route="' + view.result + '"] button',
        test: step + ".gl-test-trigger",
        name: ".gl-pipe-title button",
        delete: ".gl-pipe-head .gl-row button:last-child"
      }[view.editor];
      show({}, trigger || step + ".gl-step-trigger");
      return;
    }
    editor.bind.onKeyDown(event);
  };
  const stored = Object.hasOwn(cfg.pipelines, pipe);
  const refs = uses(d, pipe);
  const assigned2 = stored ? cards.filter((r) => !r.closed && r.pipeline === pipe) : [];
  const openCount = assigned2.length;
  const deleteHint = assigned2.some((r) => !r.snapshot && r.selection?.manual) ? "Reassign waiting cards that explicitly use this pipeline, or rename it." : refs.length ? "Change incoming routes before deleting" : "";
  const nameIssue = nameError(d.pipelines, pipe, "pipeline", cfg.pipelines);
  return /* @__PURE__ */ React20.createElement(Designer.Provider, { value: model }, /* @__PURE__ */ React20.createElement("div", { className: "gl-designer", ...editor.bind, onKeyDown: shortcut }, /* @__PURE__ */ React20.createElement(UpdateNotice, { editor, open: () => switchTab("workflow.yaml") }), /* @__PURE__ */ React20.createElement(Tabs, { label: "Workflow", items: tabs2, selected: tab, choose: switchTab }, editor.raw ? /* @__PURE__ */ React20.createElement(YamlEditor, { editor }) : page === "team" ? /* @__PURE__ */ React20.createElement(Team, { workflow, instruction: view.instruction }) : page === "instructions" ? /* @__PURE__ */ React20.createElement(Panel, { name: "Review instructions", sub: "Choose a workflow version and a simulated turn to see the instructions in the order Gal\xE8re sends them." }, /* @__PURE__ */ React20.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React20.createElement(
    InstructionPreview,
    {
      draft: draftConfig,
      draftRevision: revision,
      stale: editor.stale,
      open: openInstructionSource
    }
  ))) : page === "schedules" ? /* @__PURE__ */ React20.createElement(Schedules, { workflow, instruction: view.instruction }) : /* @__PURE__ */ React20.createElement(React20.Fragment, null, /* @__PURE__ */ React20.createElement(
    Heading,
    {
      name: library ? "Operations" : "Pipelines",
      note: /* @__PURE__ */ React20.createElement(React20.Fragment, null, library ? "Define a Worker\u2019s task and the choices it can return. Inspect built-in checks and waits here." : "Choose an operation for each position and set where its outcomes send the card.", " ", library ? /* @__PURE__ */ React20.createElement(Doc, { topic: "steps" }, "How to edit an operation") : /* @__PURE__ */ React20.createElement(Doc, { topic: "pipeline" }, "Pipeline guide"))
    },
    library ? /* @__PURE__ */ React20.createElement(NewStep, null) : /* @__PURE__ */ React20.createElement(Button, { icon: "plus", onClick: () => create(), disabled: !canAdd }, "New pipeline")
  ), !library && /* @__PURE__ */ React20.createElement("div", { className: "gl-design-tabs", role: "group", "aria-label": "Pipelines and defaults" }, Object.entries(d.pipelines).map(([k, row]) => /* @__PURE__ */ React20.createElement(
    Button,
    {
      key: k,
      "aria-pressed": page === "pipeline" && pipe === k,
      onClick: () => open({ pipe: k })
    },
    display(row)
  )), /* @__PURE__ */ React20.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React20.createElement(Button, { "aria-pressed": page === "defaults", onClick: () => open({ page: "defaults" }) }, "Defaults & limits")), /* @__PURE__ */ React20.createElement("div", { className: "gl-design-section", tabIndex: -1, ref: section }, problem && !problem.step && !problem.id && problem.field !== "limit" && problem.editor !== "name" && /* @__PURE__ */ React20.createElement("div", { className: "gl-design-error", tabIndex: -1 }, /* @__PURE__ */ React20.createElement(Problem, null, problem.message)), library ? /* @__PURE__ */ React20.createElement(Library, null) : page === "defaults" ? /* @__PURE__ */ React20.createElement(Defaults, { ...model, saving }) : /* @__PURE__ */ React20.createElement("section", { className: "gl-panel gl-pipeline", "aria-label": "Pipeline " + display(p) }, /* @__PURE__ */ React20.createElement("div", { className: "gl-pipe-head" }, /* @__PURE__ */ React20.createElement("div", { className: "gl-pipe-title" }, view.editor === "name" ? /* @__PURE__ */ React20.createElement("div", { className: "gl-rename" }, /* @__PURE__ */ React20.createElement(
    Input,
    {
      label: "Pipeline name",
      value: p.name,
      error: nameIssue,
      maxLength: 48,
      onChange: (v) => action((x) => {
        x.pipelines[pipe].name = v;
      }),
      onKeyDown: (e) => {
        if (e.key === "Enter" && !nameIssue) show({}, ".gl-pipe-title button");
      }
    }
  ), /* @__PURE__ */ React20.createElement(
    Button,
    {
      tone: "small",
      disabled: !!nameIssue,
      onClick: () => show({}, ".gl-pipe-title button")
    },
    "Done"
  )) : /* @__PURE__ */ React20.createElement("h3", null, /* @__PURE__ */ React20.createElement(
    Button,
    {
      tone: "ghost",
      "aria-label": "Rename pipeline " + display(p),
      onClick: () => show({ editor: "name" }, ".gl-rename input", true)
    },
    display(p),
    " ",
    /* @__PURE__ */ React20.createElement(Icon, { name: "edit", size: 14 })
  )), /* @__PURE__ */ React20.createElement("p", null, catalog.inputs[inputOf(p)], " \xB7 ", refs.join(" \xB7 ") || "No incoming routes"), !!openCount && /* @__PURE__ */ React20.createElement("small", null, openCount, " open ", openCount === 1 ? "card" : "cards", " assigned.", " ", !refs.length && deleteHint)), /* @__PURE__ */ React20.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React20.createElement(
    Input,
    {
      label: "Entry step",
      value: p.entry,
      options: Object.entries(p.states).map(([id2, node]) => [id2, display(node)]),
      onChange: (id2) => action((x) => {
        x.pipelines[pipe].entry = id2;
      })
    }
  ), /* @__PURE__ */ React20.createElement(
    Button,
    {
      tone: "small",
      disabled: !canAdd,
      "aria-label": "Copy pipeline " + display(p),
      onClick: () => create(pipe)
    },
    "Copy"
  ), /* @__PURE__ */ React20.createElement(
    Button,
    {
      tone: "small dangerText",
      disabled: !!deleteHint,
      "aria-label": "Delete pipeline " + display(p),
      title: deleteHint || "Delete this pipeline from the draft",
      onClick: () => show({ editor: "delete" }, ".gl-delete button")
    },
    "Delete"
  ))), view.editor === "delete" && !deleteHint && /* @__PURE__ */ React20.createElement("div", { className: "gl-delete gl-line" }, /* @__PURE__ */ React20.createElement("p", { className: "gl-grow" }, "Remove ", display(p), " from this draft? Its operations stay available in Operations. Cards that already started keep their routes and Worker settings."), /* @__PURE__ */ React20.createElement(Button, { tone: "small", onClick: () => show({}) }, "Keep pipeline"), /* @__PURE__ */ React20.createElement(
    Button,
    {
      tone: "small dangerText",
      onClick: () => action(
        (x) => {
          delete x.pipelines[pipe];
        },
        { pipe: d.default_pipeline },
        ".gl-design-section"
      )
    },
    "Remove pipeline"
  )), view.editor === "name" && /* @__PURE__ */ React20.createElement("p", { className: "gl-name-note" }, stored ? "Intake, handoffs and future restarts follow a new name. Started cards keep their captured steps." : "Copy of " + (view.copyOf || "an existing pipeline") + ". Choose this pipeline on a card or set a handoff.", " ", nameHelp), /* @__PURE__ */ React20.createElement(StepList, null))), /* @__PURE__ */ React20.createElement("p", null, "Waiting cards use the latest saved workflow when they start. Started cards keep their", " ", /* @__PURE__ */ React20.createElement(Doc, { topic: "snapshot" }, "captured workflow"), "."))), /* @__PURE__ */ React20.createElement(SaveBar, { editor, alsoProject: identities(cfg) !== identities(project.config) })));
}
function Defaults({ d, cfg, action, saving }) {
  const options = (kind) => Object.entries(d.pipelines).filter(([, p]) => inputOf(p) === kind).map(([id2, p]) => [id2, display(p)]);
  return /* @__PURE__ */ React20.createElement(React20.Fragment, null, /* @__PURE__ */ React20.createElement(
    Panel,
    {
      name: "Pipeline defaults",
      sub: /* @__PURE__ */ React20.createElement(React20.Fragment, null, "Issues with the ", /* @__PURE__ */ React20.createElement(Doc, { topic: "intake" }, "intake label"), " ", /* @__PURE__ */ React20.createElement("b", null, cfg.label), " use the default pipeline. Add the ", /* @__PURE__ */ React20.createElement(Doc, { topic: "planning" }, "umbrella label"), " to track an objective instead.")
    },
    /* @__PURE__ */ React20.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React20.createElement(
      Input,
      {
        label: "Umbrella pipeline",
        disabled: saving,
        options: options("objective"),
        value: d.umbrella_pipeline,
        onChange: (v) => action((x) => {
          x.umbrella_pipeline = v;
        })
      }
    ), /* @__PURE__ */ React20.createElement(
      Input,
      {
        label: "Default pipeline",
        disabled: saving,
        note: "Also used for manual cards unless you choose another pipeline.",
        options: options("task"),
        value: d.default_pipeline,
        onChange: (v) => action((x) => {
          x.default_pipeline = v;
        })
      }
    ))
  ), /* @__PURE__ */ React20.createElement(
    Panel,
    {
      name: "Loop protection",
      sub: "The limit applies to every pipeline in this project. A handoff keeps the count."
    },
    /* @__PURE__ */ React20.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React20.createElement(
      Input,
      {
        label: "Maximum visits to the same Worker step",
        disabled: saving,
        type: "number",
        value: d.loop_limit,
        min: 1,
        max: 100,
        step: 1,
        error: !validLimit(d.loop_limit) ? "Enter a whole number from 1 to 100." : null,
        onChange: (v) => action((x) => {
          x.loop_limit = v;
        }),
        note: "Gal\xE8re pauses the card before another visit to this position. A new operator decision or a wait for unfinished subtasks starts a fresh count."
      }
    ), /* @__PURE__ */ React20.createElement("p", null, "Inspect the route and replies on the card before retrying. Started cards keep the limit captured at the start. ", /* @__PURE__ */ React20.createElement(Doc, { topic: "loops" }, "How to resume a paused loop")))
  ));
}

// settings.jsx
import React22, { useEffect as useEffect15, useRef as useRef13, useState as useState20, useSyncExternalStore } from "react";
import { ToggleRow } from "@hermes/plugin-sdk";

// updates.jsx
import React21, { useEffect as useEffect14, useState as useState19 } from "react";
function Updates() {
  const { state, defaultProfile, perform, write, ask, go } = useApp();
  const [offer, show] = useState19();
  const local = state.local_patch?.build === state.build ? state.local_patch : null;
  const upstream = local?.base || state.release?.build === state.build && state.release.revision;
  const active = local?.repairs.length || 0;
  const check = () => perform(async () => {
    show();
    show(await write("check_update"));
  });
  const install = () => {
    const { current, latest } = offer;
    ask(
      "Update Gal\xE8re",
      "Hermes will install revision " + latest.slice(0, 12) + " for this installation. Active turns can finish. Repair Service will check local fixes against the new release. Save edits in other tabs before continuing.",
      () => perform(async () => {
        show();
        const result = await write("update_plugin", { current, latest });
        show({ status: "installed", current: result.revision });
      }),
      "primary"
    );
  };
  return /* @__PURE__ */ React21.createElement(React21.Fragment, null, /* @__PURE__ */ React21.createElement(Panel, { name: "Gal\xE8re updates", sub: "Applies to this Hermes installation and all managed profiles." }, /* @__PURE__ */ React21.createElement("div", { className: "gl-pad gl-stack" }, /* @__PURE__ */ React21.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React21.createElement("strong", null, "Gal\xE8re ", state.version), /* @__PURE__ */ React21.createElement("span", null, "Build ", /* @__PURE__ */ React21.createElement("code", null, state.build)), upstream && /* @__PURE__ */ React21.createElement("span", null, "Upstream ", /* @__PURE__ */ React21.createElement("code", null, upstream.slice(0, 12))), /* @__PURE__ */ React21.createElement("span", { className: "gl-spacer" }), defaultProfile && /* @__PURE__ */ React21.createElement(Button, { onClick: check }, "Check for updates")), !defaultProfile && /* @__PURE__ */ React21.createElement("p", null, "Open Gal\xE8re in the default Hermes profile to check for and install updates."), offer && /* @__PURE__ */ React21.createElement("div", { className: "gl-row", role: "status" }, offer.status === "pinned" ? /* @__PURE__ */ React21.createElement("span", null, "Revision pinned. Review the pin in Hermes before changing versions.") : offer.current !== upstream && /* @__PURE__ */ React21.createElement("span", null, "Installed revision ", /* @__PURE__ */ React21.createElement("code", null, offer.current.slice(0, 12))), offer.status === "current" && /* @__PURE__ */ React21.createElement(Tag, { tone: "good" }, "Up to date"), offer.status === "installed" && /* @__PURE__ */ React21.createElement("strong", null, "Update installed. Reload the tab to verify."), offer.status === "available" && /* @__PURE__ */ React21.createElement(React21.Fragment, null, /* @__PURE__ */ React21.createElement("span", null, "Available revision ", /* @__PURE__ */ React21.createElement("code", null, offer.latest.slice(0, 12))), /* @__PURE__ */ React21.createElement(Button, { tone: "primary", onClick: install }, "Update Gal\xE8re"))), /* @__PURE__ */ React21.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React21.createElement(LogLink, { action: "update_plugin" }, "View installations"), /* @__PURE__ */ React21.createElement(LogLink, { action: "check_update" }, "View update checks")), /* @__PURE__ */ React21.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React21.createElement("strong", null, "Local repairs"), /* @__PURE__ */ React21.createElement(Tag, { tone: active ? "blue" : "dim" }, active, " active"), !!state.pending_reviews && /* @__PURE__ */ React21.createElement(Tag, { tone: "amber" }, state.pending_reviews, " awaiting review"), /* @__PURE__ */ React21.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React21.createElement(Button, { tone: "small", onClick: () => go("Settings", "Repairs") }, "Open repair notebook")), /* @__PURE__ */ React21.createElement("p", null, "Update Gal\xE8re runs ", /* @__PURE__ */ React21.createElement("code", null, "hermes plugins update galere"), ". Running turns can finish. Repair Service checks the new release, closes fixes already included and retests the rest. It installs verified corrections and postpones uncertain fixes until the problem returns."), !!state.pending_reviews && (!state.cron.enabled || state.hermes_paused) && /* @__PURE__ */ React21.createElement("p", null, "Repair reviews resume automatically when scheduling resumes."), /* @__PURE__ */ React21.createElement(Help, { title: "Verify a Gal\xE8re update" }, /* @__PURE__ */ React21.createElement("p", null, "This tab loaded Gal\xE8re ", state.version, ", build ", /* @__PURE__ */ React21.createElement("code", null, state.build), ". Compare it with the build reported by ", /* @__PURE__ */ React21.createElement("code", null, "hermes galere-check"), " on the gateway machine.", " ", /* @__PURE__ */ React21.createElement(Doc, { topic: "update" }, "How to verify an update")), /* @__PURE__ */ React21.createElement("p", null, "The scheduler reloads Gal\xE8re in idle Staff profiles after an update. Let active turns finish. If scheduling is off, run ", /* @__PURE__ */ React21.createElement("code", null, "hermes galere-check --refresh-staff"), ".", " ", /* @__PURE__ */ React21.createElement(LogLink, { action: "refresh_staff" }, "View profile reloads")), /* @__PURE__ */ React21.createElement("p", null, "If the check reports an older HTTP API, the WebApp can still use the gateway. For scripts that call the API directly, run ", /* @__PURE__ */ React21.createElement("code", null, "hermes galere-check --refresh-http"), ".", " ", /* @__PURE__ */ React21.createElement(LogLink, { action: "refresh_http" }, "View API reloads"))))), /* @__PURE__ */ React21.createElement(
    Panel,
    {
      name: "Project templates",
      sub: "Compare each project with the templates installed on this machine. Merge changes into a draft and review them before choosing Save changes."
    },
    !state.projects.length && /* @__PURE__ */ React21.createElement(Empty, null, "No projects connected."),
    state.projects.map((project) => /* @__PURE__ */ React21.createElement(ProjectTemplates, { key: project.id, project }))
  ));
}
function ProjectTemplates({ project }) {
  const { read, go, state, revision } = useApp();
  const [status, set] = useState19();
  const name = projectName(state, project.id);
  useEffect14(() => {
    let live = true;
    set();
    read("documents", { op: "status", project: project.id, revision: project.revision }).then(
      (value) => live && set(value),
      () => live && set({ error: true })
    );
    return () => {
      live = false;
    };
  }, [project.id, project.revision, revision]);
  return /* @__PURE__ */ React21.createElement("div", { className: "gl-pad gl-stack gl-rule" }, /* @__PURE__ */ React21.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React21.createElement("strong", { className: "gl-grow" }, name), !status && /* @__PURE__ */ React21.createElement("span", null, "Comparing\u2026"), status?.error && /* @__PURE__ */ React21.createElement(Problem, null, "Comparison failed. Check project Git and refresh."), ["workflow", "project"].map((file) => /* @__PURE__ */ React21.createElement(
    Button,
    {
      key: file,
      tone: "small",
      "aria-label": "Open " + file + ".yaml for " + name,
      onClick: () => go(file === "workflow" ? "Workflow" : "Project", file + ".yaml", project.id)
    },
    file,
    ".yaml"
  ))), status?.pending && /* @__PURE__ */ React21.createElement(React21.Fragment, null, /* @__PURE__ */ React21.createElement("div", { className: "gl-row" }, status.pending.length ? status.pending.map((file) => /* @__PURE__ */ React21.createElement(Tag, { key: file, tone: "amber" }, "Review ", file, ".yaml")) : /* @__PURE__ */ React21.createElement(Tag, { tone: "good" }, "Template bases current"), !status.different.length && /* @__PURE__ */ React21.createElement("span", null, "Prompts and definitions match")), !!status.different.length && /* @__PURE__ */ React21.createElement(Help, { title: "Prompts and definitions that differ \xB7 " + status.different.length }, status.different.map((key) => /* @__PURE__ */ React21.createElement("span", { key }, key.replaceAll("_", " ").replaceAll(".", " \u2192 "))))));
}

// settings.jsx
var tabs3 = ["General", "GitHub access", "Backup", "project.yaml"];
var scopes2 = {
  General: "Project resources, operator and issue selection for this project.",
  "GitHub access": "Choose the bot that acts for each repository. Private keys are shared by App ID on this installation.",
  Backup: "Sync this project\u2019s settings and Worker notes with a dedicated GitHub repository.",
  Services: "Manage the Technician and Repair Service for all projects.",
  System: "Shared by all projects on this Hermes installation.",
  GitHub: "Manage GitHub Apps and assign them to Staff profiles.",
  Repairs: "Local reports from the Repair Service across all projects.",
  "Developer settings": "Applies immediately to all Gal\xE8re projects in this browser."
};
var numeric = (value) => validId(String(value)) ? Number(value) : value;
var same2 = (a, b) => JSON.stringify(a) === JSON.stringify(b);
var globalTabs = ["System", "Services", "GitHub", "Repairs", "Updates", "Developer settings"];
function Settings() {
  const { state, selection, destination, guard: guard2, defaultProfile } = useApp();
  const [section, show] = useState20(
    destination?.repair ? "Repairs" : destination?.instruction ? "Services" : globalTabs.includes(destination) ? destination : "System"
  );
  const scope = section === "Repairs" && !defaultProfile ? "Open the default Hermes profile to manage repairs." : section === "Repairs" && !state.service_apps.RepairService ? "Assign the Repair Service App in Settings \u2192 GitHub before enabling publication." : scopes2[section];
  return /* @__PURE__ */ React22.createElement(
    Tabs,
    {
      items: globalTabs,
      selected: section,
      label: "Settings",
      choose: (tab) => guard2(() => show(tab))
    },
    section !== "Updates" && /* @__PURE__ */ React22.createElement(Heading, { name: section, note: scope + " Gal\xE8re " + state.version }),
    section === "System" && /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(Scheduler, null), /* @__PURE__ */ React22.createElement(Prerequisites, null), /* @__PURE__ */ React22.createElement(Limits, null)),
    section === "Services" && /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(Team, { installation: true }), defaultProfile && /* @__PURE__ */ React22.createElement(InstallationInstructions, { destination: destination?.instruction })),
    section === "GitHub" && /* @__PURE__ */ React22.createElement(GitHubSettings, null),
    section === "Repairs" && /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(RepairAccess, null), /* @__PURE__ */ React22.createElement(Repairs, null)),
    section === "Developer settings" && /* @__PURE__ */ React22.createElement(DeveloperSettings, { selection }),
    section === "Updates" && /* @__PURE__ */ React22.createElement(Updates, null)
  );
}
function DeveloperSettings({ selection, native = false }) {
  const enabled = useSyncExternalStore(selection.subscribe, selection.get);
  const label2 = "Allow text selection";
  const hint = "Drag across text, including button labels and messages. Press Ctrl+C or \u2318C to copy.";
  if (native)
    return /* @__PURE__ */ React22.createElement("section", { "data-selectable-text": enabled || void 0 }, /* @__PURE__ */ React22.createElement("h3", null, "Developer settings"), /* @__PURE__ */ React22.createElement(
      ToggleRow,
      {
        label: label2,
        description: hint + " " + scopes2["Developer settings"],
        checked: enabled,
        onChange: selection.set
      }
    ));
  return /* @__PURE__ */ React22.createElement(Panel, { name: "Developer settings" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-pad gl-stack" }, /* @__PURE__ */ React22.createElement(Check, { checked: enabled, onChange: selection.set }, label2), /* @__PURE__ */ React22.createElement("p", null, hint, " ", /* @__PURE__ */ React22.createElement(Doc, { topic: "developer" }, "Text selection settings")), /* @__PURE__ */ React22.createElement("p", null, "With a form open, press Ctrl+K or \u2318K and search for \u201Ctext selection\u201D to switch without losing your draft.")));
}
function normalize2(cfg) {
  const next = copy(cfg);
  next.name = next.name.trim();
  next.operator = next.operator.trim().replace(/^@/, "");
  next.label = next.label.trim();
  for (const repo of [...next.resources, ...next.backup ? [next.backup] : []]) {
    repo.name = repoName(repo.name);
    repo.branch = repo.branch.trim();
  }
  if (next.backup) next.backup.backup = next.backup.backup.trim();
  for (const app of Object.values(next.apps)) {
    app.slug = appSlug(app.slug);
    app.id = numeric(String(app.id).trim());
    app.installation = numeric(installId(String(app.installation)));
  }
  return next;
}
function ProjectPage() {
  const { project, act, ask, perform, write, select, pending, focusInvalid, open, destination } = useApp();
  const [section, show] = useState20(
    tabs3.includes(destination) && destination !== "project.yaml" ? destination : "General"
  );
  const [verified, check] = useState20();
  const [errors, mark] = useState20({});
  const [issue, explain] = useState20("");
  const [working, status] = useState20("");
  useEffect15(() => check(), [project.id, project.revision]);
  const clear = () => {
    check();
    mark({});
    explain("");
  };
  const error = (e) => {
    if (e.checks) {
      check(e.checks);
      show("GitHub access");
    } else if (e.fields) {
      const k = Object.keys(e.fields)[0] || "";
      show(k.startsWith("apps.") ? "GitHub access" : k.startsWith("backup") ? "Backup" : "General");
      mark(e.fields);
    }
    explain(e.message);
    focusInvalid();
    return true;
  };
  const editor = useDocument({
    file: "project",
    view: section,
    show: (next) => show(next || "General"),
    start: (config) => config,
    prepare: (config) => ({ config: normalize2(config) }),
    clear,
    failure: error,
    afterSave: clear
  });
  useEffect15(() => {
    if (destination === "project.yaml") editor.changeView(destination, true);
  }, []);
  const cfg = editor.form;
  const scratch = useQuery(
    section === "General" && cfg.project_scratch_directory ? "check_scratch" : null,
    { project_scratch_directory: cfg.project_scratch_directory },
    0,
    350
  );
  const patch = (changes) => editor.update({ ...cfg, ...changes });
  const verify = () => {
    const config = normalize2(cfg);
    perform(async () => {
      status("Verifying\u2026");
      clear();
      try {
        check(await write("verify", { project: project.id, config }));
      } finally {
        status("");
      }
    }, error);
  };
  const model = {
    cfg,
    patch,
    errors: { ...errors, project_scratch_directory: scratch?.error || errors.project_scratch_directory },
    dirty: editor.dirty,
    check,
    verify,
    verified,
    working
  };
  return /* @__PURE__ */ React22.createElement("div", { className: "gl-designer", ...editor.bind }, /* @__PURE__ */ React22.createElement(
    Tabs,
    {
      label: "Project",
      items: tabs3,
      selected: section,
      choose: (next) => editor.changeView(next, next === "project.yaml")
    },
    editor.raw ? /* @__PURE__ */ React22.createElement(YamlEditor, { editor }) : /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(Heading, { name: section, note: scopes2[section] }, section === "General" && /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(Button, { icon: "plus", onClick: () => open("wizard") }, "Connect a project"), /* @__PURE__ */ React22.createElement(Button, { onClick: () => open("wizard", { restore: true }) }, "Restore backup"))), issue && /* @__PURE__ */ React22.createElement("div", { tabIndex: -1, className: "gl-form-error" }, /* @__PURE__ */ React22.createElement(Problem, null, issue)), section === "General" && /* @__PURE__ */ React22.createElement(Project, { ...model }), section === "GitHub access" && /* @__PURE__ */ React22.createElement(GitHub, { ...model }), section === "Backup" && /* @__PURE__ */ React22.createElement(Backup, { ...model }), verified && !projectReady(verified, normalize2(cfg)) && /* @__PURE__ */ React22.createElement(Problem, null, "Fix project prerequisites in GitHub access and verify again before saving."), section === "General" && /* @__PURE__ */ React22.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React22.createElement("small", null, "Project Git \xB7 ", id(editor.revision), " \xB7 Worker memory is saved separately."), /* @__PURE__ */ React22.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React22.createElement(
      Button,
      {
        tone: "dangerText",
        disabled: pending || editor.dirty,
        onClick: () => ask(
          "Remove project",
          "Stop work on " + project.config.name + " and remove its cards, checkouts, local settings, Worker notes and project Staff profiles. Verify your backup first. Remote repositories, shared Staff and imported keys stay in place.",
          () => act("remove", {}, () => select(""))
        )
      },
      "Remove project"
    )))
  ), /* @__PURE__ */ React22.createElement(
    SaveBar,
    {
      editor,
      disabled: !!scratch?.error || !!(verified && !projectReady(verified, normalize2(cfg)))
    }
  ));
}
function Project({ cfg, patch, errors }) {
  const bind = (k) => ({ value: cfg[k], onChange: (v) => patch({ [k]: v }), error: errors[k] });
  const aliases = Object.keys(cfg.apps);
  return /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(Panel, { name: "Project and intake" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React22.createElement(Input, { label: "Project name", note: "Shown in Projects and on cards.", ...bind("name") }), /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: "Operator account",
      note: /* @__PURE__ */ React22.createElement(React22.Fragment, null, "The ", /* @__PURE__ */ React22.createElement(Doc, { topic: "operator" }, "GitHub account"), " that can approve work."),
      ...bind("operator")
    }
  ), /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: "Intake label",
      note: /* @__PURE__ */ React22.createElement(React22.Fragment, null, "Must exist in every project repository. Selects", " ", /* @__PURE__ */ React22.createElement(Doc, { topic: "intake" }, "eligible open issues"), ". Also create the separate", " ", /* @__PURE__ */ React22.createElement(Doc, { topic: "planning" }, "umbrella label"), " for project plans."),
      ...bind("label")
    }
  )), /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: "Worker slots",
      note: /* @__PURE__ */ React22.createElement(React22.Fragment, null, "Each ", /* @__PURE__ */ React22.createElement(Doc, { topic: "slots" }, "slot"), " lets one Worker run at a time in this project. Choose 1\u2013128. Staff run separately."),
      ...bind("slots"),
      type: "number",
      min: 1,
      max: 128
    }
  ), /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: "Project priority",
      note: "Choose 1\u20139999. With priorities of 9 and 1, two eligible projects have a 90% and 10% chance of the next card start.",
      ...bind("priority"),
      value: cfg.priority ?? 1,
      type: "number",
      min: 1,
      max: 9999
    }
  ), /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: "Outside contributions",
      ...bind("external_issues"),
      note: "For labeled issues from people other than the operator or the configured bots.",
      options: [
        ["authorize", "Require an operator comment authorizing work"],
        ["allow", "Accept all labeled issues"]
      ]
    }
  )), cfg.external_issues === "allow" && /* @__PURE__ */ React22.createElement("div", { className: "gl-callout" }, "Anyone who can get an issue labeled can submit tasks. Workers can run code on the gateway. Use this only with trusted contributors."), /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: "Card prefix",
      ...bind("card_prefix"),
      maxLength: 8,
      note: "Up to 8 letters or digits. Leave blank for the first 4 letters or digits of the project name. Existing names stay unchanged."
    }
  ), /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: "GitHub card names",
      ...bind("github_card_name"),
      options: [
        ["issue", "Issue number"],
        ["repository-issue", "Repository and issue number"]
      ],
      note: "Gal\xE8re adds the prefix and a dash. Duplicate names get _1, _2 and so on."
    }
  )), /* @__PURE__ */ React22.createElement(
    Check,
    {
      checked: !!cfg.ignore_failed_ci,
      onChange: (ignore_failed_ci) => patch({ ignore_failed_ci })
    },
    "Ignore failed CI by default when merging"
  ), /* @__PURE__ */ React22.createElement("p", null, "Each card can override this setting. The queue still waits for pending checks and respects branch protection."), /* @__PURE__ */ React22.createElement(
    Check,
    {
      checked: !!cfg.mergeability_analysis,
      onChange: (mergeability_analysis) => patch({ mergeability_analysis })
    },
    "Analyze recurring merge conflicts"
  ), /* @__PURE__ */ React22.createElement("p", null, "The GitHub Manager can open an unlabeled issue in the affected repository when repeated returns to the Developer suggest a change to file layout or generation."), /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: "Project scratch directory",
      ...bind("project_scratch_directory"),
      note: "Local root for all card scratch directories. Use an existing, writable absolute directory on the gateway without symbolic links. Loss of access pauses the project. Leave blank for Hermes storage. Applies when cards first start or restart. Saved in project Git."
    }
  ), /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: "Project instructions",
      rows: 4,
      maxLength: 32e3,
      ...bind("instructions"),
      note: /* @__PURE__ */ React22.createElement(React22.Fragment, null, "Add shared guidance to ", /* @__PURE__ */ React22.createElement(Doc, { topic: "model" }, "Worker prompts"), ", such as a test command. Keep task details in the linked source and credentials out of Git.")
    }
  ))), /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "Project resources",
      sub: /* @__PURE__ */ React22.createElement(React22.Fragment, null, "The ", /* @__PURE__ */ React22.createElement(Doc, { topic: "manager" }, "GitHub Manager"), " checks each remote repository. Choose a destination branch and a ", /* @__PURE__ */ React22.createElement(Doc, { topic: "repositories" }, "default bot"), " for each.")
    },
    cfg.resources.map((repo, i) => {
      const change = (key, value) => patch({ resources: cfg.resources.map((r, j) => i === j ? { ...repo, [key]: value } : r) });
      const field = (key) => ({
        value: repo[key],
        onChange: (v) => change(key, v),
        error: errors["resources." + i + "." + key]
      });
      const assignment = repo.identities || {};
      const suffix = cfg.resources.length === 1 ? "" : " " + (i + 1);
      return /* @__PURE__ */ React22.createElement("div", { key: i, className: "gl-pad gl-rule" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React22.createElement(
        Input,
        {
          label: "GitHub repository" + suffix,
          placeholder: "octocat/widgets",
          note: "GitHub URL or owner/repo",
          ...field("name")
        }
      ), /* @__PURE__ */ React22.createElement(
        Input,
        {
          label: "Destination branch" + suffix,
          note: "Existing branch for delivery",
          ...field("branch")
        }
      ), /* @__PURE__ */ React22.createElement(
        Input,
        {
          label: "Default App" + suffix,
          note: "Manage bots in GitHub access",
          options: aliases,
          ...field("app")
        }
      )), /* @__PURE__ */ React22.createElement("div", { className: "gl-row" }, validRepo(repoName(repo.name)) && /* @__PURE__ */ React22.createElement(Link, { url: "https://github.com/" + repoName(repo.name) + "/labels" }, "Check project labels"), /* @__PURE__ */ React22.createElement("span", { className: "gl-spacer" }), cfg.resources.length > 1 && /* @__PURE__ */ React22.createElement(
        Button,
        {
          tone: "dangerText small",
          "aria-label": "Remove repository " + (i + 1),
          onClick: () => patch({ resources: cfg.resources.filter((_, k) => k !== i) })
        },
        "Remove repository"
      )), (aliases.length > 1 || !!Object.keys(assignment).length) && /* @__PURE__ */ React22.createElement(Help, { title: "Assign Apps by agent \xB7 " + Object.keys(assignment).length + " overrides" }, /* @__PURE__ */ React22.createElement("p", null, "These choices take precedence over the Worker\u2019s App and the repository default. Each selected App needs access to this repository."), /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, [...Object.keys(cfg.staff), ...Object.keys(cfg.workers), "MergeQueue"].map((agent) => /* @__PURE__ */ React22.createElement(
        Input,
        {
          key: agent,
          label: (agent === "MergeQueue" ? "Merge queue" : label(agent)) + " identity" + suffix,
          options: [["", "Use " + (cfg.workers[agent]?.app || repo.app)], ...aliases],
          value: assignment[agent] || "",
          onChange: (v) => {
            const next = { ...assignment };
            if (v) next[agent] = v;
            else delete next[agent];
            change("identities", next);
          }
        }
      )))));
    }),
    /* @__PURE__ */ React22.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React22.createElement(
      Button,
      {
        icon: "plus",
        disabled: cfg.resources.length >= 50,
        onClick: () => patch({
          resources: [
            ...cfg.resources,
            { type: "github_repository", name: "", branch: "main", app: aliases[0], identities: {} }
          ]
        })
      },
      "Add GitHub repository"
    ), /* @__PURE__ */ React22.createElement("small", null, "Verify access in GitHub access before starting new work."))
  ), /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "Worker identities",
      sub: "Choose a default GitHub App for a Worker across repositories. An assignment on a specific repository takes precedence."
    },
    /* @__PURE__ */ React22.createElement("div", { className: "gl-pad gl-form" }, Object.entries(cfg.workers).map(([name, value]) => /* @__PURE__ */ React22.createElement(
      Input,
      {
        key: name,
        label: name + " App",
        options: [["", "Repository default"], ...aliases],
        value: value.app || "",
        onChange: (v) => patch({ workers: { ...cfg.workers, [name]: { ...value, app: v || null } } })
      }
    )))
  ));
}
function AddApp({ cfg, patch, close }) {
  const { focusInvalid } = useApp();
  const [alias, set] = useState20("");
  const repos = [...cfg.resources, cfg.backup].filter(Boolean).map((r) => repoName(r.name)).filter(validRepo);
  const [target, pick] = useState20("");
  const repo = target || repos[0];
  const owner = repo?.split("/")[0];
  const [org, selectOrg] = useState20();
  const [existing, choose] = useState20(true);
  const backupOnly = cfg.backup && repo === repoName(cfg.backup.name) && !cfg.resources.some((r) => repoName(r.name) === repo);
  const [id2, enter] = useState20("");
  const [error, warn] = useState20({});
  const add = () => {
    const name = alias.trim();
    const issues = {};
    if (!validName(name))
      issues.name = "Start with a letter. Use up to 48 letters, digits, hyphens or underscores.";
    else if (Object.hasOwn(cfg.apps, name))
      issues.name = "Use a different name. This alias is already in use.";
    if (!validId(id2.trim())) issues.id = "Enter the number next to App ID on the General page.";
    if (Object.keys(issues).length) {
      warn(issues);
      focusInvalid();
      return;
    }
    patch({ apps: { ...cfg.apps, [name]: { id: Number(id2), slug: "", installation: "" } } });
    close(name, repo);
  };
  return /* @__PURE__ */ React22.createElement(
    EditSheet,
    {
      name: "Add GitHub App",
      action: "Add to draft",
      dirty: !!alias || !!id2,
      close,
      save: add,
      wide: true
    },
    /* @__PURE__ */ React22.createElement("p", null, "Use another bot for a repository, a Worker or the backup. A new alias can also point to a different installation of the same App."),
    /* @__PURE__ */ React22.createElement(
      Input,
      {
        label: "App alias",
        note: "Local name in project settings, for example review.",
        value: alias,
        error: error.name,
        onChange: set
      }
    ),
    !!repo && /* @__PURE__ */ React22.createElement(React22.Fragment, null, repos.length > 1 && /* @__PURE__ */ React22.createElement(
      Input,
      {
        label: "Repository for lookup",
        note: "Sets the owner and permissions in the registration guide. Assign the App after adding it.",
        options: repos,
        value: repo,
        onChange: (v) => {
          pick(v);
          selectOrg(void 0);
        }
      }
    ), /* @__PURE__ */ React22.createElement(
      Registration,
      {
        owner,
        org: org ?? owner.toLowerCase() !== cfg.operator.trim().replace(/^@/, "").toLowerCase(),
        change: selectOrg,
        existing,
        choose,
        restore: backupOnly
      }
    )),
    /* @__PURE__ */ React22.createElement(
      Input,
      {
        label: "App ID",
        note: "In GitHub Apps choose Edit and copy the number next to App ID on the General page.",
        inputMode: "numeric",
        value: id2,
        error: error.id,
        onChange: enter
      }
    ),
    /* @__PURE__ */ React22.createElement("p", null, "Next, import a key if needed and find the installation. Assign the alias in General or Backup before verifying.")
  );
}
function AppIdentity({ model, name, added, initialRepo }) {
  const { cfg, patch, errors, check } = model;
  const { perform, write } = useApp();
  const ref2 = useRef13();
  const app = cfg.apps[name];
  const choices2 = [
    ...new Set(
      [...cfg.resources, cfg.backup].filter(Boolean).map((r) => repoName(r.name)).filter(validRepo)
    )
  ];
  const uses2 = cfg.resources.filter(
    (r) => r.app === name || Object.values(r.identities || {}).includes(name)
  );
  const backup = cfg.backup?.app === name;
  const agents = Object.entries(cfg.workers).filter(([, w]) => w.app === name).map(([k]) => k);
  const used = !!uses2.length || agents.length > 0 || backup;
  const [repo, choose] = useState20(
    initialRepo || uses2[0]?.name || (backup ? cfg.backup.name : choices2[0]) || ""
  );
  const [result, display2] = useState20("");
  const [issue, warn] = useState20("");
  const [busy, lookup] = useState20(false);
  const target = repoName(repo);
  const change = (values) => {
    warn("");
    display2("");
    patch({ apps: { ...cfg.apps, [name]: { ...app, ...values } } });
  };
  useEffect15(() => {
    if (added) {
      ref2.current?.scrollIntoView({ block: "center" });
      ref2.current?.querySelector("input:not([type=file])")?.focus({ preventScroll: true });
    }
  }, [added]);
  const discover = () => {
    if (!validId(String(app.id).trim()) || !validRepo(target)) {
      warn("Enter the numeric App ID and one repository this App can access.");
      return;
    }
    perform(async () => {
      lookup(true);
      try {
        const details = await write("discover_app", { app_id: Number(app.id), repository: target });
        change(details);
        display2(
          "Found " + details.slug + " on " + target + ". Check the details below, then save any changes."
        );
      } catch (e) {
        warn(e.message);
      } finally {
        lookup(false);
      }
    });
  };
  const input = (key, caption, note) => /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: name + " \xB7 " + caption,
      note,
      value: app[key],
      onChange: (v) => change({ [key]: key === "slug" ? v : numeric(v) }),
      error: errors["apps." + name + "." + key],
      inputMode: key === "id" ? "numeric" : "text"
    }
  );
  return /* @__PURE__ */ React22.createElement("section", { className: "gl-pad gl-rule", ref: ref2 }, /* @__PURE__ */ React22.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React22.createElement("h3", null, name), used ? /* @__PURE__ */ React22.createElement(Tag, { tone: "good" }, "Assigned") : /* @__PURE__ */ React22.createElement(Tag, null, "Unassigned"), !used && Object.keys(cfg.apps).length > 1 && /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React22.createElement(
    Button,
    {
      tone: "dangerText small",
      onClick: () => {
        const apps = { ...cfg.apps };
        delete apps[name];
        patch({ apps });
      }
    },
    "Remove alias"
  ))), /* @__PURE__ */ React22.createElement("p", null, used ? "Used by " + [...uses2.map((r) => r.name), ...agents, ...backup ? ["configuration backup"] : []].join(", ") + ". To remove this alias, change its assignments first." : "Choose this alias in General or Backup. Removing an alias leaves the key in Hermes."), /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, input("id", "App ID", "Number next to App ID in the App\u2019s General settings."), /* @__PURE__ */ React22.createElement(ImportKey, { appId: app.id, onSaved: () => check() })), /* @__PURE__ */ React22.createElement("div", { className: "gl-row gl-filters" }, /* @__PURE__ */ React22.createElement(
    Input,
    {
      label: name + " \xB7 Lookup repository",
      value: repo,
      onChange: (v) => {
        choose(v);
        warn("");
        display2("");
      },
      note: "Use owner/repository to find the two values below. This lookup value is temporary."
    }
  ), /* @__PURE__ */ React22.createElement(Button, { onClick: discover }, busy ? "Looking up\u2026" : "Find installation")), /* @__PURE__ */ React22.createElement(Problem, null, issue), result && /* @__PURE__ */ React22.createElement("div", { role: "status" }, result), (issue || result) && /* @__PURE__ */ React22.createElement("div", null, /* @__PURE__ */ React22.createElement(LogLink, { action: "discover_app" }, "View lookup log")), /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, input("slug", "App slug", "Public App URL or name after github.com/apps/."), input(
    "installation",
    "Installation ID",
    "Use Install App \u2192 Configure. Paste the URL or its final number."
  )));
}
function GitHub(model) {
  const { cfg, patch, verify, verified, working } = model;
  const [adding, add] = useState20(false);
  const [latest, scroll] = useState20({});
  return /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "GitHub Apps",
      sub: /* @__PURE__ */ React22.createElement(React22.Fragment, null, "One ", /* @__PURE__ */ React22.createElement(Doc, { topic: "app" }, "GitHub App"), " can serve the entire project. Import a key once per App. Imports take effect immediately across projects, even if you discard the draft."),
      action: /* @__PURE__ */ React22.createElement(Button, { icon: "plus", onClick: () => add(true), disabled: Object.keys(cfg.apps).length >= 100 }, "Add App")
    },
    /* @__PURE__ */ React22.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React22.createElement(Help, { title: "How do I install an App or rotate a key?" }, /* @__PURE__ */ React22.createElement("p", null, "Register the App under the repository owner. From GitHub Apps choose Edit \u2192 Install App and select only the repositories you need. For organizations, use the organization\u2019s Developer settings."), /* @__PURE__ */ React22.createElement(AccessGuide, null), /* @__PURE__ */ React22.createElement(KeyGuide, null), /* @__PURE__ */ React22.createElement("p", null, "To ", /* @__PURE__ */ React22.createElement(Doc, { topic: "rotation" }, "rotate the key"), ", import the new file under the same ID. Verify all affected projects before deleting the old key on GitHub.")), /* @__PURE__ */ React22.createElement(KeyNote, null)),
    Object.keys(cfg.apps).map((name) => /* @__PURE__ */ React22.createElement(
      AppIdentity,
      {
        key: name,
        name,
        model,
        added: name === latest.name,
        initialRepo: name === latest.name ? latest.repo : void 0
      }
    ))
  ), /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "Test repository access",
      sub: "Checks Apps, branches, operator, intake and umbrella labels using this draft. Every required item must pass. Backup access is separate. No changes are published."
    },
    /* @__PURE__ */ React22.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React22.createElement("div", null, /* @__PURE__ */ React22.createElement(Button, { icon: "check", onClick: verify }, working === "Verifying\u2026" ? working : "Verify access")), (verified || working === "Verifying\u2026") && /* @__PURE__ */ React22.createElement(ProjectChecks, { groups: verified, cfg: normalize2(cfg), busy: working === "Verifying\u2026" }))
  ), adding && /* @__PURE__ */ React22.createElement(
    AddApp,
    {
      cfg,
      patch,
      close: (name, repo) => {
        add(false);
        scroll({ name, repo });
      }
    }
  ));
}
function Backup({ cfg, patch, errors, dirty }) {
  const { project, act, ask, state } = useApp();
  const b = cfg.backup;
  const [last, remember] = useState20();
  const change = (key) => ({
    value: b[key],
    onChange: (v) => patch({ backup: { ...b, [key]: v } }),
    error: errors["backup." + key] || (key === "backup" ? errors.backup : void 0)
  });
  return /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "Configuration backup",
      sub: /* @__PURE__ */ React22.createElement(React22.Fragment, null, "Gal\xE8re already keeps local Git history. A ", /* @__PURE__ */ React22.createElement(Doc, { topic: "backup" }, "remote backup"), " of the project settings and Worker notes is optional.")
    },
    /* @__PURE__ */ React22.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React22.createElement(
      Check,
      {
        checked: !!b,
        onChange: (enabled) => {
          if (!enabled) remember(b);
          patch({
            backup: enabled ? last || project.config.backup || {
              name: "",
              branch: "main",
              backup: "galere/active",
              app: Object.keys(cfg.apps)[0],
              identities: {}
            } : null
          });
        }
      },
      "Sync this project with GitHub"
    ), /* @__PURE__ */ React22.createElement("p", null, "Includes the team, prompts, pipelines, schedules and Worker memory. Cards, session logs, Staff memory, repair notes and private keys stay on this machine."), b ? /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement("div", { className: "gl-advice" }, /* @__PURE__ */ React22.createElement("h4", null, "Use a dedicated private repository"), /* @__PURE__ */ React22.createElement("p", null, "Initialize it with a README and restrict who can update the base branch. Merged changes can replace your operator, prompts and schedules. Saving enables sync even while the project is paused.")), /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React22.createElement(
      Input,
      {
        label: "Configuration repository",
        placeholder: "octocat/galere-config",
        note: "Use a GitHub URL or owner/repository.",
        ...change("name")
      }
    ), /* @__PURE__ */ React22.createElement(
      Input,
      {
        label: "Backup App",
        note: "Grant Contents read and write on this repository.",
        options: Object.keys(cfg.apps),
        ...change("app")
      }
    )), /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, /* @__PURE__ */ React22.createElement(
      Input,
      {
        label: "Back up to",
        note: "Use a fresh branch. Gal\xE8re pushes here. Avoid editing this branch.",
        ...change("backup")
      }
    ), /* @__PURE__ */ React22.createElement(
      Input,
      {
        label: "Merge from",
        note: "Existing base branch for incoming changes. Often main.",
        ...change("branch")
      }
    )), /* @__PURE__ */ React22.createElement(Help, { title: "How does synchronization work?" }, /* @__PURE__ */ React22.createElement("p", null, "Gal\xE8re pushes local commits to the backup branch, merges the base into local settings and pushes the merged revision to the backup. It never force-pushes. Change App and backup connections locally."), /* @__PURE__ */ React22.createElement("p", null, "Conflicts leave local settings active. Reconcile changes in the base branch, then sync again. If someone edited the backup branch, preserve its history and choose a fresh branch."))) : project.config.backup ? /* @__PURE__ */ React22.createElement("p", null, "Save to stop syncing. Your existing GitHub backup stays in place.") : /* @__PURE__ */ React22.createElement("p", null, "Enable this option to choose a repository and separate branches for backups and incoming changes."))
  ), b && /* @__PURE__ */ React22.createElement(Panel, { name: "Sync status" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-grow gl-stack" }, /* @__PURE__ */ React22.createElement("p", null, project.last_sync ? "Last attempt \xB7 " + format(project.last_sync, true) : "No sync recorded yet."), project.sync_message && /* @__PURE__ */ React22.createElement(Problem, null, project.sync_message), /* @__PURE__ */ React22.createElement("div", null, /* @__PURE__ */ React22.createElement(LogLink, { action: "sync" }, "View sync log")), /* @__PURE__ */ React22.createElement("p", null, state.cron.enabled ? "The scheduler checks for backups due about every ten minutes." : "Automatic sync needs the shared scheduler. You can still sync manually."), dirty && /* @__PURE__ */ React22.createElement("p", null, "Save the project or discard pending changes before syncing.")), /* @__PURE__ */ React22.createElement(
    Button,
    {
      icon: "refresh",
      disabled: dirty,
      onClick: () => ask(
        "Sync now",
        "Push local settings and notes to " + b.name + " on " + b.backup + ", then apply compatible changes from " + b.branch + " to this project.",
        () => act("sync"),
        "primary"
      )
    },
    "Sync now"
  ))));
}
function Scheduler() {
  const { state, act, ask, status, live } = useApp();
  const { enabled, minutes } = state.cron;
  const unpaused = state.projects.filter((p) => !p.paused).map((p) => p.name);
  const backups = state.projects.filter((p) => p.backup).map((p) => p.name);
  const effect = unpaused.length ? "Unpaused projects \xB7 " + unpaused.join(", ") + "." : "No project is currently unpaused.";
  const job = enabled ? "Stop Gal\xE8re" : "Start Gal\xE8re";
  return /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "System automation",
      sub: /* @__PURE__ */ React22.createElement(React22.Fragment, null, "The ", /* @__PURE__ */ React22.createElement(Doc, { topic: "scheduler" }, "scheduler"), " checks for work, collects results and syncs backups even after you close the WebApp. ", /* @__PURE__ */ React22.createElement(Doc, { topic: "maintenance" }, "Pause or update Gal\xE8re"))
    },
    /* @__PURE__ */ React22.createElement("div", { className: "gl-line" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-grow gl-stack" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React22.createElement(Tag, { tone: live ? "good" : "amber" }, status), enabled && /* @__PURE__ */ React22.createElement("span", null, minutes > 1 ? "Every " + minutes + " minutes" : "Every minute"), /* @__PURE__ */ React22.createElement("small", null, state.pulse ? "Last check \xB7 " + format(state.pulse, true) : "No checks recorded yet"), /* @__PURE__ */ React22.createElement(LogLink, { action: "pulse" }, "View scheduler log")), /* @__PURE__ */ React22.createElement("p", null, effect, " ", backups.length > 0 && "Automatic backups \xB7 " + backups.join(", ") + "."), state.hermes_paused ? /* @__PURE__ */ React22.createElement("p", null, "Hermes has stopped new work. Resume Hermes separately before expecting any runs.") : enabled && !live ? /* @__PURE__ */ React22.createElement("p", null, "Allow two checks after enabling. If none arrive, run ", /* @__PURE__ */ React22.createElement("code", null, "hermes gateway status"), " and", " ", /* @__PURE__ */ React22.createElement("code", null, "hermes cron list"), " in the default profile.") : !enabled ? /* @__PURE__ */ React22.createElement("p", null, "Enabling adds one shared cron job. Paused projects stay paused. Start projects from Overview.") : null), /* @__PURE__ */ React22.createElement(
      Button,
      {
        onClick: () => ask(
          job,
          enabled ? "Stop automation for every project and remove the shared Hermes cron job. Keep individual project settings. Current turns can finish. Results, schedules, maintenance and automatic backups may wait until you enable it again." : "Check prerequisites and start the shared scheduler every minute. " + effect + " Paused projects stay paused. Configured backups can sync and active jobs can incur model charges.",
          () => act("scheduler", { enabled: !enabled, minutes: 1 }),
          enabled ? "danger" : "primary"
        )
      },
      job
    ))
  );
}
var limits = {
  global_slots: [
    "Global Worker slots",
    0,
    null,
    "Includes project Workers and one-off local tasks. Zero disables the global limit. Staff use no slots."
  ],
  memory_mib: ["Available memory minimum (MiB)", 0, null, "Free memory required before starting work."],
  disk_mib: [
    "Free disk minimum (MiB)",
    0,
    null,
    "Applies to Hermes and project scratch disks. Below this limit, each check can park one waiting card idle for at least 7 days on the affected disk and remove its checkouts, including unpublished changes."
  ],
  cpu_percent: ["CPU limit (%)", 0, 100, "Wait when measured use reaches this percentage."],
  cpu_temperature_c: [
    "CPU temperature limit (\xB0C)",
    0,
    null,
    "Wait when any CPU sensor reaches this temperature. Without readings, this check is skipped."
  ],
  codex_allowance_percent: [
    "Codex quota allowance (%)",
    0,
    null,
    "Workers get priority over routine Staff checks on the same Codex subscription. At 100%, usage must be below the elapsed share of each measured window. Higher values allow earlier starts. Zero turns pacing off."
  ],
  codex_recheck_minutes: [
    "Codex quota recheck (minutes)",
    1,
    null,
    "Refresh usage every 15 minutes by default. If quota is expected sooner, Gal\xE8re checks on the first scheduler pass at or after that time. See Stats for the expected pickup."
  ],
  retries: [
    "Resend attempts",
    0,
    10,
    "Retries for missing or invalid Worker replies before the card stalls."
  ],
  run_minutes: ["Turn timeout (minutes)", 1, 1440, "Maximum time for a run before recovery."],
  miss_limit: [
    "Misses before repair",
    2,
    null,
    "Skipped or failed jobs across services. Pauses and waits for Codex quota or Worker priority are excluded."
  ],
  miss_minutes: [
    "Count misses over (minutes)",
    1,
    null,
    "Look back this far when deciding whether to call the Repair Service."
  ],
  detail_days: [
    "Detail retention (days)",
    1,
    3650,
    "Age limit on saved session output and resource samples."
  ],
  detail_mib: [
    "Detail storage (MiB)",
    1,
    null,
    "Shared budget for details. Gal\xE8re removes the oldest first."
  ]
};
function Limits() {
  const { state, act, ask, focusInvalid } = useApp();
  const [draft, set] = useState20();
  const [errors, mark] = useState20({});
  const base = draft?.base || state.settings;
  const value = draft?.value || base;
  const stale = !same2(base, state.settings);
  const dirty = !same2(value, base);
  useDirty(dirty);
  const update = (change) => {
    set({ base, value: { ...value, ...change } });
    mark({});
  };
  const tech = value.technician;
  const changeTech = (fields2) => update({ technician: { ...tech, ...fields2 } });
  const reset = () => {
    set();
    mark({});
  };
  const save = () => {
    const issues = {};
    for (const [k, [, min, max]] of Object.entries(limits)) {
      if (!Number.isSafeInteger(value[k]) || value[k] < min || max !== null && value[k] > max)
        issues[k] = max ? "Enter a whole number from " + min + " to " + max + "." : "Enter a whole number of at least " + min + ".";
    }
    if (Object.keys(issues).length) {
      mark(issues);
      focusInvalid();
      return;
    }
    const commit = () => act("settings", { settings: value, expected: base }, reset);
    if (value.detail_days < base.detail_days || value.detail_mib < base.detail_mib)
      ask(
        "Reduce retention",
        "Older session output and samples across all projects may be permanently deleted on the next cleanup.",
        commit
      );
    else commit();
  };
  const fields = (...names3) => /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, names3.map((k) => {
    const [label2, min, max, note] = limits[k];
    return /* @__PURE__ */ React22.createElement(
      Input,
      {
        key: k,
        type: "number",
        label: label2,
        min,
        max: max ?? void 0,
        note,
        value: value[k],
        error: errors[k],
        onChange: (v) => update({ [k]: v })
      }
    );
  }));
  return /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "Machine limits and recovery",
      sub: /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(Doc, { topic: "limits" }, "Machine limits"), " and ", /* @__PURE__ */ React22.createElement(Doc, { topic: "retention" }, "log retention"), " apply to all projects. Active work can finish when the machine is busy.")
    },
    /* @__PURE__ */ React22.createElement("div", { className: "gl-pad" }, stale && /* @__PURE__ */ React22.createElement(Problem, null, "Installation settings changed. Reload them before saving a new value."), /* @__PURE__ */ React22.createElement("div", null, /* @__PURE__ */ React22.createElement("h4", null, "Before starting work"), /* @__PURE__ */ React22.createElement("p", null, "Set a resource threshold to zero to disable that check. See Stats for machine readings.")), fields("global_slots", "memory_mib", "disk_mib"), fields("cpu_percent", "cpu_temperature_c"), fields("codex_allowance_percent", "codex_recheck_minutes"), /* @__PURE__ */ React22.createElement("h4", null, "Recovery"), fields("retries", "run_minutes", "miss_limit", "miss_minutes"), value.run_minutes > 55 && /* @__PURE__ */ React22.createElement("p", null, "Long runs may lose repository access when the GitHub App token expires after one hour."), /* @__PURE__ */ React22.createElement(Check, { checked: tech.enabled, onChange: (enabled) => changeTech({ enabled }) }, "Run periodic Technician checks in addition to incident recovery"), tech.enabled && /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(Cron, { value: tech.cron, onChange: (cron) => changeTech({ cron }) }), /* @__PURE__ */ React22.createElement(
      Input,
      {
        label: "Technician scheduled prompt",
        note: "Extra instructions for these checks across all projects.",
        rows: 3,
        maxLength: 32e3,
        value: tech.prompt,
        onChange: (prompt) => changeTech({ prompt })
      }
    )), /* @__PURE__ */ React22.createElement("h4", null, "Session output and resource samples"), fields("detail_days", "detail_mib"), /* @__PURE__ */ React22.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React22.createElement(Button, { tone: "primary", disabled: !dirty || stale, onClick: save }, "Save installation settings"), (dirty || stale) && /* @__PURE__ */ React22.createElement(Button, { onClick: reset }, stale ? "Reload installation settings" : "Discard edits")))
  );
}
function GitHubSettings() {
  const { state, act, ask, open, defaultProfile, setup } = useApp();
  const [selected, choose] = useState20("");
  const owner = state.projects.find((p) => p.id === selected) || state.project;
  const local = owner?.id === state.project?.id;
  const other = useQuery(
    defaultProfile && !local ? "overview" : null,
    { project: owner?.id, compact: true, revision: owner?.revision }
  );
  const project = local ? state.project : other?.project;
  const apps = useQuery(defaultProfile ? "github_apps" : null, {});
  if (!defaultProfile) return /* @__PURE__ */ React22.createElement("p", null, "Open the default Hermes profile to manage GitHub Apps.");
  if (!apps) return /* @__PURE__ */ React22.createElement("p", { role: "status" }, "Loading GitHub Apps\u2026");
  const cfg = project?.config;
  const choices2 = apps.map(({ id: id2, slug }) => {
    const name = slug || setup.report?.apps.find((a) => a.id === id2)?.slug;
    return [id2, name ? name + "[bot] \xB7 App " + id2 : "App " + id2];
  });
  const select = (role, repo) => {
    const app = repo ? cfg.apps[repo.identities[role] || ""]?.id : state.service_apps[role];
    const fallback = repo ? "Repository default \xB7 App " + cfg.apps[repo.app].id : "Unassigned";
    const options = [["", fallback], ...choices2];
    if (app && !apps.some((a) => a.id === app)) options.push([app, "App " + app + " \xB7 missing key"]);
    return /* @__PURE__ */ React22.createElement(
      Input,
      {
        key: role,
        label: repo && cfg.resources.length > 1 ? label(role) + " \xB7 " + repo.name : label(role),
        value: app || "",
        options,
        onChange: (v) => act("assign_app", {
          role,
          app_id: v ? Number(v) : null,
          ...repo ? { project: project.id, repository: repo.name, revision: project.revision } : { expected: app ?? null }
        })
      }
    );
  };
  return /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "GitHub Apps",
      sub: "Keys are shared across projects. Reassign an App before removing its key from Hermes.",
      action: /* @__PURE__ */ React22.createElement(Button, { icon: "plus", onClick: () => open("appSetup", { allowBackup: true }) }, "Add App")
    },
    !apps.length && /* @__PURE__ */ React22.createElement(Empty, null, "No GitHub Apps saved."),
    apps.map(({ id: id2, used_by: uses2 }, i) => /* @__PURE__ */ React22.createElement("div", { className: "gl-line", key: id2 }, /* @__PURE__ */ React22.createElement("strong", null, choices2[i][1]), /* @__PURE__ */ React22.createElement("small", null, uses2.length ? "Used by " + uses2.join(", ") : "Unassigned"), /* @__PURE__ */ React22.createElement("span", { className: "gl-spacer" }), /* @__PURE__ */ React22.createElement(
      Button,
      {
        tone: "dangerText small",
        "aria-label": "Remove App " + id2,
        disabled: !!uses2.length,
        onClick: () => ask(
          "Remove App",
          "Delete the private key for App " + id2 + " from Hermes? Keep a backup if you plan to use it again. The GitHub registration and installations stay in place.",
          () => act("remove_app", { app_id: id2 }, setup.invalidate)
        )
      },
      "Remove"
    )))
  ), /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "Service profiles",
      sub: "Changes apply immediately across projects. Changing the Repair Service App turns off publication. Enable it separately in Settings \u2192 Repairs."
    },
    /* @__PURE__ */ React22.createElement("div", { className: "gl-pad gl-stack" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, select("RepairService"), select("Technician")), /* @__PURE__ */ React22.createElement("small", null, "For Gal\xE8re repairs, the App needs write access to issues, contents and pull requests on milyin/hermes-galere. Each publication requires confirmation. The Technician has no GitHub actions."))
  ), owner && /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "Project profiles",
      action: /* @__PURE__ */ React22.createElement(Input, { label: "Project", options: projectOptions(state), value: owner.id, onChange: choose }),
      sub: "Each choice saves a repository assignment to project Git. Manage Worker and repository defaults in project Settings \u2192 General."
    },
    !cfg && /* @__PURE__ */ React22.createElement(Empty, null, "Loading project\u2026"),
    cfg?.resources.map((repo) => /* @__PURE__ */ React22.createElement("div", { className: "gl-pad gl-rule gl-stack", key: repo.name }, /* @__PURE__ */ React22.createElement("strong", null, repo.name), /* @__PURE__ */ React22.createElement("div", { className: "gl-form" }, select("GitHubManager", repo), select("ProjectManager", repo))))
  ));
}
function RepairAccess() {
  const { state, act, defaultProfile } = useApp();
  const id2 = state.service_apps.RepairService;
  return /* @__PURE__ */ React22.createElement(Panel, { name: "Repair Service GitHub access" }, /* @__PURE__ */ React22.createElement("div", { className: "gl-pad gl-repair-access" }, /* @__PURE__ */ React22.createElement(
    Check,
    {
      checked: !!state.repair_app,
      disabled: !defaultProfile || !id2,
      onChange: (enabled) => act("repair_access", { enabled, app_id: id2, expected: state.repair_app })
    },
    "Allow Repair Service to publish issues and pull requests"
  )));
}
function RepairActions({ record }) {
  const { state, ask, act, defaultProfile } = useApp();
  const { id: id2, details, status } = record;
  const app = state.repair_app;
  const request = { id: id2, revision: details.revision };
  const busy = state.cron.enabled || state.active.length > 0;
  const canAct = defaultProfile && !details.repository && ["proposed", "applied"].includes(status);
  const draft = canAct && status === "proposed" && !details.applied_build;
  return /* @__PURE__ */ React22.createElement(React22.Fragment, null, draft && busy && /* @__PURE__ */ React22.createElement("p", null, "For a manual draft, let current runs finish and stop Gal\xE8re in System."), /* @__PURE__ */ React22.createElement("div", { className: "gl-row" }, draft && /* @__PURE__ */ React22.createElement(
    Button,
    {
      disabled: busy,
      onClick: () => ask(
        "Apply local patch",
        "Activate \u201C" + record.title + "\u201D at " + details.revision + " for this upstream revision. The next update will reassess it. Reload Gal\xE8re after applying.",
        () => act("repair_apply", request)
      )
    },
    "Apply local patch"
  ), details.issue && /* @__PURE__ */ React22.createElement(Link, { url: details.issue }, "View issue"), details.pull_request ? /* @__PURE__ */ React22.createElement(Link, { url: details.pull_request }, "View pull request") : canAct && app && /* @__PURE__ */ React22.createElement(
    Button,
    {
      onClick: () => ask(
        "Create issue and PR",
        "Publish \u201C" + record.title + "\u201D to milyin/hermes-galere as " + app.slug + "[bot]. Check the title, diagnosis, test, before and after results and complete patch at " + details.revision + " for private data. This creates a public issue, branch and pull request.",
        () => act("repair_publish", { ...request, app })
      )
    },
    "Create issue and PR"
  )));
}
function Repairs() {
  const { state, go, destination } = useApp();
  const records = [...state.repairs].sort(
    (a, b) => Number(b.id === destination?.repair) - Number(a.id === destination?.repair)
  );
  return /* @__PURE__ */ React22.createElement(
    Panel,
    {
      name: "Repair notebook",
      sub: "Repair Service records each patch, its tests and every decision after an update."
    },
    /* @__PURE__ */ React22.createElement("div", { className: "gl-pad" }, /* @__PURE__ */ React22.createElement("p", null, "The ", /* @__PURE__ */ React22.createElement(Doc, { topic: "technician" }, "Technician"), " reports faults to Repair Service. Verified fixes apply locally. Each update starts with the upstream release. Repair Service retests earlier fixes automatically. Publishing to GitHub always requires your confirmation."), /* @__PURE__ */ React22.createElement("div", null, /* @__PURE__ */ React22.createElement(Doc, { topic: "repair", standalone: true }, "How local repairs and updates work"))),
    !state.repairs.length && /* @__PURE__ */ React22.createElement(Empty, null, "No local repairs recorded."),
    records.map((x) => /* @__PURE__ */ React22.createElement("div", { key: x.id, className: "gl-pad gl-rule gl-stack" }, /* @__PURE__ */ React22.createElement(
      Help,
      {
        expanded: x.id === destination?.repair,
        title: x.title + " \xB7 " + title(x.status) + " \xB7 " + id(x.id)
      },
      /* @__PURE__ */ React22.createElement("p", null, state.projects.find((p) => p.id === x.project)?.name || "Installation", " \xB7 Gal\xE8re ", x.version, " \xB7 ", format(x.created, true), " \xB7 ", /* @__PURE__ */ React22.createElement("code", null, x.id)),
      /* @__PURE__ */ React22.createElement(RepairActions, { record: x }),
      !!x.history?.length && /* @__PURE__ */ React22.createElement(React22.Fragment, null, /* @__PURE__ */ React22.createElement("strong", null, "History"), x.history.map((row, i) => /* @__PURE__ */ React22.createElement("div", { key: i, className: "gl-row" }, /* @__PURE__ */ React22.createElement("small", null, format(row.at, true), " \xB7 ", row.version), /* @__PURE__ */ React22.createElement(Tag, { tone: repairTones[row.status] }, title(row.status)), /* @__PURE__ */ React22.createElement("span", null, row.assessment)))),
      /* @__PURE__ */ React22.createElement(
        Pairs,
        {
          items: Object.entries(x.details).filter(([k, v]) => v && !["assessment", "review_after", "issue", "pull_request"].includes(k)).map(([k, v]) => [k === "path" ? "Local candidate" : title(k), String(v)])
        }
      ),
      /* @__PURE__ */ React22.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React22.createElement(Button, { tone: "small", onClick: () => go("Forum", { repair: x.id }) }, "Related topics"), /* @__PURE__ */ React22.createElement(
        Button,
        {
          tone: "small",
          onClick: () => go("Forum", { create: true, repair: x.id, project: x.project })
        },
        "Ask Repair Service"
      ))
    ), x.details.assessment && /* @__PURE__ */ React22.createElement("p", null, x.details.assessment)))
  );
}
var repairTones = { applied: "good", closed: "good", reassessing: "blue", postponed: "amber" };

// merge-queues.jsx
import React23 from "react";
function Revision({ sha }) {
  return /* @__PURE__ */ React23.createElement("code", { title: sha }, sha.slice(0, 8));
}
var shortTarget = (key) => key.replace(/^github\.com\//, "");
function Entry({ item, queue, now }) {
  const { open, state, live, status } = useApp();
  const { card, project, url, head, name, title: title2, reasons, run, destinations } = item;
  const activity = run?.metrics;
  const other = activity?.url && activity.url !== url;
  const after = item.after.map(
    ({ name: name2, destination }) => destination === queue ? name2 : name2 + " in " + shortTarget(destination)
  );
  const together = destinations.filter(
    (d) => d !== queue && !item.after.some((entry) => entry.destination === d)
  );
  const landed = activity?.landings?.find((r) => r.url === url);
  return /* @__PURE__ */ React23.createElement("li", { className: "gl-queue-item" }, /* @__PURE__ */ React23.createElement("span", { className: "gl-queue-position" }, item.position), /* @__PURE__ */ React23.createElement("div", null, /* @__PURE__ */ React23.createElement(
    "button",
    {
      className: "gl-text-btn",
      type: "button",
      onClick: () => open("card", { card, project }),
      "aria-label": "Open card " + name + " " + title2
    },
    title2
  ), /* @__PURE__ */ React23.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React23.createElement(CardRef, { name, id: card }), /* @__PURE__ */ React23.createElement("small", null, projectName(state, project)))), /* @__PURE__ */ React23.createElement("div", null, /* @__PURE__ */ React23.createElement(Link, { url }, "#", url.split("/").pop()), /* @__PURE__ */ React23.createElement("div", null, /* @__PURE__ */ React23.createElement("small", null, "Approved ", /* @__PURE__ */ React23.createElement(Revision, { sha: head })))), /* @__PURE__ */ React23.createElement("div", null, run && /* @__PURE__ */ React23.createElement(React23.Fragment, null, landed ? /* @__PURE__ */ React23.createElement("span", null, "Merged at ", /* @__PURE__ */ React23.createElement(Revision, { sha: landed.commit })) : /* @__PURE__ */ React23.createElement(React23.Fragment, null, /* @__PURE__ */ React23.createElement("b", null, activity.activity || run.state), other && /* @__PURE__ */ React23.createElement("div", null, /* @__PURE__ */ React23.createElement("small", null, "For ", shortTarget(activity.destination))), !other && activity.base && /* @__PURE__ */ React23.createElement("div", null, /* @__PURE__ */ React23.createElement("small", null, "Base ", /* @__PURE__ */ React23.createElement(Revision, { sha: activity.base })))), /* @__PURE__ */ React23.createElement("div", null, /* @__PURE__ */ React23.createElement(RunLink, { run: run.id, card, project }))), reasons.map((text) => /* @__PURE__ */ React23.createElement("p", { key: text }, text)), !run && !reasons.length && /* @__PURE__ */ React23.createElement("span", null, !live ? status : after.length ? "After " + after.join(", ") : "Awaiting dispatch"), !!together.length && /* @__PURE__ */ React23.createElement("small", { className: "gl-other-targets" }, "Also requires ", together.map(shortTarget).join(", "))), /* @__PURE__ */ React23.createElement("time", { title: format(item.since, true), dateTime: new Date(item.since * 1e3).toISOString() }, age(now - item.since)));
}
function Queue({ queue, now }) {
  const { act, ask, state, open } = useApp();
  const { id: id2, name, branch, projects, items, recent, paused } = queue;
  const verb = paused ? "Resume" : "Pause";
  const toggle = () => {
    const change = () => act("merge.pause", { destination: id2, paused: !paused });
    if (projects.length === 1) change();
    else
      ask(
        verb + " shared queue",
        "This affects " + projects.map((p) => projectName(state, p)).join(", ") + ".",
        change,
        "primary"
      );
  };
  return /* @__PURE__ */ React23.createElement(
    Panel,
    {
      name: /* @__PURE__ */ React23.createElement(React23.Fragment, null, /* @__PURE__ */ React23.createElement(Link, { url: "https://github.com/" + name }, name), " \u2192 ", /* @__PURE__ */ React23.createElement("code", null, branch)),
      sub: [
        paused && "Queue paused",
        items.length + (items.length === 1 ? " pull request" : " pull requests"),
        projects.length > 1 && "Shared by " + projects.map((p) => projectName(state, p)).join(", ")
      ].filter(Boolean).join(" \xB7 "),
      action: /* @__PURE__ */ React23.createElement(
        Button,
        {
          tone: "small",
          icon: paused ? "play" : "pause",
          "aria-label": verb + " queue for " + name + " " + branch,
          onClick: toggle
        },
        verb,
        " queue"
      )
    },
    items.length > 0 && /* @__PURE__ */ React23.createElement(React23.Fragment, null, /* @__PURE__ */ React23.createElement("div", { className: "gl-queue-item gl-queue-head", "aria-hidden": "true" }, /* @__PURE__ */ React23.createElement("span", null, "#"), /* @__PURE__ */ React23.createElement("span", null, "Card"), /* @__PURE__ */ React23.createElement("span", null, "Pull request"), /* @__PURE__ */ React23.createElement("span", null, "Current activity"), /* @__PURE__ */ React23.createElement("span", null, "In queue")), /* @__PURE__ */ React23.createElement("ol", { className: "gl-queue-list", "aria-label": name + " into " + branch }, items.map((item) => /* @__PURE__ */ React23.createElement(Entry, { key: item.card + item.url, item, now, queue: id2 })))),
    recent.map(({ details, run, card, at: at2, name: name2, project }) => /* @__PURE__ */ React23.createElement("div", { className: "gl-line gl-queue-event", key: run + (details.url || "") }, /* @__PURE__ */ React23.createElement("div", null, /* @__PURE__ */ React23.createElement("button", { type: "button", className: "gl-text-btn", onClick: () => open("card", { card, project }) }, name2), " ", details.commit ? /* @__PURE__ */ React23.createElement(React23.Fragment, null, /* @__PURE__ */ React23.createElement(Link, { url: details.url }, "#", details.url.split("/").pop()), " merged at", " ", /* @__PURE__ */ React23.createElement(Revision, { sha: details.commit }), !!details.generators.length && " \xB7 Regenerated " + details.generators.join(", ")) : /* @__PURE__ */ React23.createElement("details", null, /* @__PURE__ */ React23.createElement("summary", null, "Returned to development"), /* @__PURE__ */ React23.createElement("p", null, details.reason)), /* @__PURE__ */ React23.createElement("small", null, format(at2, true))), /* @__PURE__ */ React23.createElement(RunLink, { run, card, project })))
  );
}
function MergeQueues() {
  const { projectScope: scope } = useApp();
  const data = useQuery("merge.queues", {}, 5e3);
  const groups = data?.queues.filter((q) => !scope || q.projects.includes(scope));
  return /* @__PURE__ */ React23.createElement(React23.Fragment, null, /* @__PURE__ */ React23.createElement(
    Heading,
    {
      name: "Merge Queues",
      note: "One queue per destination branch. Cards waiting for prerequisites join the numbered order when they can merge."
    },
    /* @__PURE__ */ React23.createElement(Doc, { topic: "queues", standalone: true }, "Guide")
  ), !data && /* @__PURE__ */ React23.createElement("p", { role: "status" }, "Loading queues\u2026"), groups?.length === 0 && /* @__PURE__ */ React23.createElement(Empty, null, "Connect a repository to see its destination queue."), groups?.map((q) => /* @__PURE__ */ React23.createElement(Queue, { key: q.id, queue: q, now: data.now })));
}

// styles.css
var styles_default = ".gl-root {\n  --bg: light-dark(#f6f7f8, #17191c);\n  --paper: light-dark(#fff, #212329);\n  --ink: light-dark(#192730, #edf2f4);\n  --dim: light-dark(#60707a, #aebac4);\n  --edge: light-dark(#dce2e5, #373e46);\n  --tint: light-dark(#eaf1f0, #283833);\n  --accent: light-dark(#125f55, #75d6ba);\n  --primary: light-dark(#10584e, #9be4ce);\n  --inverted: light-dark(white, #0b372e);\n  --gl-teal: #239988;\n  --gl-green: #55994e;\n  --gl-red: #c15451;\n  --gl-blue: #4378ba;\n  --gl-purple: #8e67b6;\n  --gl-orange: #bb7426;\n  --gl-indigo: #6070a3;\n  --gl-brown: #957453;\n  --danger: light-dark(#ac3835, #ff9993);\n  --quiet: light-dark(#edf0f3, #30363e);\n  font:\n    13px/1.5 -apple-system,\n    BlinkMacSystemFont,\n    'Segoe UI',\n    sans-serif;\n  font-variant-numeric: tabular-nums;\n  background: var(--bg);\n  color: var(--ink);\n  height: 100%;\n  width: 100%;\n  min-height: 0;\n  min-width: 0;\n  overflow: hidden;\n  position: relative;\n  container-type: inline-size;\n  display: flex;\n  flex-direction: column;\n  text-align: left;\n  isolation: isolate;\n}\n.gl-root * {\n  box-sizing: border-box;\n}\n.gl-root :is(h1, h2, h3, h4, p, ol, dl, dd, pre) {\n  margin: 0;\n}\n.gl-root h1 {\n  font-size: clamp(24px, 4cqw, 35px);\n  font-weight: 650;\n  letter-spacing: -0.04em;\n  line-height: 1.2;\n}\n.gl-root h2 {\n  font-size: 22px;\n  letter-spacing: -0.035em;\n  font-weight: 625;\n  line-height: 1.3;\n}\n.gl-root h3 {\n  font-size: 15px;\n  letter-spacing: -0.02em;\n  font-weight: 625;\n  line-height: 1.4;\n}\n.gl-root h4 {\n  font-size: 14px;\n  font-weight: 550;\n  line-height: 1.45;\n  margin: 3px 0;\n}\n.gl-root :is(p, small, time) {\n  font-size: 12px;\n  color: var(--dim);\n  line-height: 1.55;\n}\n.gl-root :is(p, dd, h2, h3, h4, pre, .gl-link) {\n  overflow-wrap: anywhere;\n}\n.gl-root :is(.gl-mono, code, pre) {\n  font:\n    12px/1.55 ui-monospace,\n    SFMono-Regular,\n    Consolas,\n    monospace;\n}\n.gl-root :is(input, textarea, select, button) {\n  font: inherit;\n  color: inherit;\n  line-height: 1.45;\n  margin: 0;\n}\n.gl-root :is(input:not([type='checkbox']), textarea, select) {\n  border-radius: 7px;\n  border: 1px solid var(--edge);\n  padding: 7px 10px;\n  background: var(--paper);\n  min-width: 0;\n  max-width: 100%;\n  box-shadow: 0 1px 2px #17272706;\n}\n.gl-root input[type='checkbox'] {\n  width: 15px;\n  height: 15px;\n  accent-color: var(--accent);\n  flex-shrink: 0;\n}\n.gl-root :is(input, textarea)::placeholder {\n  color: var(--dim);\n  opacity: 1;\n}\n.gl-root textarea {\n  resize: vertical;\n  min-height: 64px;\n  white-space: pre-wrap;\n}\n.gl-root button {\n  border: 0;\n  background: transparent;\n  cursor: pointer;\n  padding: 0;\n  text-align: inherit;\n}\n.gl-root :is(button, input, select, textarea):disabled,\n.gl-root button[aria-disabled='true'] {\n  cursor: default;\n  opacity: 0.5;\n}\n.gl-root :is(button, a, select, input, textarea, summary, [tabindex='0']):focus-visible {\n  outline: 2px solid var(--accent);\n  outline-offset: 2px;\n}\n.gl-root .gl-btn {\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n  gap: 6px;\n  border: 1px solid var(--edge);\n  border-radius: 7px;\n  color: var(--ink);\n  font-weight: 520;\n  background: var(--paper);\n  padding: 7px 12px;\n  min-height: 34px;\n  transition: border-color 0.12s;\n  max-width: 100%;\n  overflow-wrap: anywhere;\n  text-align: center;\n  box-shadow: 0 1px 2px #1c332006;\n}\n.gl-root .gl-btn:hover:not(:disabled) {\n  background: var(--tint);\n  border-color: color-mix(in srgb, var(--accent) 45%, var(--edge));\n}\n.gl-root .gl-btn.primary {\n  background: var(--primary);\n  border-color: var(--primary);\n  color: var(--inverted);\n}\n.gl-root .gl-btn.primary:hover:not(:disabled) {\n  background: color-mix(in srgb, var(--primary) 88%, #000);\n}\n.gl-root .gl-btn.ghost,\n.gl-root .gl-btn.dangerText {\n  background: transparent;\n  border-color: transparent;\n  box-shadow: none;\n  padding: 6px 8px;\n  color: var(--dim);\n}\n.gl-root .gl-btn.small {\n  font-size: 12px;\n  min-height: 29px;\n  padding: 5px 9px;\n}\n.gl-root .gl-btn.dangerText {\n  color: var(--danger);\n}\n.gl-root .gl-btn.danger,\n.gl-root .gl-btn.danger:hover:not(:disabled) {\n  background: #ac3835;\n  color: white;\n}\n.gl-root .gl-link,\n.gl-root .gl-text-btn {\n  display: inline-flex;\n  gap: 3px;\n  align-items: center;\n  color: var(--accent);\n  text-decoration: none;\n  font-weight: 550;\n}\n.gl-root .gl-link:hover,\n.gl-root .gl-text-btn:hover {\n  text-decoration: underline;\n}\n.gl-root .gl-link svg,\n.gl-root .gl-btn svg {\n  flex-shrink: 0;\n}\n.gl-root .gl-link.gl-doc {\n  display: inline-block;\n  max-width: 100%;\n  vertical-align: baseline;\n}\n.gl-root .gl-head-tools > .gl-link {\n  justify-self: end;\n  margin-inline: 5px;\n  font-size: 13px;\n  min-height: 32px;\n}\n/* Firefox can't start a selection on bare text inside a flex or scrollable button. */\n.gl-root[data-selectable-text='true'] .gl-text-btn {\n  display: inline-block;\n  overflow: clip;\n}\n.gl-frame {\n  flex: 1;\n  width: 100%;\n  min-height: 0;\n  overflow: auto;\n  overflow-anchor: none;\n  scroll-padding-top: 12px;\n  max-width: 1420px;\n  margin: auto;\n  padding: 0 clamp(16px, 3.8cqw, 48px) 40px;\n}\n.gl-head,\n.gl-row,\n.gl-heading,\n.gl-panel-title,\n.gl-sheet-top,\n.gl-sheet footer,\n.gl-line,\n.gl-brand,\n.gl-worker,\n.gl-check,\n.gl-flow {\n  display: flex;\n  align-items: center;\n  gap: 10px;\n  flex-wrap: wrap;\n}\n.gl-head {\n  min-height: 52px;\n  gap: 0 18px;\n  border-bottom: 1px solid var(--edge);\n  background: var(--bg);\n}\n.gl-brand {\n  font-size: 18px;\n  letter-spacing: -0.04em;\n  font-weight: 650;\n  gap: 8px;\n  flex-wrap: nowrap;\n}\n.gl-brand svg {\n  width: 28px;\n  height: 28px;\n}\n.gl-root .gl-project-selector {\n  width: clamp(120px, 14cqw, 210px);\n  padding-block: 4px;\n  text-overflow: ellipsis;\n}\n.gl-head-tools {\n  display: flex;\n  align-items: center;\n  gap: 10px;\n  margin-left: auto;\n}\n.gl-breadcrumb {\n  color: var(--dim);\n  gap: 6px;\n}\n.gl-breadcrumb strong {\n  color: var(--ink);\n  overflow-wrap: anywhere;\n}\n.gl-projects .gl-btn {\n  scroll-margin-block: 4px;\n}\n.gl-projects .gl-text-btn {\n  font-variant-numeric: tabular-nums;\n  min-width: 32px;\n  min-height: 32px;\n  text-align: left;\n}\n.gl-projects td:first-child p {\n  margin-top: 5px;\n  overflow-wrap: anywhere;\n}\n.gl-spacer {\n  flex: 1;\n}\n.gl-grow {\n  flex: 1 1 160px;\n  min-width: 0;\n}\n.gl-root .gl-truncate {\n  display: block;\n  overflow: hidden;\n  text-overflow: ellipsis;\n  white-space: nowrap;\n  min-width: 0;\n}\n.gl-root .gl-signal {\n  display: flex;\n  align-items: center;\n  gap: 7px;\n  font-size: 12px;\n  color: var(--dim);\n}\n.gl-signal i,\n.gl-worker i,\n.gl-dot,\n.gl-legend i {\n  display: inline-block;\n  width: 8px;\n  height: 8px;\n  border-radius: 50%;\n  background: #c99042;\n}\n.gl-signal i.on {\n  background: #339878;\n  box-shadow: 0 0 0 3px #389e7422;\n}\n.gl-nav {\n  display: flex;\n  flex-wrap: wrap;\n  gap: 0 16px;\n  align-self: stretch;\n}\n.gl-nav button {\n  display: inline-flex;\n  align-items: center;\n  gap: 6px;\n  padding: 7px 0 5px;\n  min-height: 36px;\n  font-weight: 525;\n  color: var(--dim);\n  border-bottom: 2px solid transparent;\n}\n.gl-nav button:hover,\n.gl-nav button[aria-current] {\n  color: var(--accent);\n  border-bottom-color: currentColor;\n}\n.gl-nav .gl-nav-count {\n  font-size: 11px;\n  background: var(--tint);\n  border-radius: 4px;\n  padding: 0 4px;\n}\n.gl-body,\n.gl-pad,\n.gl-sheet-body,\n.gl-welcome {\n  display: flex;\n  flex-direction: column;\n  gap: 18px;\n}\n.gl-body {\n  padding-top: 16px;\n}\n.gl-heading,\n.gl-panel-title,\n.gl-sheet-top,\n.gl-line {\n  justify-content: space-between;\n}\n.gl-heading {\n  min-height: 38px;\n  gap: 15px;\n  margin-bottom: 3px;\n}\n.gl-heading p,\n.gl-panel-title p {\n  margin-top: 4px;\n}\n.gl-heading p {\n  font-size: 13px;\n}\n.gl-eyebrow,\n.gl-group {\n  text-transform: uppercase;\n  font-size: 10.5px;\n  font-weight: 650;\n  letter-spacing: 0.09em;\n  color: var(--dim);\n}\n.gl-welcome {\n  width: min(990px, 100%);\n  margin: clamp(0px, 1cqw, 14px) auto;\n  gap: 20px;\n}\n.gl-welcome h1 {\n  margin-top: 9px;\n}\n.gl-welcome > div:first-child p {\n  font-size: 14px;\n  max-width: 710px;\n  margin: 9px 0 0;\n}\n.gl-flow {\n  padding: 16px 19px;\n  gap: 12px;\n  color: var(--dim);\n}\n.gl-welcome .gl-flow {\n  justify-content: center;\n  padding: 0;\n}\n.gl-flow span {\n  font-weight: 540;\n  border: 1px solid var(--edge);\n  background: var(--paper);\n  border-bottom: 2px solid var(--edge);\n  padding: 6px 12px;\n  border-radius: 6px;\n  color: var(--ink);\n}\n.gl-panel {\n  background: var(--paper);\n  border: 1px solid var(--edge);\n  border-radius: 12px;\n  min-width: 0;\n  box-shadow: 0 2px 3px #22363703;\n  overflow: hidden;\n}\n.gl-panel-title,\n.gl-pad {\n  padding: 16px 19px;\n}\n.gl-line {\n  padding: 13px 19px;\n  gap: 11px;\n}\n.gl-panel-title + .gl-line,\n.gl-timeline-events > .gl-line:first-child,\n.gl-line + .gl-line,\n.gl-panel-title + .gl-pad,\n.gl-panel-title + .gl-flow,\n.gl-panel .gl-event {\n  border-top: 1px solid var(--edge);\n}\n.gl-line p {\n  margin-top: 2px;\n}\n.gl-terminal {\n  display: grid;\n  grid-template-columns: minmax(0, 1fr);\n  gap: 8px;\n  border: 1px solid var(--edge);\n  border-radius: 9px;\n  background: var(--tint);\n  padding: 14px 16px;\n}\n.gl-panel > .gl-terminal {\n  border-inline: none;\n  border-radius: 0;\n}\n.gl-root .gl-terminal h4 {\n  margin: 0;\n}\n.gl-root .gl-terminal code {\n  flex: 1 1 300px;\n  min-width: 0;\n  white-space: normal;\n  overflow-wrap: anywhere;\n  padding: 6px 9px;\n  border: 1px solid var(--edge);\n  border-radius: 6px;\n  background: var(--paper);\n  color: var(--ink);\n  font:\n    12px/1.5 ui-monospace,\n    SFMono-Regular,\n    Consolas,\n    monospace;\n  user-select: all;\n  -webkit-user-select: all;\n}\n.gl-terminal .gl-worker {\n  flex: 0 1 112px;\n  overflow-wrap: anywhere;\n}\n@media (max-width: 540px) {\n  .gl-terminal .gl-worker {\n    flex-grow: 1;\n  }\n  .gl-terminal code {\n    order: 1;\n  }\n}\n.gl-terminal small:not(:empty) {\n  display: block;\n  margin-top: 4px;\n}\n.gl-terminal p,\n.gl-terminal small {\n  color: var(--ink);\n}\n.gl-empty {\n  padding: 36px 20px;\n  min-height: 110px;\n  display: flex;\n  justify-content: center;\n  align-items: center;\n  gap: 10px;\n  color: var(--dim);\n  text-align: center;\n}\n.gl-metrics,\n.gl-two,\n.gl-form {\n  display: grid;\n  grid-template-columns: repeat(6, minmax(0, 1fr));\n  gap: 13px;\n}\n.gl-two {\n  grid-template-columns: repeat(2, minmax(0, 1fr));\n  gap: 18px;\n}\n.gl-form {\n  grid-template-columns: repeat(auto-fit, minmax(min(204px, 100%), 1fr));\n  align-items: end;\n  gap: 14px;\n}\n.gl-form > .gl-span {\n  grid-column: 1 / -1;\n}\n.gl-metric {\n  display: flex;\n  flex-direction: column;\n  align-items: flex-start;\n  color: var(--dim);\n  font-size: 12px;\n  overflow-wrap: anywhere;\n}\n.gl-metrics .gl-metric {\n  padding: 13px 15px;\n  border-radius: 11px;\n  border: 1px solid var(--edge);\n  background: var(--paper);\n}\n.gl-metrics .gl-metric:hover {\n  border-color: var(--accent);\n}\n.gl-metric .gl-metric-count {\n  display: flex;\n  flex-direction: column;\n  width: 100%;\n  gap: 4px;\n  color: var(--accent);\n  min-height: 26px;\n}\n.gl-metric .gl-metric-count:hover strong {\n  text-decoration: underline;\n}\n.gl-projects .gl-metric-count {\n  justify-content: center;\n  font-size: 14px;\n}\n.gl-slot-usage {\n  white-space: nowrap;\n}\n.gl-metrics strong {\n  font-size: 26px;\n  font-weight: 560;\n  letter-spacing: -0.04em;\n  color: var(--ink);\n}\n.gl-tag {\n  display: inline-flex;\n  align-items: center;\n  gap: 5px;\n  border-radius: 5px;\n  font-weight: 550;\n  padding: 3px 7px;\n  font-size: 11.5px;\n  line-height: 1.45;\n  white-space: nowrap;\n  color: var(--dim);\n  background: color-mix(in srgb, currentColor 10%, var(--paper));\n}\n.gl-tag.amber {\n  color: light-dark(#91520d, #ffc576);\n}\n.gl-tag.good {\n  color: light-dark(#116754, #70d9b8);\n}\n.gl-tag.blue {\n  color: light-dark(#2b5b9b, #9ebffc);\n}\n.gl-tag.purple {\n  color: light-dark(#704596, #cca8ee);\n}\n.gl-tag.red {\n  color: var(--danger);\n}\n.gl-worker {\n  font-weight: 575;\n  gap: 7px;\n  min-width: 100px;\n}\n.gl-event {\n  display: grid;\n  grid-template-columns: auto 10px minmax(100px, 1fr) minmax(0, 32%) auto;\n  gap: 11px;\n  align-items: center;\n  padding: 10px 19px;\n}\n.gl-event time {\n  max-width: 154px;\n  font-size: 11px;\n}\n.gl-event b {\n  font-weight: 540;\n}\n.gl-event > .gl-btn {\n  grid-column: 5;\n}\n.gl-scroll {\n  overflow: auto;\n}\n.gl-root table {\n  border-collapse: collapse;\n  font-size: 13px;\n  width: 100%;\n  text-align: left;\n}\n.gl-root :is(td, th) {\n  border-bottom: 1px solid var(--edge);\n  padding: 13px 16px;\n  text-align: left;\n  vertical-align: middle;\n}\n.gl-root th {\n  background: var(--bg);\n  font-size: 11.5px;\n  color: var(--dim);\n  font-weight: 580;\n  white-space: nowrap;\n}\n.gl-root td:first-child {\n  min-width: 165px;\n  max-width: 400px;\n}\n.gl-root tbody tr:last-child td {\n  border-bottom: 0;\n}\n.gl-root tr:has(.gl-name) {\n  cursor: pointer;\n}\n.gl-root tr:has(.gl-name):hover {\n  background: var(--tint);\n}\n.gl-root .gl-name {\n  font-weight: 560;\n  overflow-wrap: anywhere;\n}\n.gl-card-table .gl-route-label {\n  display: block;\n  font-weight: 400;\n}\n.gl-card-table td:has(.gl-current-step) {\n  vertical-align: top;\n  align-self: start;\n}\n.gl-card-table tbody tr:hover {\n  --dim: var(--ink);\n}\n/* Keep the column headers aligned while each card has its own inset surface. */\n.gl-panel:has(.gl-card-tree) {\n  background: var(--bg);\n  border: 0;\n  box-shadow: none;\n}\n.gl-card-tree tbody tr {\n  --indent: min(28px, 18cqw / var(--levels));\n  --row-gap: 6px;\n  position: relative;\n  margin-inline-start: calc(var(--depth) * var(--indent));\n  margin-bottom: var(--row-gap);\n  background: var(--paper);\n  border: 1px solid var(--edge);\n  border-radius: 9px;\n}\n/* Draw in the gutter, spanning the gap and the row's 1px border. */\n.gl-tree-lines {\n  position: absolute;\n  inset: calc(-1px - var(--row-gap)) 0 -1px -1px;\n  pointer-events: none;\n}\n.gl-tree-lines > span {\n  --level: var(--depth);\n  position: absolute;\n  inset-block: 0;\n  inset-inline-start: calc((var(--level) - var(--depth) - 0.5) * var(--indent));\n  border-inline-start: 1px solid var(--edge);\n}\n.gl-tree-lines > :is(.gl-tree-join, .gl-tree-elbow) {\n  width: calc(var(--indent) / 2);\n  bottom: calc((100% - var(--row-gap)) / 2);\n  border-bottom: 1px solid var(--edge);\n  border-end-start-radius: 5px;\n}\n.gl-tree-lines > .gl-tree-join {\n  border-inline-start: 0;\n  border-radius: 0;\n}\n.gl-root .gl-card-tree :is(td, th) {\n  border-bottom: 0;\n}\n.gl-root .gl-card-tree .gl-card-references td {\n  grid-column: 1 / -1;\n  max-width: none;\n  padding: 3px 16px;\n}\n@container (width > 680px) {\n  .gl-root .gl-card-tree {\n    display: grid;\n    min-width: min-content;\n    grid-template-columns: 1fr repeat(var(--columns), auto);\n  }\n  .gl-card-tree :is(thead, tbody, tr) {\n    display: grid;\n    grid-column: 1 / -1;\n    grid-template-columns: subgrid;\n    align-items: center;\n  }\n  .gl-root .gl-card-tree td:first-child {\n    max-width: none;\n  }\n}\n.gl-issue-number {\n  color: var(--accent);\n}\n.gl-progress {\n  display: flex;\n  align-items: center;\n  gap: 3px;\n  min-width: 124px;\n}\n.gl-progress i {\n  height: 6px;\n  width: 13px;\n  background: var(--edge);\n  border-radius: 2px;\n}\n.gl-progress small {\n  margin-left: 4px;\n}\n.gl-short {\n  width: 128px;\n}\n.gl-overlay {\n  position: absolute;\n  inset: 0;\n  background: #071e2b55;\n  z-index: 30;\n  display: flex;\n  justify-content: flex-end;\n  align-items: stretch;\n}\n.gl-sheet {\n  width: min(100%, 520px);\n  display: flex;\n  flex-direction: column;\n  color: var(--ink);\n  background: var(--paper);\n  box-shadow: -8px 0 50px #102e2a1a;\n  outline: 0;\n}\n.gl-sheet.wide {\n  width: min(100%, 700px);\n}\n.gl-sheet-body {\n  padding: 20px 24px;\n  overflow: auto;\n  flex: 1;\n  overscroll-behavior: contain;\n}\n.gl-sheet-body > * {\n  flex-shrink: 0;\n}\n.gl-sheet-top,\n.gl-sheet footer {\n  padding: 15px 23px;\n  border-bottom: 1px solid var(--edge);\n}\n.gl-sheet-top h2 {\n  font-size: 19px;\n}\n.gl-sheet footer {\n  border: 0;\n  border-top: 1px solid var(--edge);\n  justify-content: flex-end;\n}\n.gl-sheet-body > p {\n  font-size: 13px;\n}\n.gl-field {\n  min-width: 0;\n  display: grid;\n  grid-template-columns: minmax(0, 1fr);\n  gap: 6px;\n}\n.gl-field > label {\n  font-size: 13px;\n  font-weight: 560;\n}\n.gl-check {\n  gap: 8px;\n  cursor: pointer;\n  flex-wrap: nowrap;\n}\n.gl-list {\n  padding-left: 20px;\n  display: grid;\n  gap: 15px;\n}\n.gl-pairs {\n  display: grid;\n  grid-template-columns: minmax(95px, 25%) 1fr;\n  gap: 8px;\n  overflow-wrap: anywhere;\n}\n.gl-pairs dt {\n  color: var(--dim);\n}\n.gl-pairs dd {\n  min-width: 0;\n}\n.gl-switch {\n  flex-wrap: wrap;\n  border: 1px solid var(--edge);\n  border-radius: 8px;\n  display: flex;\n  padding: 3px;\n  gap: 3px;\n  background: var(--bg);\n}\n.gl-switch button {\n  flex: 1 1 auto;\n  overflow-wrap: normal;\n  padding: 5px 12px;\n  text-align: center;\n  border-radius: 5px;\n  color: var(--dim);\n  min-width: min-content;\n}\n.gl-switch button[aria-pressed='true'] {\n  background: var(--paper);\n  box-shadow: 0 1px 4px #102c241a;\n  color: var(--ink);\n  font-weight: 550;\n}\n.gl-root .gl-callout p {\n  color: var(--ink);\n}\n.gl-callout {\n  padding: 12px;\n  border-radius: 7px;\n  background: var(--tint);\n  color: var(--accent);\n  overflow-wrap: anywhere;\n}\n.gl-message,\n.gl-problem {\n  color: var(--accent);\n  background: var(--tint);\n  overflow-wrap: anywhere;\n  border-radius: 7px;\n  padding: 11px 14px;\n}\n.gl-message {\n  display: flex;\n  flex-shrink: 0;\n  align-items: center;\n  justify-content: space-between;\n  gap: 12px;\n}\n.gl-root > .gl-message,\n.gl-sheet > .gl-message,\n.gl-root > .gl-problem {\n  border-radius: 0;\n  max-height: 28vh;\n  overflow: auto;\n}\n.gl-message button {\n  min-width: 28px;\n  min-height: 28px;\n  display: grid;\n  place-items: center;\n}\n.gl-root .gl-problem {\n  color: var(--danger);\n  background: color-mix(in srgb, var(--danger) 7%, var(--paper));\n  border-left: 3px solid var(--danger);\n}\n.gl-update {\n  background: var(--paper);\n  border-bottom: 1px solid var(--edge);\n  padding: 14px 20px;\n  max-height: 36vh;\n  overflow: auto;\n  flex-shrink: 0;\n  user-select: text;\n}\n.gl-root .gl-update code {\n  user-select: all;\n  color: var(--ink);\n}\n.gl-update .gl-flags {\n  display: inline-block;\n  max-width: 100%;\n}\n.gl-update-start {\n  margin: auto;\n  width: min(100%, 520px);\n  max-height: 100%;\n  padding: clamp(16px, 5cqw, 32px);\n  border: 1px solid var(--edge);\n  border-radius: 12px;\n}\n.gl-update-start strong {\n  margin-top: 12px;\n  font-size: 21px;\n}\n.gl-root .gl-update-start p {\n  font-size: 14px;\n}\n.gl-invalid {\n  color: var(--danger);\n  font-weight: 550;\n}\n.gl-root :is(input, textarea, select)[aria-invalid='true'] {\n  border: 1.5px solid var(--danger);\n}\n.gl-root .gl-stack,\n.gl-root .gl-fields {\n  display: flex;\n  flex-direction: column;\n  min-width: 0;\n  gap: 8px;\n}\n.gl-root .gl-fields {\n  margin: 0;\n  border: none;\n  padding: 0;\n  gap: 19px;\n}\n.gl-root .gl-stack p,\n.gl-fields p,\n.gl-help summary,\n.gl-root .gl-field small {\n  font-size: 13px;\n}\n.gl-root .gl-help {\n  min-width: 0;\n  overflow-wrap: anywhere;\n}\n.gl-root .gl-help summary {\n  color: var(--accent);\n  cursor: pointer;\n  font-weight: 550;\n  min-height: 26px;\n  padding: 3px 0;\n}\n.gl-root .gl-help[open] summary {\n  margin-bottom: 4px;\n}\n.gl-root .gl-bullets {\n  display: grid;\n  gap: 4px;\n  margin: 0;\n  padding: 0 0 0 17px;\n  color: var(--dim);\n}\n.gl-bullets b {\n  color: var(--ink);\n}\n.gl-root .gl-check {\n  min-height: 26px;\n  align-items: center;\n}\n.gl-repair-access .gl-check:has(input:disabled) {\n  color: var(--dim);\n  cursor: default;\n}\n.gl-prerequisite-rule {\n  margin-inline-start: 26px;\n}\n.gl-root .gl-link.gl-btn {\n  color: var(--accent);\n  border-color: var(--accent);\n  text-decoration: none;\n}\n.gl-root .gl-link svg {\n  flex-shrink: 0;\n}\n.gl-checklist {\n  container: checklist / inline-size;\n  border-block: 1px solid var(--edge);\n}\n.gl-root .gl-checklist :is(th, td) {\n  padding: 11px 16px;\n}\n.gl-root .gl-checklist tbody th {\n  background: transparent;\n  color: var(--ink);\n  font-size: 13px;\n}\n.gl-root .gl-checklist tbody tr:last-child th {\n  border: 0;\n}\n.gl-check-result {\n  display: flex;\n  flex-wrap: wrap;\n  gap: 8px 14px;\n  align-items: center;\n  color: var(--dim);\n  font-size: 12px;\n  overflow-wrap: anywhere;\n}\n.gl-check-result .gl-grow {\n  flex-basis: 210px;\n}\n.gl-check-result strong {\n  color: light-dark(#91520d, #ffc576);\n  margin-right: 7px;\n  font-weight: 600;\n}\n.gl-check-result strong.gl-ready {\n  color: var(--accent);\n}\n@container (max-width: 660px) {\n  .gl-root .gl-checklist :is(table, tbody) {\n    display: block;\n  }\n  .gl-root .gl-checklist thead {\n    position: absolute;\n    clip-path: inset(50%);\n    overflow: hidden;\n    width: 1px;\n    height: 1px;\n  }\n  .gl-root .gl-checklist tr {\n    display: flex;\n    align-items: center;\n    gap: 6px 12px;\n    flex-wrap: wrap;\n    padding: 12px 16px;\n  }\n  .gl-root .gl-checklist tr + tr {\n    border-top: 1px solid var(--edge);\n  }\n  .gl-root .gl-checklist :is(th, td) {\n    padding: 0;\n    border: 0;\n    min-width: 0;\n    max-width: 100%;\n    white-space: normal;\n    overflow-wrap: anywhere;\n  }\n  .gl-root .gl-checklist th {\n    margin-right: auto;\n  }\n  .gl-checklist td[data-label='Requirement'] {\n    font-size: 12px;\n    color: var(--dim);\n  }\n  .gl-checklist td:last-child {\n    flex-basis: 100%;\n  }\n}\n.gl-root .gl-setup-progress {\n  list-style: none;\n  padding: 0;\n  display: grid;\n  grid-template-columns: repeat(2, minmax(0, 1fr));\n  gap: 6px;\n  color: var(--dim);\n  font-size: 12px;\n}\n.gl-setup-progress li {\n  display: flex;\n  gap: 4px;\n  align-items: center;\n  flex-wrap: wrap;\n  border-top: 3px solid var(--edge);\n  padding-top: 6px;\n}\n.gl-setup-progress .done {\n  border-color: var(--accent);\n  color: var(--accent);\n}\n.gl-setup-progress [aria-current] {\n  font-weight: 650;\n}\n.gl-root .gl-step-title {\n  font-size: 18px;\n  outline: none;\n}\n.gl-root .gl-sheet-body {\n  scroll-padding: 18px;\n}\n.gl-root :is(.gl-fields, .gl-sheet-body, .gl-line, .gl-row, .gl-stack, .gl-heading, .gl-tag) {\n  overflow-wrap: anywhere;\n}\n.gl-root :is(.gl-row, .gl-line, .gl-heading, .gl-panel-title, .gl-head) > * {\n  min-width: 0;\n}\n.gl-sheet-top,\n.gl-sheet footer {\n  flex-shrink: 0;\n}\n@media (max-height: 430px) {\n  .gl-sheet .gl-sheet-top,\n  .gl-sheet footer {\n    padding: 6px 12px;\n  }\n  .gl-sheet-body {\n    padding: 10px 12px;\n  }\n}\n.gl-transcript {\n  display: flex;\n  flex-direction: column;\n  gap: 14px;\n  background: #172328;\n  color: #dae6e9;\n  border-radius: 9px;\n  min-height: 180px;\n  max-height: 48vh;\n  overflow: auto;\n  padding: 17px;\n}\n.gl-transcript span {\n  font-size: 11px;\n  color: #7acbb9;\n}\n.gl-transcript pre {\n  white-space: pre-wrap;\n  margin-top: 3px;\n}\n.gl-root details summary {\n  cursor: pointer;\n}\n\n.gl-token-warning {\n  margin: 0 19px 16px;\n}\n.gl-axis-row small {\n  display: block;\n  font-variant-numeric: tabular-nums;\n  overflow-wrap: anywhere;\n}\n.gl-usage-pies {\n  display: grid;\n  grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr));\n  gap: 20px;\n  padding: 0 19px 20px;\n}\n.gl-usage-pies figure {\n  margin: 0 auto;\n  width: min(100%, 300px);\n}\n.gl-usage-pies figcaption {\n  font-size: 14px;\n  font-weight: 600;\n  text-align: center;\n}\n.gl-pie {\n  width: 140px;\n  aspect-ratio: 1;\n  border-radius: 50%;\n  margin: 12px auto;\n}\n.gl-usage-pies ul {\n  padding: 0;\n  margin: 0;\n}\n.gl-usage-pies li {\n  display: grid;\n  grid-template-columns: 10px 1fr auto minmax(6ch, max-content);\n  align-items: center;\n  gap: 8px;\n  padding: 3px 0;\n  overflow-wrap: anywhere;\n}\n.gl-usage-pies i {\n  height: 10px;\n  border-radius: 2px;\n}\n.gl-usage-pies b {\n  white-space: nowrap;\n  text-align: right;\n}\n.gl-timeline {\n  min-width: 610px;\n  padding: 0 20px 16px;\n}\n.gl-legend {\n  display: flex;\n  flex-wrap: wrap;\n  gap: 14px;\n  padding: 0 20px 16px;\n  color: var(--dim);\n  font-size: 12px;\n}\n.gl-legend span {\n  display: inline-flex;\n  align-items: center;\n  gap: 6px;\n}\n.gl-legend i {\n  border-radius: 2px;\n  width: 10px;\n  height: 10px;\n}\n.gl-legend.gl-sensors {\n  grid-column: 1 / -1;\n  gap: 4px 16px;\n  padding: 4px 0 8px;\n  font-variant-numeric: tabular-nums;\n}\n.gl-axis-row {\n  display: grid;\n  grid-template-columns: clamp(172px, 23cqw, 340px) minmax(0, 1fr);\n  align-items: center;\n  min-height: 48px;\n  border-bottom: 1px solid var(--edge);\n}\n.gl-axis-row > div:first-child {\n  min-width: 0;\n  padding: 7px 12px 7px 0;\n}\n.gl-root button.gl-card-id {\n  display: inline-block;\n  vertical-align: middle;\n  max-width: 100%;\n  overflow-wrap: anywhere;\n  flex: none;\n  min-height: 24px;\n  white-space: normal;\n  font: 12px/1.5 ui-monospace, monospace;\n  letter-spacing: normal;\n  user-select: text;\n  -webkit-user-select: text;\n  cursor: copy;\n}\n.gl-card-id:hover {\n  text-decoration: underline;\n}\n.gl-task-label {\n  display: flex;\n  flex-wrap: wrap;\n  align-items: center;\n  gap: 0 6px;\n}\n.gl-task-label > .gl-truncate {\n  flex: 1 1 5ch;\n}\n.gl-task-row > div:first-child {\n  padding-block: 1px;\n}\n.gl-root .gl-task-row .gl-truncate.gl-text-btn {\n  min-height: 24px;\n}\n.gl-root .gl-task-row :is(small, p) {\n  line-height: 14px;\n}\n.gl-axis-row b,\n.gl-axis-row .gl-text-btn {\n  font-size: 12px;\n  font-weight: 560;\n}\n.gl-axis-row .gl-text-btn {\n  width: 100%;\n  text-align: left;\n}\n.gl-axis-row p {\n  font-size: 10.5px;\n}\n.gl-axis {\n  min-height: 34px;\n  font-size: 11px;\n  color: var(--dim);\n  border-top: 1px solid var(--edge);\n}\n.gl-axis > div:last-child {\n  position: relative;\n  height: 19px;\n}\n.gl-axis time {\n  position: absolute;\n  white-space: nowrap;\n  font-size: 11px;\n}\n.gl-group {\n  padding: 10px 0 7px;\n  border-bottom: 1px solid var(--edge);\n}\n.gl-timeline-group {\n  margin-top: 12px;\n  outline: 1px solid var(--edge);\n  border-radius: 6px;\n}\n.gl-timeline-group h4 {\n  margin: 0;\n  background: var(--tint);\n  border-left: 4px solid var(--accent);\n  border-radius: 6px 6px 0 0;\n}\n.gl-timeline-group h4:only-child {\n  border-radius: 6px;\n}\n.gl-timeline-section h5 {\n  margin: 0;\n  padding-left: 16px;\n  font-size: 12px;\n  background: var(--bg);\n  border-block: 1px solid var(--edge);\n}\n.gl-timeline-group .gl-axis-row:last-child {\n  border-bottom: 0;\n}\n.gl-timeline-group .gl-axis-row > div:first-child,\n.gl-timeline-group .gl-group,\n.gl-timeline-group .gl-sensors {\n  padding-left: 12px;\n}\n.gl-timeline-section .gl-axis-row > div:first-child {\n  padding-left: clamp(16px, 3cqw, 40px);\n}\n.gl-timeline-group > p,\n.gl-timeline-section > p {\n  padding: 6px 12px;\n}\n.gl-root .gl-text-btn.gl-fold {\n  display: flex;\n  flex-flow: row nowrap;\n  max-width: min(100%, 100cqw - 96px);\n  min-height: 30px;\n  padding: 0 6px;\n  text-align: left;\n}\n.gl-fold svg {\n  flex: none;\n}\n.gl-fold[aria-expanded='true'] svg {\n  transform: rotate(90deg);\n}\n.gl-slot-tracks {\n  display: grid;\n  grid-auto-rows: minmax(36px, 1fr);\n  align-self: stretch;\n}\n.gl-track {\n  height: 100%;\n  position: relative;\n  background-image: linear-gradient(to right, var(--edge) 1px, transparent 1px);\n  background-size: 25% 100%;\n  border-right: 1px solid var(--edge);\n}\n.gl-track svg {\n  display: block;\n  width: 100%;\n  height: 100%;\n  position: absolute;\n}\n.gl-chart-limit {\n  position: absolute;\n  left: 1px;\n  transform: translateY(-50%);\n  padding: 0 3px;\n  font-size: 10px;\n  line-height: 1;\n  color: var(--danger);\n  background: var(--paper);\n  pointer-events: none;\n}\n.gl-sensor-track {\n  min-height: 84px;\n}\n.gl-pickup-time {\n  display: grid;\n  margin-top: 6px;\n}\n.gl-pickup-time b {\n  color: var(--accent);\n}\n.gl-projection-axis {\n  display: flex;\n  justify-content: space-between;\n  position: absolute;\n  inset: 0 0 auto;\n  pointer-events: none;\n}\n.gl-projection-axis span {\n  padding: 0 4px;\n  font-size: 11px;\n  color: var(--accent);\n}\n.gl-projection-axis span:nth-child(2) {\n  position: absolute;\n  right: 0;\n  background: var(--tint);\n}\n.gl-projection-axis span:last-child {\n  position: relative;\n}\n.gl-quota-forecast .gl-track {\n  background-size: 16.5% 100%;\n}\n.gl-quota-forecast .gl-track svg {\n  top: 17px;\n  height: calc(100% - 17px);\n}\n.gl-legend .gl-pickup-key {\n  width: 3px;\n  height: 12px;\n  background: var(--accent);\n}\n@container (max-width: 660px) {\n  .gl-quota-forecast {\n    position: sticky;\n    left: 10px;\n    width: calc(100cqw - 68px);\n    grid-template-columns: minmax(0, 1fr);\n  }\n  .gl-quota-forecast > div:first-child {\n    display: grid;\n    grid-template-columns: repeat(2, minmax(0, 1fr));\n    column-gap: 8px;\n  }\n  .gl-pickup-time {\n    grid-column: 2;\n    grid-row: 1 / 3;\n    margin: 0;\n  }\n}\n.gl-track .gl-wait,\n.gl-legend .gl-stripe {\n  background: repeating-linear-gradient(\n    130deg,\n    var(--edge),\n    var(--edge) 2px,\n    transparent 2px,\n    transparent 5px\n  );\n}\n.gl-track .gl-wait {\n  position: absolute;\n  top: calc(50% - 6px);\n  height: 12px;\n}\n.gl-track .gl-block {\n  position: absolute;\n  top: calc(50% - 12px);\n  height: 24px;\n  border-radius: 4px;\n  min-width: 5px;\n  color: white;\n  font-size: 11px;\n  overflow: hidden;\n  white-space: nowrap;\n  box-shadow: 0 0 0 1px var(--paper);\n  font-weight: 550;\n  line-height: 24px;\n}\n.gl-track .gl-block span {\n  padding: 0 4px;\n  display: block;\n  text-overflow: ellipsis;\n  overflow: hidden;\n}\n.gl-track .gl-block.run {\n  container-type: inline-size;\n}\n.gl-track .gl-block .gl-short-role {\n  display: none;\n}\n@container (max-width: 86px) {\n  .gl-track .gl-block span:first-child {\n    display: none;\n  }\n}\n@container (min-width: 48px) and (max-width: 86px) {\n  .gl-track .gl-block .gl-short-role {\n    display: block;\n  }\n}\n.gl-track .gl-short-role b {\n  font: inherit;\n}\n@container (max-width: 59px) {\n  .gl-track .gl-block .gl-short-role b {\n    display: none;\n  }\n}\n@container (max-width: 134px) {\n  .gl-track .gl-block.measured span:first-child {\n    display: none;\n  }\n}\n@container (min-width: 36px) and (max-width: 134px) {\n  .gl-track .gl-block.measured .gl-short-role {\n    display: block;\n  }\n}\n.gl-track .gl-block.live.run {\n  border-right: 2px dashed #defeed;\n}\n.gl-track .gl-lane-events {\n  position: absolute;\n  inset: 0;\n  width: 100%;\n  height: 100%;\n}\n.gl-track .gl-lane-events:hover {\n  background: color-mix(in srgb, var(--accent) 4%, transparent);\n}\n.gl-track .gl-lane-events:focus-visible {\n  outline-offset: -2px;\n}\n.gl-track .gl-block:hover {\n  outline: 2px solid var(--ink);\n  z-index: 6;\n}\n.gl-track .gl-block.refusal,\n.gl-legend .gl-ref {\n  border-radius: 2px;\n  transform: rotate(45deg);\n  background: var(--gl-red);\n}\n.gl-track .gl-block.refusal {\n  width: 11px;\n  height: 11px;\n  margin-left: -5px;\n  top: calc(50% - 6px);\n}\n.gl-track .gl-block.status,\n.gl-legend .gl-status {\n  min-width: 2px;\n  width: 2px;\n  border-radius: 0;\n  background: var(--ink);\n}\n.gl-track .gl-block.status {\n  top: calc(50% - 17px);\n  height: 34px;\n  margin-left: -1px;\n  z-index: 1;\n}\n.gl-track .gl-block.skip,\n.gl-legend .gl-skip {\n  border-radius: 1px;\n  background: var(--gl-orange);\n  width: 4px;\n  min-width: 4px;\n}\n.gl-marker-note {\n  position: absolute;\n  bottom: 0;\n  background: var(--ink);\n  color: var(--paper);\n  padding: 1px 5px;\n  border-radius: 4px;\n  font-size: 10px;\n  transform: translateX(-50%);\n}\n.gl-bar {\n  background: var(--edge);\n  height: 7px;\n  border-radius: 2px;\n  width: 30%;\n  overflow: hidden;\n}\n.gl-bar i {\n  display: block;\n  height: 100%;\n  background: var(--gl-blue);\n}\n@container (max-width:1020px) {\n  .gl-metrics {\n    grid-template-columns: repeat(3, minmax(0, 1fr));\n  }\n}\n@container (max-width:820px) {\n  .gl-metrics {\n    grid-template-columns: repeat(2, minmax(0, 1fr));\n  }\n  .gl-two {\n    grid-template-columns: 1fr;\n  }\n  .gl-event {\n    padding: 9px 13px;\n    gap: 8px;\n  }\n}\n@container (max-width:1230px) {\n  .gl-head,\n  .gl-nav {\n    column-gap: 12px;\n  }\n  .gl-nav button svg {\n    display: none;\n  }\n  .gl-head-tools {\n    gap: 6px;\n  }\n}\n@container (max-width:1020px) {\n  .gl-head .gl-brand span {\n    display: none;\n  }\n  .gl-head {\n    min-height: 44px;\n  }\n  .gl-head,\n  .gl-nav {\n    column-gap: 8px;\n  }\n  .gl-nav button {\n    gap: 4px;\n    font-size: 12px;\n  }\n  .gl-nav .gl-nav-count {\n    font-size: 10px;\n    padding-inline: 2px;\n  }\n  .gl-root .gl-head-tools > .gl-link {\n    margin-inline: 0;\n  }\n}\n@container (min-width:641px) and (max-width:730px) {\n  .gl-head .gl-brand {\n    display: none;\n  }\n  .gl-head,\n  .gl-nav {\n    column-gap: 6px;\n  }\n}\n@container (min-width:641px) and (max-width:860px) {\n  .gl-root .gl-signal {\n    min-width: 24px;\n    justify-content: center;\n  }\n  .gl-root .gl-signal span {\n    position: absolute;\n    clip-path: inset(50%);\n    width: 1px;\n    height: 1px;\n    overflow: hidden;\n  }\n  .gl-root .gl-project-selector {\n    width: 108px;\n    font-size: 12px;\n    padding-inline: 5px;\n  }\n}\n@container (max-width:640px) {\n  .gl-head {\n    display: grid;\n    grid-template-columns: minmax(0, 1fr) auto;\n    padding-top: 4px;\n  }\n  .gl-root .gl-project-selector {\n    grid-area: 2 / 1 / 3 / -1;\n    width: 100%;\n  }\n  .gl-nav {\n    grid-area: 3 / 1 / 4 / -1;\n    justify-content: space-between;\n    column-gap: 4px;\n  }\n  .gl-head .gl-brand span {\n    display: inline;\n  }\n}\n@container (max-width:400px) {\n  .gl-head .gl-brand span {\n    display: none;\n  }\n}\n@container (max-width:520px) {\n  .gl-frame {\n    padding: 0 13px 20px;\n  }\n  .gl-heading h2 {\n    font-size: 19px;\n  }\n\n  .gl-panel-title,\n  .gl-pad,\n  .gl-line,\n  .gl-sheet-body,\n  .gl-sheet-top,\n  .gl-sheet footer {\n    padding: 13px;\n  }\n  .gl-metrics .gl-metric {\n    padding: 12px;\n  }\n  .gl-metrics strong {\n    font-size: 23px;\n  }\n  .gl-overlay .gl-sheet {\n    width: 100%;\n  }\n  .gl-event {\n    grid-template-columns: 1fr auto;\n    gap: 4px;\n  }\n  .gl-event .gl-dot {\n    display: none;\n  }\n  .gl-event > .gl-btn {\n    grid-column: 2;\n    grid-row: 2;\n  }\n  .gl-heading .gl-row,\n  .gl-sheet footer {\n    gap: 6px;\n  }\n  .gl-flow {\n    gap: 5px;\n    padding: 13px;\n  }\n  .gl-flow span {\n    font-size: 11px;\n    padding: 4px 6px;\n  }\n  .gl-sheet footer .gl-btn {\n    padding: 6px 9px;\n  }\n  .gl-short {\n    width: 90px;\n  }\n}\n.gl-root .gl-fields.gl-registration {\n  gap: 13px;\n}\n.gl-registration .gl-stack {\n  gap: 5px;\n}\n.gl-registration .gl-grow {\n  flex: 1 1 235px;\n}\n.gl-root .gl-help .gl-stack {\n  gap: 9px;\n}\n.gl-root .gl-link:not(.gl-btn) {\n  text-decoration: underline;\n  text-decoration-thickness: 1px;\n  text-underline-offset: 2px;\n}\n.gl-root .gl-link:not(.gl-btn):hover {\n  text-decoration-thickness: 2px;\n}\n.gl-root .gl-text-btn {\n  min-height: 26px;\n}\n.gl-root .gl-stack .gl-tag {\n  align-self: flex-start;\n}\n.gl-filters {\n  align-items: flex-end;\n}\n.gl-filters .gl-field {\n  flex: 1 1 165px;\n}\n.gl-filters .gl-field:first-child {\n  flex: 1.75 1 220px;\n}\n.gl-references .gl-field:first-child {\n  flex: 1 1 125px;\n}\n.gl-references .gl-field:nth-child(2) {\n  flex: 3 1 215px;\n}\n.gl-advice {\n  background: var(--bg);\n  border-radius: 8px;\n  padding: 13px 15px;\n}\n.gl-approval-reply code {\n  overflow-wrap: anywhere;\n  white-space: normal;\n  user-select: all;\n}\n.gl-root .gl-name {\n  min-height: 26px;\n}\n.gl-root .gl-scroll:focus-visible {\n  outline-offset: -3px;\n}\n\n.gl-root .gl-event > div {\n  overflow-wrap: anywhere;\n}\n.gl-sheet-body .gl-event {\n  padding: 10px 12px;\n  gap: 8px;\n}\n.gl-root .gl-event .gl-text-btn {\n  min-width: 0;\n}\n@container (max-width:520px) {\n  .gl-root .gl-event time {\n    max-width: none;\n    grid-column: 1;\n    font-size: 11px;\n  }\n  .gl-event > div {\n    grid-row: 2;\n    grid-column: 1;\n  }\n  .gl-root .gl-event .gl-text-btn {\n    grid-row: 3;\n    grid-column: 1;\n  }\n}\n.gl-rule {\n  border-top: 1px solid var(--edge);\n}\n.gl-settings button {\n  flex: 1 0 auto;\n  min-height: 34px;\n}\n.gl-save {\n  padding: 10px 0;\n}\n.gl-root .gl-line .gl-grow {\n  flex-basis: 260px;\n  overflow-wrap: anywhere;\n}\n.gl-stack.gl-grow .gl-row {\n  overflow-wrap: anywhere;\n}\n.gl-root .gl-field :is(label, small) {\n  overflow-wrap: anywhere;\n}\n.gl-root .gl-form .gl-stack {\n  align-self: center;\n}\n.gl-root .gl-panel-title > div:first-child {\n  flex: 1 1 270px;\n}\n.gl-root .gl-signal {\n  min-height: 26px;\n}\n.gl-root .gl-settings {\n  align-items: stretch;\n}\n@container (max-width:620px) {\n  .gl-root .gl-settings button {\n    flex: 1 1 auto;\n    padding: 6px;\n  }\n  .gl-fields .gl-switch {\n    flex-wrap: wrap;\n  }\n  .gl-root .gl-field > input,\n  .gl-root .gl-field > select,\n  .gl-root .gl-field > textarea {\n    font-size: 16px;\n  }\n}\n.gl-marker-line {\n  position: absolute;\n  background: var(--ink);\n  height: 100%;\n  width: 1px;\n}\n.gl-marker-note {\n  white-space: nowrap;\n  pointer-events: none;\n}\n.gl-track[role='slider'] {\n  cursor: crosshair;\n}\n.gl-track .gl-block.run {\n  background: color-mix(in srgb, var(--agent) 74%, #0a1a1f);\n}\n.gl-root .gl-axis-row p {\n  font-size: 12px;\n}\n.gl-root .gl-legend {\n  padding-bottom: 8px;\n}\n.gl-root .gl-truncate.gl-text-btn {\n  min-height: 28px;\n}\n.gl-root .gl-track:focus-visible {\n  outline-offset: 0;\n}\n\n/* Read alerts once in the topmost dialog. Keep the underlying page still. */\n.gl-root:has(.gl-overlay) > .gl-message,\n.gl-overlay[inert] .gl-message,\n.gl-root:has(.gl-overlay) > .gl-update,\n.gl-overlay[inert] .gl-update {\n  display: none;\n}\n.gl-message button[aria-label='Dismiss'] {\n  flex-shrink: 0;\n}\n.gl-message .gl-btn {\n  display: inline-flex;\n  flex-shrink: 0;\n}\n.gl-root .gl-form-error,\n.gl-root .gl-field {\n  scroll-margin-block: 18px;\n}\n.gl-save.gl-saving {\n  padding: 12px;\n  background: var(--paper);\n  border: 1px solid var(--edge);\n  border-radius: 10px;\n}\n@media (min-height: 560px) {\n  /* Keep the navigation clear of controls on short screens and two-row layouts. */\n  @container (min-width:731px) {\n    .gl-frame {\n      scroll-padding-top: 56px;\n    }\n    .gl-head {\n      position: sticky;\n      top: 0;\n      z-index: 10;\n    }\n  }\n  @container (min-width:620px) {\n    .gl-save.gl-saving {\n      position: sticky;\n      bottom: 10px;\n      z-index: 2;\n      box-shadow: 0 6px 24px #11192010;\n    }\n    .gl-frame:has(.gl-saving) {\n      scroll-padding-bottom: 114px;\n    }\n  }\n}\n\n.gl-narrow-only {\n  display: none;\n}\n.gl-root .gl-sr {\n  position: absolute;\n  width: 1px;\n  height: 1px;\n  overflow: hidden;\n  clip-path: inset(50%);\n  white-space: nowrap;\n  padding: 0;\n  margin: -1px;\n  border: 0;\n}\n\n.gl-root .gl-setup-progress li > span:first-child {\n  display: inline-flex;\n  justify-content: center;\n  align-items: center;\n  min-height: 18px;\n}\n.gl-root .gl-time-window,\n.gl-root .gl-history-tools {\n  gap: 5px 10px;\n}\n.gl-toolbar-links {\n  margin-left: auto;\n  font-size: 12px;\n}\n.gl-root .gl-range .gl-btn {\n  padding-inline: 8px;\n}\n.gl-root .gl-range {\n  gap: 6px;\n}\n@container (max-width:680px) {\n  .gl-root .gl-card-table,\n  .gl-root .gl-card-table tbody {\n    display: block;\n  }\n  .gl-root .gl-card-table thead {\n    position: absolute;\n    clip-path: inset(50%);\n    overflow: hidden;\n    width: 1px;\n    height: 1px;\n  }\n  .gl-card-table tr {\n    display: flex;\n    flex-wrap: wrap;\n    align-items: center;\n    padding: 14px;\n    gap: 6px 12px;\n  }\n  .gl-root .gl-projects tr {\n    display: grid;\n    grid-template-columns: repeat(2, minmax(0, 1fr));\n    align-items: start;\n  }\n  .gl-projects td:first-child,\n  .gl-projects td:last-child {\n    grid-column: 1 / -1;\n  }\n  .gl-card-tree tbody tr {\n    --indent: min(18px, 28cqw / var(--levels));\n  }\n  .gl-card-tree .gl-card-references {\n    padding: 0;\n  }\n  .gl-root .gl-card-table tbody tr + tr {\n    border-top: 1px solid var(--edge);\n  }\n  .gl-root .gl-card-table td {\n    border: 0;\n    padding: 0;\n    min-width: 0;\n    max-width: 100%;\n    overflow-wrap: anywhere;\n  }\n  .gl-root .gl-card-table td:first-child {\n    flex-basis: 100%;\n    min-width: 0;\n    max-width: none;\n    padding-bottom: 4px;\n  }\n  .gl-root .gl-card-table td:last-child {\n    flex-basis: 100%;\n  }\n  .gl-narrow-only {\n    display: inline;\n  }\n  .gl-root .gl-card-table .gl-name {\n    text-align: left;\n  }\n  .gl-root .gl-card-table .gl-progress {\n    min-width: 0;\n  }\n}\n@container (max-width:450px) {\n  .gl-root .gl-setup-progress {\n    font-size: 11.5px;\n    gap: 5px;\n  }\n  .gl-root .gl-setup-progress li {\n    flex-direction: column;\n    justify-content: flex-start;\n    align-items: flex-start;\n    flex-wrap: nowrap;\n    gap: 1px;\n  }\n}\n\n.gl-root .gl-log-link {\n  align-self: center;\n  font-size: 12.5px;\n  min-height: 28px;\n  text-decoration: underline;\n  text-underline-offset: 3px;\n  text-decoration-thickness: 1px;\n}\n.gl-running,\n.gl-start-footer {\n  flex-wrap: wrap;\n  gap: 5px 16px;\n}\n.gl-running .gl-grow,\n.gl-start-footer .gl-grow {\n  flex-basis: 170px;\n}\n.gl-root .gl-check-group {\n  min-width: 0;\n  overflow-wrap: anywhere;\n}\n.gl-check-group > strong {\n  display: block;\n  margin-bottom: 8px;\n  font-weight: 550;\n}\n.gl-check-group .gl-checklist {\n  /* Use the WebApp width here. Chromium can collapse a size container when\n     its fieldset is disabled and the verification response replaces rows. */\n  container: normal;\n  border: 1px solid var(--edge);\n  border-radius: 9px;\n  overflow: hidden;\n}\n.gl-root .gl-check-group table {\n  font-size: 12.5px;\n}\n.gl-root .gl-check-group td:last-child {\n  overflow-wrap: anywhere;\n  color: var(--dim);\n}\n.gl-root .gl-check-group .gl-checklist :is(th, td) {\n  padding: 10px 12px;\n}\n@container (max-width: 660px) {\n  .gl-root .gl-check-group .gl-checklist :is(th, td) {\n    padding: 0;\n  }\n  .gl-root .gl-check-group tr {\n    padding: 10px 13px;\n    gap: 4px 12px;\n  }\n}\n.gl-root .gl-start-steps,\n.gl-root .gl-log,\n.gl-root .gl-log-steps {\n  display: grid;\n  padding: 0;\n  list-style: none;\n  gap: 0;\n}\n.gl-start-steps {\n  border: 1px solid var(--edge);\n  border-radius: 10px;\n  overflow: hidden;\n}\n.gl-start-steps > li {\n  display: flex;\n  gap: 8px;\n  padding: 11px 14px;\n  align-items: center;\n  font-size: 13px;\n}\n.gl-start-steps > li[aria-current] {\n  background: var(--tint);\n  font-weight: 600;\n}\n.gl-start-steps > li + li,\n.gl-log > li + li {\n  border-top: 1px solid var(--edge);\n}\n.gl-step-index {\n  flex: 0 0 22px;\n  display: grid;\n  place-items: center;\n  color: var(--accent);\n  font-weight: 600;\n}\n.gl-start-footer {\n  width: 100%;\n}\n.gl-log > li {\n  padding-block: 12px;\n  overflow-wrap: anywhere;\n}\n.gl-root .gl-log-steps {\n  margin-top: 8px;\n  padding-left: 12px;\n  border-left: 2px solid var(--edge);\n  gap: 5px;\n  font-size: 12.5px;\n}\n.gl-log-steps time {\n  display: inline-block;\n  margin-right: 7px;\n  font-variant-numeric: tabular-nums;\n}\n@container (max-width: 500px) {\n  .gl-start-steps > li {\n    padding: 9px;\n    gap: 6px;\n  }\n  .gl-start-steps .gl-grow {\n    font-size: 12px;\n    overflow-wrap: anywhere;\n  }\n}\n\n/* Keep every branch readable in the main view and the narrow card drawer. */\n.gl-root .gl-map {\n  list-style: none;\n  padding: 0;\n  container-type: inline-size;\n  background: var(--paper);\n}\n.gl-map > li {\n  border-top: 1px solid var(--edge);\n  padding: 12px 19px 12px 42px;\n  position: relative;\n  display: grid;\n  align-items: center;\n  gap: 8px 18px;\n  grid-template-columns: minmax(190px, 30%) minmax(0, 1fr);\n  overflow-wrap: anywhere;\n}\n.gl-map > li:focus {\n  outline: 2px solid var(--accent);\n  outline-offset: -2px;\n}\n.gl-map > li::before {\n  content: '';\n  position: absolute;\n  top: 0;\n  bottom: 0;\n  left: 23px;\n  border-left: 1px solid var(--edge);\n}\n.gl-map > li:first-child::before {\n  top: 24px;\n}\n.gl-map > li:last-child::before {\n  bottom: calc(100% - 24px);\n}\n.gl-map > li::after {\n  content: '';\n  position: absolute;\n  left: 18px;\n  top: 19px;\n  width: 9px;\n  height: 9px;\n  background: var(--paper);\n  border: 1px solid var(--dim);\n  border-radius: 2px;\n}\n.gl-map > li.worker::after {\n  border-radius: 100%;\n  background: var(--gl-teal);\n  border-color: var(--gl-teal);\n}\n.gl-map > li.decision::after {\n  transform: rotate(45deg);\n  border-color: var(--gl-purple);\n  background: var(--gl-purple);\n}\n.gl-map > li.visited::before {\n  border-left-color: var(--accent);\n}\n.gl-map > li.current {\n  background: var(--tint);\n  box-shadow: inset 3px 0 var(--accent);\n}\n.gl-map-node,\n.gl-map-links,\n.gl-map-id {\n  min-width: 0;\n}\n.gl-map-id,\n.gl-map-links,\n.gl-map-id span,\n.gl-transition > div,\n.gl-current-step > span {\n  display: flex;\n  align-items: center;\n  gap: 7px;\n  flex-wrap: wrap;\n}\n.gl-map-id code {\n  color: var(--dim);\n}\n.gl-map li.current .gl-map-id code {\n  color: var(--ink);\n}\n.gl-map summary,\n.gl-graph-details summary,\n.gl-test summary {\n  cursor: pointer;\n  font-size: 12px;\n  color: var(--accent);\n  font-weight: 550;\n  padding: 4px 0;\n}\n.gl-root .gl-map li.current details p {\n  color: var(--ink);\n}\n.gl-map-links {\n  gap: 7px 12px;\n}\n.gl-transition {\n  padding: 5px 9px;\n  border: 1px solid var(--edge);\n  border-radius: 7px;\n  background: var(--paper);\n  min-width: 0;\n  max-width: 100%;\n}\n.gl-transition span {\n  color: var(--dim);\n}\n.gl-transition b {\n  font-weight: 550;\n  font-size: 12px;\n}\n.gl-transition code {\n  color: var(--accent);\n  font-weight: 600;\n}\n.gl-transition small {\n  display: block;\n  font-size: 11.5px;\n}\n.gl-transition.transfer {\n  background: var(--tint);\n  border-color: transparent;\n}\n.gl-transition.taken {\n  border-color: var(--accent);\n}\n.gl-graph-details {\n  border-radius: 8px;\n  border: 1px solid var(--edge);\n  overflow: hidden;\n  background: var(--paper);\n}\n.gl-graph-details > summary {\n  padding: 10px 14px;\n  overflow-wrap: anywhere;\n}\n.gl-test {\n  background: var(--tint);\n  border-radius: 9px;\n  padding: 14px;\n}\n.gl-test pre {\n  max-height: 300px;\n  overflow: auto;\n  white-space: pre-wrap;\n}\n@container (min-width:681px) {\n  .gl-projects td:has(.gl-metric) {\n    vertical-align: top;\n  }\n  .gl-projects .gl-metric .gl-text-btn {\n    white-space: nowrap;\n  }\n  .gl-card-table .gl-current-step {\n    min-width: 124px;\n  }\n  .gl-root .gl-card-table :is(td, th) {\n    padding-inline: 10px;\n  }\n}\n.gl-root .gl-card-table .gl-tag,\n.gl-root .gl-current-step .gl-tag {\n  white-space: normal;\n  overflow-wrap: anywhere;\n}\n.gl-root .gl-card-filters {\n  row-gap: 12px;\n}\n.gl-root .gl-current-step {\n  overflow-wrap: anywhere;\n}\n.gl-current-step > span {\n  font-weight: 550;\n  flex-wrap: nowrap;\n}\n.gl-current-step .gl-dot {\n  flex-shrink: 0;\n}\n@container (max-width:660px) {\n  .gl-map > li {\n    grid-template-columns: minmax(0, 1fr);\n    padding-right: 12px;\n  }\n  .gl-map-links {\n    gap: 6px;\n  }\n}\n@container (max-width:400px) {\n  .gl-map > li {\n    padding-left: 30px;\n  }\n  .gl-map > li::before {\n    left: 15px;\n  }\n  .gl-map > li::after {\n    left: 10px;\n  }\n  .gl-transition {\n    width: 100%;\n  }\n}\n\n.gl-root :is(.gl-test, .gl-map .transfer, .gl-map li.current) small {\n  color: var(--ink);\n}\n\n/* Pipelines. A step, its branches and the controls for a selected element\n   stay together in the same list item, including in a narrow Hermes pane. */\n.gl-designer {\n  display: flex;\n  flex-direction: column;\n  min-width: 0;\n  gap: 12px;\n  overflow-wrap: anywhere;\n}\n.gl-design-tabs,\n.gl-save-bar,\n.gl-pipe-head,\n.gl-step-actions,\n.gl-rename,\n.gl-design-labels > div:first-child {\n  display: flex;\n  align-items: center;\n  gap: 6px;\n  flex-wrap: wrap;\n}\n.gl-root .gl-design-tabs .gl-btn {\n  border-radius: 7px;\n  background: transparent;\n  box-shadow: none;\n  color: var(--dim);\n  border-color: transparent;\n  font-weight: 550;\n  min-height: 32px;\n  padding: 6px 12px;\n}\n.gl-root .gl-design-tabs .gl-btn:hover:not(:disabled) {\n  color: var(--accent);\n}\n.gl-root .gl-design-tabs .gl-btn[aria-pressed='true'] {\n  background: var(--paper);\n  color: var(--accent);\n  border-color: var(--edge);\n  box-shadow: 0 1px 3px #102c2410;\n}\n.gl-root .gl-design-tabs .gl-btn:focus-visible {\n  outline-offset: 0;\n}\n.gl-save-bar {\n  position: absolute;\n  bottom: 7px;\n  /* Hermes reserves the lower right for notifications. Keep the draft\n     controls together on the left, aligned with the main content. */\n  inset-inline: max(clamp(12px, 3.8cqw, 48px), (100% - 1324px) / 2);\n  width: fit-content;\n  max-width: calc(100% - clamp(24px, 7.6cqw, 96px));\n  margin: 0;\n  z-index: 2;\n  flex-wrap: nowrap;\n  padding: 9px 13px;\n  background: var(--paper);\n  border-radius: 10px;\n  border: 1px solid var(--edge);\n  box-shadow: 0 2px 6px #102c240c;\n}\n.gl-save-bar [role='status'] {\n  margin-right: 12px;\n  font-weight: 560;\n  color: var(--accent);\n}\n/* Reserve space for the actions outside the scrolling frame. Keyboard\n   focus and the first visible branch must stay clear of both bars. */\n.gl-frame:has(.gl-save-bar) {\n  margin-bottom: 68px;\n  padding-bottom: 16px;\n}\n.gl-frame:has(.gl-subtabs) .gl-head {\n  position: static;\n}\n.gl-design-section {\n  container-type: inline-size;\n  min-width: 0;\n  outline: none;\n}\n.gl-design-error {\n  margin: 3px 0 9px;\n  min-width: 0;\n}\n.gl-pipeline {\n  container-type: inline-size;\n  --node-width: 26%;\n  --wires: minmax(0, 0.76fr) 24px minmax(0, 1.12fr) 76px minmax(0, 1.14fr);\n}\n.gl-pipe-head {\n  padding: 16px 19px;\n  justify-content: space-between;\n  gap: 12px 20px;\n}\n.gl-pipe-title {\n  flex: 1 1 270px;\n  min-width: 0;\n}\n.gl-root .gl-pipe-title h3 .gl-btn {\n  font: inherit;\n  font-size: 17px;\n  text-align: left;\n  min-height: 28px;\n  color: var(--ink);\n  padding: 1px 4px;\n  margin-left: -5px;\n}\n.gl-root .gl-pipe-title h3 svg {\n  color: var(--accent);\n  vertical-align: -1px;\n  margin-left: 4px;\n}\n.gl-pipe-head > .gl-row {\n  min-width: 0;\n  gap: 7px;\n}\n.gl-pipe-head > .gl-row .gl-field {\n  display: flex;\n  flex-wrap: wrap;\n  align-items: center;\n  margin-right: 10px;\n}\n.gl-pipe-head > .gl-row select {\n  max-width: min(220px, 100%);\n  padding: 5px 9px;\n}\n.gl-rename {\n  align-items: end;\n  margin-bottom: 5px;\n}\n.gl-rename .gl-field {\n  flex: 1 1 175px;\n  max-width: 360px;\n}\n.gl-name-note {\n  padding: 0 19px 13px;\n}\n.gl-design-labels,\n.gl-map.gl-editable > li {\n  display: grid;\n  align-items: start;\n  grid-template-columns: minmax(0, var(--node-width)) minmax(0, 1fr);\n  gap: 11px 20px;\n  padding: 12px 18px 12px 42px;\n}\n.gl-design-labels {\n  align-items: center;\n  border-top: 1px solid var(--edge);\n  font-weight: 600;\n  color: var(--dim);\n  font-size: 12px;\n  background: var(--bg);\n  padding-block: 5px;\n}\n.gl-design-labels > div:first-child {\n  gap: 12px;\n}\n.gl-design-labels > div:nth-child(2),\n.gl-wire {\n  display: grid;\n  grid-template-columns: var(--wires);\n  gap: 0 5px;\n  align-items: center;\n}\n.gl-design-labels span:nth-child(2) {\n  grid-column: 3;\n}\n.gl-design-labels > div:nth-child(2) > span:last-child {\n  grid-column: 5;\n}\n.gl-map.gl-editable > li.gl-open {\n  box-shadow: inset 3px 0 var(--accent);\n}\n.gl-map.gl-editable > li.gl-invalid-node {\n  box-shadow: inset 3px 0 var(--danger);\n}\n.gl-root .gl-designer .gl-btn.ghost:not(.gl-pipe-title *, [role='tab']) {\n  padding: 2px 4px;\n  color: var(--accent);\n  font-weight: 550;\n}\n.gl-root .gl-designer .gl-btn.ghost[aria-expanded='true'] {\n  background: var(--tint);\n}\n.gl-root .gl-designer .gl-btn[aria-expanded='true'] span svg {\n  transform: rotate(90deg);\n}\n.gl-root .gl-designer .gl-step-trigger {\n  margin: -3px 0 0 -5px;\n  min-height: 28px;\n  text-align: left;\n}\n.gl-step-trigger > span,\n.gl-return .gl-btn > span,\n.gl-signal-definition .gl-btn > span {\n  display: flex;\n  align-items: center;\n  gap: 7px;\n  flex-wrap: wrap;\n  min-width: 0;\n}\n.gl-root .gl-step-trigger code {\n  color: var(--dim);\n}\n.gl-root .gl-step-trigger:is([aria-expanded='true'], :hover) code {\n  color: var(--ink);\n}\n.gl-root .gl-map-node > small {\n  display: block;\n  margin: 3px 0;\n}\n.gl-root .gl-step-actions {\n  gap: 3px 6px;\n  margin: 6px 0 0 -5px;\n}\n.gl-root .gl-step-actions .gl-btn.small,\n.gl-root .gl-designer .gl-wire-action .gl-btn,\n.gl-root .gl-designer .gl-insert {\n  min-height: 27px;\n  white-space: nowrap;\n  gap: 3px;\n}\n.gl-step-actions svg,\n.gl-insert svg {\n  width: 14px;\n  height: 14px;\n}\n.gl-wires {\n  display: grid;\n  min-width: 0;\n  grid-template-columns: minmax(0, 1fr);\n  gap: 5px;\n}\n.gl-wire > *,\n.gl-wire .gl-btn > span {\n  min-width: 0;\n}\n.gl-return .gl-btn {\n  text-align: left;\n  margin-left: -5px;\n}\n.gl-root .gl-return code,\n.gl-root .gl-signal-definition code {\n  color: var(--accent);\n  font-weight: 550;\n}\n.gl-root .gl-wire .gl-go select {\n  width: 100%;\n  cursor: pointer;\n  font-size: 12px;\n  font-weight: 550;\n  text-overflow: ellipsis;\n  padding: 5px 7px;\n  min-height: 31px;\n  box-shadow: none;\n}\n.gl-root .gl-wire .gl-go select:hover {\n  border-color: var(--accent);\n}\n.gl-root .gl-wire .gl-go span {\n  display: block;\n  font-size: 12px;\n  font-weight: 520;\n  padding-left: 8px;\n}\n.gl-wire.transfer select {\n  background: var(--tint);\n  color: var(--accent);\n}\n.gl-wire.missing select,\n.gl-wire select[aria-invalid='true'] {\n  border-color: var(--danger);\n  color: var(--danger);\n}\n.gl-root .gl-wire-action {\n  display: flex;\n  flex-wrap: wrap;\n  row-gap: 3px;\n  justify-content: flex-start;\n}\n.gl-path {\n  text-align: center;\n  color: var(--dim);\n  font-size: 16px;\n}\n.gl-editable > li > .gl-inline,\n.gl-editable > li > .gl-test,\n.gl-editable > li > .gl-design-error {\n  grid-column: 1/-1;\n  min-width: 0;\n}\n.gl-inline {\n  background: var(--bg);\n  padding: 15px;\n  border-radius: 9px;\n  min-width: 0;\n}\n.gl-designer .gl-defined {\n  flex: 1 1 100%;\n  min-width: 0;\n}\n.gl-defined .gl-form,\n.gl-step-fields .gl-form {\n  align-items: start;\n}\n.gl-root .gl-inline h4 {\n  margin: 0;\n}\n.gl-design-error:focus-visible {\n  outline: 2px solid var(--danger);\n  outline-offset: 2px;\n}\n.gl-root .gl-signal-definition > .gl-btn {\n  min-width: min(170px, 100%);\n  text-align: left;\n  justify-content: flex-start;\n}\n.gl-root .gl-signal-definition > .gl-defined {\n  padding: 14px;\n  background: var(--bg);\n  border-radius: 8px;\n}\n\n@container (max-width:1000px) {\n  .gl-pipeline {\n    --node-width: 29%;\n    --wires: minmax(0, 0.8fr) 16px minmax(0, 1.18fr) 66px;\n  }\n  .gl-design-labels > div:nth-child(2) > span:last-child {\n    display: none;\n  }\n  .gl-wire small {\n    grid-column: 3/-1;\n    padding: 2px 0 3px;\n  }\n  .gl-wire small:empty {\n    display: none;\n  }\n}\n@container (max-width:750px) {\n  .gl-map.gl-editable > li {\n    grid-template-columns: minmax(0, 1fr);\n    padding-right: 14px;\n  }\n  .gl-editable > li:is(.worker, .check, .decision) > .gl-step-fields,\n  .gl-editable > li:is(.worker, .check, .decision) > .gl-test {\n    grid-row: 2;\n  }\n  .gl-design-labels {\n    display: flex;\n    padding-left: 18px;\n  }\n  .gl-design-labels > div:nth-child(2) {\n    display: none;\n  }\n  .gl-map-node:has(.gl-step-actions) {\n    display: grid;\n    grid-template-columns: minmax(0, 1fr) auto;\n    gap: 4px 8px;\n    align-items: start;\n  }\n  .gl-map-node:has(.gl-step-actions) > small {\n    grid-column: 1/-1;\n    grid-row: 2;\n  }\n  .gl-root .gl-step-actions {\n    margin-top: -2px;\n  }\n  .gl-map-node .gl-step-trigger {\n    justify-self: start;\n  }\n  .gl-pipe-head {\n    padding: 14px;\n  }\n  .gl-designer .gl-save-bar {\n    padding: 7px;\n    gap: 5px;\n  }\n}\n@container (max-width:595px) {\n  .gl-save-bar .gl-btn[title] > span {\n    display: none;\n  }\n  .gl-save-bar [role='status'] {\n    font-size: 12px;\n    margin: 0;\n  }\n  .gl-map-node:has(.gl-step-actions) {\n    display: block;\n  }\n  .gl-map.gl-editable > li {\n    padding-left: 30px;\n  }\n  .gl-map.gl-editable > li::before {\n    left: 15px;\n  }\n  .gl-map.gl-editable > li::after {\n    left: 10px;\n  }\n  .gl-root .gl-designer .gl-btn.gl-step-trigger {\n    margin-top: -2px;\n  }\n  .gl-inline,\n  .gl-test {\n    padding: 10px;\n  }\n  .gl-root .gl-design-tabs {\n    gap: 4px;\n  }\n  .gl-root .gl-design-tabs .gl-btn {\n    font-size: 12px;\n    min-height: 32px;\n    padding: 4px 8px;\n  }\n  .gl-root .gl-design-tabs .gl-spacer {\n    display: none;\n  }\n}\n@container (max-width:475px) {\n  .gl-save-bar [role='status'] {\n    position: absolute;\n    width: 1px;\n    height: 1px;\n    overflow: hidden;\n    clip-path: inset(50%);\n  }\n  .gl-save-bar .gl-btn {\n    font-size: 12px;\n    padding: 5px 7px;\n  }\n  .gl-pipe-head > .gl-row .gl-field {\n    flex-basis: 100%;\n  }\n  .gl-pipe-head > .gl-row select {\n    flex: 1;\n    min-width: 65px;\n  }\n  .gl-pipeline {\n    --wires: 16px minmax(0, 1fr) auto;\n  }\n  .gl-return {\n    grid-column: 1/3;\n  }\n  .gl-wire .gl-wire-action {\n    grid-column: 3;\n    grid-row: 1;\n  }\n  .gl-wire .gl-path {\n    grid-row: 2;\n    grid-column: 1;\n  }\n  .gl-wire .gl-go {\n    grid-column: 2/-1;\n    grid-row: 2;\n  }\n  .gl-wire small {\n    grid-column: 2/-1;\n  }\n  .gl-wire {\n    padding-block: 5px;\n    gap: 3px 6px;\n  }\n  .gl-root .gl-wire .gl-go select {\n    min-height: 36px;\n  }\n  .gl-root .gl-designer .gl-insert {\n    min-height: 32px;\n  }\n  .gl-wire + .gl-wire {\n    border-top: 1px solid var(--edge);\n  }\n  .gl-root .gl-signal-definition > .gl-defined {\n    padding: 10px;\n  }\n}\n@container (max-width:335px) {\n  .gl-save-bar .gl-btn.primary svg {\n    display: none;\n  }\n  .gl-save-bar .gl-btn.small {\n    padding: 5px;\n  }\n}\n\n/* Worker definitions and their fixed counterparts share the same index.\n   Keep the selection and editor in the same document, including on mobile. */\n.gl-body:has(> .gl-tab-bar) {\n  padding-top: 0;\n  gap: 10px;\n}\n.gl-tab-bar {\n  display: flex;\n  align-items: center;\n  flex-wrap: wrap;\n  gap: 0 20px;\n  border-bottom: 1px solid var(--edge);\n}\n.gl-subtabs {\n  display: flex;\n  align-items: center;\n  gap: 0 16px;\n  flex-wrap: wrap;\n}\n.gl-root .gl-subtabs .gl-btn.ghost[role='tab'] {\n  border-radius: 0;\n  padding: 6px 4px;\n  min-height: 40px;\n  border-bottom: 2px solid transparent;\n  margin-bottom: -1px;\n  color: var(--dim);\n  font-size: 13px;\n}\n.gl-root .gl-subtabs .gl-btn.ghost[role='tab']:hover {\n  color: var(--accent);\n  border-color: transparent;\n}\n.gl-root .gl-subtabs .gl-btn.ghost[role='tab'][aria-selected='true'] {\n  color: var(--accent);\n  border-bottom-color: currentColor;\n}\n.gl-library {\n  display: grid;\n  grid-template-columns: minmax(205px, 26%) minmax(0, 1fr);\n  align-items: start;\n  gap: 16px;\n}\n.gl-index {\n  padding: 12px;\n  position: sticky;\n  top: 4px;\n  max-height: calc(100cqh - 108px);\n  display: flex;\n  flex-direction: column;\n}\n.gl-index-list {\n  overflow: auto;\n  padding: 4px;\n  margin-inline: -4px;\n  scrollbar-width: thin;\n}\n.gl-index-list > div {\n  display: grid;\n  gap: 2px;\n  grid-template-columns: minmax(0, 1fr);\n}\n.gl-root .gl-index h3 {\n  color: var(--dim);\n  font-size: 12px;\n  margin: 12px 6px 3px;\n  font-weight: 600;\n}\n.gl-root .gl-designer .gl-index .gl-btn.ghost[aria-pressed] {\n  text-align: left;\n  justify-content: flex-start;\n  box-shadow: none;\n  min-height: 34px;\n  padding: 6px;\n  color: var(--ink);\n  line-height: 1.4;\n}\n.gl-root .gl-index .gl-btn b {\n  font-weight: 550;\n}\n.gl-index .gl-btn > span {\n  display: flex;\n  flex-wrap: wrap;\n  align-items: baseline;\n  justify-content: space-between;\n  gap: 0 6px;\n  width: 100%;\n}\n.gl-root .gl-designer .gl-index .gl-btn.ghost[aria-pressed='true'] {\n  background: var(--tint);\n  color: var(--accent);\n}\n.gl-root .gl-index :is([aria-pressed='true'], .gl-btn:hover, .gl-btn:focus-visible) small {\n  color: var(--ink);\n}\n.gl-root .gl-index-list p {\n  padding: 8px;\n}\n.gl-definition {\n  scroll-margin-top: 12px;\n}\n.gl-definition > .gl-form,\n.gl-definition .gl-form {\n  align-items: start;\n}\n.gl-root .gl-definition h4 {\n  font-size: 15px;\n}\n.gl-root .gl-definition .gl-pad {\n  gap: 16px;\n}\n.gl-uses {\n  display: flex;\n  align-items: center;\n  gap: 6px;\n  flex-wrap: wrap;\n}\n.gl-uses b {\n  margin-right: 4px;\n}\n.gl-uses button {\n  overflow-wrap: anywhere;\n}\n.gl-definition :is(pre, textarea),\n.gl-designer .gl-test pre {\n  white-space: pre-wrap;\n  overflow-wrap: anywhere;\n  word-break: break-word;\n}\n.gl-root .gl-definition textarea {\n  font: inherit;\n  line-height: 1.52;\n  min-height: 64px;\n  resize: vertical;\n}\n.gl-step-spec {\n  display: grid;\n  grid-template-columns: minmax(0, 27%) minmax(0, 1fr);\n  align-items: baseline;\n  gap: 10px 14px;\n}\n.gl-step-spec dt {\n  font-weight: 600;\n}\n.gl-root .gl-step-spec dd {\n  color: var(--dim);\n}\n.gl-choices {\n  border-top: 1px solid var(--edge);\n  padding-top: 16px;\n}\n.gl-choice,\n.gl-preview {\n  padding: 12px 14px;\n  border: 1px solid var(--edge);\n  border-radius: 8px;\n  background: var(--bg);\n}\n.gl-choice .gl-row > .gl-field {\n  flex: 1 1 165px;\n}\n.gl-choice .gl-row:has(.gl-field) {\n  align-items: end;\n}\n.gl-choice .gl-row .gl-btn.dangerText {\n  min-height: 36px;\n}\n.gl-root .gl-preview pre {\n  max-height: 400px;\n  overflow: auto;\n  line-height: 1.6;\n}\n.gl-step-fields .gl-stack .gl-form {\n  grid-template-columns: minmax(0, 1fr);\n}\n.gl-inserting {\n  border: 1px solid var(--edge);\n}\n.gl-map-copy {\n  white-space: pre-wrap;\n}\n@container (max-width:750px) {\n  .gl-library {\n    grid-template-columns: minmax(0, 1fr);\n    gap: 10px;\n  }\n  .gl-index {\n    position: static;\n    max-height: none;\n  }\n  .gl-index-list {\n    max-height: 180px;\n  }\n  .gl-index-list > div {\n    grid-template-columns: repeat(auto-fit, minmax(min(150px, 100%), 1fr));\n  }\n  .gl-index-list h3 {\n    grid-column: 1/-1;\n  }\n  .gl-step-spec {\n    grid-template-columns: minmax(0, 1fr);\n    gap: 4px;\n  }\n  .gl-step-spec dt {\n    margin-top: 8px;\n  }\n  .gl-definition .gl-panel-title,\n  .gl-definition .gl-pad,\n  .gl-choice {\n    padding: 12px;\n  }\n  .gl-index .gl-field {\n    gap: 3px;\n  }\n}\n\n.gl-root .gl-subtabs .gl-btn.ghost[role='tab']:focus-visible {\n  outline-offset: 0;\n}\n.gl-run-feed .gl-history-table {\n  min-width: 720px;\n}\n.gl-history-table td {\n  vertical-align: top;\n  max-width: 320px;\n  overflow-wrap: anywhere;\n}\n.gl-history-table th:first-child,\n.gl-history-table td:first-child {\n  width: 106px;\n}\n.gl-history-table td:nth-child(3) {\n  width: 33%;\n}\n.gl-history-table td:nth-child(4),\n.gl-history-table td:last-child {\n  white-space: nowrap;\n}\n.gl-history-table td small {\n  display: block;\n  margin-top: 3px;\n}\n.gl-root :is(.gl-run-prompt, .gl-diff, .gl-conflict-sides pre) {\n  white-space: pre-wrap;\n  max-height: 390px;\n  overflow: auto;\n  border: 1px solid var(--edge);\n  padding: 12px;\n  border-radius: 7px;\n  color: var(--ink);\n  background: var(--paper);\n  user-select: text;\n}\n.gl-root .gl-diff span {\n  display: block;\n  min-height: 1em;\n}\n.gl-diff .gl-minus {\n  color: var(--danger);\n  background: color-mix(in srgb, var(--danger) 6%, var(--paper));\n}\n.gl-diff .gl-plus {\n  color: var(--accent);\n  background: var(--tint);\n}\n.gl-diff .gl-context {\n  color: var(--dim);\n  font-weight: 550;\n  margin-top: 0.4em;\n}\n.gl-conflict-sides {\n  display: grid;\n  grid-template-columns: 1fr 1fr;\n  gap: 10px;\n}\n.gl-conflict-sides > div {\n  min-width: 0;\n  display: grid;\n  gap: 6px;\n  justify-items: start;\n  grid-template-rows: auto 1fr auto;\n}\n.gl-root .gl-conflict-sides pre {\n  width: 100%;\n  max-height: 240px;\n}\n.gl-root textarea.gl-config-text {\n  font:\n    13px/1.5 ui-monospace,\n    Consolas,\n    monospace;\n  tab-size: 2;\n}\n.gl-yaml-code {\n  height: clamp(300px, 54vh, 850px);\n  display: flex;\n  background: var(--paper);\n  border: 1px solid var(--edge);\n  border-radius: 8px;\n  min-height: 210px;\n  resize: vertical;\n  overflow: hidden;\n}\n.gl-root .gl-yaml-code :is(pre, textarea) {\n  border-radius: 0;\n  box-shadow: none;\n  padding: 12px;\n  margin: 0;\n  height: 100%;\n  min-height: 0;\n  font:\n    13px/21px ui-monospace,\n    SFMono-Regular,\n    Consolas,\n    monospace;\n  white-space: pre;\n  user-select: text;\n  overflow-wrap: normal;\n}\n.gl-root .gl-yaml-code pre {\n  overflow: hidden;\n  user-select: none;\n  flex: 0 0 auto;\n  min-width: 4em;\n  text-align: right;\n  padding-bottom: 40px;\n  border-right: 1px solid var(--edge);\n  background: var(--bg);\n  color: var(--dim);\n}\n.gl-root .gl-yaml-code textarea {\n  resize: none;\n  overflow: auto;\n  flex: 1;\n  border: 0;\n  tab-size: 2;\n  outline-offset: -2px;\n}\n.gl-root .gl-yaml-code:focus-within {\n  outline: 2px solid var(--accent);\n}\n.gl-root .gl-yaml-code textarea:focus {\n  outline: none;\n}\n@container (max-width:880px) {\n  .gl-save-bar small {\n    display: none;\n  }\n}\n@container (max-width:830px) {\n  .gl-root .gl-time-window {\n    gap: 4px 6px;\n  }\n  .gl-time-window > small {\n    flex: 1 1 175px;\n    text-wrap: balance;\n  }\n  .gl-time-window .gl-check,\n  .gl-time-window .gl-toolbar-links {\n    gap: 6px;\n    font-size: 12px;\n  }\n  .gl-tab-bar {\n    column-gap: 12px;\n  }\n  .gl-subtabs {\n    column-gap: 12px;\n  }\n  .gl-root .gl-subtabs .gl-btn.ghost[role='tab'] {\n    font-size: 12px;\n    padding-inline: 1px;\n    min-height: 35px;\n  }\n}\n@container (max-width:680px) {\n  .gl-conflict-sides {\n    grid-template-columns: minmax(0, 1fr);\n  }\n}\n@container (max-width:440px) {\n  .gl-root .gl-nav button {\n    font-size: 11px;\n    gap: 2px;\n  }\n  .gl-root .gl-nav {\n    gap: 3px;\n  }\n  .gl-time-window > small {\n    order: 1;\n  }\n  .gl-subtabs {\n    gap: 0 10px;\n  }\n  .gl-root .gl-yaml-code :is(pre, textarea) {\n    padding-inline: 6px;\n    font-size: 12px;\n  }\n}\n\n.gl-root .gl-yaml-tools select {\n  max-width: 100%;\n}\n.gl-root .gl-yaml-code textarea[wrap='soft'] {\n  white-space: pre-wrap;\n  overflow-wrap: anywhere;\n}\n.gl-root .gl-yaml-code pre[hidden] {\n  display: none;\n}\n\n/* Place the result and action next to each other on a narrow WebApp. */\n@container (max-width: 790px) {\n  .gl-run-feed .gl-history-table {\n    display: block;\n    min-width: 0;\n  }\n  .gl-history-table thead {\n    position: absolute;\n    width: 1px;\n    height: 1px;\n    clip-path: inset(50%);\n    overflow: hidden;\n  }\n  .gl-history-table tbody {\n    display: block;\n  }\n  .gl-history-table tr {\n    display: grid;\n    grid-template-columns: minmax(0, 1fr) max-content;\n    gap: 7px 10px;\n    align-items: start;\n    padding: 14px;\n    border-bottom: 1px solid var(--edge);\n  }\n  .gl-history-table tr:last-child {\n    border-bottom: 0;\n  }\n  .gl-root .gl-history-table tr td {\n    min-width: 0;\n    width: auto;\n    max-width: none;\n    padding: 0;\n    border: 0;\n  }\n  .gl-history-table td:first-child {\n    grid-area: 1/1;\n  }\n  .gl-history-table td:first-child small {\n    display: inline;\n    margin-inline-start: 6px;\n  }\n  .gl-history-table td:nth-child(2) {\n    grid-area: 2/1/3/3;\n    display: flex;\n    align-items: center;\n    flex-wrap: wrap;\n    gap: 4px 8px;\n  }\n  .gl-history-table td:nth-child(2) .gl-worker {\n    min-width: 0;\n    max-width: 100%;\n  }\n  .gl-history-table td:nth-child(3) {\n    grid-area: 3/1/4/3;\n  }\n  .gl-history-table td:nth-child(4) {\n    grid-area: 1/2;\n    text-align: end;\n  }\n  .gl-history-table td:nth-child(5) {\n    grid-area: 4/1;\n  }\n  .gl-history-table td:last-child {\n    grid-area: 4/2;\n    text-align: end;\n  }\n  .gl-history-table td .gl-text-btn {\n    display: inline;\n    overflow-wrap: anywhere;\n  }\n}\n/* Forum shares the WebApp's navigation, panels, form controls and status colors. */\n.gl-forum,\n.gl-forum-form,\n.gl-forum-info {\n  display: flex;\n  flex-direction: column;\n  min-width: 0;\n  gap: 10px;\n  overflow-wrap: anywhere;\n}\n.gl-forum .gl-heading > div:first-child {\n  flex: 1 1 420px;\n}\n.gl-forum-scope {\n  display: grid;\n  gap: 12px;\n  grid-template-columns: repeat(auto-fit, minmax(min(320px, 100%), 1fr));\n}\n.gl-forum-scope select {\n  max-width: 100%;\n  text-overflow: ellipsis;\n}\n.gl-topic-row {\n  display: grid;\n  grid-template-columns: minmax(0, 1fr) auto;\n  align-items: center;\n  gap: 4px 16px;\n  padding: 9px 14px;\n  overflow-wrap: anywhere;\n}\n.gl-topic-row:not(.compact) {\n  grid-template-columns: minmax(0, 1fr) 64px minmax(170px, 22%);\n}\n.gl-topic-head {\n  color: var(--dim);\n  background: var(--bg);\n  font-size: 13px;\n  font-weight: 600;\n}\n.gl-topic-head > :nth-child(2),\n.gl-topic-count {\n  text-align: center;\n}\n.gl-topic-head > :last-child {\n  text-align: right;\n}\n.gl-topic-count {\n  font-variant-numeric: tabular-nums;\n}\n.gl-topic-row + .gl-topic-row,\n.gl-panel-title + .gl-topic-row,\n.gl-forum-post {\n  border-top: 1px solid var(--edge);\n}\n.gl-root .gl-topic-row .gl-stack {\n  gap: 2px;\n}\n.gl-root button.gl-topic-title {\n  color: var(--accent);\n  font-weight: 625;\n  font-size: 14px;\n  text-align: left;\n  line-height: 1.45;\n  overflow-wrap: anywhere;\n}\n.gl-root button.gl-topic-title:hover {\n  text-decoration: underline;\n}\n.gl-root .gl-tag.teal {\n  color: var(--accent);\n  background: var(--tint);\n}\n.gl-topic-when {\n  display: grid;\n  justify-items: end;\n  gap: 2px;\n}\n.gl-forum-delivery > span {\n  display: inline-flex;\n  align-items: center;\n  flex-wrap: wrap;\n  gap: 6px;\n}\n.gl-topic-meta,\n.gl-topic-when,\n.gl-forum-post time,\n.gl-forum-delivery {\n  font-size: 12px;\n  color: var(--dim);\n}\n.gl-topic-meta span + span {\n  padding-left: 10px;\n  border-left: 1px solid var(--edge);\n}\n.gl-mentions {\n  margin-top: 4px;\n  border: 1px solid var(--edge);\n  border-radius: 7px;\n  overflow: hidden;\n}\n.gl-mentions [role='option'] {\n  display: flex;\n  flex-wrap: wrap;\n  align-items: baseline;\n  padding: 6px 10px;\n  gap: 2px 12px;\n  cursor: pointer;\n}\n.gl-mentions [aria-selected='true'] {\n  background: var(--tint);\n  box-shadow: inset 3px 0 var(--accent);\n}\n.gl-mentions [role='option']:hover {\n  text-decoration: underline;\n}\n.gl-root .gl-mentions [aria-selected='true'] small,\n.gl-root .gl-forum-hint,\n.gl-root .gl-forum-hint p {\n  color: var(--ink);\n}\n.gl-forum-form,\n.gl-forum-info {\n  padding: 10px 14px;\n}\n.gl-forum-info {\n  flex-direction: row;\n  align-items: center;\n  justify-content: space-between;\n  flex-wrap: wrap;\n}\n.gl-forum-hint {\n  padding: 10px 13px;\n  border-radius: 6px;\n  background: var(--tint);\n}\n.gl-root .gl-forum-posts {\n  padding: 0;\n  list-style: none;\n}\n.gl-forum-post {\n  padding: 10px 14px;\n  display: flex;\n  flex-direction: column;\n  gap: 5px;\n  scroll-margin-top: 12px;\n}\n.gl-forum-post time {\n  margin-left: auto;\n}\n.gl-post-header {\n  position: relative;\n}\n.gl-read-times {\n  position: absolute;\n  top: 100%;\n  left: 0;\n  z-index: 2;\n  max-width: 100%;\n  padding: 6px 10px;\n  border: 1px solid var(--edge);\n  border-radius: 6px;\n  background: var(--paper);\n  color: var(--ink);\n  box-shadow: 0 3px 12px #0002;\n  font-size: 12px;\n}\n.gl-read-times > span {\n  display: block;\n}\n.gl-post-body {\n  white-space: pre-wrap;\n  line-height: 1.5;\n  font-size: 14px;\n  max-width: 95ch;\n}\n.gl-post-body .gl-link {\n  display: inline;\n  overflow-wrap: anywhere;\n}\n.gl-forum-delivery > span {\n  padding-right: 6px;\n}\n.gl-forum-delivery .gl-btn {\n  margin-left: 3px;\n}\n@container (min-width:731px) {\n  .gl-topic-count span {\n    position: absolute;\n    clip-path: inset(50%);\n  }\n}\n@container (max-width:730px) {\n  .gl-topic-head {\n    display: none;\n  }\n  .gl-topic-row {\n    grid-template-columns: minmax(0, 1fr);\n  }\n  .gl-topic-row:not(.compact) {\n    grid-template-columns: auto minmax(0, 1fr);\n  }\n  .gl-topic-row .gl-stack {\n    grid-column: 1/-1;\n  }\n  .gl-topic-count {\n    font-size: 12px;\n    color: var(--dim);\n  }\n  .gl-topic-when {\n    display: flex;\n    align-items: center;\n    gap: 12px;\n    flex-wrap: wrap;\n  }\n  .gl-topic-row,\n  .gl-forum-post {\n    padding: 9px 12px;\n  }\n}\n@container (max-width:535px) {\n  .gl-forum-post time {\n    margin-left: 0;\n  }\n  .gl-topic-meta span + span {\n    padding: 0;\n    border: none;\n  }\n}\n\n.gl-root .gl-btn.gl-list-custom,\n.gl-root .gl-list-shortcuts .gl-btn[aria-pressed='true'] {\n  background: var(--tint);\n  border-color: var(--accent);\n  color: var(--accent);\n}\n.gl-root .gl-btn.gl-list-custom::before {\n  content: '';\n  width: 7px;\n  height: 7px;\n  border-radius: 50%;\n  background: currentColor;\n}\n/* Keep pagination mounted so new controls inherit inert while Filter is open. */\n.gl-root .gl-list-pages:empty {\n  display: none;\n}\n.gl-list-options {\n  display: grid;\n  gap: 4px 12px;\n  grid-template-columns: repeat(auto-fit, minmax(min(204px, 100%), 1fr));\n}\n\n@container (max-width:420px) {\n  .gl-heading .gl-list-count {\n    flex-basis: 100%;\n  }\n  .gl-heading .gl-row:has(> .gl-list-count) > .gl-btn {\n    padding-inline: 7px;\n  }\n}\n\n.gl-queue-list {\n  padding: 0;\n  list-style: none;\n}\n.gl-queue-item {\n  display: grid;\n  grid-template-columns: 2ch minmax(0, 1.6fr) minmax(118px, .7fr) minmax(0, 1.15fr) 9ch;\n  align-items: center;\n  gap: 16px;\n  padding: 13px 19px;\n  border-top: 1px solid var(--edge);\n  overflow-wrap: anywhere;\n}\n.gl-queue-head {\n  padding-block: 7px;\n  background: var(--bg);\n  color: var(--dim);\n  font-weight: 550;\n  font-size: 12px;\n}\n.gl-queue-item .gl-text-btn {\n  text-align: left;\n}\n.gl-queue-item .gl-row {\n  margin-top: 3px;\n  gap: 6px;\n}\n.gl-queue-item b {\n  color: var(--accent);\n}\n.gl-queue-item .gl-btn {\n  margin-top: 5px;\n}\n.gl-queue-position {\n  color: var(--dim);\n  font-weight: 600;\n}\n.gl-queue-event {\n  border-top: 1px solid var(--edge);\n}\n.gl-other-targets,\n.gl-queue-event small {\n  display: block;\n  margin-top: 3px;\n}\n.gl-queue-event summary {\n  cursor: pointer;\n  font-weight: 600;\n}\n@container (max-width: 720px) {\n  .gl-queue-item {\n    grid-template-columns: 2ch minmax(0, 1fr) auto;\n    align-items: start;\n    gap: 8px;\n    padding: 13px;\n  }\n  .gl-queue-head {\n    display: none;\n  }\n  .gl-queue-item > :nth-child(4) {\n    grid-column: 2;\n  }\n  .gl-queue-item time {\n    font-size: 12px;\n    color: var(--dim);\n    text-align: right;\n  }\n}\n@container (max-width: 460px) {\n  .gl-queue-item > :nth-child(2) {\n    grid-column: 2 / -1;\n  }\n  .gl-queue-item > :nth-child(3) {\n    grid-column: 2;\n  }\n  .gl-queue-item > :nth-child(4) {\n    grid-column: 2 / -1;\n  }\n  .gl-queue-item time {\n    grid-row: 2;\n    grid-column: 3;\n  }\n}\n\n.gl-delivery-checks {\n  margin-block: 0.6rem;\n  overflow-wrap: anywhere;\n}\n.gl-delivery-checks ul {\n  margin: 0.25rem 0 0;\n  padding-inline-start: 1.25rem;\n}\n.gl-root .gl-delivery-checks .gl-link {\n  min-height: 26px;\n  max-width: 100%;\n}\n.gl-card-pulls {\n  border: 1px solid var(--edge);\n  background: var(--tint);\n  border-radius: 10px;\n  padding: 12px 16px;\n}\n.gl-card-pulls > .gl-link {\n  display: flex;\n}\n.gl-root .gl-card-pulls .gl-field small {\n  color: var(--ink);\n}\n\n.gl-instruction-preview {\n  min-width: 0;\n}\n.gl-instruction-fields {\n  display: grid;\n  grid-template-columns: repeat(auto-fit, minmax(min(100%, 210px), 1fr));\n  gap: 12px;\n}\n.gl-root .gl-instruction-preview pre {\n  padding: 10px;\n  max-width: 100%;\n  white-space: pre-wrap;\n  overflow-wrap: anywhere;\n}\n.gl-instruction-details > summary {\n  cursor: pointer;\n}\n.gl-instruction-sources {\n  display: grid;\n  gap: 8px;\n  overflow-wrap: anywhere;\n}\n.gl-instruction-sources .gl-row {\n  flex-wrap: wrap;\n  margin-top: 6px;\n}\n";

// main.jsx
var pages2 = { Projects, Cards, "Merge Queues": MergeQueues, Stats, Forum, Settings };
var boardPages = ["Cards", "Merge Queues", "Stats"];
var projectPages = {
  Overview: { label: "Overview", component: Overview },
  Workflow: { label: "Workflow", component: Workflow },
  Project: { label: "Settings", component: ProjectPage }
};
var projectTabs = Object.fromEntries(Object.entries(projectPages).map(([id2, page]) => [page.label, id2]));
function ProjectView({ page, visit, projectId }) {
  const { state, go } = useApp();
  const { label: label2, component: Page } = projectPages[page];
  return /* @__PURE__ */ React24.createElement(
    Tabs,
    {
      label: "Project pages",
      context: /* @__PURE__ */ React24.createElement("div", { className: "gl-row gl-breadcrumb" }, /* @__PURE__ */ React24.createElement(Button, { tone: "ghost", icon: "left", onClick: () => go("Projects") }, "All projects"), /* @__PURE__ */ React24.createElement("strong", null, projectName(state, projectId))),
      focusOnMount: true,
      items: Object.keys(projectTabs),
      selected: label2,
      choose: (next) => go(projectTabs[next])
    },
    /* @__PURE__ */ React24.createElement(Page, { key: visit })
  );
}
function recoveryFor(overview) {
  if (!overview?.build || !overview.installed_build) return "incomplete";
  if (overview.build !== overview.installed_build) return "restart";
  return overview.build !== GALERE_BUILD ? "reload" : "";
}
async function staleDashboard(ctx, reply, timeoutMs) {
  let dashboard = reply?.value;
  if (reply?.ok === false && !reply.recovery) {
    try {
      dashboard = await ctx.rest("/status", { method: "GET", timeoutMs });
    } catch {
      return;
    }
    const valid = (id2) => typeof id2 === "string" && /^[0-9a-f]{16}$/.test(id2);
    if (dashboard?.ok === false || !valid(dashboard?.build) || !valid(dashboard.installed_build)) return;
  } else if (!reply?.ok) return;
  if (recoveryFor(dashboard) === "restart") return dashboard;
}
async function ownerRequest(route, body, timeoutMs) {
  if (route === "github-key" || [
    "check_update",
    "update_plugin",
    "assign_app",
    "remove_app",
    "github_apps",
    "repair_access",
    "repair_apply",
    "repair_publish"
  ].includes(body.action))
    return { ok: false, error: "Switch to the default Hermes profile to do this." };
  const connection = host2.state.focusedSessionOwner.get()?.connectionId || host2.state.connectionId.get();
  const routes = connection ? await host2.profileRoutes(connection) : [];
  const owner = routes.find((r) => r.connectionId === connection && r.targetProfile === "default");
  if (!owner) return { ok: false, error: "Open Gal\xE8re in the default Hermes profile on this connection." };
  return host2.requestProfile(owner, "plugin.galere.webapp", { route, body }, timeoutMs);
}
var sheets = {
  wizard: Wizard,
  chooseProject: ChooseProject,
  appSetup: AppSetup,
  activation: Activation,
  card: CardSheet,
  restart: RestartCard,
  quietHost: QuietHost,
  edit: CardEditor,
  priority: PriorityEditor,
  session: Session
};
function textSelectionPreference(storage) {
  const key = "allowTextSelection";
  let enabled = storage.get(key, false) === true;
  const listeners = /* @__PURE__ */ new Set();
  return {
    get: () => enabled,
    set(value) {
      storage.set(key, value);
      enabled = value;
      for (const update of listeners) update();
    },
    subscribe(update) {
      listeners.add(update);
      return () => listeners.delete(update);
    }
  };
}
function App({ ctx, selection }) {
  const selectable = useSyncExternalStore2(selection.subscribe, selection.get);
  const pointer = useRef14();
  const [state, setState] = useState21();
  const [project, setProject] = useState21("");
  const [page, setPage] = useState21("Projects");
  const installation = page === "Projects" || boardPages.includes(page);
  const [{ destination, visit }, jump2] = useState21({ destination: "", visit: 0 });
  const [stack, setStack] = useState21([]);
  const sheetOwner = installation && stack[0]?.owner;
  const overviewProject = sheetOwner || project;
  const projectSelector = useRef14();
  const [pending, busy] = useState21(false);
  const [revision, reload] = useState21(0);
  const [notice, announce] = useState21();
  const [operation, showOperation] = useState21();
  const [log, showLogs] = useState21("");
  const [unreachable, warn] = useState21("");
  const [recovery, setRecovery] = useState21("");
  const blocked = useRef14(false);
  const update = useCallback2((reason) => {
    blocked.current = !!reason;
    setRecovery(reason);
  }, []);
  const [confirmation, confirm] = useState21();
  const drafts = useRef14(/* @__PURE__ */ new Set());
  const pipelineSelection = useRef14(/* @__PURE__ */ new Map());
  const [cardQuery, setCardQuery] = useState21("");
  const runFilters = useRef14(/* @__PURE__ */ new Map());
  const writing = useRef14(false);
  const seq = useRef14(0);
  const frame = useRef14();
  const root = useRef14();
  const focusInvalid = useInvalidFocus(root, pending);
  const direct = useRef14(false);
  const transport = useCallback2(
    async (route, payload) => {
      const body = { ...payload, build: GALERE_BUILD };
      const timeoutMs = { profile: 21e4, update_plugin: 24e4 }[payload.action] || 12e4;
      if (host2.state.profile.get() !== "default") return ownerRequest(route, body, timeoutMs);
      const gateway = () => host2.request("plugin.galere.webapp", { route, body }, timeoutMs);
      if (direct.current) return gateway();
      const reply = await ctx.rest("/" + route, { method: "POST", body, timeoutMs });
      if (route !== "view" || body.action !== "overview") return reply;
      const dashboard = await staleDashboard(ctx, reply, timeoutMs);
      if (!dashboard) return reply;
      const installed = dashboard.installed_build;
      try {
        const live2 = await gateway();
        if (live2?.ok && live2.value?.build === installed && live2.value.installed_build === installed) {
          direct.current = installed === GALERE_BUILD;
          return live2;
        }
      } catch {
      }
      return {
        ok: false,
        error: "The Gal\xE8re HTTP API differs from the installed build.",
        recovery: { httpBuild: dashboard.build, installedBuild: installed }
      };
    },
    [ctx]
  );
  const send = useCallback2(
    async (route, payload, trace) => {
      if (route === "view" || payload.action === "forum.seen") return transport(route, payload);
      trace ||= traceId();
      const action = route === "github-key" ? route : payload.action;
      const role = action === "profile" ? payload.data?.role : "";
      const item = {
        action,
        role,
        trace,
        name: operationName(action, role),
        state: "running",
        start: Date.now() / 1e3
      };
      showOperation(item);
      let reply;
      try {
        reply = await transport(route, route === "action" ? { ...payload, trace } : payload);
        return reply;
      } finally {
        const state2 = !reply ? "unconfirmed" : !reply.ok ? "failed" : reply.saved === false ? "attention" : "done";
        showOperation((old) => old === item ? { ...item, state: state2, finish: Date.now() / 1e3 } : old);
      }
    },
    [transport]
  );
  const call = useCallback2(
    async (route, action, data, trace) => {
      if (route === "action" && blocked.current)
        throw new Error("Finish the Gal\xE8re update before continuing.");
      const log2 = route === "action" ? { action, trace: trace || traceId() } : void 0;
      let res;
      try {
        res = await send(route, { action, data }, log2?.trace);
      } catch {
        throw Object.assign(
          new Error("No response from Gal\xE8re. Check the Hermes connection and refresh before retrying."),
          { log: log2 }
        );
      }
      if (res?.recovery && action !== "overview") update(res.recovery);
      if (!res?.ok)
        throw Object.assign(new Error(res?.error || "Hermes could not reach Gal\xE8re. Refresh and retry."), {
          recovery: res?.recovery,
          fields: res?.fields,
          checks: res?.checks,
          log: log2
        });
      return res.value;
    },
    [send, update]
  );
  const setup = usePrerequisites(call);
  const read = (action, data = {}) => call("view", action, data);
  const write = (action, data = {}, trace) => call("action", action, data, trace);
  const fail = (e, retry) => announce({ error: true, text: e.message || String(e), retry, log: e.log });
  const retryRead = () => {
    announce();
    if (!blocked.current && root.current?.querySelector('.gl-checklist table[aria-label="Prerequisites"]'))
      setup.retry();
    reload((n) => n + 1);
  };
  const clearSuccess = () => {
    if (notice && !notice.error) announce();
  };
  const refresh = async () => {
    const n = ++seq.current;
    const slow = setTimeout(() => {
      if (n === seq.current && !blocked.current)
        warn("Waiting for updated data from Hermes. Check your connection if this continues.");
    }, 5e3);
    try {
      const data = await read("overview", { project: overviewProject, compact: true, installation });
      if (seq.current === n) {
        warn("");
        const reason = recoveryFor(data);
        const wasBlocked = blocked.current;
        update(reason);
        if (reason) return;
        if (wasBlocked) announce();
        if (data.workflows)
          for (const card of data.cards) {
            const position = card.snapshot;
            if (position?.prepared) card.snapshot = { ...data.workflows[position.revision], ...position };
          }
        if (data.boards) {
          if (data.project) data.boards[data.project.id].cards = data.cards;
          setProject((id2) => id2 && !data.boards[id2] ? "" : id2);
          data.allCards = Object.values(data.boards).flatMap((board) => board.cards);
        }
        setState(data);
      }
    } catch (e) {
      if (n === seq.current) {
        if (e.recovery || blocked.current) {
          update(e.recovery || { overviewError: e.message });
          warn("");
        } else warn(e.message);
      }
    } finally {
      clearTimeout(slow);
    }
  };
  useEffect16(() => {
    let active = true;
    let timer;
    let polling = false;
    const poll = async () => {
      if (!active || polling) return;
      clearTimeout(timer);
      polling = true;
      await refresh();
      polling = false;
      if (active) timer = setTimeout(poll, 5e3);
    };
    const resume = () => {
      if (document.visibilityState === "visible") poll();
    };
    document.addEventListener("visibilitychange", resume);
    poll();
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", resume);
      ++seq.current;
      clearTimeout(timer);
    };
  }, [overviewProject, revision, installation]);
  useEffect16(() => {
    if (!notice || notice.error) return;
    const t = setTimeout(() => announce(), 5e3);
    return () => clearTimeout(t);
  }, [notice]);
  const ask = (name, note, work, tone = "danger") => confirm({ name, note, work, tone });
  const guard2 = (work) => {
    if (writing.current || blocked.current) return;
    if (drafts.current.size)
      ask("Discard changes", "You\u2019ll lose your unsaved changes. Cancel to continue editing.", work);
    else work();
  };
  const go = (next, target = "", projectId) => {
    if (page === next && !target && !projectId) return;
    guard2(() => {
      announce();
      if (next === "Projects") setProject("");
      else if (projectPages[next]) setProject(projectId || sheetOwner || project || state.project.id);
      else if (boardPages.includes(next) && target.project !== void 0)
        setProject(target.project);
      if (next === "Stats" && target.tab) {
        const scope = target.project ?? project;
        const saved = runFilters.current.get(scope);
        runFilters.current.set(scope, target.tab === "Event journal" ? { ...saved, eventFilter: "", eventLimit: 80 } : { ...saved, filters: { job: target.job || "" }, pages: [] });
      }
      setPage(next);
      jump2({ destination: target, visit: visit + 1 });
      setStack([]);
    });
  };
  const select = (id2) => {
    announce();
    setProject(id2);
    setPage(id2 ? "Overview" : "Projects");
    jump2({ destination: "", visit: visit + 1 });
    setStack([]);
  };
  const open = (kind, data = {}) => {
    const show = () => {
      announce();
      if (kind === "wizard" && drafts.current.size) {
        setProject("");
        setPage("Projects");
        jump2({ destination: "", visit: visit + 1 });
      }
      const owner = data.project || data.row?.project || data.card && state.allCards?.find((row) => row.id === data.card)?.project;
      const removed = kind === "session" && page !== "Merge Queues" && !state.boards?.[owner];
      setStack((s) => [...s, { kind, ...data, owner: removed ? void 0 : owner }]);
    };
    if (kind === "wizard") guard2(show);
    else show();
  };
  const close = () => {
    announce();
    setStack((s) => s.slice(0, -1));
  };
  const perform = async (fn, onError) => {
    if (writing.current || blocked.current) return;
    writing.current = true;
    busy(true);
    announce();
    try {
      await fn();
      reload((n) => n + 1);
    } catch (e) {
      if (!onError?.(e)) fail(e);
    } finally {
      writing.current = false;
      busy(false);
    }
  };
  const act = (action, data = {}, then, onError) => perform(async () => {
    const trace = traceId();
    const reply = await write(action, { project: state.project?.id || "", ...data }, trace);
    then?.(reply);
    const messages = {
      check_tools: reply?.model ? "CLI ready \xB7 " + reply.model : "Project tools are ready",
      run: reply ? "Run started \xB7 follow it in Stats \u2192 Runs and skips" : "Run skipped \xB7 see Stats \u2192 Runs and skips for the reason",
      sync: reply || "Configuration synchronized",
      configure: "Saved to project Git",
      say: "Message queued \xB7 the card stays under your control",
      pause: "Project paused \xB7 current work can finish",
      resume: "Project started",
      scheduler: data.enabled ? "Gal\xE8re started" : "Gal\xE8re stopped",
      remove_app: "App key removed from Hermes",
      assign_app: data.repository ? "Profile assignment saved to project Git" : "Service assignment saved",
      repair_access: data.enabled ? "Repair publication access verified" : "Repair publication disabled",
      repair_apply: "Patch applied. Reload Gal\xE8re and verify the installed build.",
      repair_publish: "Verified the issue and pull request",
      memory: "Memory saved to project Git",
      discard: "Queued message removed",
      "forum.create": "Topic opened",
      "forum.reply": "Reply posted",
      "forum.close": "Topic closed",
      "forum.join": "You joined the topic",
      "merge.pause": data.paused ? "Merge queue paused" : "Merge queue resumed",
      "card.create": "Card created",
      "card.edit": "Card updated",
      "card.park": "Card parked",
      "card.delete": "Card deleted",
      "card.restart": "Card restarted",
      "card.quiet_host": "Waiting for a quiet host",
      "card.release": "Card returned to automation",
      remove: "Project removed"
    };
    announce({
      text: messages[action] || "Changes saved",
      log: { action, trace },
      error: action === "sync" && !!reply,
      run: action === "run" ? reply : void 0
    });
  }, onError);
  const Page = pages2[page];
  const activePage = projectPages[page] ? "Projects" : page;
  const current = state?.project;
  const pageProject = project || current?.id;
  const projectScope = state?.boards?.[project] ? project : "";
  const chooseProject = (id2) => guard2(() => {
    if (activePage === "Projects") select(id2);
    else setProject(id2);
  });
  useEffect16(() => {
    frame.current?.scrollTo(0, 0);
    if (page === "Merge Queues" && destination.project || page === "Projects" && visit)
      projectSelector.current?.focus();
  }, [page, visit]);
  const live = !!(state?.cron.enabled && !state.hermes_paused && state.pulse && state.now - state.pulse < Math.max(150, (state.cron.minutes || 1) * 125));
  const status = state?.hermes_paused ? "Hermes paused" : live ? "Scheduler active" : state?.cron.enabled ? "Waiting for gateway" : "Scheduling off";
  const api = {
    ctx,
    setup,
    selection,
    selectable,
    defaultProfile: !state?.staff && host2.state.profile.get() === "default",
    state,
    project: current,
    projectScope,
    destination,
    pipelineSelection,
    cardQuery,
    setCardQuery,
    runFilters,
    drafts,
    guard: guard2,
    focusInvalid,
    notice,
    operation,
    showLogs,
    recovery,
    update,
    send,
    live,
    status,
    revision,
    read,
    write,
    refresh,
    go,
    select,
    open,
    close,
    perform,
    pending: pending || !!recovery,
    act,
    ask,
    fail,
    retryRead,
    announce
  };
  return /* @__PURE__ */ React24.createElement(Context.Provider, { value: api }, /* @__PURE__ */ React24.createElement(
    "div",
    {
      ref: root,
      className: "gl-root",
      "data-selectable-text": selectable || void 0,
      onPointerDownCapture: (e) => {
        if (selectable) pointer.current = { x: e.clientX, y: e.clientY };
      },
      onChangeCapture: clearSuccess,
      onClickCapture: (e) => {
        const start = pointer.current;
        pointer.current = null;
        if (selectable && e.detail && start && Math.hypot(start.x - e.clientX, start.y - e.clientY) > 2 && window.getSelection()?.isCollapsed === false) {
          e.preventDefault();
          e.stopPropagation();
          return;
        }
        if (!e.target.closest(".gl-message") && e.target.closest("button, a, summary")) clearSuccess();
      }
    },
    /* @__PURE__ */ React24.createElement("style", null, styles_default),
    /* @__PURE__ */ React24.createElement(Message, null),
    unreachable && /* @__PURE__ */ React24.createElement(Problem, null, /* @__PURE__ */ React24.createElement("div", { className: "gl-row" }, /* @__PURE__ */ React24.createElement("span", null, state ? "Showing the last available data. " : "", unreachable), /* @__PURE__ */ React24.createElement(Button, { onClick: () => reload((v) => v + 1) }, "Try again"), /* @__PURE__ */ React24.createElement(Doc, { topic: "troubleshooting", standalone: true }, "Troubleshooting"), project && /* @__PURE__ */ React24.createElement(Button, { onClick: () => guard2(() => select("")) }, "All projects"))),
    state ? /* @__PURE__ */ React24.createElement("div", { className: "gl-frame", ref: frame, onFocus: revealFocus }, /* @__PURE__ */ React24.createElement("div", { className: "gl-head" }, /* @__PURE__ */ React24.createElement(Brand, null), /* @__PURE__ */ React24.createElement(
      "select",
      {
        ref: projectSelector,
        className: "gl-project-selector",
        "aria-label": "Project",
        value: project,
        title: project ? projectName(state, project) : "All projects",
        disabled: pending || !state.projects.length || !installation && !projectPages[page],
        onChange: (e) => chooseProject(e.target.value)
      },
      /* @__PURE__ */ React24.createElement("option", { value: "" }, "All projects"),
      projectOptions(state).map(([id2, name]) => /* @__PURE__ */ React24.createElement("option", { key: id2, value: id2 }, name))
    ), /* @__PURE__ */ React24.createElement("nav", { className: "gl-nav", "aria-label": "Gal\xE8re" }, Object.keys(pages2).map((k) => /* @__PURE__ */ React24.createElement(
      "button",
      {
        key: k,
        "aria-current": activePage === k ? "page" : void 0,
        disabled: pending,
        onClick: () => go(k === "Projects" && project ? "Overview" : k)
      },
      /* @__PURE__ */ React24.createElement(Icon, { name: k }),
      /* @__PURE__ */ React24.createElement("span", null, k),
      k === "Forum" && state.forum.unread > 0 && /* @__PURE__ */ React24.createElement("span", { className: "gl-nav-count" }, state.forum.unread, /* @__PURE__ */ React24.createElement("i", { className: "gl-sr" }, state.forum.unread === 1 ? " unread topic" : " unread topics")),
      k === "Projects" && state.notices.length > 0 && /* @__PURE__ */ React24.createElement("span", { className: "gl-nav-count" }, state.notices.length, /* @__PURE__ */ React24.createElement("i", { className: "gl-sr" }, state.notices.length === 1 ? " pending decision" : " pending decisions"))
    ))), /* @__PURE__ */ React24.createElement("div", { className: "gl-head-tools" }, /* @__PURE__ */ React24.createElement("button", { type: "button", className: "gl-text-btn", onClick: () => showLogs({ filter: "all" }) }, "Logs"), /* @__PURE__ */ React24.createElement(Doc, { topic: "home", standalone: true }, "Docs"), /* @__PURE__ */ React24.createElement(
      "button",
      {
        className: "gl-signal",
        disabled: pending,
        title: status + " \xB7 View scheduling for this installation",
        onClick: () => go("Settings", "System")
      },
      /* @__PURE__ */ React24.createElement("i", { className: live ? "on" : "" }),
      /* @__PURE__ */ React24.createElement("span", null, status)
    ), /* @__PURE__ */ React24.createElement(
      Button,
      {
        tone: "ghost",
        icon: "refresh",
        "aria-label": "Refresh",
        title: "Refresh current data",
        onClick: retryRead
      }
    ))), /* @__PURE__ */ React24.createElement("main", { className: "gl-body" }, !installation && project && current?.id !== project || installation && !state.boards ? /* @__PURE__ */ React24.createElement("p", { role: "status" }, "Loading\u2026") : !current && (projectPages[page] || page === "Projects" || page === "Cards") ? /* @__PURE__ */ React24.createElement(Welcome, null) : projectPages[page] ? /* @__PURE__ */ React24.createElement(ProjectView, { key: pageProject, projectId: pageProject, page, visit }) : /* @__PURE__ */ React24.createElement(Page, { key: visit }))) : !unreachable && !recovery && /* @__PURE__ */ React24.createElement("div", { role: "status", className: "gl-empty" }, "Connecting to Hermes\u2026"),
    stack.length > 0 && overviewProject && current?.id !== overviewProject ? /* @__PURE__ */ React24.createElement(Sheet, { name: "Opening project", close: sheetOwner ? close : () => select("") }, unreachable ? /* @__PURE__ */ React24.createElement(Problem, null, unreachable) : /* @__PURE__ */ React24.createElement("p", { role: "status" }, "Loading\u2026")) : stack.map(({ kind, ...props }, index) => {
      const Component = sheets[kind];
      return /* @__PURE__ */ React24.createElement(Component, { key: kind + index, ...props });
    }),
    confirmation && /* @__PURE__ */ React24.createElement(
      Sheet,
      {
        name: confirmation.name,
        close: () => confirm(),
        footer: /* @__PURE__ */ React24.createElement(React24.Fragment, null, /* @__PURE__ */ React24.createElement(Button, { onClick: () => confirm() }, "Cancel"), /* @__PURE__ */ React24.createElement(
          Button,
          {
            tone: confirmation.tone,
            onClick: () => {
              confirm();
              confirmation.work();
            }
          },
          confirmation.name
        ))
      },
      /* @__PURE__ */ React24.createElement("div", null, confirmation.note)
    ),
    log && /* @__PURE__ */ React24.createElement(Diagnostics, { ...log })
  ));
}
var main_default = {
  id: "galere",
  name: "Gal\xE8re",
  register(ctx) {
    const selection = textSelectionPreference(ctx.storage);
    ctx.registerSettingsPage?.({
      id: "preferences",
      title: "Gal\xE8re",
      render: () => /* @__PURE__ */ React24.createElement(DeveloperSettings, { selection, native: true })
    });
    const path = "/galere/";
    ctx.registerMany([
      {
        id: "page",
        area: ROUTES_AREA,
        data: { path },
        render: () => /* @__PURE__ */ React24.createElement(App, { ctx, selection })
      },
      { id: "nav", area: SIDEBAR_NAV_AREA, data: { path, label: "Gal\xE8re", codicon: "project" } },
      {
        id: "text-selection",
        area: PALETTE_AREA,
        data: {
          id: "galere.toggleTextSelection",
          label: "Toggle Gal\xE8re text selection",
          keywords: ["galere", "copy", "select text", "user-select"],
          detail: () => selection.get() ? "on" : "off",
          detailVariant: "state",
          run: () => selection.set(!selection.get())
        }
      }
    ]);
  }
};
export {
  main_default as default
};
