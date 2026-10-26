async function parseResponse(response) {
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const message = payload?.error?.message || payload?.detail || payload?.message || `${response.status} ${response.statusText}`;
    const error = new Error(message);
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  return payload;
}

export async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...options, headers });
  return parseResponse(response);
}

export const api = {
  bootstrap: () => apiFetch("/api/shell/bootstrap"),
  listConversations: () => apiFetch("/api/conversations?limit=100&status=active"),
  createConversation: (payload) => apiFetch("/api/conversations", { method: "POST", body: JSON.stringify(payload) }),
  renameConversation: (id, title) => apiFetch(`/api/conversations/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ title }) }),
  deleteConversation: (id) => apiFetch(`/api/conversations/${encodeURIComponent(id)}`, { method: "DELETE" }),
  conversationView: (id) => apiFetch(`/api/conversations/${encodeURIComponent(id)}/view`),
  coreChat: (coreType, payload) => apiFetch(`/api/core-ai/${encodeURIComponent(coreType)}/chat`, { method: "POST", body: JSON.stringify(payload) }),
  setCurrentModel: (coreType, modelInstanceId) => apiFetch(`/api/core-ai/${encodeURIComponent(coreType)}/current-model`, { method: "POST", body: JSON.stringify({ model_instance_id: modelInstanceId }) }),
  contextRecord: (id) => apiFetch(`/api/context-build-records/${encodeURIComponent(id)}`),

  listProjects: () => apiFetch("/api/projects"),
  createProject: (payload) => apiFetch("/api/projects", { method: "POST", body: JSON.stringify(payload) }),
  updateProject: (id, payload) => apiFetch(`/api/projects/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(payload) }),
  deleteProject: (id) => apiFetch(`/api/projects/${encodeURIComponent(id)}`, { method: "DELETE" }),
  projectLinks: (id) => apiFetch(`/api/projects/${encodeURIComponent(id)}/conversation-links`),
  linkProjectConversation: (projectId, conversationId) => apiFetch(`/api/projects/${encodeURIComponent(projectId)}/conversation-links`, { method: "POST", body: JSON.stringify({ conversation_id: conversationId }) }),
  projectFiles: (projectId) => apiFetch(`/api/project-files?project_id=${encodeURIComponent(projectId)}`),
  listProjectFiles: () => apiFetch("/api/project-files"),
  registerProjectFile: (payload) => apiFetch("/api/project-files", { method: "POST", body: JSON.stringify(payload) }),
  setProjectFileContext: (id, contextEnabled) => apiFetch(`/api/project-files/${encodeURIComponent(id)}/context`, { method: "PATCH", body: JSON.stringify({ context_enabled: contextEnabled }) }),
  canvas: (ownerType, ownerId) => apiFetch(`/api/canvas?owner_type=${encodeURIComponent(ownerType)}&owner_id=${encodeURIComponent(ownerId)}`),
  upsertCanvasTab: (payload) => apiFetch("/api/canvas/tabs", { method: "POST", body: JSON.stringify(payload) }),

  listPublicMemory: (status = "") => apiFetch(`/api/public-memory/cards${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  createPublicMemory: (payload) => apiFetch("/api/public-memory/cards/candidates", { method: "POST", body: JSON.stringify(payload) }),
  proposeActivatePublicMemory: (id) => apiFetch(`/api/public-memory/cards/${encodeURIComponent(id)}/propose-activate`, { method: "POST", body: JSON.stringify({ actor_type: "user" }) }),
  proposeArchivePublicMemory: (id, reason = "") => apiFetch(`/api/public-memory/cards/${encodeURIComponent(id)}/propose-archive`, { method: "POST", body: JSON.stringify({ actor_type: "user", reason }) }),

  listNotebooks: () => apiFetch("/api/private-notebooks"),
  notebookPages: (id) => apiFetch(`/api/private-notebooks/${encodeURIComponent(id)}/pages?include_blocks=true`),
  createNotebookPage: (id, payload) => apiFetch(`/api/private-notebooks/${encodeURIComponent(id)}/pages`, { method: "POST", body: JSON.stringify(payload) }),
  updateNotebookPage: (id, payload) => apiFetch(`/api/private-notebooks/pages/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(payload) }),

  listMcpServers: () => apiFetch("/api/mcp-servers"),
  createMcpServer: (payload) => apiFetch("/api/mcp-servers", { method: "POST", body: JSON.stringify(payload) }),
  listReferenceBridges: () => apiFetch("/api/reference-bridges"),
  createReferenceBridge: (payload) => apiFetch("/api/reference-bridges", { method: "POST", body: JSON.stringify(payload) }),
  revokeReferenceBridge: (id, reason = "") => apiFetch(`/api/reference-bridges/${encodeURIComponent(id)}/revoke`, { method: "POST", body: JSON.stringify({ actor_type: "user", reason }) }),

  listApiKeys: () => apiFetch("/api/api-key-refs?include_inactive=true"),
  createApiKey: (payload) => apiFetch("/api/api-key-refs", { method: "POST", body: JSON.stringify(payload) }),
  fetchProviderModels: (providerName, keyRefId, baseUrl) => {
    const params = new URLSearchParams();
    if (keyRefId) params.set("api_key_ref_id", keyRefId);
    if (baseUrl) params.set("base_url", baseUrl);
    return apiFetch(`/api/providers/${encodeURIComponent(providerName)}/models?${params.toString()}`);
  },
  createModelInstance: (payload) => apiFetch("/api/model-instances", { method: "POST", body: JSON.stringify(payload) }),

  getSetting: (key) => apiFetch(`/api/settings/${encodeURIComponent(key)}`),
  setSetting: (key, value) => apiFetch(`/api/settings/${encodeURIComponent(key)}`, { method: "PUT", body: JSON.stringify({ value, scope_type: "global" }) }),
  listAuditLogs: () => apiFetch("/api/audit-logs?limit=100"),
  createBackup: () => apiFetch("/api/backup-transfer/backups", { method: "POST", body: JSON.stringify({ reason: "frontend manual backup" }) }),
  createExport: () => apiFetch("/api/backup-transfer/exports", { method: "POST", body: JSON.stringify({ redacted: true, reason: "frontend redacted export" }) }),

  sessionContext: () => apiFetch("/api/session/context"),
  sessionRoot: () => apiFetch("/api/session/context/root", { method: "POST", body: "{}" }),
  sessionSwitch: (spaceId) => apiFetch("/api/session/context/switch", { method: "POST", body: JSON.stringify({ space_id: spaceId }) }),

  cliDoctor: (workspaceRoot = "") => {
    const query = workspaceRoot ? `?workspace_root=${encodeURIComponent(workspaceRoot)}` : "";
    return apiFetch(`/api/cli/doctor${query}`);
  },
  cliDoctorCheck: (workspaceRoot) => apiFetch("/api/cli/doctor/check", {
    method: "POST",
    body: JSON.stringify({ workspace_root: workspaceRoot, execute_protocol_probe: true }),
  }),
  cliReadiness: (workspaceRoot, executeProtocolProbe = true) => apiFetch("/api/cli/readiness/check", {
    method: "POST",
    body: JSON.stringify({ workspace_root: workspaceRoot, execute_protocol_probe: executeProtocolProbe }),
  }),
  listCliSessions: () => apiFetch("/api/cli/sessions"),
  getCliSession: (id) => apiFetch(`/api/cli/sessions/${encodeURIComponent(id)}`),
  endCliSession: (id) => apiFetch(`/api/cli/sessions/${encodeURIComponent(id)}/end`, { method: "POST", body: "{}" }),
  listCliRuns: (sessionId = "") => apiFetch(`/api/cli/runs${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ""}`),
  getCliRun: (id) => apiFetch(`/api/cli/runs/${encodeURIComponent(id)}`),
  listCliEvents: (id, afterSequence = 0) => apiFetch(`/api/cli/runs/${encodeURIComponent(id)}/events?after_sequence=${encodeURIComponent(afterSequence)}`),
  cancelCliRun: (id) => apiFetch(`/api/cli/runs/${encodeURIComponent(id)}/cancel`, { method: "POST", body: "{}" }),

  listCliTasks: () => apiFetch("/api/cli-orchestrator/tasks"),
  getCliTask: (id) => apiFetch(`/api/cli-orchestrator/tasks/${encodeURIComponent(id)}`),
  createCliTask: (payload) => apiFetch("/api/cli-orchestrator/tasks", { method: "POST", body: JSON.stringify(payload) }),
  confirmCliTask: (id) => apiFetch(`/api/cli-orchestrator/tasks/${encodeURIComponent(id)}/confirm`, { method: "POST", body: "{}" }),
  rejectCliTask: (id) => apiFetch(`/api/cli-orchestrator/tasks/${encodeURIComponent(id)}/reject`, { method: "POST", body: "{}" }),
  cancelCliTask: (id) => apiFetch(`/api/cli-orchestrator/tasks/${encodeURIComponent(id)}/cancel`, { method: "POST", body: "{}" }),
  grantCliResult: (id) => apiFetch(`/api/cli-orchestrator/tasks/${encodeURIComponent(id)}/result-context/grant`, {
    method: "POST",
    body: JSON.stringify({ confirm: true }),
  }),
  revokeCliResult: (id) => apiFetch(`/api/cli-orchestrator/tasks/${encodeURIComponent(id)}/result-context/revoke`, { method: "POST", body: "{}" }),

  getCliChangeSet: (id) => apiFetch(`/api/cli/change-sets/${encodeURIComponent(id)}`),
  reviewCliChangeSet: (id, approvedFileIds) => apiFetch(`/api/cli/change-sets/${encodeURIComponent(id)}/review`, {
    method: "POST",
    body: JSON.stringify({ approved_file_ids: approvedFileIds, confirm: true }),
  }),
  rejectCliChangeSet: (id, reason = "") => apiFetch(`/api/cli/change-sets/${encodeURIComponent(id)}/reject`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  }),
  applyCliChangeSet: (id) => apiFetch(`/api/cli/change-sets/${encodeURIComponent(id)}/apply`, { method: "POST", body: "{}" }),
};
