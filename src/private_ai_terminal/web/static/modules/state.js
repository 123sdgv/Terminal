export const state = {
  bootstrap: null,
  spaces: [],
  conversations: [],
  projects: [],
  modelInstances: [],
  coreModels: [],
  activeConversationId: null,
  activeConversationView: null,
  activeProjectId: null,
  activeProjectTab: "chat",
  activeCoreType: "gpt",
  activeModelInstanceId: null,
  pinnedConversationIds: new Set(),
  selectionMode: false,
  selectedConversationIds: new Set(),
  settingsTab: "general",
  worldBooks: [],
  rooms: [],
  publicMemoryCards: [],
  auditLogs: [],
  selectedProviderModels: [],
  currentContextRecordId: null,
  drawerType: null,
  loading: false,
};

export function resetRuntimeState() {
  state.activeConversationView = null;
  state.currentContextRecordId = null;
  state.loading = false;
}
