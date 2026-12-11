// Everything from the server or the file system is put in with textContent, never as HTML.
const invoke = window.__TAURI__.core.invoke;
const $ = (id) => document.getElementById(id);
const SCREENS = ["signin", "setup", "home", "rules", "activity", "settings"];

let tab = "home";
let changing = false; // the folder screen, opened again from Settings
let shown = "";
let status = {};
let updateProblem = ""; // kept in the notice, where the Home screen's own messages cannot replace it

const element = (tag, text, attributes = {}) =>
  Object.assign(document.createElement(tag), { textContent: text, ...attributes });

const note = (text) => {
  $("notice").textContent = text;
  $("notice").hidden = !text;
};

const run = async (work) => {
  try {
    note("");
    await work();
  } catch (error) {
    note(String(error));
  }
  await refresh();
};

const ago = (at) => new Date(at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

const waiting = (seconds) => (seconds >= 90 ? `${Math.round(seconds / 60)} min` : `${seconds} s`);

function drawHome() {
  const last = status.last_sync;
  $("mailbox-name").textContent = status.mailbox;
  $("server").textContent = status.server;
  $("headline").textContent = status.syncing
    ? "Syncing now."
    : last
      ? `Last sync ${ago(last.at)}: ${last.sent} sent, ${last.matched} matched your rules` +
        (last.failed ? `, ${last.failed} could not be sent.` : ".")
      : "Nothing synced yet.";
  const total = status.interval * 60;
  const left = status.next_in ?? total;
  $("fill").style.width = status.paused || status.syncing ? "0" : `${100 - (100 * left) / total}%`;
  $("next").textContent = status.paused ? "Paused." : status.syncing ? "" : `Next sync in ${waiting(left)}.`;
  $("sync").disabled = status.syncing;
  $("pause").textContent = status.paused ? "Resume" : "Pause";
  if (document.activeElement !== $("interval")) $("interval").value = status.interval;
}

async function drawSetup() {
  const [mailboxes, accounts] = await Promise.all([invoke("mailboxes"), invoke("accounts")]);
  $("mailbox").replaceChildren(...mailboxes.map((m) => element("option", `${m.name} (${m.address})`, { value: m.id })));
  $("mailbox").dataset.names = JSON.stringify(Object.fromEntries(mailboxes.map((m) => [m.id, m.name])));
  $("account").replaceChildren(...accounts.map((a, at) => element("option", a.name, { value: at })));
  const drawFolders = () => {
    const folders = accounts[$("account").value]?.folders ?? [];
    $("folders").replaceChildren(...folders.map((folder) => {
      const before = status.folders.find(([path]) => path === folder.path);
      const tick = element("input", "", { type: "checkbox", checked: Boolean(before) });
      tick.dataset.path = folder.path;
      const kind = element("select", "");
      kind.setAttribute("aria-label", `${folder.name} holds`);
      kind.append(element("option", "Inbox", { value: "inbox" }), element("option", "Sent", { value: "sent" }));
      kind.value = before ? before[1] : folder.suggested;
      const label = element("label", "");
      label.append(tick, element("span", folder.name));
      const row = element("div", "");
      row.append(label, kind);
      return row;
    }));
  };
  const chosen = accounts.findIndex((a) => a.folders.some((f) => status.folders.some(([path]) => path === f.path)));
  if (chosen >= 0) $("account").value = chosen;
  $("account").onchange = drawFolders;
  drawFolders();
  $("allow").disabled = !mailboxes.length || !accounts.length;
  if (!mailboxes.length) note("You have no Local mailbox yet. Add one in the web app, then reopen this screen.");
  else if (!accounts.length) note("No Thunderbird mail was found on this computer.");
  $("cancel-setup").hidden = !changing;
}

async function drawRules() {
  const { rules, ignored } = await invoke("rules");
  $("rule-list").replaceChildren(...(rules.length
    ? rules.map((r) => element("li", `${r.field} ${r.match} “${r.value}”`))
    : [element("li", "No rules yet, so nothing is sent. Add one in the web app.")]));
  $("ignore-list").replaceChildren(...(ignored.length
    ? ignored.map((i) => element("li", `${i.kind} “${i.value}”`))
    : [element("li", "Nothing is ignored.")]));
}

const EVENTS = { sync: "Synced", sync_failed: "Sync failed", folder_unreadable: "A folder could not be read",
                 message_refused: "The server refused an email", update_check: "Checked for updates",
                 update_check_failed: "Could not check for updates", update_installed: "Installing an update",
                 update_failed: "The update could not be installed" };
const REASONS = { network: "the server could not be reached", signed_out: "sign in again", refused: "the server refused" };

async function drawActivity() {
  const entries = await invoke("activity");
  $("log").replaceChildren(...(entries.length
    ? entries.map((entry) => {
        const { sent, matched, failed, error } = entry.detail;
        const counts = sent === undefined ? "" : `: ${sent} sent, ${matched} matched, ${failed} failed`;
        const why = error ? ` (${REASONS[error] ?? error})` : "";
        return element("li", `${ago(entry.at)}  ${EVENTS[entry.event] ?? entry.event}${why}${counts}`,
                       { className: entry.level });
      })
    : [element("li", "Nothing yet. Each sync is listed here.")]));
}

function drawSettings() {
  $("chosen").replaceChildren(...status.folders.map(([path, kind]) =>
    element("li", `${kind === "sent" ? "Sent" : "Inbox"}: ${path}`)));
  $("version").textContent = status.version;
}

async function refresh() {
  status = await invoke("status");
  const screen = status.screen === "signin" ? "signin" : status.screen === "setup" || changing ? "setup" : tab;
  $("tabs").hidden = status.screen !== "home" || changing;
  for (const name of SCREENS) $(name).hidden = name !== screen;
  for (const button of $("tabs").children) {
    if (button.dataset.tab === screen) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  const entered = screen !== shown;
  const offer = ["signin", "setup", "home"].includes(screen) && status.update;
  $("update").hidden = !offer;
  if (offer) {
    // Fetching the installer needs a sign-in; opening the download page in the browser does not.
    const waits = screen === "signin" && offer.method === "install";
    $("update-now").hidden = waits;
    $("update-text").textContent = updateProblem || `Version ${offer.version} is available.` +
      (waits ? " Sign in to update." : offer.method === "download" ? " Update opens the download in your browser." : "");
  }
  shown = screen;
  if (entered) {
    note("");
    if (screen === "signin") $("signin-form").server.value = status.server;
    if (screen === "setup") await drawSetup().catch((error) => note(String(error)));
    if (screen === "rules") await drawRules().catch((error) => note(String(error)));
    if (screen === "activity") await drawActivity();
    if (screen === "settings") drawSettings();
  }
  if (screen === "home") {
    drawHome();
    note(status.problem || (status.remembered ? "" : "No keychain was found, so you will sign in again next time."));
  }
  if (screen === "signin" && entered && status.problem) note(status.problem);
}

$("tabs").onclick = (event) => {
  if (event.target.dataset.tab) {
    tab = event.target.dataset.tab;
    refresh();
  }
};
$("signin-form").onsubmit = (event) => {
  event.preventDefault();
  const { server, username, password } = event.target;
  run(async () => {
    await invoke("sign_in", { server: server.value, username: username.value, password: password.value });
    password.value = "";
  });
};
$("allow").onclick = () => run(async () => {
  const folders = [...$("folders").children]
    .filter((row) => row.querySelector("input").checked)
    .map((row) => ({ path: row.querySelector("input").dataset.path, kind: row.querySelector("select").value }));
  const mailboxId = $("mailbox").value;
  const mailboxName = JSON.parse($("mailbox").dataset.names)[mailboxId];
  await invoke("choose", { mailboxId, mailboxName, folders });
  changing = false;
  tab = "home";
});
$("cancel-setup").onclick = () => { changing = false; refresh(); };
$("change").onclick = () => { changing = true; refresh(); };
$("sync").onclick = () => run(() => invoke("sync_now"));
$("pause").onclick = () => run(() => invoke("pause", { paused: !status.paused }));
$("interval").onchange = (event) => run(() => invoke("set_interval", { minutes: Number(event.target.value) || 15 }));
$("edit-rules").onclick = () => run(() => invoke("edit_rules"));
$("update-now").onclick = async () => {
  $("update-now").disabled = true;
  updateProblem = "";
  await invoke("install_update").catch((error) => { updateProblem = String(error); });
  $("update-now").disabled = false;
  await refresh();
};
$("check-updates").onclick = () => run(async () => {
  $("newest").hidden = true;
  await invoke("check_updates");
  status = await invoke("status");
  $("newest").hidden = Boolean(status.update);
  if (status.update) tab = "home";
});
$("disconnect").onclick = () => run(async () => {
  await invoke("disconnect");
  tab = "home";
});

refresh();
// A screen is drawn when it is entered; this keeps the countdown and the update notice current.
setInterval(refresh, 1000);
