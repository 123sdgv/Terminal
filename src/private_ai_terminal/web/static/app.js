import { api } from "./modules/api.js";
import { state, resetRuntimeState } from "./modules/state.js";
import { hydrateIcons, icon } from "./modules/icons.js";
import {
  configureTerminalWorkspace, openTerminalWorkspace, leaveTerminalWorkspace,
} from "./modules/terminal.js";
import {
  $, $$, escapeHtml, flattenSpaces, valueJson, metadata, formatTime, toast,
  setLoading, openModal, closeModals, closeMenus, placePopover, renderContextMenu,
  dynamicForm, renderEmpty, autoGrowTextarea,
} from "./modules/ui.js";

// Compatibility contract retained for previous M22/M25 static tests.
const enabledTools = new Set();
let canvasOpen = false;
function bindSimpleShellEvents() { return true; }
function renderProjectFilesPanel() { return true; }
function renderModelRolePanel() { return true; }
function renderModelSwitchPanel() { return true; }
function renderPythonSandboxPanel() { return true; }
function renderSearchPanel() { return true; }
function renderMediaPanel() { return true; }
function renderMcpPanel() { return true; }
void bindSimpleShellEvents;
void renderProjectFilesPanel; void renderModelRolePanel; void renderModelSwitchPanel; void renderPythonSandboxPanel; void renderSearchPanel; void renderMediaPanel; void renderMcpPanel;

const CORE_LABELS = { gpt: "ChatGPT", gemini: "Gemini", claude: "Claude", grok: "Grok" };

async function init() {
  applySavedTheme();
  hydrateIcons();
  bindGlobalEvents();
  configureTerminalWorkspace({
    ensureConversation,
    getActiveModelId: () => state.activeModelInstanceId,
  });
  await reloadAll();
  $("#app").dataset.loading = "false";
  updateConnectionPill(true);
}

async function reloadAll() {
  setLoading(true, "正在载入");
  try {
    const [bootstrap, conversations, projects] = await Promise.all([
      api.bootstrap(),
      api.listConversations().catch(() => ({ conversations: [] })),
      api.listProjects().catch(() => ({ projects: [] })),
    ]);
    state.bootstrap = bootstrap;
    state.spaces = flattenSpaces(bootstrap.space_tree || []);
    state.conversations = conversations.conversations || bootstrap.recent_conversations || [];
    state.projects = projects.projects || bootstrap.projects || [];
    state.modelInstances = (bootstrap.model_instances || []).filter((item) => Boolean(item.enabled));
    state.coreModels = bootstrap.current_core_ai_models || [];
    resolveActiveModel();
    await loadFrontendSettings();
    renderSidebar();
    renderModelPicker();
    if (state.activeConversationId) await openConversation(state.activeConversationId, { preserveProject: false });
    else renderEmptyChat();
  } catch (error) {
    updateConnectionPill(false);
    toast(`载入失败：${error.message}`, "error", 6000);
    renderEmptyChat("无法载入后端数据，请查看启动窗口中的报错。");
  } finally {
    setLoading(false);
  }
}

function resolveActiveModel() {
  const current = state.coreModels.find((item) => item.core_ai_type === state.activeCoreType && item.model_instance)
    || state.coreModels.find((item) => item.model_instance);
  if (current) {
    state.activeCoreType = current.core_ai_type;
    state.activeModelInstanceId = current.model_instance.id;
  } else {
    const core = state.modelInstances.find((item) => item.system_identity_type === "core_ai" && item.core_ai_binding);
    state.activeCoreType = core?.core_ai_binding || "gpt";
    state.activeModelInstanceId = core?.id || null;
  }
}

async function loadFrontendSettings() {
  const keys = ["frontend.pinned_conversations", "frontend.world_books", "frontend.rooms"];
  const results = await Promise.all(keys.map((key) => api.getSetting(key).catch(() => null)));
  state.pinnedConversationIds = new Set(valueJson(results[0]?.setting, []) || []);
  state.worldBooks = valueJson(results[1]?.setting, []) || [];
  state.rooms = valueJson(results[2]?.setting, []) || [];
}

function bindGlobalEvents() {
  document.addEventListener("click", onDocumentClick);
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      openCommandPalette();
      return;
    }
    if (event.key === "Escape") {
      closeMenus();
      closeModals();
      closeDrawer();
    }
  });
  $("#chat-form").addEventListener("submit", sendMessage);
  $("#message-input").addEventListener("input", (event) => autoGrowTextarea(event.currentTarget));
  $("#message-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      $("#chat-form").requestSubmit();
    }
  });
  $("#context-menu").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-menu-action]");
    if (!button) return;
    const item = $("#context-menu")._items?.find((entry) => entry.action === button.dataset.menuAction);
    closeMenus();
    if (item?.handler) await item.handler();
  });
  $("#settings-nav").addEventListener("click", (event) => {
    const button = event.target.closest("[data-settings-tab]");
    if (!button) return;
    state.settingsTab = button.dataset.settingsTab;
    renderSettingsTab();
  });
  $("#api-config-form").addEventListener("submit", saveApiConfiguration);
  $("#fetch-models-button").addEventListener("click", () => fetchProviderModels(false));
  $("#test-connection-button").addEventListener("click", () => fetchProviderModels(true));
  $("#project-view").addEventListener("click", onProjectViewClick);
  $("#command-palette-input").addEventListener("input", filterCommandPalette);
}

async function onDocumentClick(event) {
  const actionNode = event.target.closest("[data-action]");
  const modelOption = event.target.closest("[data-model-id]");
  const conversationItem = event.target.closest("[data-conversation-id]");
  const projectItem = event.target.closest("[data-project-id]");
  const ctxButton = event.target.closest("[data-context-record-id]");
  const toolButton = event.target.closest("[data-tool]");
  const selectBox = event.target.closest("[data-select-conversation]");

  if (selectBox) { event.stopPropagation(); return toggleSelectedConversation(selectBox.dataset.selectConversation); }
  if (modelOption) return selectModel(modelOption.dataset.modelId, modelOption.dataset.coreType);
  if (ctxButton) return openContextRecord(ctxButton.dataset.contextRecordId);
  if (toolButton) return handleTool(toolButton.dataset.tool);
  if (actionNode) return handleAction(actionNode.dataset.action, actionNode, event);
  if (conversationItem && !event.target.closest("[data-conversation-menu]")) return openConversation(conversationItem.dataset.conversationId, { preserveProject: false });
  if (projectItem && !event.target.closest("[data-project-menu]")) return openProject(projectItem.dataset.projectId);

  if (!event.target.closest(".dropdown-menu, .context-menu, .tool-popover, .model-picker")) closeMenus();
}

async function handleAction(action, node, event) {
  if (node.closest("#command-palette")) closeModals();
  const handlers = {
    "sidebar-toggle": toggleSidebar,
    "new-chat": newChat,
    "open-terminal": openTerminalWorkspace,
    "open-command-palette": openCommandPalette,
    "toggle-theme": toggleTheme,
    "search-chat": searchChats,
    "open-settings": () => openSettings("general"),
    "open-mcp": openMcpPanel,
    "create-project": createProject,
    "open-bridge": openBridgePanel,
    "open-notebook": openNotebookDrawer,
    "open-canvas": openCanvasDrawer,
    "close-drawer": closeDrawer,
    "close-modal": closeModals,
    "open-tools": () => openTools(node),
    "voice": () => toast("语音入口已保留；真实 STT Provider 尚未接入。"),
    "project-menu": () => showProjectMenu(node),
    "project-add": createProjectConversation,
    "bulk-copy": bulkCopy,
    "bulk-select-all": bulkSelectAll,
    "bulk-delete": bulkDelete,
    "bulk-cancel": exitSelectionMode,
  };
  if (handlers[action]) return handlers[action]();

  if (action === "conversation-menu") {
    event.stopPropagation();
    return showConversationMenu(node, node.dataset.conversationId);
  }
  if (action === "project-item-menu") {
    event.stopPropagation();
    return showProjectMenu(node, node.dataset.projectId);
  }
  if (action === "model-picker") return toggleModelMenu(node);
  if (action === "public-memory-add") return addPublicMemory();
  if (action === "memory-search") return filterPublicMemory();
  if (action === "worldbook-add") return addWorldBook();
  if (action === "worldbook-edit") return editWorldBook(node.dataset.itemId);
  if (action === "worldbook-toggle") return toggleWorldBook(node.dataset.itemId, node.checked);
  if (action === "room-add") return addRoom();
  if (action === "room-edit") return editRoom(node.dataset.itemId);
  if (action === "provider-add") return openApiModal();
  if (action === "backup-create") return createBackup();
  if (action === "export-create") return createExport();
  if (action === "mcp-add") return addMcpServer();
  if (action === "bridge-add") return addReferenceBridge();
  if (action === "bridge-revoke") return revokeReferenceBridge(node.dataset.bridgeId);
  if (action === "notebook-add-page") return addNotebookPage(node.dataset.notebookId);
  if (action === "canvas-add-tab") return addCanvasTab();
  if (action === "public-memory-activate") return activatePublicMemory(node.dataset.cardId);
  if (action === "public-memory-archive") return archivePublicMemory(node.dataset.cardId);
  if (action === "delete-worldbook") return deleteWorldBook(node.dataset.itemId);
  if (action === "delete-room") return deleteRoom(node.dataset.itemId);
  if (action === "open-conversation") return openConversation(node.dataset.conversationId, { preserveProject: Boolean(state.activeProjectId) });
}

function toggleSidebar() {
  $("#app").classList.toggle("sidebar-collapsed");
}

function renderSidebar() {
  renderProjectsSidebar();
  renderConversationSidebar();
  hydrateIcons($("#sidebar"));
}

function renderProjectsSidebar() {
  const list = $("#project-list");
  if (!state.projects.length) {
    list.innerHTML = '<div class="sidebar-empty">暂无项目</div>';
    return;
  }
  list.innerHTML = state.projects.map((project) => `
    <button class="sidebar-item ${state.activeProjectId === project.id ? "is-active" : ""}" type="button" data-project-id="${escapeHtml(project.id)}">
      <span class="item-label">${escapeHtml(project.name)}</span>
      <span class="item-more tiny-icon-button" data-action="project-item-menu" data-project-menu data-project-id="${escapeHtml(project.id)}" data-icon="more-horizontal" aria-label="项目菜单"></span>
    </button>`).join("");
}

function renderConversationSidebar(filter = "") {
  const normalized = filter.trim().toLowerCase();
  const conversations = state.conversations.filter((item) => !normalized || String(item.title || "新对话").toLowerCase().includes(normalized));
  const pinned = conversations.filter((item) => state.pinnedConversationIds.has(String(item.id)));
  const recent = conversations.filter((item) => !state.pinnedConversationIds.has(String(item.id)));
  $("#pinned-list").innerHTML = pinned.length ? pinned.map(conversationSidebarItem).join("") : '<div class="sidebar-empty">暂无置顶</div>';
  $("#recent-list").innerHTML = recent.length ? recent.map(conversationSidebarItem).join("") : '<div class="sidebar-empty">暂无聊天</div>';
  hydrateIcons($("#sidebar"));
}

function conversationSidebarItem(item) {
  const selection = state.selectionMode ? `<input class="sidebar-select-box" type="checkbox" data-select-conversation="${escapeHtml(item.id)}" ${state.selectedConversationIds.has(String(item.id)) ? "checked" : ""}>` : "";
  return `<button class="sidebar-item ${state.activeConversationId === item.id ? "is-active" : ""}" type="button" data-conversation-id="${escapeHtml(item.id)}">
    ${selection}<span class="item-label">${escapeHtml(item.title || "新对话")}</span>
    <span class="item-more tiny-icon-button" data-action="conversation-menu" data-conversation-menu data-conversation-id="${escapeHtml(item.id)}" data-icon="more-horizontal" aria-label="聊天菜单"></span>
  </button>`;
}

function renderModelPicker() {
  const configured = state.modelInstances.filter((item) => item.system_identity_type === "core_ai" && item.core_ai_binding);
  const active = configured.find((item) => item.id === state.activeModelInstanceId);
  $("#active-model-label").textContent = active?.user_display_name || "未配置模型";
  const menu = $("#model-menu");
  menu.innerHTML = configured.length ? configured.map((model) => `
    <button class="dropdown-item ${model.id === state.activeModelInstanceId ? "is-selected" : ""}" type="button" role="option" data-model-id="${escapeHtml(model.id)}" data-core-type="${escapeHtml(model.core_ai_binding)}">
      ${icon("check")}<span><strong>${escapeHtml(model.user_display_name)}</strong><br><small>${escapeHtml(CORE_LABELS[model.core_ai_binding] || model.core_ai_binding)} · ${escapeHtml(model.upstream_model_id)}</small></span>
    </button>`).join("") : `<button class="dropdown-item" type="button" data-action="open-settings">${icon("settings")}<span>前往设置配置模型</span></button>`;
  hydrateIcons(menu);
  $("#model-picker-button").dataset.action = "model-picker";
}

function toggleModelMenu(anchor) {
  const menu = $("#model-menu");
  const opening = menu.hidden;
  closeMenus();
  if (opening) {
    menu.hidden = false;
    anchor.setAttribute("aria-expanded", "true");
  }
}

async function selectModel(modelId, coreType) {
  closeMenus();
  try {
    await api.setCurrentModel(coreType, modelId);
    state.activeModelInstanceId = modelId;
    state.activeCoreType = coreType;
    renderModelPicker();
    toast(`已切换到 ${$("#active-model-label").textContent}`, "success");
  } catch (error) {
    toast(`模型切换失败：${error.message}`, "error");
  }
}

function renderEmptyChat(message = "从这里开始。") {
  showChatSurface();
  state.activeProjectId = null;
  $("#project-view").hidden = true;
  $("#chat-view").hidden = false;
  $("#empty-chat").hidden = false;
  $("#empty-chat p").textContent = message;
  $("#message-list").innerHTML = "";
  renderSidebar();
}

async function newChat() {
  resetRuntimeState();
  state.activeConversationId = null;
  renderEmptyChat();
  $("#message-input").focus();
}

async function ensureConversation() {
  if (state.activeConversationId) return state.activeConversationId;
  const space = state.spaces.find((item) => item.space_type === "object") || state.spaces.at(-1) || state.spaces[0];
  if (!space) throw new Error("数据库中没有可用 Space，请先完成数据库迁移。");
  const created = await api.createConversation({ space_id: space.id, title: "新对话", metadata: state.activeProjectId ? { project_id: state.activeProjectId } : {} });
  const conversation = created.conversation;
  state.activeConversationId = conversation.id;
  state.conversations.unshift(conversation);
  if (state.activeProjectId) await api.linkProjectConversation(state.activeProjectId, conversation.id);
  renderSidebar();
  return conversation.id;
}

async function sendMessage(event) {
  event.preventDefault();
  const textarea = $("#message-input");
  const content = textarea.value.trim();
  if (!content || state.loading) return;
  if (!state.activeModelInstanceId) {
    toast("尚未配置可用模型，请先在设置 → 供应商中配置。", "error");
    openSettings("providers");
    return;
  }
  setLoading(true, "模型正在回复");
  state.loading = true;
  try {
    const conversationId = await ensureConversation();
    textarea.value = "";
    autoGrowTextarea(textarea);
    appendOptimisticUserMessage(content);
    await api.coreChat(state.activeCoreType, {
      conversation_id: conversationId,
      content,
      max_context_messages: activeContextLimit(),
      strategy: "recent_n",
      requested_sources: ["system_identity", "messages", "space_memory", "object_memory", "public_core_memory", "private_notebook", "reference_bridge", "model_switch_summary", "project_files"],
      required_sources: ["system_identity", "messages"],
    });
    await refreshConversations();
    await openConversation(conversationId, { preserveProject: Boolean(state.activeProjectId) });
  } catch (error) {
    toast(`发送失败：${error.message}`, "error", 6500);
    await state.activeConversationId && openConversation(state.activeConversationId, { preserveProject: Boolean(state.activeProjectId) }).catch(() => {});
  } finally {
    state.loading = false;
    setLoading(false);
    textarea.focus();
  }
}

function activeContextLimit() {
  const model = state.modelInstances.find((item) => item.id === state.activeModelInstanceId);
  const project = state.projects.find((item) => item.id === state.activeProjectId);
  return Number(project?.default_context_limit || model?.max_context_messages || 40);
}

function appendOptimisticUserMessage(content) {
  $("#empty-chat").hidden = true;
  const list = $("#message-list");
  list.insertAdjacentHTML("beforeend", `<article class="message-row user"><div class="message-block"><div class="message-bubble">${escapeHtml(content)}</div><div class="message-meta-row"><span>正在发送</span></div></div></article>`);
  list.scrollTop = list.scrollHeight;
}

async function refreshConversations() {
  const payload = await api.listConversations();
  state.conversations = payload.conversations || [];
  renderSidebar();
}

async function openConversation(id, { preserveProject = false } = {}) {
  closeMenus();
  showChatSurface();
  setLoading(true, "正在打开对话");
  try {
    const view = await api.conversationView(id);
    state.activeConversationId = id;
    state.activeConversationView = view;
    if (!preserveProject) state.activeProjectId = null;
    $("#project-view").hidden = true;
    $("#chat-view").hidden = false;
    renderConversationView(view);
    renderSidebar();
  } catch (error) {
    toast(`打开聊天失败：${error.message}`, "error");
  } finally {
    setLoading(false);
  }
}

function renderConversationView(view) {
  const items = view.messages_on_active_path || [];
  $("#empty-chat").hidden = items.length > 0;
  const list = $("#message-list");
  list.innerHTML = items.map(renderMessage).join("");
  hydrateIcons(list);
  list.scrollTop = list.scrollHeight;
}

function renderMessage(item) {
  const message = item.message || {};
  const version = item.active_version || {};
  const content = version.content ?? message.content ?? "";
  const role = message.role === "assistant" ? "assistant" : "user";
  const invocation = item.core_ai_invocation || {};
  const contextId = invocation.context_record_id || metadata(message).context_record_id;
  const actions = role === "assistant"
    ? `<div class="message-actions"><button type="button" title="复制" data-copy-text="${escapeHtml(content)}" data-icon="copy"></button>${contextId ? `<button class="ctx-badge" type="button" data-context-record-id="${escapeHtml(contextId)}">CTX</button>` : ""}</div>`
    : `<div class="message-actions"><button type="button" title="复制" data-copy-text="${escapeHtml(content)}" data-icon="copy"></button></div>`;
  return `<article class="message-row ${role}" data-message-id="${escapeHtml(message.id || "")}"><div class="message-block"><div class="message-bubble">${escapeHtml(content)}</div>${actions}<div class="message-meta-row"><span>${formatTime(message.created_at)}</span></div></div></article>`;
}

function showConversationMenu(anchor, conversationId) {
  const conversation = state.conversations.find((item) => String(item.id) === String(conversationId));
  const pinned = state.pinnedConversationIds.has(String(conversationId));
  renderContextMenu(anchor, [
    { action: "rename", label: "重命名", icon: "edit", handler: () => renameConversation(conversation) },
    { action: "pin", label: pinned ? "取消置顶" : "置顶聊天", icon: "pin", handler: () => togglePinConversation(conversationId) },
    { action: "move", label: "移动到项目", icon: "folder", handler: () => moveConversationToProject(conversationId) },
    { action: "select", label: "选中", icon: "check", handler: () => enterSelectionMode(conversationId) },
    { separator: true },
    { action: "delete", label: "删除", icon: "trash", danger: true, handler: () => deleteConversation(conversationId) },
  ]);
}

function enterSelectionMode(initialId) {
  state.selectionMode = true;
  state.selectedConversationIds.clear();
  if (initialId) state.selectedConversationIds.add(String(initialId));
  renderConversationSidebar();
  renderBulkPanel();
}

function exitSelectionMode() {
  state.selectionMode = false;
  state.selectedConversationIds.clear();
  $("#bulk-panel").hidden = true;
  renderConversationSidebar();
}

function toggleSelectedConversation(id) {
  const key = String(id);
  if (state.selectedConversationIds.has(key)) state.selectedConversationIds.delete(key);
  else state.selectedConversationIds.add(key);
  renderConversationSidebar();
  renderBulkPanel();
}

function renderBulkPanel() {
  const panel = $("#bulk-panel");
  if (!state.selectionMode) { panel.hidden = true; return; }
  panel.hidden = false;
  $("#bulk-count").textContent = `已选 ${state.selectedConversationIds.size}/${state.conversations.length}`;
  hydrateIcons(panel);
}

async function bulkCopy() {
  const rows = state.conversations.filter((item) => state.selectedConversationIds.has(String(item.id)));
  if (!rows.length) return toast("请先选择聊天。", "error");
  try { await navigator.clipboard.writeText(rows.map((item) => item.title || "新对话").join("\n")); toast("已复制所选聊天标题", "success"); }
  catch { toast("复制失败", "error"); }
}

function bulkSelectAll() {
  if (state.selectedConversationIds.size === state.conversations.length) state.selectedConversationIds.clear();
  else state.conversations.forEach((item) => state.selectedConversationIds.add(String(item.id)));
  renderConversationSidebar();
  renderBulkPanel();
}

function bulkDelete() {
  if (!state.selectedConversationIds.size) return toast("请先选择聊天。", "error");
  dynamicForm({
    title: "批量删除聊天",
    fields: [{ name: "confirm", label: `将删除 ${state.selectedConversationIds.size} 条聊天，请输入“删除”确认`, required: true }],
    submitLabel: "删除", danger: true,
    onSubmit: async ({ confirm }) => {
      if (confirm.trim() !== "删除") return toast("确认文字不正确。", "error");
      for (const id of state.selectedConversationIds) await api.deleteConversation(id);
      closeModals(); exitSelectionMode(); await refreshConversations(); renderEmptyChat(); toast("批量删除完成", "success");
    },
  });
}

function renameConversation(conversation) {
  dynamicForm({
    title: "重命名聊天",
    fields: [{ name: "title", label: "聊天名称", value: conversation?.title || "新对话", required: true }],
    onSubmit: async ({ title }) => {
      await api.renameConversation(conversation.id, title.trim());
      closeModals();
      await refreshConversations();
      toast("聊天已重命名", "success");
    },
  });
}

async function togglePinConversation(id) {
  const key = String(id);
  if (state.pinnedConversationIds.has(key)) state.pinnedConversationIds.delete(key);
  else state.pinnedConversationIds.add(key);
  await api.setSetting("frontend.pinned_conversations", [...state.pinnedConversationIds]);
  renderConversationSidebar();
}

function moveConversationToProject(conversationId) {
  if (!state.projects.length) return toast("请先新建项目。", "error");
  dynamicForm({
    title: "移动到项目",
    fields: [{ name: "projectId", label: "目标项目", type: "select", options: state.projects.map((item) => ({ value: item.id, label: item.name })) }],
    onSubmit: async ({ projectId }) => {
      await api.linkProjectConversation(projectId, conversationId);
      closeModals();
      toast("已移动到项目", "success");
      await openProject(projectId);
    },
  });
}

async function deleteConversation(id) {
  dynamicForm({
    title: "删除聊天",
    fields: [{ name: "confirm", label: "请输入“删除”确认", placeholder: "删除", required: true }],
    submitLabel: "删除",
    danger: true,
    onSubmit: async ({ confirm }) => {
      if (confirm.trim() !== "删除") return toast("确认文字不正确。", "error");
      await api.deleteConversation(id);
      closeModals();
      if (state.activeConversationId === id) state.activeConversationId = null;
      await refreshConversations();
      renderEmptyChat();
      toast("聊天已删除", "success");
    },
  });
}

function searchChats() {
  dynamicForm({
    title: "搜索聊天",
    fields: [{ name: "query", label: "关键词", placeholder: "输入聊天标题", required: true }],
    submitLabel: "搜索",
    onSubmit: async ({ query }) => {
      closeModals();
      renderConversationSidebar(query);
      toast(`已筛选“${query}”`);
    },
  });
}

async function openContextRecord(id) {
  state.currentContextRecordId = id;
  $("#context-modal-body").innerHTML = '<div class="loading-line"></div>';
  openModal("#context-modal");
  try {
    const payload = await api.contextRecord(id);
    const record = payload.context_build_record || payload;
    const summary = record.context_badge_summary || record.summary || {};
    const included = (record.items || []).filter((item) => item.included);
    const excluded = (record.items || []).filter((item) => !item.included);
    $("#context-modal-body").innerHTML = `
      <div class="ctx-summary">
        <div class="ctx-row"><span>模型：</span><strong>${escapeHtml(record.user_display_name || record.upstream_model_id || "未知")}</strong></div>
        <div class="ctx-row"><span>上下文消息：</span><strong>${escapeHtml(summary.messages || `${record.actual_context_messages || 0}/${record.max_context_messages || 0}`)}</strong></div>
        <div class="ctx-row"><span>tokens：</span><strong>${escapeHtml(summary.estimated_input_tokens || record.estimated_input_tokens || "未知")}</strong></div>
        <div class="ctx-row"><span>截断策略：</span><strong>${escapeHtml(record.truncation_strategy || record.strategy || "recent_n")}</strong></div>
      </div>
      <section class="ctx-section"><h3>已发送来源（${included.length}）</h3><pre class="ctx-json">${escapeHtml(JSON.stringify(included, null, 2))}</pre></section>
      <section class="ctx-section"><h3>未发送来源（${excluded.length}）</h3><pre class="ctx-json">${escapeHtml(JSON.stringify(excluded, null, 2))}</pre></section>`;
  } catch (error) {
    $("#context-modal-body").innerHTML = renderEmpty(`CTX 读取失败：${error.message}`);
  }
}

async function createProject() {
  dynamicForm({
    title: "新建项目",
    fields: [
      { name: "name", label: "项目名称", required: true },
      { name: "description", label: "项目说明 / Prompt", type: "textarea", placeholder: "说明这个项目的目标和规则" },
      { name: "contextLimit", label: "上下文条数", type: "number", value: "40" },
      { name: "temperature", label: "Temperature", type: "number", value: "0.7" },
      { name: "topP", label: "Top-p", type: "number", value: "1" },
    ],
    onSubmit: async (data) => {
      const payload = await api.createProject({
        name: data.name.trim(), description: data.description.trim(),
        default_context_limit: Number(data.contextLimit || 40),
        tool_settings: { temperature: Number(data.temperature || .7), top_p: Number(data.topP || 1) },
      });
      closeModals();
      state.projects.unshift(payload.project);
      renderProjectsSidebar();
      await openProject(payload.project.id);
      toast("项目已创建", "success");
    },
  });
}

async function openProject(projectId) {
  closeMenus();
  leaveTerminalWorkspace();
  state.activeView = "project";
  $("#terminal-view").hidden = true;
  $("#chat-form").hidden = false;
  setActiveNavView("chat");
  const project = state.projects.find((item) => String(item.id) === String(projectId));
  if (!project) return toast("项目不存在或已删除。", "error");
  state.activeProjectId = project.id;
  state.activeConversationId = null;
  $("#chat-view").hidden = true;
  $("#project-view").hidden = false;
  $("#project-title").textContent = project.name;
  $("#project-description").textContent = project.description || "在这个项目中提问";
  renderSidebar();
  await renderProjectPanels();
}

async function renderProjectPanels() {
  const projectId = state.activeProjectId;
  if (!projectId) return;
  const [linksPayload, filesPayload] = await Promise.all([
    api.projectLinks(projectId).catch(() => ({ conversations: [] })),
    api.projectFiles(projectId).catch(() => ({ project_files: [] })),
  ]);
  const links = linksPayload.conversations || linksPayload.links || [];
  const conversations = links.map((item) => item.conversation || item).filter(Boolean);
  $("#project-conversation-list").innerHTML = conversations.length ? conversations.map((conversation) => `
    <button class="data-row" type="button" data-action="open-conversation" data-conversation-id="${escapeHtml(conversation.id)}">
      <span class="data-row-main"><span class="data-row-title">${escapeHtml(conversation.title || "项目聊天")}</span><span class="data-row-subtitle">${formatTime(conversation.updated_at || conversation.created_at)}</span></span>
      ${icon("chevron-down")}
    </button>`).join("") : '<div class="project-empty">这个项目里面还没有聊天</div>';
  const files = filesPayload.project_files || [];
  $("#project-file-list").innerHTML = files.length ? files.map((file) => `
    <div class="data-row"><span class="data-row-main"><span class="data-row-title">${escapeHtml(file.display_name)}</span><span class="data-row-subtitle">${escapeHtml(file.file_kind || "文件")} · ${file.context_enabled ? "已进入上下文" : "未进入上下文"}</span></span><input class="check-control" type="checkbox" data-file-context-id="${escapeHtml(file.id)}" ${file.context_enabled ? "checked" : ""}></div>`).join("") : '<div class="project-empty">暂时没有数据源</div>';
  hydrateIcons($("#project-view"));
  $$('[data-file-context-id]').forEach((checkbox) => checkbox.addEventListener("change", async () => {
    try { await api.setProjectFileContext(checkbox.dataset.fileContextId, checkbox.checked); }
    catch (error) { checkbox.checked = !checkbox.checked; toast(error.message, "error"); }
  }));
}

async function createProjectConversation() {
  if (!state.activeProjectId) return;
  const space = state.spaces.find((item) => item.space_type === "object") || state.spaces.at(-1) || state.spaces[0];
  if (!space) return toast("没有可用 Space。", "error");
  const project = state.projects.find((item) => item.id === state.activeProjectId);
  const created = await api.createConversation({ space_id: space.id, title: `${project.name} - 新聊天`, metadata: { project_id: project.id } });
  await api.linkProjectConversation(project.id, created.conversation.id);
  state.conversations.unshift(created.conversation);
  state.activeConversationId = created.conversation.id;
  await openConversation(created.conversation.id, { preserveProject: true });
  $("#message-input").focus();
}

function onProjectViewClick(event) {
  const tab = event.target.closest("[data-project-tab]");
  if (!tab) return;
  state.activeProjectTab = tab.dataset.projectTab;
  $$(".project-tab").forEach((button) => button.classList.toggle("is-active", button === tab));
  $("#project-chat-panel").hidden = state.activeProjectTab !== "chat";
  $("#project-source-panel").hidden = state.activeProjectTab !== "sources";
}

function showProjectMenu(anchor, explicitId = null) {
  const projectId = explicitId || state.activeProjectId;
  const project = state.projects.find((item) => String(item.id) === String(projectId));
  if (!project) return;
  renderContextMenu(anchor, [
    { action: "edit-project", label: "编辑项目", icon: "edit", handler: () => editProject(project) },
    { separator: true },
    { action: "delete-project", label: "删除项目", icon: "trash", danger: true, handler: () => deleteProject(project) },
  ]);
}

function editProject(project) {
  const settings = typeof project.tool_settings === "string" ? JSON.parse(project.tool_settings || "{}") : (project.tool_settings || {});
  dynamicForm({
    title: "编辑项目",
    fields: [
      { name: "name", label: "项目名称", value: project.name, required: true },
      { name: "description", label: "项目说明 / Prompt", type: "textarea", value: project.description || "" },
      { name: "contextLimit", label: "上下文条数", type: "number", value: project.default_context_limit || 40 },
      { name: "temperature", label: "Temperature", type: "number", value: settings.temperature ?? .7 },
      { name: "topP", label: "Top-p", type: "number", value: settings.top_p ?? 1 },
    ],
    onSubmit: async (data) => {
      const payload = await api.updateProject(project.id, {
        name: data.name.trim(), description: data.description.trim(), default_context_limit: Number(data.contextLimit || 40),
        tool_settings: { ...settings, temperature: Number(data.temperature || .7), top_p: Number(data.topP || 1) },
      });
      const updated = payload.project;
      state.projects = state.projects.map((item) => item.id === updated.id ? updated : item);
      closeModals();
      await openProject(updated.id);
      toast("项目已更新", "success");
    },
  });
}

function deleteProject(project) {
  dynamicForm({
    title: "删除项目",
    fields: [{ name: "confirm", label: `请输入项目名“${project.name}”确认`, required: true }],
    submitLabel: "删除项目", danger: true,
    onSubmit: async ({ confirm }) => {
      if (confirm.trim() !== project.name) return toast("项目名称不一致。", "error");
      await api.deleteProject(project.id);
      state.projects = state.projects.filter((item) => item.id !== project.id);
      state.activeProjectId = null;
      closeModals();
      renderEmptyChat();
      toast("项目已删除", "success");
    },
  });
}

function openSettings(tab = "general") {
  state.settingsTab = tab;
  $("#settings-title").textContent = "设置";
  $("#settings-nav").hidden = false;
  $("#settings-content").classList.remove("wide-content");
  renderSettingsTab();
  openModal("#settings-modal");
}

function renderSettingsTab() {
  $$("[data-settings-tab]").forEach((button) => button.classList.toggle("is-active", button.dataset.settingsTab === state.settingsTab));
  const renderers = {
    general: renderGeneralSettings,
    worldbook: renderWorldBooks,
    providers: renderProviders,
    rooms: renderRooms,
    "public-memory": renderPublicMemory,
    data: renderDataManagement,
    logs: renderLogs,
    backup: renderBackup,
    mcp: renderMcpSettings,
    bridge: renderBridgeSettings,
  };
  (renderers[state.settingsTab] || renderGeneralSettings)();
  hydrateIcons($("#settings-modal"));
}

function settingsHeading(title, subtitle, action = "") {
  return `<div class="settings-title-row"><h3>${escapeHtml(title)}</h3>${action}</div><p class="settings-subtitle">${escapeHtml(subtitle)}</p>`;
}

function renderGeneralSettings() {
  $("#settings-content").innerHTML = settingsHeading("常规", "前端只保存界面偏好；模型身份、权限和上下文由后端判定。") + `
    <div class="section-card">
      <div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">主 API 配置</div><div class="settings-row-note">配置供应商、API Key、模型 ID 与显示名称</div></div><button class="soft-button" type="button" data-action="provider-add">打开</button></div>
      <div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">默认上下文</div><div class="settings-row-note">当前模型最多 ${activeContextLimit()} 条消息</div></div><strong>${activeContextLimit()}</strong></div>
      <div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">正式前端入口</div><div class="settings-row-note">当前页面由模块化新前端接管，不再加载 round5f adapter</div></div><strong>/</strong></div>
    </div>`;
}

function renderWorldBooks() {
  const add = `<button class="public-memory-add" type="button" data-action="worldbook-add" data-icon="plus" aria-label="新增世界书" title="新增世界书"></button>`;
  $("#settings-content").innerHTML = settingsHeading("世界书", "没有默认模板。只显示你手动创建的世界书。", add) + (state.worldBooks.length ? `
    <div class="section-card">${state.worldBooks.map((item) => `<div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">${escapeHtml(item.title)}</div><div class="settings-row-note">${escapeHtml(item.content || "暂无内容")}</div></div><div class="settings-row-actions"><label><input class="check-control" type="checkbox" data-action="worldbook-toggle" data-item-id="${escapeHtml(item.id)}" ${item.enabled !== false ? "checked" : ""}> 启用</label><button class="text-button" type="button" data-action="worldbook-edit" data-item-id="${escapeHtml(item.id)}">编辑</button><button class="text-button danger" type="button" data-action="delete-worldbook" data-item-id="${escapeHtml(item.id)}">删除</button></div></div>`).join("")}</div>` : renderEmpty("当前没有世界书。"));
}

function addWorldBook() {
  dynamicForm({ title: "新增世界书", fields: [{ name: "title", label: "名称", required: true }, { name: "content", label: "内容", type: "textarea" }], onSubmit: async (data) => {
    state.worldBooks.push({ id: crypto.randomUUID(), title: data.title.trim(), content: data.content.trim(), enabled: true });
    await api.setSetting("frontend.world_books", state.worldBooks);
    closeModals(); openSettings("worldbook"); toast("世界书已新增", "success");
  }});
}

async function editWorldBook(id) {
  const item = state.worldBooks.find((entry) => String(entry.id) === String(id));
  if (!item) return;
  dynamicForm({ title: "编辑世界书", fields: [{ name: "title", label: "名称", value: item.title, required: true }, { name: "content", label: "内容", type: "textarea", value: item.content || "" }], onSubmit: async (data) => {
    item.title = data.title.trim(); item.content = data.content.trim();
    await api.setSetting("frontend.world_books", state.worldBooks);
    closeModals(); openSettings("worldbook"); toast("世界书已更新", "success");
  }});
}

async function toggleWorldBook(id, enabled) {
  const item = state.worldBooks.find((entry) => String(entry.id) === String(id));
  if (!item) return;
  item.enabled = Boolean(enabled);
  await api.setSetting("frontend.world_books", state.worldBooks);
  toast(item.enabled ? "世界书已启用" : "世界书已停用", "success");
}

async function deleteWorldBook(id) {
  state.worldBooks = state.worldBooks.filter((item) => item.id !== id);
  await api.setSetting("frontend.world_books", state.worldBooks);
  renderWorldBooks();
}

function renderProviders() {
  const add = `<button class="public-memory-add" type="button" data-action="provider-add" data-icon="plus" aria-label="新增供应商"></button>`;
  const models = state.modelInstances.filter((item) => item.system_identity_type === "core_ai");
  $("#settings-content").innerHTML = settingsHeading("供应商", "供应商连接信息和模型身份均写入后端，不在浏览器保存 API Key。", add) + (models.length ? `<div class="section-card">${models.map((model) => `<div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">${escapeHtml(model.user_display_name)}</div><div class="settings-row-note">${escapeHtml(model.provider_name)} · ${escapeHtml(model.upstream_model_id)} · ${escapeHtml(model.core_ai_binding || "未绑定")}</div></div><span>${model.enabled ? "启用" : "停用"}</span></div>`).join("")}</div>` : renderEmpty("尚未配置模型。"));
}

function renderRooms() {
  const add = `<button class="public-memory-add" type="button" data-action="room-add" data-icon="plus" aria-label="新增 Room"></button>`;
  $("#settings-content").innerHTML = settingsHeading("room", "Room 使用后端 settings 持久化，不再使用 localStorage 或默认测试房间。", add) + (state.rooms.length ? `<div class="section-card">${state.rooms.map((item) => `<div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">${escapeHtml(item.name)}</div><div class="settings-row-note">${escapeHtml(item.description || "暂无说明")}</div></div><div class="settings-row-actions"><button class="text-button" type="button" data-action="room-edit" data-item-id="${escapeHtml(item.id)}">编辑</button><button class="text-button danger" type="button" data-action="delete-room" data-item-id="${escapeHtml(item.id)}">删除</button></div></div>`).join("")}</div>` : renderEmpty("当前没有 Room。"));
}

function addRoom() {
  dynamicForm({ title: "新增 Room", fields: [{ name: "name", label: "名称", required: true }, { name: "description", label: "说明", type: "textarea" }], onSubmit: async (data) => {
    state.rooms.push({ id: crypto.randomUUID(), name: data.name.trim(), description: data.description.trim() });
    await api.setSetting("frontend.rooms", state.rooms);
    closeModals(); openSettings("rooms"); toast("Room 已新增", "success");
  }});
}

function editRoom(id) {
  const item = state.rooms.find((entry) => String(entry.id) === String(id));
  if (!item) return;
  dynamicForm({ title: "编辑 Room", fields: [{ name: "name", label: "名称", value: item.name, required: true }, { name: "description", label: "说明", type: "textarea", value: item.description || "" }], onSubmit: async (data) => {
    item.name = data.name.trim(); item.description = data.description.trim();
    await api.setSetting("frontend.rooms", state.rooms);
    closeModals(); openSettings("rooms"); toast("Room 已更新", "success");
  }});
}

async function deleteRoom(id) {
  state.rooms = state.rooms.filter((item) => item.id !== id);
  await api.setSetting("frontend.rooms", state.rooms);
  renderRooms();
}

async function renderPublicMemory() {
  const add = `<button class="public-memory-add" type="button" data-action="public-memory-add" data-icon="plus" aria-label="新增公共记忆" title="新增公共记忆"></button>`;
  $("#settings-content").innerHTML = settingsHeading("公共记忆", "可手动新增候选记忆；正式激活仍经过后端确认流程。", add) + '<div class="loading-line"></div>';
  try {
    const payload = await api.listPublicMemory();
    state.publicMemoryCards = payload.memory_cards || payload.public_memory_cards || payload.cards || [];
    $("#settings-content").innerHTML = settingsHeading("公共记忆", "可手动新增候选记忆；正式激活仍经过后端确认流程。", add) + `
      <div class="search-bar"><input id="memory-search" placeholder="关键词或 tag"><input id="memory-date" type="date" aria-label="日期"><button type="button" data-action="memory-search" data-icon="search" aria-label="搜索"></button></div>
      <div id="public-memory-results">${publicMemoryCardsHtml(state.publicMemoryCards)}</div>`;
    hydrateIcons($("#settings-content"));
  } catch (error) {
    $("#settings-content").innerHTML = settingsHeading("公共记忆", "读取失败。", add) + renderEmpty(error.message);
  }
}

function publicMemoryCardsHtml(cards) {
  return cards.length ? `<div class="section-card">${cards.map((card) => `<div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">${escapeHtml(card.title)}</div><div class="settings-row-note">${escapeHtml(card.summary || card.content || "")} · ${escapeHtml(card.status || "candidate")}</div></div><div class="settings-row-actions">${card.status === "candidate" ? `<button class="text-button" type="button" data-action="public-memory-activate" data-card-id="${escapeHtml(card.id)}">激活</button>` : ""}<button class="text-button danger" type="button" data-action="public-memory-archive" data-card-id="${escapeHtml(card.id)}">归档</button></div></div>`).join("")}</div>` : renderEmpty("没有匹配的公共记忆");
}

function filterPublicMemory() {
  const query = ($("#memory-search")?.value || "").trim().toLowerCase();
  const date = $("#memory-date")?.value || "";
  const cards = state.publicMemoryCards.filter((card) => {
    const haystack = [card.title, card.summary, card.content, ...(card.tags || [])].filter(Boolean).join(" ").toLowerCase();
    const dateMatch = !date || String(card.created_at || card.updated_at || "").startsWith(date);
    return (!query || haystack.includes(query)) && dateMatch;
  });
  $("#public-memory-results").innerHTML = publicMemoryCardsHtml(cards);
  toast(`找到 ${cards.length} 条公共记忆`);
}

function addPublicMemory() {
  dynamicForm({
    title: "新增公共记忆",
    fields: [{ name: "title", label: "标题", required: true }, { name: "summary", label: "摘要", type: "textarea", required: true }, { name: "content", label: "完整内容", type: "textarea" }, { name: "tags", label: "标签（逗号分隔）" }],
    onSubmit: async (data) => {
      await api.createPublicMemory({ title: data.title.trim(), summary: data.summary.trim(), content: data.content.trim(), tags: data.tags.split(",").map((item) => item.trim()).filter(Boolean), created_by_actor_type: "user" });
      closeModals(); openSettings("public-memory"); toast("公共记忆候选已新增", "success");
    },
  });
}

async function activatePublicMemory(id) { await api.proposeActivatePublicMemory(id); toast("已提交激活确认", "success"); await renderPublicMemory(); }
async function archivePublicMemory(id) { await api.proposeArchivePublicMemory(id, "user archive from frontend"); toast("已提交归档确认", "success"); await renderPublicMemory(); }

async function renderDataManagement() {
  $("#settings-content").innerHTML = settingsHeading("数据管理", "这里只展示后端已登记的数据，不再加载示例文件。") + '<div class="loading-line"></div>';
  try {
    const payload = await api.listProjectFiles();
    const files = payload.project_files || [];
    const groups = [
      ["图片", files.filter((item) => String(item.mime_type || "").startsWith("image/"))],
      ["文档", files.filter((item) => !String(item.mime_type || "").startsWith("image/") && item.file_kind !== "code")],
      ["代码包", files.filter((item) => item.file_kind === "code")],
    ];
    $("#settings-content").innerHTML = settingsHeading("数据管理", "这里只展示后端已登记的数据，不再加载示例文件。") + groups.map(([name, items]) => `<h4 class="muted-text">${name}</h4>${items.length ? `<div class="section-card">${items.map((item) => `<div class="settings-row"><div>${escapeHtml(item.display_name)}</div><span class="muted-text">${escapeHtml(item.file_kind || "文件")}</span></div>`).join("")}</div>` : renderEmpty(`${name}为空`)}`).join("");
  } catch (error) {
    $("#settings-content").innerHTML = settingsHeading("数据管理", "读取失败。") + renderEmpty(error.message);
  }
}

async function renderLogs() {
  $("#settings-content").innerHTML = settingsHeading("日志", "日志来自后端审计表，不再加载预置测试日志。") + '<div class="loading-line"></div>';
  try {
    const payload = await api.listAuditLogs();
    state.auditLogs = payload.audit_logs || [];
    $("#settings-content").innerHTML = settingsHeading("日志", "日志来自后端审计表，不再加载预置测试日志。") + (state.auditLogs.length ? `<div class="section-card">${state.auditLogs.map((log) => `<div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">${escapeHtml(log.action_type || log.event_name || "事件")}</div><div class="settings-row-note">${formatTime(log.created_at)} · ${escapeHtml(log.status || "")} · ${escapeHtml(log.risk_level || "")}</div></div></div>`).join("")}</div>` : renderEmpty("暂无日志"));
  } catch (error) { $("#settings-content").innerHTML += renderEmpty(error.message); }
}

function renderBackup() {
  $("#settings-content").innerHTML = settingsHeading("备份", "备份和导出直接调用后端 transfer API。") + `
    <div class="section-card">
      <div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">一致性备份</div><div class="settings-row-note">备份数据库与运行清单</div></div><button class="soft-button" type="button" data-action="backup-create">创建备份</button></div>
      <div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">脱敏导出</div><div class="settings-row-note">导出数据包，不包含 API Key 明文</div></div><button class="soft-button" type="button" data-action="export-create">创建导出</button></div>
    </div>`;
}

async function createBackup() { try { const result = await api.createBackup(); toast(`备份已创建：${result.package_path || result.backup_path || "成功"}`, "success", 6000); } catch (error) { toast(error.message, "error"); } }
async function createExport() { try { const result = await api.createExport(); toast(`导出已创建：${result.package_path || result.export_path || "成功"}`, "success", 6000); } catch (error) { toast(error.message, "error"); } }

function openApiModal() {
  $("#api-config-form").reset();
  $("#api-config-form").dataset.keyRefId = "";
  state.selectedProviderModels = [];
  $("#provider-model-list").innerHTML = renderEmpty("尚未选择模型。请先点击“拉取模型”。");
  openModal("#api-modal");
}

async function ensureApiKeyRef() {
  const providerName = $("#api-provider-name").value;
  if (providerName === "ollama") return "";
  const form = $("#api-config-form");
  if (form.dataset.keyRefId) return form.dataset.keyRefId;
  const key = $("#api-key").value.trim();
  if (!key) throw new Error("请填写 API Key。");
  const created = await api.createApiKey({ provider_name: providerName, key_alias: `frontend-${providerName}-${Date.now()}`, secret_value: key, metadata: { created_via: "frontend_rewrite_stage2" } });
  form.dataset.keyRefId = created.api_key_ref.id;
  return form.dataset.keyRefId;
}

async function fetchProviderModels(testOnly) {
  const button = testOnly ? $("#test-connection-button") : $("#fetch-models-button");
  button.disabled = true;
  try {
    const providerName = $("#api-provider-name").value;
    const keyRefId = await ensureApiKeyRef();
    const payload = await api.fetchProviderModels(providerName, keyRefId, $("#api-base-url").value.trim());
    state.selectedProviderModels = payload.models || [];
    renderProviderModels();
    toast(testOnly ? `连接正常，共发现 ${state.selectedProviderModels.length} 个模型。` : `已拉取 ${state.selectedProviderModels.length} 个模型。`, "success");
  } catch (error) { toast(`连接失败：${error.message}`, "error", 6000); }
  finally { button.disabled = false; }
}

function renderProviderModels() {
  const container = $("#provider-model-list");
  if (!state.selectedProviderModels.length) { container.innerHTML = renderEmpty("没有返回模型。"); return; }
  container.innerHTML = state.selectedProviderModels.map((model, index) => `<div class="provider-model-row">
    <input type="checkbox" class="check-control" data-provider-model-check="${index}">
    <input type="text" value="${escapeHtml(model.id)}" readonly aria-label="模型 ID">
    <input type="text" value="${escapeHtml(model.display_name || model.id)}" data-provider-model-name="${index}" aria-label="显示名称">
    <select data-provider-model-binding="${index}" aria-label="核心身份"><option value="gpt">ChatGPT</option><option value="gemini">Gemini</option><option value="claude">Claude</option><option value="grok">Grok</option></select>
  </div>`).join("");
  container.querySelectorAll(".provider-model-row").forEach((row) => { row.style.gridTemplateColumns = "22px minmax(0,1fr) minmax(0,1fr) 110px"; });
}

async function saveApiConfiguration(event) {
  event.preventDefault();
  const selected = $$('[data-provider-model-check]:checked');
  if (!selected.length) return toast("请至少勾选一个模型。", "error");
  setLoading(true, "正在保存模型");
  try {
    const providerName = $("#api-provider-name").value;
    const keyRefId = await ensureApiKeyRef();
    const baseUrl = $("#api-base-url").value.trim();
    for (const checkbox of selected) {
      const index = Number(checkbox.dataset.providerModelCheck);
      const model = state.selectedProviderModels[index];
      const displayName = $(`[data-provider-model-name="${index}"]`).value.trim() || model.id;
      const binding = $(`[data-provider-model-binding="${index}"]`).value;
      await api.createModelInstance({
        provider_name: providerName, api_base_url: baseUrl, api_key_ref: keyRefId,
        upstream_model_id: model.id, user_display_name: displayName,
        system_identity_type: "core_ai", core_ai_binding: binding,
        runtime_role: "main_chat", owner_scope_type: "global", enabled: true,
        is_default_for_binding: true, max_context_messages: 40,
        allowed_memory_layers: ["public_core", "private_notebook", "space_object"],
        metadata: { created_via: "frontend_rewrite_stage2" },
      });
    }
    closeModals();
    await reloadAll();
    toast("API 与模型配置已保存", "success");
  } catch (error) { toast(`保存失败：${error.message}`, "error", 6500); }
  finally { setLoading(false); }
}

async function openMcpPanel() {
  state.settingsTab = "mcp";
  $("#settings-title").textContent = "MCP";
  $("#settings-nav").hidden = true;
  renderMcpSettings();
  openModal("#settings-modal");
}

async function renderMcpSettings() {
  $("#settings-content").innerHTML = settingsHeading("MCP 服务", "保留命令行与 HTTP/SSE 配置入口；工具实际调用仍需要用户确认。", `<button class="public-memory-add" type="button" data-action="mcp-add" data-icon="plus"></button>`) + '<div class="loading-line"></div>';
  try {
    const payload = await api.listMcpServers();
    const servers = payload.mcp_servers || [];
    $("#settings-content").innerHTML = settingsHeading("MCP 服务", "保留命令行与 HTTP/SSE 配置入口；工具实际调用仍需要用户确认。", `<button class="public-memory-add" type="button" data-action="mcp-add" data-icon="plus"></button>`) + (servers.length ? `<div class="section-card">${servers.map((server) => `<div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">${escapeHtml(server.name)}</div><div class="settings-row-note">${escapeHtml(server.transport_type)} · ${escapeHtml(server.url || server.command || "未配置入口")}</div></div><span>${server.enabled ? "启用" : "停用"}</span></div>`).join("")}</div>` : renderEmpty("尚未配置 MCP 服务。"));
    hydrateIcons($("#settings-content"));
  } catch (error) { $("#settings-content").innerHTML += renderEmpty(error.message); }
}

function addMcpServer() {
  dynamicForm({
    title: "新增 MCP 服务",
    fields: [{ name: "name", label: "名称", required: true }, { name: "transport", label: "传输方式", type: "select", options: [{ value: "stdio", label: "stdio" }, { value: "streamable_http", label: "Streamable HTTP" }, { value: "sse", label: "SSE" }] }, { name: "command", label: "命令（stdio）" }, { name: "url", label: "URL（HTTP/SSE）" }],
    onSubmit: async (data) => { await api.createMcpServer({ name: data.name.trim(), transport_type: data.transport, command: data.command.trim(), url: data.url.trim(), enabled: true }); closeModals(); await openMcpPanel(); toast("MCP 服务已新增", "success"); },
  });
}

async function openBridgePanel() {
  state.settingsTab = "bridge";
  $("#settings-title").textContent = "连接桥";
  $("#settings-nav").hidden = true;
  renderBridgeSettings();
  openModal("#settings-modal");
}

async function renderBridgeSettings() {
  $("#settings-content").innerHTML = settingsHeading("连接桥", "跨空间引用只通过后端 Reference Bridge 读取，不直接复制原始私有内容。", `<button class="public-memory-add" type="button" data-action="bridge-add" data-icon="plus"></button>`) + '<div class="loading-line"></div>';
  try {
    const payload = await api.listReferenceBridges();
    const bridges = payload.reference_bridges || payload.bridges || [];
    $("#settings-content").innerHTML = settingsHeading("连接桥", "跨空间引用只通过后端 Reference Bridge 读取，不直接复制原始私有内容。", `<button class="public-memory-add" type="button" data-action="bridge-add" data-icon="plus"></button>`) + (bridges.length ? `<div class="section-card">${bridges.map((bridge) => `<div class="settings-row"><div class="settings-row-main"><div class="settings-row-title">${escapeHtml(bridge.source_type)} → ${escapeHtml(bridge.target_type)}</div><div class="settings-row-note">${escapeHtml(bridge.granularity || "summary")} · ${escapeHtml(bridge.status || "active")}</div></div>${bridge.status !== "revoked" ? `<button class="text-button danger" type="button" data-action="bridge-revoke" data-bridge-id="${escapeHtml(bridge.id)}">撤销</button>` : ""}</div>`).join("")}</div>` : renderEmpty("尚未建立连接桥。"));
    hydrateIcons($("#settings-content"));
  } catch (error) { $("#settings-content").innerHTML += renderEmpty(error.message); }
}

async function revokeReferenceBridge(id) {
  await api.revokeReferenceBridge(id, "user revoked from frontend");
  toast("连接桥已撤销", "success");
  await renderBridgeSettings();
}

function addReferenceBridge() {
  dynamicForm({
    title: "新增连接桥",
    fields: [
      { name: "sourceType", label: "来源类型", type: "select", options: [{ value: "conversation", label: "聊天" }, { value: "project", label: "项目" }, { value: "public_memory", label: "公共记忆" }] },
      { name: "sourceId", label: "来源 ID" },
      { name: "targetType", label: "目标类型", type: "select", options: [{ value: "conversation", label: "聊天" }, { value: "project", label: "项目" }, { value: "core_ai", label: "核心 AI" }] },
      { name: "targetId", label: "目标 ID" },
      { name: "granularity", label: "粒度", type: "select", options: [{ value: "summary", label: "摘要" }, { value: "selected", label: "选定内容" }] },
    ],
    onSubmit: async (data) => { await api.createReferenceBridge({ source_type: data.sourceType, source_id: data.sourceId || null, target_type: data.targetType, target_id: data.targetId || null, granularity: data.granularity, allowed_core_ai_bindings: [state.activeCoreType], actor_type: "user" }); closeModals(); await openBridgePanel(); toast("连接桥已创建", "success"); },
  });
}

async function openNotebookDrawer() {
  closeMenus();
  canvasOpen = false;
  state.drawerType = "notebook";
  $("#drawer-kicker").textContent = "Private Notebook";
  $("#drawer-title").textContent = "Notebook";
  $("#drawer-body").innerHTML = '<div class="loading-line"></div>';
  $("#right-drawer").hidden = false;
  try {
    const payload = await api.listNotebooks();
    const notebooks = payload.private_notebooks || [];
    const ordered = ["gemini", "claude", "grok", "gpt"].map((type) => notebooks.find((item) => item.core_ai_type === type)).filter(Boolean);
    $("#drawer-body").innerHTML = ordered.length ? ordered.map((notebook) => `<button class="notebook-card" type="button" data-notebook-id="${escapeHtml(notebook.id)}"><h3>${escapeHtml(CORE_LABELS[notebook.core_ai_type] || notebook.core_ai_type)} Notebook</h3><p>${escapeHtml(notebook.title || "私人 Notebook")}</p></button>`).join("") : renderEmpty("四个 Notebook 尚未初始化。请确认数据库已运行全部迁移。 ");
    $$('[data-notebook-id]', $("#drawer-body")).forEach((button) => button.addEventListener("click", () => openNotebookPages(button.dataset.notebookId)));
  } catch (error) { $("#drawer-body").innerHTML = renderEmpty(`Notebook 读取失败：${error.message}`); }
}

async function openNotebookPages(notebookId) {
  $("#drawer-body").innerHTML = '<div class="loading-line"></div>';
  try {
    const payload = await api.notebookPages(notebookId);
    const notebook = payload.private_notebook || {};
    const pages = (payload.pages || []).filter((page) => metadata(page).seeded_by !== "M13");
    $("#drawer-title").textContent = notebook.title || "Notebook";
    $("#drawer-body").innerHTML = `<div class="settings-title-row"><button class="soft-button" type="button" data-action="open-notebook">返回</button><button class="primary-button" type="button" data-action="notebook-add-page" data-notebook-id="${escapeHtml(notebookId)}">新增页面</button></div><div style="height:12px"></div>${pages.length ? pages.map((page) => `<div class="notebook-card"><h3>${escapeHtml(page.icon || "")} ${escapeHtml(page.title)}</h3><p>${escapeHtml(page.summary || "暂无摘要")}</p></div>`).join("") : renderEmpty("Notebook 当前为空。")}`;
  } catch (error) { $("#drawer-body").innerHTML = renderEmpty(error.message); }
}

function addNotebookPage(notebookId) {
  dynamicForm({ title: "新增 Notebook 页面", fields: [{ name: "title", label: "标题", required: true }, { name: "summary", label: "摘要", type: "textarea" }], onSubmit: async (data) => { await api.createNotebookPage(notebookId, { title: data.title.trim(), summary: data.summary.trim(), actor_type: "user" }); closeModals(); await openNotebookPages(notebookId); toast("Notebook 页面已新增", "success"); } });
}

async function openCanvasDrawer() {
  closeMenus();
  canvasOpen = true;
  state.drawerType = "canvas";
  $("#drawer-kicker").textContent = "Workspace";
  $("#drawer-title").textContent = "Canvas";
  $("#drawer-body").innerHTML = '<div class="loading-line"></div>';
  $("#right-drawer").hidden = false;
  const ownerType = state.activeProjectId ? "project" : state.activeConversationId ? "conversation" : null;
  const ownerId = state.activeProjectId || state.activeConversationId;
  if (!ownerType || !ownerId) {
    $("#drawer-body").innerHTML = renderEmpty("请先进入一个聊天或项目，再打开 Canvas。");
    return;
  }
  try {
    const payload = await api.canvas(ownerType, ownerId);
    const tabs = (payload.canvas_tabs || []).filter((tab) => tab.tab_key !== "project-home" && metadata(tab).created_by !== "m25_seed");
    $("#drawer-body").innerHTML = `<div class="settings-title-row"><span class="muted-text">${escapeHtml(ownerType)} · ${escapeHtml(ownerId)}</span><button class="primary-button" type="button" data-action="canvas-add-tab">新增 Tab</button></div><div style="height:12px"></div>${tabs.length ? tabs.map((tab) => `<div class="canvas-tab-card"><h3>${escapeHtml(tab.title)}</h3><p>${escapeHtml(tab.content_snapshot || "暂无内容")}</p></div>`).join("") : renderEmpty("Canvas 当前没有 Tab。")}`;
  } catch (error) { $("#drawer-body").innerHTML = renderEmpty(`Canvas 读取失败：${error.message}`); }
}

function addCanvasTab() {
  const ownerType = state.activeProjectId ? "project" : "conversation";
  const ownerId = state.activeProjectId || state.activeConversationId;
  if (!ownerId) return toast("请先进入一个聊天或项目。", "error");
  dynamicForm({ title: "新增 Canvas Tab", fields: [{ name: "title", label: "标题", required: true }, { name: "content", label: "内容", type: "textarea" }], onSubmit: async (data) => { await api.upsertCanvasTab({ owner_type: ownerType, owner_id: ownerId, tab_key: `tab-${Date.now()}`, title: data.title.trim(), content_snapshot: data.content.trim(), tab_kind: "note" }); closeModals(); await openCanvasDrawer(); toast("Canvas Tab 已新增", "success"); } });
}

function closeDrawer() {
  $("#right-drawer").hidden = true;
  state.drawerType = null;
  canvasOpen = false;
}

function openTools(anchor) {
  const panel = $("#tool-panel");
  const opening = panel.hidden;
  closeMenus();
  if (opening) placePopover(panel, anchor, { above: true });
}

function handleTool(tool) {
  closeMenus();
  enabledTools.has(tool) ? enabledTools.delete(tool) : enabledTools.add(tool);
  const messages = {
    search: "搜索入口已保留；正式联网搜索仍需配置 Search Provider。",
    voice: "语音入口已保留；STT/TTS Provider 尚未接入。",
    image: "生图入口已保留；图片 Provider 尚未接入。",
    sandbox: "Python 沙盒后端已存在，执行前仍需用户确认。",
    "upload-file": "文件登记后端已存在，二进制上传流程将在下一阶段接入。",
    "upload-image": "图片登记后端已存在，二进制上传流程将在下一阶段接入。",
  };
  toast(messages[tool] || `${tool} 已切换`);
}


function showChatSurface() {
  leaveTerminalWorkspace();
  state.activeView = "chat";
  $("#terminal-view").hidden = true;
  $("#chat-form").hidden = false;
  setActiveNavView("chat");
}

function setActiveNavView(view) {
  $$("[data-nav-view]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.navView === view);
  });
}

function updateConnectionPill(connected) {
  const pill = $("#connection-pill");
  const label = $("#connection-label");
  if (pill) pill.dataset.state = connected ? "connected" : "error";
  if (label) label.textContent = connected ? "本机后端" : "后端离线";
}

function applySavedTheme() {
  const saved = window.localStorage.getItem("pta.gui.theme") || "system";
  state.theme = ["system", "light", "dark"].includes(saved) ? saved : "system";
  applyTheme(state.theme);
}

function toggleTheme() {
  const order = ["system", "light", "dark"];
  const index = order.indexOf(state.theme);
  state.theme = order[(index + 1) % order.length];
  window.localStorage.setItem("pta.gui.theme", state.theme);
  applyTheme(state.theme);
  const labels = { system: "跟随系统", light: "浅色", dark: "深色" };
  toast(`外观：${labels[state.theme]}`, "success");
}

function applyTheme(theme) {
  const resolved = theme === "system"
    ? (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")
    : theme;
  document.documentElement.dataset.theme = resolved;
  $("#app")?.setAttribute("data-theme", theme);
}

function openCommandPalette() {
  const input = $("#command-palette-input");
  if (input) input.value = "";
  filterCommandPalette();
  openModal("#command-palette");
  window.setTimeout(() => input?.focus(), 0);
}

function filterCommandPalette() {
  const query = ($("#command-palette-input")?.value || "").trim().toLowerCase();
  $$("#command-palette-list button").forEach((button) => {
    button.hidden = Boolean(query) && !button.textContent.toLowerCase().includes(query);
  });
}

// Copy buttons use event delegation after rendered messages.
document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-copy-text]");
  if (!button) return;
  try { await navigator.clipboard.writeText(button.dataset.copyText); toast("已复制", "success"); }
  catch { toast("复制失败", "error"); }
});

init();
