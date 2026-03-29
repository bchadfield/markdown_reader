const state = {
  config: null,
  currentPath: "",
  currentContent: "",
  annotations: [],
  selection: null,
  notesOpen: false,
  sidebarCollapsed: false,
};

const bodyEl = document.body;
const readerEl = document.getElementById("reader");
const composerEl = document.getElementById("composer");
const selectionPreviewEl = document.getElementById("selection-preview");
const commentInputEl = document.getElementById("comment-input");
const annotationListEl = document.getElementById("annotation-list");
const annotationCountEl = document.getElementById("annotation-count");
const notesTotalEl = document.getElementById("notes-total");
const clearSelectionEl = document.getElementById("clear-selection");
const notesToggleEl = document.getElementById("notes-toggle");
const sidebarToggleEl = document.getElementById("sidebar-toggle");
const notesPanelEl = document.getElementById("notes-panel");
const saveCommentEl = document.getElementById("save-comment");
const openFileButtonEl = document.getElementById("open-file");
const currentFileLabelEl = document.getElementById("current-file-label");
const recentDocumentsListEl = document.getElementById("recent-documents-list");
const storagePathEl = document.getElementById("storage-path");
const exportButtons = Array.from(document.querySelectorAll(".export-button"));

marked.setOptions({
  gfm: true,
  breaks: false,
  headerIds: false,
  mangle: false,
});

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "Request failed");
  }
  return data;
}

function renderDocumentMeta() {
  const current = state.config?.current_document;
  if (!current?.path) {
    currentFileLabelEl.textContent = "No document selected";
    storagePathEl.textContent = `Shared annotations live in ${state.config?.storage_path || ""}`;
    renderRecentDocuments();
    return;
  }
  currentFileLabelEl.textContent = current.path;
  storagePathEl.textContent = `Shared annotations: ${state.config.storage_path}`;
  renderRecentDocuments();
}

function renderRecentDocuments() {
  const recentDocuments = state.config?.recent_documents || [];
  recentDocumentsListEl.innerHTML = "";
  if (recentDocuments.length === 0) {
    recentDocumentsListEl.innerHTML = `<p class="empty-state">Your recently opened files will appear here.</p>`;
    return;
  }

  for (const item of recentDocuments) {
    const button = document.createElement("button");
    const isCurrent = item.path === state.config?.current_document?.path;
    button.type = "button";
    button.className = "recent-document-button";
    if (isCurrent) {
      button.classList.add("is-active");
    }
    button.disabled = item.exists !== "true" || isCurrent;
    button.innerHTML = `
      <strong>${escapeHtml(item.label)}</strong>
      <span>${escapeHtml(item.path)}</span>
    `;
    if (item.exists !== "true") {
      button.classList.add("is-missing");
      button.title = "File not found";
    } else if (isCurrent) {
      button.title = "Current document";
    } else {
      button.addEventListener("click", () => openRecentDocument(item.path));
    }
    recentDocumentsListEl.appendChild(button);
  }
}

async function loadConfig() {
  state.config = await fetchJson("/api/config");
  renderDocumentMeta();
}

async function loadCurrentFile() {
  const current = state.config?.current_document;
  if (!current?.path) {
    state.currentPath = "";
    state.currentContent = "";
    state.annotations = [];
    clearSelection({ render: false });
    readerEl.innerHTML = `<p class="empty-state">Choose a markdown file to start reading.</p>`;
    renderAnnotationList();
    return;
  }

  const data = await fetchJson("/api/file");
  state.currentPath = data.path;
  state.currentContent = data.content;
  clearSelection({ render: false });
  await loadAnnotations();
  renderMarkdown();
}

async function pickFile() {
  const result = await fetchJson("/api/pick-file", { method: "POST" });
  if (result.cancelled) {
    return;
  }
  await loadConfig();
  await loadCurrentFile();
  setNotesOpen(false);
  setSidebarCollapsed(true);
}

async function openRecentDocument(path) {
  await fetchJson("/api/open-document", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
  await loadConfig();
  await loadCurrentFile();
  setNotesOpen(false);
  setSidebarCollapsed(true);
}

async function loadAnnotations() {
  if (!state.currentPath) {
    state.annotations = [];
    renderAnnotationList();
    return;
  }
  const data = await fetchJson("/api/annotations");
  state.annotations = data.annotations;
  renderAnnotationList();
}

function renderMarkdown() {
  const html = DOMPurify.sanitize(marked.parse(state.currentContent || ""));
  readerEl.innerHTML = html || `<p class="empty-state">Choose a markdown file.</p>`;
  applyHighlights();
}

function renderAnnotationList() {
  const count = String(state.annotations.length);
  annotationCountEl.textContent = count;
  notesTotalEl.textContent = count;
  annotationListEl.innerHTML = "";
  if (state.annotations.length === 0) {
    annotationListEl.innerHTML = `<p class="empty-state">No highlights saved for this document yet.</p>`;
    return;
  }
  for (const annotation of state.annotations) {
    const card = document.createElement("article");
    card.className = "annotation-card";
    const createdAt = new Date(annotation.created_at).toLocaleString();
    card.innerHTML = `
      <blockquote>${escapeHtml(annotation.quote)}</blockquote>
      <p>${escapeHtml(annotation.comment || "No comment")}</p>
      <footer>
        <small>${escapeHtml(createdAt)}</small>
        <button type="button" class="delete-button">Delete</button>
      </footer>
    `;
    card.querySelector(".delete-button").addEventListener("click", (event) => {
      event.stopPropagation();
      deleteAnnotation(annotation.id);
    });
    card.addEventListener("click", () => scrollToAnnotation(annotation.id));
    annotationListEl.appendChild(card);
  }
}

function renderComposer() {
  const hasSelection = Boolean(state.selection);
  composerEl.hidden = !hasSelection;
  if (hasSelection) {
    selectionPreviewEl.textContent = state.selection.quote;
    return;
  }
  selectionPreviewEl.textContent = "";
  commentInputEl.value = "";
}

function setNotesOpen(open) {
  state.notesOpen = open;
  bodyEl.classList.toggle("notes-open", open);
  notesToggleEl.setAttribute("aria-expanded", String(open));
  notesPanelEl.setAttribute("aria-hidden", String(!open));
}

function setSidebarCollapsed(collapsed) {
  state.sidebarCollapsed = collapsed;
  bodyEl.classList.toggle("sidebar-collapsed", collapsed);
  sidebarToggleEl.setAttribute("aria-expanded", String(!collapsed));
}

function clearSelection(options = {}) {
  const { render = true } = options;
  state.selection = null;
  commentInputEl.value = "";
  const selection = window.getSelection();
  if (selection) {
    selection.removeAllRanges();
  }
  renderComposer();
  if (render) {
    renderMarkdown();
  }
}

function getTextNodes(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      return node.parentElement?.closest(".highlight, .pending-highlight") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
    },
  });
  const nodes = [];
  while (walker.nextNode()) {
    nodes.push(walker.currentNode);
  }
  return nodes;
}

function getSelectionOffsets() {
  const selection = window.getSelection();
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) {
    return null;
  }
  const range = selection.getRangeAt(0);
  if (!readerEl.contains(range.commonAncestorContainer)) {
    return null;
  }
  const preSelectionRange = document.createRange();
  preSelectionRange.selectNodeContents(readerEl);
  preSelectionRange.setEnd(range.startContainer, range.startOffset);
  const start = preSelectionRange.toString().length;
  const selectedText = range.toString();
  const end = start + selectedText.length;
  const quote = selectedText.trim();
  if (end <= start || !quote) {
    return null;
  }
  const fullText = readerEl.textContent || "";
  return {
    id: "__pending__",
    quote,
    start,
    end,
    pending: true,
    context_before: fullText.slice(Math.max(0, start - 40), start),
    context_after: fullText.slice(end, Math.min(fullText.length, end + 40)),
  };
}

function applyHighlights() {
  const allAnnotations = [...state.annotations];
  if (state.selection) {
    allAnnotations.push(state.selection);
  }
  const resolved = allAnnotations
    .map((annotation) => resolveAnnotationOffsets(annotation, getTextNodes(readerEl)))
    .filter(Boolean)
    .sort((left, right) => right.start - left.start);
  for (const entry of resolved) {
    const textNodes = getTextNodes(readerEl);
    const item = locateRange(textNodes, entry.annotation, entry.start, entry.end);
    if (item) {
      wrapAnnotation(item);
    }
  }
}

function resolveAnnotationOffsets(annotation, textNodes) {
  const fullText = textNodes.map((node) => node.textContent).join("");
  let start = annotation.start;
  let end = annotation.end;
  const quote = annotation.quote || "";
  if (fullText.slice(start, end).trim() !== quote.trim()) {
    const fallbackStart = findQuoteWithContext(fullText, annotation);
    if (fallbackStart === -1) {
      return null;
    }
    start = fallbackStart;
    end = fallbackStart + quote.length;
  }
  return { annotation, start, end };
}

function findQuoteWithContext(fullText, annotation) {
  const quote = annotation.quote || "";
  const directMatch = fullText.indexOf(quote);
  if (directMatch === -1) {
    return -1;
  }
  if (!annotation.context_before && !annotation.context_after) {
    return directMatch;
  }
  let fromIndex = 0;
  while (fromIndex !== -1) {
    const matchIndex = fullText.indexOf(quote, fromIndex);
    if (matchIndex === -1) {
      return -1;
    }
    const before = fullText.slice(Math.max(0, matchIndex - (annotation.context_before || "").length), matchIndex);
    const after = fullText.slice(matchIndex + quote.length, matchIndex + quote.length + (annotation.context_after || "").length);
    if (
      (!annotation.context_before || before.endsWith(annotation.context_before)) &&
      (!annotation.context_after || after.startsWith(annotation.context_after))
    ) {
      return matchIndex;
    }
    fromIndex = matchIndex + quote.length;
  }
  return -1;
}

function locateRange(textNodes, annotation, start, end) {
  let offset = 0;
  let startNode = null;
  let endNode = null;
  let startOffset = 0;
  let endOffset = 0;
  for (const node of textNodes) {
    const nextOffset = offset + node.textContent.length;
    if (!startNode && start >= offset && start <= nextOffset) {
      startNode = node;
      startOffset = start - offset;
    }
    if (!endNode && end >= offset && end <= nextOffset) {
      endNode = node;
      endOffset = end - offset;
    }
    offset = nextOffset;
  }
  if (!startNode || !endNode) {
    return null;
  }
  return { annotation, startNode, startOffset, endNode, endOffset };
}

function wrapAnnotation(item) {
  const textNodes = getTextNodes(readerEl);
  let wrapping = false;
  for (const node of textNodes) {
    if (node === item.startNode) {
      wrapping = true;
    }
    if (!wrapping) {
      continue;
    }
    const from = node === item.startNode ? item.startOffset : 0;
    const to = node === item.endNode ? item.endOffset : node.textContent.length;
    if (to > from) {
      wrapTextSlice(node, from, to, item.annotation);
    }
    if (node === item.endNode) {
      break;
    }
  }
}

function wrapTextSlice(node, start, end, annotation) {
  const text = node.textContent;
  const before = text.slice(0, start);
  const middle = text.slice(start, end);
  const after = text.slice(end);
  const fragment = document.createDocumentFragment();
  if (before) {
    fragment.appendChild(document.createTextNode(before));
  }
  if (middle) {
    const mark = document.createElement("mark");
    mark.className = annotation.pending ? "pending-highlight" : "highlight";
    mark.dataset.annotationId = annotation.id;
    mark.textContent = middle;
    fragment.appendChild(mark);
  }
  if (after) {
    fragment.appendChild(document.createTextNode(after));
  }
  node.parentNode.replaceChild(fragment, node);
}

async function saveAnnotation() {
  if (!state.selection || !state.currentPath) {
    return;
  }
  await fetchJson("/api/annotations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      id: crypto.randomUUID(),
      quote: state.selection.quote,
      comment: commentInputEl.value.trim(),
      start: state.selection.start,
      end: state.selection.end,
      context_before: state.selection.context_before,
      context_after: state.selection.context_after,
    }),
  });
  clearSelection({ render: false });
  await loadAnnotations();
  renderMarkdown();
}

async function deleteAnnotation(id) {
  await fetch(`/api/annotations?id=${encodeURIComponent(id)}`, { method: "DELETE" });
  await loadAnnotations();
  renderMarkdown();
}

function scrollToAnnotation(id) {
  setNotesOpen(false);
  const target = readerEl.querySelector(`[data-annotation-id="${CSS.escape(id)}"]`);
  if (target) {
    target.scrollIntoView({ behavior: "smooth", block: "center" });
  }
}

async function exportAnnotations(format) {
  const response = await fetch(`/api/export?format=${encodeURIComponent(format)}`);
  if (!response.ok) {
    return;
  }
  const content = await response.text();
  const disposition = response.headers.get("Content-Disposition") || "";
  const match = disposition.match(/filename="([^"]+)"/);
  const filename = match ? match[1] : `annotations.${format}`;
  if (format === "prompt") {
    await navigator.clipboard.writeText(content);
    storagePathEl.textContent = `Agent prompt copied to clipboard from ${filename}`;
    return;
  }
  downloadTextFile(content, filename, response.headers.get("Content-Type") || "text/plain;charset=utf-8");
}

function downloadTextFile(content, filename, type) {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function escapeHtml(value) {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function captureSelection() {
  if (!state.currentPath) {
    return;
  }
  const selection = getSelectionOffsets();
  if (!selection) {
    return;
  }
  state.selection = selection;
  renderComposer();
  setNotesOpen(true);
  renderMarkdown();
  const domSelection = window.getSelection();
  if (domSelection) {
    domSelection.removeAllRanges();
  }
}

function handleKeydown(event) {
  if (event.key !== "Escape" || !state.selection) {
    return;
  }
  event.preventDefault();
  clearSelection();
}

readerEl.addEventListener("mouseup", captureSelection);
readerEl.addEventListener("keyup", captureSelection);
saveCommentEl.addEventListener("click", saveAnnotation);
clearSelectionEl.addEventListener("click", () => clearSelection());
notesToggleEl.addEventListener("click", () => setNotesOpen(!state.notesOpen));
sidebarToggleEl.addEventListener("click", () => setSidebarCollapsed(!state.sidebarCollapsed));
openFileButtonEl.addEventListener("click", pickFile);
document.addEventListener("keydown", handleKeydown);
exportButtons.forEach((button) => {
  button.addEventListener("click", () => exportAnnotations(button.dataset.format));
});

async function init() {
  await loadConfig();
  await loadCurrentFile();
  renderComposer();
  setNotesOpen(false);
  setSidebarCollapsed(false);
}

init().catch((error) => {
  readerEl.innerHTML = `<p class="empty-state">${escapeHtml(error.message)}</p>`;
});
