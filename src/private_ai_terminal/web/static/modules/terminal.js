import { api } from "./api.js";
import { state } from "./state.js";
import { $, $$, escapeHtml, formatTime, toast } from "./ui.js";
import { hydrateIcons } from "./icons.js";

const TERMINAL_STATUSES = new Set(["completed", "cancelled", "failed", "ended", "rejected", "applied"]);
const ACTION_DEFAULTS = {
  describe: "描述当前受控运行时、协议能力和禁止边界。",
  list_workspace: "列出授权工作区中的文件。",
  read_file: "读取授权工作区中的相对路径。",
  propose_patch: "提出一个需要人工审查的补丁，不直接写入工作区。",
  long_running: "启动一个可取消、可超时的受控长任务。",
};

let ensureConversationCallback = null;
let getActiveModelCallback = null;

export function configureTerminalWorkspace({ ensureConversation, getActiveModelId }) {
  ensureConversationCallback = ensureConversation;
  getActiveModelCallback = getActiveModelId;
  bindTerminalEvents();
  restoreTerminalPreferences();
  renderTerminalWorkspace();
}

export async function openTerminalWorkspace() {
  state.activeView = "terminal";
  $("#chat-view").hidden = true;
  $("#project-view").hidden = true;
  $("#terminal-view").hidden = false;
  $("#chat-form").hidden = true;
  setActiveNavigation("terminal");
  renderTerminalWorkspace();
  await refreshTerminalWorkspace({ quiet: true });
}

export function leaveTerminalWorkspace() {
  stopPolling();
  $("#terminal-view").hidden = true;
  $("#chat-form").hidden = false;
}

export async function refreshTerminalWorkspace({ quiet = false } = {}) {
  if (state.terminal.busy) return;
  state.terminal.busy = true;
  try {
    const [context, sessions, tasks] = await Promise.all([
      api.sessionContext().catch(() => null),
      api.listCliSessions().catch(() => ({ cli_sessions: [] })),
      api.listCliTasks().catch(() => ({ cli_orchestrator_tasks: [] })),
    ]);
    if (context) {
      const safeContext = context.request_context || context;
      state.bootstrap = { ...(state.bootstrap || {}), session_context: safeContext };
    }
    state.terminal.sessions = sessions.cli_sessions || [];
    state.terminal.tasks = tasks.cli_orchestrator_tasks || [];
    if (state.terminal.activeTask?.id) {
      await refreshActiveTask({ quiet: true });
    }
    updateConnectionStatus(true);
    if (!quiet) toast("执行工作台已刷新", "success");
  } catch (error) {
    updateConnectionStatus(false, error);
    if (!quiet) toast(publicError(error), "error", 6000);
  } finally {
    state.terminal.busy = false;
    renderTerminalWorkspace();
  }
}

function bindTerminalEvents() {
  const view = $("#terminal-view");
  if (!view || view.dataset.bound === "1") return;
  view.dataset.bound = "1";
  view.addEventListener("click", async (event) => {
    const actionChoice = event.target.closest("[data-terminal-action-choice]");
    if (actionChoice) {
      selectAction(actionChoice.dataset.terminalActionChoice);
      return;
    }
    const actionNode = event.target.closest("[data-terminal-action]");
    if (!actionNode) return;
    await handleTerminalAction(actionNode.dataset.terminalAction);
  });
  view.addEventListener("change", (event) => {
    if (event.target.matches("[data-change-file-id]")) {
      const fileId = event.target.dataset.changeFileId;
      if (event.target.checked) state.terminal.selectedChangeFileIds.add(fileId);
      else state.terminal.selectedChangeFileIds.delete(fileId);
      renderChangeSet();
    }
    if (event.target.id === "terminal-runtime-kind" || event.target.id === "terminal-workspace") {
      persistTerminalPreferences();
    }
  });
  $("#terminal-workspace")?.addEventListener("blur", persistTerminalPreferences);
}

async function handleTerminalAction(action) {
  const handlers = {
    refresh: () => refreshTerminalWorkspace(),
    doctor: runDoctor,
    readiness: runReadiness,
    "load-history": () => refreshTerminalWorkspace(),
    run: createTask,
    cancel: cancelActive,
    "refresh-active": () => refreshActiveTask(),
    "confirm-task": confirmActiveTask,
    "reject-change": rejectActiveChange,
    "review-change": reviewActiveChange,
    "apply-change": applyActiveChange,
    "grant-result": grantResultContext,
    "revoke-result": revokeResultContext,
  };
  if (!handlers[action]) return;
  try {
    await handlers[action]();
  } catch (error) {
    toast(publicError(error), "error", 7000);
    updateConnectionStatus(error?.status !== 0, error);
    renderTerminalWorkspace();
  }
}

function selectAction(action) {
  if (!Object.hasOwn(ACTION_DEFAULTS, action)) return;
  state.terminal.action = action;
  const summary = $("#terminal-task-summary");
  if (summary && (!summary.value.trim() || Object.values(ACTION_DEFAULTS).includes(summary.value.trim()))) {
    summary.value = ACTION_DEFAULTS[action];
  }
  renderActionForm();
}

async function runDoctor() {
  const workspace = workspaceValue();
  setTerminalBusy(true, "Doctor 正在检查");
  try {
    const result = workspace
      ? await api.cliDoctorCheck(workspace)
      : await api.cliDoctor();
    state.terminal.doctor = result.cli_doctor || result;
    if (result.cli_runtime_readiness_report || result.readiness_report) {
      state.terminal.readiness = result.cli_runtime_readiness_report || result.readiness_report;
    }
    toast(workspace ? "主动 Doctor 检查完成" : "静态 Doctor 检查完成", "success");
  } finally {
    setTerminalBusy(false);
    renderTerminalWorkspace();
  }
}

async function runReadiness() {
  const workspace = requireWorkspace();
  setTerminalBusy(true, "正在生成 Readiness 证明");
  try {
    state.terminal.readiness = await api.cliReadiness(workspace, true);
    toast("Readiness 证明已生成；它不授予权限。", "success", 5000);
  } finally {
    setTerminalBusy(false);
    renderTerminalWorkspace();
  }
}

async function createTask() {
  if (!ensureConversationCallback || !getActiveModelCallback) {
    throw new Error("执行工作台尚未完成初始化。");
  }
  const workspace = requireWorkspace();
  const modelId = getActiveModelCallback();
  if (!modelId) throw new Error("请先在设置中配置并选择一个 Core AI 模型。");
  const conversationId = await ensureConversationCallback();
  const action = state.terminal.action;
  const relativePath = $("#terminal-relative-path")?.value.trim() || null;
  const unifiedDiff = $("#terminal-unified-diff")?.value || null;
  if (["read_file", "propose_patch"].includes(action) && !relativePath) {
    throw new Error("该动作需要填写相对路径。");
  }
  if (action === "propose_patch" && !unifiedDiff?.trim()) {
    throw new Error("Patch 动作需要填写 Unified Diff。");
  }
  const summary = $("#terminal-task-summary")?.value.trim() || ACTION_DEFAULTS[action];
  const payload = {
    conversation_id: conversationId,
    model_instance_id: modelId,
    task_summary: summary,
    action,
    project_id: state.activeProjectId || null,
    workspace_root: workspace,
    user_confirmed_workspace: true,
    runtime_kind: $("#terminal-runtime-kind")?.value || "acp_sidecar",
    relative_path: relativePath,
    unified_diff: unifiedDiff,
    max_entries: action === "list_workspace" ? numericValue("#terminal-max-entries", 200) : null,
    max_bytes: action === "read_file" ? 1048576 : null,
    requested_sources: ["system_identity", "messages"],
    required_sources: ["system_identity", "messages"],
    context_metadata: {
      frontend_surface: "gui-final01",
      authority_grant: false,
    },
  };
  setTerminalBusy(true, "正在创建受控任务");
  try {
    const bundle = await api.createCliTask(payload);
    absorbTaskBundle(bundle);
    toast("受控任务已创建", "success");
    await hydrateActiveRecords();
    startPollingIfNeeded();
  } finally {
    setTerminalBusy(false);
    renderTerminalWorkspace();
  }
}

async function refreshActiveTask({ quiet = false } = {}) {
  const taskId = state.terminal.activeTask?.id;
  if (!taskId) {
    if (!quiet) toast("当前没有活动任务", "info");
    return;
  }
  const bundle = await api.getCliTask(taskId);
  absorbTaskBundle(bundle);
  await hydrateActiveRecords();
  startPollingIfNeeded();
  if (!quiet) toast("当前任务已刷新", "success");
}

function absorbTaskBundle(bundle) {
  if (!bundle || typeof bundle !== "object") return;
  const task = bundle.cli_orchestrator_task;
  if (task) state.terminal.activeTask = { ...task };
  const runtime = bundle.cli_runtime;
  if (runtime?.cli_session) state.terminal.activeSession = { ...runtime.cli_session };
  if (runtime?.cli_run) state.terminal.activeRun = { ...runtime.cli_run };
  if (runtime?.cli_change_set) state.terminal.changeSet = { ...runtime.cli_change_set };
  if (Array.isArray(runtime?.cli_change_files)) state.terminal.changeFiles = [...runtime.cli_change_files];
  if (Array.isArray(runtime?.workspace_preview)) state.terminal.workspacePreview = [...runtime.workspace_preview];
  if (bundle.reflection_preflight) {
    state.terminal.activeTask = {
      ...(state.terminal.activeTask || {}),
      reflection_preflight: bundle.reflection_preflight,
    };
  }
}

async function hydrateActiveRecords() {
  const task = state.terminal.activeTask;
  if (!task) return;
  if (task.cli_session_id) {
    const sessionBundle = await api.getCliSession(task.cli_session_id).catch(() => null);
    if (sessionBundle?.cli_session) state.terminal.activeSession = sessionBundle.cli_session;
  }
  if (task.cli_run_id) {
    const runBundle = await api.getCliRun(task.cli_run_id).catch(() => null);
    if (runBundle?.cli_run) state.terminal.activeRun = runBundle.cli_run;
    const eventsBundle = await api.listCliEvents(task.cli_run_id, 0).catch(() => ({ cli_events: [] }));
    state.terminal.events = eventsBundle.cli_events || [];
    state.terminal.lastSequence = Math.max(0, ...state.terminal.events.map((item) => Number(item.sequence || 0)));
  }
  const changeId = task.change_set_id || state.terminal.activeRun?.change_set_id || state.terminal.changeSet?.id;
  if (changeId) {
    const changeBundle = await api.getCliChangeSet(changeId).catch(() => null);
    if (changeBundle) absorbChangeBundle(changeBundle);
  }
}

function absorbChangeBundle(bundle) {
  if (bundle.cli_change_set) state.terminal.changeSet = { ...bundle.cli_change_set };
  if (Array.isArray(bundle.cli_change_files)) state.terminal.changeFiles = [...bundle.cli_change_files];
  if (Array.isArray(bundle.workspace_preview)) state.terminal.workspacePreview = [...bundle.workspace_preview];
  const known = new Set(state.terminal.changeFiles.map((item) => String(item.id)));
  state.terminal.selectedChangeFileIds = new Set(
    [...state.terminal.selectedChangeFileIds].filter((id) => known.has(id))
  );
}

async function confirmActiveTask() {
  const taskId = requireActiveTask();
  setTerminalBusy(true, "正在确认任务");
  try {
    absorbTaskBundle(await api.confirmCliTask(taskId));
    await hydrateActiveRecords();
    toast("任务确认已提交；变更仍需逐文件审查。", "success", 5000);
  } finally {
    setTerminalBusy(false);
    renderTerminalWorkspace();
  }
}

async function cancelActive() {
  const task = state.terminal.activeTask;
  const run = state.terminal.activeRun;
  if (!task?.id && !run?.id) throw new Error("当前没有可取消的任务或运行。");
  setTerminalBusy(true, "正在取消并清理进程");
  try {
    const bundle = task?.id ? await api.cancelCliTask(task.id) : await api.cancelCliRun(run.id);
    absorbTaskBundle(bundle);
    await hydrateActiveRecords();
    stopPolling();
    toast("取消请求已提交，进程清理由后端负责。", "success", 5000);
  } finally {
    setTerminalBusy(false);
    renderTerminalWorkspace();
  }
}

async function reviewActiveChange() {
  const changeId = requireActiveChange();
  const selected = [...state.terminal.selectedChangeFileIds];
  if (!selected.length) throw new Error("至少选择一个 Change Set 文件。");
  setTerminalBusy(true, "正在确认所选文件");
  try {
    absorbChangeBundle(await api.reviewCliChangeSet(changeId, selected));
    toast("所选文件已确认，Pending Change 保持权威。", "success", 5000);
  } finally {
    setTerminalBusy(false);
    renderTerminalWorkspace();
  }
}

async function rejectActiveChange() {
  const changeId = requireActiveChange();
  setTerminalBusy(true, "正在拒绝 Change Set");
  try {
    absorbChangeBundle(await api.rejectCliChangeSet(changeId, "Rejected from GUI final review"));
    toast("Change Set 已拒绝", "success");
  } finally {
    setTerminalBusy(false);
    renderTerminalWorkspace();
  }
}

async function applyActiveChange() {
  const changeId = requireActiveChange();
  setTerminalBusy(true, "正在执行哈希复核与应用");
  try {
    absorbChangeBundle(await api.applyCliChangeSet(changeId));
    toast("Change Set 已通过后端事务边界应用", "success", 5500);
  } finally {
    setTerminalBusy(false);
    renderTerminalWorkspace();
  }
}

async function grantResultContext() {
  const taskId = requireActiveTask();
  absorbTaskBundle(await api.grantCliResult(taskId));
  toast("CLI 结果已显式授权进入上下文", "success");
  renderTerminalWorkspace();
}

async function revokeResultContext() {
  const taskId = requireActiveTask();
  absorbTaskBundle(await api.revokeCliResult(taskId));
  toast("CLI 结果上下文授权已撤销", "success");
  renderTerminalWorkspace();
}

function startPollingIfNeeded() {
  const runStatus = state.terminal.activeRun?.status;
  if (!runStatus || TERMINAL_STATUSES.has(runStatus) || runStatus === "awaiting_confirmation") {
    stopPolling();
    return;
  }
  if (state.terminal.pollingTimer) return;
  state.terminal.pollingTimer = window.setInterval(async () => {
    try {
      await refreshActiveTask({ quiet: true });
      renderTerminalWorkspace();
    } catch (error) {
      stopPolling();
      toast(publicError(error), "error", 6000);
    }
  }, 1200);
}

function stopPolling() {
  if (state.terminal.pollingTimer) {
    window.clearInterval(state.terminal.pollingTimer);
    state.terminal.pollingTimer = null;
  }
}

export function renderTerminalWorkspace() {
  if (!$("#terminal-view")) return;
  renderStatusCards();
  renderActionForm();
  renderHistory();
  renderEvents();
  renderScope();
  renderReflection();
  renderChangeSet();
  renderResultContext();
  hydrateIcons($("#terminal-view"));
}

function renderStatusCards() {
  const doctor = state.terminal.doctor;
  const readiness = state.terminal.readiness;
  setText("#terminal-doctor-status", statusLabel(doctor, "尚未检查"));
  setText("#terminal-doctor-detail", doctorDetail(doctor));
  setCardState("doctor", reportState(doctor));
  setText("#terminal-readiness-status", statusLabel(readiness, "尚未证明"));
  setText("#terminal-readiness-detail", readinessDetail(readiness));
  setCardState("readiness", reportState(readiness));
  const context = state.bootstrap?.session_context || {};
  const scopeType = context.scope_type || context.active_scope_type || context.space?.space_type || "root";
  setText("#terminal-scope-status", String(scopeType).replaceAll("_", " "));
  setText("#terminal-scope-detail", context.space_name || context.active_space?.name || "后端拥有作用域");
  const session = state.terminal.activeSession;
  setBadge("#terminal-session-badge", session?.status || "NO SESSION");
  const run = state.terminal.activeRun;
  setBadge("#terminal-run-badge", run?.status || "IDLE");
  const cancellable = Boolean(run?.id && !TERMINAL_STATUSES.has(run.status));
  const cancel = $("#terminal-cancel-button");
  if (cancel) cancel.disabled = !cancellable || state.terminal.busy;
}

function renderActionForm() {
  $$("[data-terminal-action-choice]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.terminalActionChoice === state.terminal.action);
  });
  const pathFields = $("#terminal-path-fields");
  const patchFields = $("#terminal-patch-fields");
  if (pathFields) pathFields.hidden = !["read_file", "propose_patch"].includes(state.terminal.action);
  if (patchFields) patchFields.hidden = state.terminal.action !== "propose_patch";
  const summary = $("#terminal-task-summary");
  if (summary && !summary.value.trim()) summary.value = ACTION_DEFAULTS[state.terminal.action];
  const runButton = $("#terminal-run-button");
  if (runButton) runButton.disabled = state.terminal.busy;
}

function renderHistory() {
  setText("#terminal-session-count", state.terminal.sessions.length);
  setText("#terminal-task-count", state.terminal.tasks.length);
  const sessionList = $("#terminal-session-list");
  if (sessionList) {
    sessionList.innerHTML = state.terminal.sessions.length
      ? state.terminal.sessions.slice(0, 6).map((item) => compactRecord(
          item.id,
          item.status,
          basename(item.workspace_root || "workspace"),
          "session"
        )).join("")
      : '<div class="empty-compact">暂无会话</div>';
  }
  const taskList = $("#terminal-task-list");
  if (taskList) {
    taskList.innerHTML = state.terminal.tasks.length
      ? state.terminal.tasks.slice(0, 6).map((item) => compactRecord(
          item.id,
          item.status,
          `${item.action || "task"} · ${truncate(item.task_summary || "", 34)}`,
          "task"
        )).join("")
      : '<div class="empty-compact">暂无任务</div>';
  }
}

function compactRecord(id, status, label, kind) {
  const active = kind === "task" && state.terminal.activeTask?.id === id;
  return `<button type="button" class="compact-record ${active ? "is-active" : ""}" data-terminal-record="${escapeHtml(id || "")}" disabled>
    <span class="record-dot ${statusTone(status)}"></span>
    <span><strong>${escapeHtml(label)}</strong><small>${escapeHtml(status || "unknown")} · ${escapeHtml(shortId(id))}</small></span>
  </button>`;
}

function renderEvents() {
  const list = $("#terminal-event-list");
  if (!list) return;
  const events = state.terminal.events;
  setText("#terminal-event-caption", events.length ? `EVENT STREAM · ${events.length} RECORDS` : "EVENT STREAM · WAITING");
  list.innerHTML = events.length
    ? events.map((event) => {
        const payload = objectValue(event.payload) || {};
        const message = payload.message || payload.summary || payload.relative_path || event.event_name || "event";
        return `<article class="event-row">
          <span class="event-sequence">${String(event.sequence || "·").padStart(3, "0")}</span>
          <span class="event-glyph ${statusTone(event.status)}"></span>
          <div><strong>${escapeHtml(event.event_name || "event")}</strong><p>${escapeHtml(truncate(String(message), 180))}</p></div>
          <time>${escapeHtml(formatTime(event.created_at || event.timestamp))}</time>
        </article>`;
      }).join("")
    : '<div class="event-empty"><span class="terminal-prompt">›</span> 选择工作区并创建结构化动作。</div>';
  list.scrollTop = list.scrollHeight;
}

function renderScope() {
  const session = state.terminal.activeSession;
  const manifest = objectValue(session?.capability_manifest) || {};
  const metadata = objectValue(session?.metadata) || {};
  const hash = metadata.tui_manifest_sha256 || manifest.manifest_sha256 || "—";
  setText("#terminal-manifest-hash", hash === "—" ? hash : shortHash(hash));
  const scopeType = state.terminal.activeTask?.scope_type || manifest.scope_type || "root";
  const binding = state.terminal.activeTask?.workspace_binding_source || manifest.workspace_binding_source || "backend";
  const actions = manifest.allowed_actions || manifest.actions || [];
  const card = $("#terminal-scope-card");
  if (card) {
    card.innerHTML = `<strong>${escapeHtml(String(scopeType).replaceAll("_", " "))} scope</strong>
      <span>${escapeHtml(String(binding).replaceAll("_", " "))}</span>
      <small>${Array.isArray(actions) && actions.length ? escapeHtml(actions.join(" · ")) : "动作能力由后端清单决定"}</small>`;
  }
}

function renderReflection() {
  const task = state.terminal.activeTask || {};
  const metadata = objectValue(task.metadata) || {};
  const preflight = task.reflection_preflight || metadata.reflection_preflight || {};
  const ids = preflight.matched_lesson_ids || [];
  setText("#terminal-reflection-count", Number(preflight.matched_count || ids.length || 0));
  const summary = $("#terminal-reflection-summary");
  if (!summary) return;
  if (!ids.length) {
    summary.innerHTML = '<span class="reflection-zero">本次没有 approved lesson 命中。权限保持不变。</span>';
    return;
  }
  const permissionState = preflight.permission_grant === false ? "no permission grant" : "authority unchanged";
  summary.innerHTML = `<div class="reflection-chip-row">${ids.map((id) => `<span class="reflection-chip">${escapeHtml(shortId(id))}</span>`).join("")}</div>
    <small>constraint ${escapeHtml(shortHash(preflight.constraint_sha256 || ""))} · approved-only · ${escapeHtml(permissionState)}</small>`;
}

function renderChangeSet() {
  const changeSet = state.terminal.changeSet;
  const files = state.terminal.changeFiles;
  setBadge("#terminal-change-badge", changeSet?.status || "NO CHANGE");
  setText("#terminal-change-status", changeSet?.status || "—");
  const container = $("#terminal-change-files");
  if (container) {
    container.innerHTML = files.length ? files.map((file, index) => {
      const preview = state.terminal.workspacePreview[index] || {};
      const meta = objectValue(file.metadata) || {};
      const selected = state.terminal.selectedChangeFileIds.has(String(file.id));
      const locked = ["applied", "rejected", "failed"].includes(changeSet?.status);
      return `<label class="change-file-card">
        <input type="checkbox" data-change-file-id="${escapeHtml(file.id)}" ${selected ? "checked" : ""} ${locked ? "disabled" : ""}>
        <span class="change-file-op">${escapeHtml(file.operation || "modify")}</span>
        <span><strong>${escapeHtml(file.relative_path || preview.relative_path || `file ${index + 1}`)}</strong>
        <small>${escapeHtml(meta.review_decision || "awaiting review")} · ${escapeHtml(shortHash(file.before_sha256 || ""))} → ${escapeHtml(shortHash(file.after_sha256 || ""))}</small></span>
      </label>`;
    }).join("") : '<div class="empty-compact">当前任务没有变更提案</div>';
  }
  const taskAwaiting = state.terminal.activeTask?.status === "awaiting_confirmation";
  setDisabled("#terminal-confirm-task", !taskAwaiting);
  setDisabled("#terminal-review-change", !changeSet?.id || !state.terminal.selectedChangeFileIds.size || !["proposed"].includes(changeSet.status));
  setDisabled("#terminal-apply-change", !changeSet?.id || changeSet.status !== "approved");
  setDisabled("#terminal-reject-change", !changeSet?.id || ["applied", "rejected", "failed"].includes(changeSet.status));
}

function renderResultContext() {
  const status = state.terminal.activeTask?.result_context_status || "blocked";
  setText("#terminal-result-context-status", status);
  setDisabled("#terminal-grant-result", !state.terminal.activeTask?.id || !["available", "revoked"].includes(status));
  setDisabled("#terminal-revoke-result", !state.terminal.activeTask?.id || status !== "granted");
}

function updateConnectionStatus(connected, error = null) {
  const pill = $("#connection-pill");
  const label = $("#connection-label");
  if (pill) pill.dataset.state = connected ? "connected" : "error";
  if (label) label.textContent = connected ? "本机后端" : "连接异常";
  setText("#terminal-backend-status", connected ? "已连接" : "不可用");
  setText("#terminal-backend-detail", connected ? "可信本地会话" : truncate(publicError(error), 48));
  setCardState("backend", connected ? "passed" : "failed");
}

function setActiveNavigation(view) {
  $$("[data-nav-view]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.navView === view);
  });
}

function setTerminalBusy(busy, label = "") {
  state.terminal.busy = busy;
  const run = $("#terminal-run-button");
  if (run) {
    run.disabled = busy;
    run.dataset.busy = busy ? "true" : "false";
    run.title = label;
  }
}

function restoreTerminalPreferences() {
  const workspace = window.localStorage.getItem("pta.gui.workspace_root") || "";
  const runtime = window.localStorage.getItem("pta.gui.runtime_kind") || "acp_sidecar";
  if ($("#terminal-workspace")) $("#terminal-workspace").value = workspace;
  if ($("#terminal-runtime-kind")) $("#terminal-runtime-kind").value = runtime;
}

function persistTerminalPreferences() {
  const workspace = $("#terminal-workspace")?.value.trim() || "";
  const runtime = $("#terminal-runtime-kind")?.value || "acp_sidecar";
  if (workspace) window.localStorage.setItem("pta.gui.workspace_root", workspace);
  else window.localStorage.removeItem("pta.gui.workspace_root");
  window.localStorage.setItem("pta.gui.runtime_kind", runtime);
}

function reportState(report) {
  if (!report) return "neutral";
  const value = String(report.status || report.overall_status || report.verdict || "").toLowerCase();
  if (["passed", "ready", "ok", "healthy"].includes(value)) return "passed";
  if (["failed", "blocked", "error", "unavailable"].includes(value)) return "failed";
  return report.ready === true ? "passed" : report.ready === false ? "failed" : "warning";
}

function statusLabel(report, fallback) {
  if (!report) return fallback;
  return String(report.status || report.overall_status || report.verdict || (report.ready === true ? "ready" : report.ready === false ? "blocked" : fallback));
}

function doctorDetail(report) {
  if (!report) return "只读诊断";
  const checks = report.checks || report.doctor_checks || [];
  if (Array.isArray(checks)) {
    const failures = checks.filter((item) => ["failed", "blocked", "error"].includes(String(item.status).toLowerCase())).length;
    return `${checks.length} 项检查 · ${failures} 项阻断`;
  }
  return report.authority_grant === false ? "不授予权限" : "检查完成";
}

function readinessDetail(report) {
  if (!report) return "不授予权限";
  const expiry = report.expires_at || report.valid_until;
  return expiry ? `有效至 ${formatTime(expiry)}` : "持久化证明 · 不授予权限";
}

function setCardState(name, value) {
  const card = $(`[data-status-card="${name}"]`);
  if (card) card.dataset.state = value;
}

function setBadge(selector, value) {
  const node = $(selector);
  if (!node) return;
  node.textContent = String(value || "unknown").replaceAll("_", " ").toUpperCase();
  node.className = `state-badge ${statusTone(value)}`;
}

function statusTone(value) {
  const status = String(value || "").toLowerCase();
  if (["completed", "passed", "ready", "active", "applied", "granted", "available", "installed", "success"].includes(status)) return "success";
  if (["failed", "blocked", "rejected", "cancelled", "error", "expired"].includes(status)) return "danger";
  if (["running", "starting", "awaiting_confirmation", "approved", "confirmed", "proposed"].includes(status)) return "warning";
  return "neutral";
}

function workspaceValue() {
  return $("#terminal-workspace")?.value.trim() || "";
}

function requireWorkspace() {
  const value = workspaceValue();
  if (!value) throw new Error("请先填写授权工作区路径。");
  persistTerminalPreferences();
  return value;
}

function requireActiveTask() {
  const id = state.terminal.activeTask?.id;
  if (!id) throw new Error("当前没有活动任务。");
  return id;
}

function requireActiveChange() {
  const id = state.terminal.changeSet?.id;
  if (!id) throw new Error("当前没有可审查的 Change Set。");
  return id;
}

function publicError(error) {
  const payload = error?.payload?.error || error?.payload || {};
  const code = payload.code || error?.code || "";
  const message = payload.message || error?.message || "操作失败。";
  const recovery = payload.recovery || error?.recovery || {};
  const action = recovery.recommended_action || "";
  return [code, message, action].filter(Boolean).join(" · ");
}

function objectValue(value) {
  if (!value) return {};
  if (typeof value === "object") return value;
  try { return JSON.parse(value); } catch { return {}; }
}

function numericValue(selector, fallback) {
  const value = Number($(selector)?.value || fallback);
  return Number.isFinite(value) ? value : fallback;
}

function setText(selector, value) {
  const node = $(selector);
  if (node) node.textContent = String(value ?? "");
}

function setDisabled(selector, disabled) {
  const node = $(selector);
  if (node) node.disabled = Boolean(disabled) || state.terminal.busy;
}

function truncate(value, length) {
  const text = String(value || "");
  return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

function shortId(value) {
  const text = String(value || "");
  return text.length > 12 ? `${text.slice(0, 6)}…${text.slice(-4)}` : text || "—";
}

function shortHash(value) {
  const text = String(value || "");
  return text ? text.slice(0, 12) : "—";
}

function basename(value) {
  return String(value || "").replaceAll("\\", "/").split("/").filter(Boolean).at(-1) || "workspace";
}
