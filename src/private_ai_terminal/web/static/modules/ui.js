import { icon, hydrateIcons } from "./icons.js";

export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

export function escapeHtml(value = "") {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

export function flattenSpaces(nodes = [], result = []) {
  for (const node of nodes) {
    result.push(node);
    if (Array.isArray(node.children)) flattenSpaces(node.children, result);
  }
  return result;
}

export function valueJson(row, fallback = null) {
  const raw = row?.value_json ?? row?.value ?? fallback;
  if (raw == null) return fallback;
  if (typeof raw !== "string") return raw;
  try { return JSON.parse(raw); } catch { return raw; }
}

export function metadata(row) {
  const raw = row?.metadata_json ?? row?.metadata ?? {};
  if (typeof raw !== "string") return raw || {};
  try { return JSON.parse(raw); } catch { return {}; }
}

export function formatTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

export function toast(message, type = "info", duration = 3300) {
  const region = $("#toast-region");
  const node = document.createElement("div");
  node.className = `toast ${type}`;
  node.textContent = message;
  region.appendChild(node);
  window.setTimeout(() => node.remove(), duration);
}

export function setLoading(loading, label = "") {
  document.body.dataset.loading = loading ? "true" : "false";
  const send = $("#send-button");
  if (send) {
    send.disabled = loading;
    send.classList.toggle("is-loading", loading);
    send.title = label || (loading ? "处理中" : "发送");
  }
}

export function openModal(id) {
  closeMenus();
  const modal = typeof id === "string" ? $(id) : id;
  if (!modal) return;
  $("#backdrop").hidden = false;
  modal.hidden = false;
  modal.dataset.open = "true";
  hydrateIcons(modal);
}

export function closeModals() {
  $$(".modal[data-open='true']").forEach((modal) => {
    modal.hidden = true;
    delete modal.dataset.open;
  });
  $("#backdrop").hidden = true;
}

export function closeMenus() {
  for (const id of ["#context-menu", "#model-menu", "#tool-panel"]) {
    const node = $(id);
    if (node) node.hidden = true;
  }
  $("#model-picker-button")?.setAttribute("aria-expanded", "false");
}

export function placePopover(node, anchor, { align = "left", above = false } = {}) {
  node.hidden = false;
  const a = anchor.getBoundingClientRect();
  const n = node.getBoundingClientRect();
  let left = align === "right" ? a.right - n.width : a.left;
  let top = above ? a.top - n.height - 8 : a.bottom + 8;
  left = Math.max(8, Math.min(left, window.innerWidth - n.width - 8));
  top = Math.max(8, Math.min(top, window.innerHeight - n.height - 8));
  node.style.left = `${left}px`;
  node.style.top = `${top}px`;
}

export function renderContextMenu(anchor, items) {
  const menu = $("#context-menu");
  menu.innerHTML = items.map((item) => item.separator
    ? '<div class="menu-separator"></div>'
    : `<button type="button" class="${item.danger ? "danger" : ""}" data-menu-action="${escapeHtml(item.action)}">${icon(item.icon || "more-horizontal")}<span>${escapeHtml(item.label)}</span></button>`
  ).join("");
  menu._items = items;
  hydrateIcons(menu);
  placePopover(menu, anchor, { align: "right" });
}

export function dynamicForm({ title, fields, submitLabel = "保存", danger = false, onSubmit }) {
  $("#form-modal-title").textContent = title;
  const form = $("#dynamic-form");
  form.innerHTML = fields.map((field) => {
    const id = `dynamic-${field.name}`;
    if (field.type === "textarea") {
      return `<label for="${id}">${escapeHtml(field.label)}<textarea id="${id}" name="${escapeHtml(field.name)}" placeholder="${escapeHtml(field.placeholder || "")}">${escapeHtml(field.value || "")}</textarea></label>`;
    }
    if (field.type === "select") {
      const options = (field.options || []).map((option) => `<option value="${escapeHtml(option.value)}" ${String(option.value) === String(field.value) ? "selected" : ""}>${escapeHtml(option.label)}</option>`).join("");
      return `<label for="${id}">${escapeHtml(field.label)}<select id="${id}" name="${escapeHtml(field.name)}">${options}</select></label>`;
    }
    if (field.type === "checkbox") {
      return `<label class="settings-row" for="${id}"><span>${escapeHtml(field.label)}</span><input id="${id}" name="${escapeHtml(field.name)}" type="checkbox" class="check-control" ${field.value ? "checked" : ""}></label>`;
    }
    return `<label for="${id}">${escapeHtml(field.label)}<input id="${id}" name="${escapeHtml(field.name)}" type="${escapeHtml(field.type || "text")}" value="${escapeHtml(field.value || "")}" placeholder="${escapeHtml(field.placeholder || "")}" ${field.required ? "required" : ""}></label>`;
  }).join("") + `<footer class="modal-footer"><button class="soft-button" type="button" data-action="close-modal">取消</button><button class="${danger ? "danger-button" : "primary-button"}" type="submit">${escapeHtml(submitLabel)}</button></footer>`;
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form).entries());
    fields.filter((field) => field.type === "checkbox").forEach((field) => { data[field.name] = form.elements[field.name].checked; });
    await onSubmit(data);
  };
  openModal("#form-modal");
  form.querySelector("input, textarea, select")?.focus();
}

export function renderEmpty(text) {
  return `<div class="dashed-empty">${escapeHtml(text)}</div>`;
}

export function autoGrowTextarea(textarea) {
  textarea.style.height = "auto";
  textarea.style.height = `${Math.min(textarea.scrollHeight, 170)}px`;
}
