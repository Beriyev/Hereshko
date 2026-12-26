const pageParams = new URLSearchParams(window.location.search);
const notebookId = pageParams.get("notebook_id");
const sessionId = pageParams.get("session_id");
const apiBaseUrl = window.HERESHKO_API_URL || "http://localhost:8000";
const disabledSourcesKey = `hereshko-disabled-sources-${notebookId}-${sessionId}`;
const disabledSourceIds = new Set(sessionId ? JSON.parse(sessionStorage.getItem(disabledSourcesKey) || "[]") : []);
let notebookSources = [];
let sessionSourceIds = null;

let mindMapSources = [];
let mindMapRoot = null;
let mindMapBusy = false;
let currentMindMap = null;
let mapZoom = 1;
let mapZoomFrame = null;
let mapZoomTarget = 1;

const elements = {
  form: document.getElementById("chatForm"),
  input: document.getElementById("chatInput"),
  web: document.getElementById("chatWeb"),
  thinking: document.getElementById("chatThinking"),
  thinkingLabel: document.getElementById("thinkingLabel"),
  hopsControl: document.getElementById("chatHopsControl"),
  maxHops: document.getElementById("chatMaxHops"),
  queriesControl: document.getElementById("chatQueriesControl"),
  maxQueries: document.getElementById("chatMaxQueries"),
  modeButton: document.getElementById("modeButton"),
  modeLabel: document.getElementById("modeLabel"),
  notebookTitle: document.getElementById("notebookTitle"),
  renameNotebook: document.getElementById("renameNotebook"),
  sourceCount: document.getElementById("sourceCount"),
  sourceList: document.getElementById("sourceList"),
  sourceEmpty: document.getElementById("sourceEmpty"),
  sourcePreview: document.getElementById("sourcePreview"),
  sourcePreviewTitle: document.getElementById("sourcePreviewTitle"),
  sourcePreviewMetadata: document.getElementById("sourcePreviewMetadata"),
  sourcePreviewText: document.getElementById("sourcePreviewText"),
  indexHealth: document.getElementById("indexHealth"),
  indexHealthBar: document.getElementById("indexHealthBar"),
  summaryText: document.getElementById("summaryText"),
  generatedTitle: document.getElementById("generatedTitle"),
  summarySourceCount: document.getElementById("summarySourceCount"),
  summaryUpdated: document.getElementById("summaryUpdated"),
  conversation: document.getElementById("conversation"),
  empty: document.getElementById("emptyConversation"),
  scroll: document.getElementById("centerScroll"),
  modal: document.getElementById("mindMapModal"),
  map: document.getElementById("map"),
  savedMap: document.getElementById("savedMindMap"),
  mapSaveTitle: document.getElementById("mindMapSaveTitle"),
  mapSaveStatus: document.getElementById("mindMapSaveStatus"),
  mapQuery: document.getElementById("mindMapQuery"),
  prompt: document.getElementById("mindMapPrompt"),
  selectedConcept: document.getElementById("selectedConcept"),
  conceptDescription: document.getElementById("conceptDescription"),
  conceptSources: document.getElementById("conceptSources"),
  toast: document.getElementById("toast"),
};

let isStreaming = false;
let toastTimer;
let savedNotebookTitle = "Untitled notebook";
let chatMode = "l1";

function showToast(message) {
  clearTimeout(toastTimer);
  elements.toast.querySelector("p").textContent = message;
  elements.toast.classList.add("show");
  toastTimer = setTimeout(() => elements.toast.classList.remove("show"), 2300);
}

function formatTimestamp(seconds) {
  const minutes = String(Math.floor(seconds / 60)).padStart(2, "0");
  const remainder = String(Math.floor(seconds % 60)).padStart(2, "0");
  return `${minutes}:${remainder}`;
}

function showBottomPanel(title, text, citation = null, images = {}) {
  elements.sourcePreviewTitle.textContent = title;
  renderFormattedText(elements.sourcePreviewText, text, [], images, { sourceExcerpt: true });
  elements.sourcePreviewText.scrollTop = 0;
  const metadata = elements.sourcePreviewMetadata;
  metadata.replaceChildren();
  const details = [];
  if (citation?.source_type) details.push(citation.source_type.toUpperCase());
  if (citation?.locations?.length) {
    const pages = [...new Set(citation.locations.map((location) => location.page_number).filter((value) => value != null))];
    const slides = [...new Set(citation.locations.map((location) => location.slide_number).filter((value) => value != null))];
    const paragraphs = [...new Set(citation.locations.map((location) => location.paragraph_index).filter((value) => value != null))];
    const timestamps = [...new Set(citation.locations.map((location) => location.timestamp_seconds).filter((value) => value != null && Number.isFinite(value) && value >= 0))];
    if (pages.length) details.push(`Pages ${pages.join(", ")}`);
    if (slides.length) details.push(`Slides ${slides.join(", ")}`);
    if (paragraphs.length) details.push(`Paragraphs ${paragraphs.join(", ")}`);
    if (timestamps.length) details.push(`Timestamps ${timestamps.map(formatTimestamp).join(", ")}`);
  }
  if (citation?.page_number != null) details.push(`Page ${citation.page_number}`);
  if (citation?.paragraph_index != null) details.push(`Paragraph ${citation.paragraph_index}`);
  if (citation?.slide_number != null) details.push(`Slide ${citation.slide_number}`);
  if (citation?.timestamp_seconds != null && Number.isFinite(citation.timestamp_seconds) && citation.timestamp_seconds >= 0) {
    details.push(`Timestamp ${formatTimestamp(citation.timestamp_seconds)}`);
  }
  if (details.length) metadata.appendChild(document.createTextNode(details.join(" · ")));
  if (citation?.source_url) {
    try {
      const url = new URL(citation.source_url);
      if (url.protocol === "http:" || url.protocol === "https:") {
        const link = document.createElement("a");
        link.href = url.href;
        link.textContent = citation.source_url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        metadata.appendChild(link);
      }
    } catch { /* Ignore invalid source URLs. */ }
  }
  metadata.hidden = !metadata.hasChildNodes();
  elements.sourcePreview.hidden = false;
  elements.sourcePreview.classList.remove("preview-enter");
  requestAnimationFrame(() => elements.sourcePreview.classList.add("preview-enter"));
}

async function saveNotebookTitle() {
  const title = elements.notebookTitle.value.trim();
  if (!title) {
    elements.notebookTitle.value = savedNotebookTitle;
    showToast("Notebook name cannot be empty.");
    return;
  }
  if (title === savedNotebookTitle) return;

  const previousTitle = savedNotebookTitle;
  elements.renameNotebook.disabled = true;
  try {
    const notebook = await apiRequest(`/notebooks/${notebookId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    });
    savedNotebookTitle = notebook.title;
    elements.notebookTitle.value = notebook.title;
    showToast("Notebook name saved.");
  } catch (error) {
    elements.notebookTitle.value = previousTitle;
    showToast(error.message);
  } finally {
    elements.renameNotebook.disabled = false;
  }
}

function autoResizeTextarea() {
  elements.input.style.height = "auto";
  elements.input.style.height = `${Math.min(elements.input.scrollHeight, 130)}px`;
}

function createMessage(role, text = "") {
  const row = document.createElement("div");
  row.className = `chat-row ${role}`;

  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  if (role === "assistant" && !text) {
    bubble.classList.add("typing-bubble");
    bubble.innerHTML = '<span class="chat-loading-dots" aria-label="Hereshko is thinking"><i></i><i></i><i></i></span>';
  } else {
    bubble.textContent = text;
  }
  row.appendChild(bubble);
  elements.conversation.appendChild(row);
  return { row, bubble };
}

function scrollToLatest() {
  requestAnimationFrame(() => {
    elements.scroll.scrollTo({ top: elements.scroll.scrollHeight, behavior: "smooth" });
  });
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function streamText(target, text, formatted = false, citations = [], images = {}) {
  target.replaceChildren();
  target.classList.add("stream-cursor", "streaming-reveal");

  if (formatted) {
    renderFormattedText(target, text, citations, images);
    [...target.children].forEach((element) => element.classList.add("stream-block"));
  } else {
    const blocks = text.split(/\n{2,}/).filter((block) => block.trim());
    const revealBlocks = blocks.length ? blocks : [text];

    revealBlocks.forEach((block, index) => {
      const element = document.createElement("span");
      element.className = "stream-block";
      element.textContent = block;
      target.appendChild(element);

      if (index < revealBlocks.length - 1) {
        target.appendChild(document.createTextNode("\n\n"));
      }
    });
  }

  const duration = Math.min(3800, Math.max(1400, text.length * 6.5));
  target.style.setProperty("--stream-duration", `${duration}ms`);
  void target.offsetWidth;
  scrollToLatest();
  await wait(duration + 80);

  target.classList.remove("stream-cursor", "streaming-reveal");
  target.style.removeProperty("--stream-duration");
  [...target.children].forEach((element) => element.classList.remove("stream-block"));
}

function renderFormattedText(target, text, citations = [], images = {}, { sourceExcerpt = false, inline = false } = {}) {
  target.replaceChildren();
  const imageMarkers = [];
  const mathExpressions = [];
  const protectedText = text.replace(/\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\$)\$(?!\$)[^\n$]+?\$(?!\$)/g, (expression) => {
    const index = mathExpressions.push(expression) - 1;
    return `HERESHKOMATH${index}TOKEN`;
  });
  const renderText = protectedText.replace(/\|image\|([0-9a-f]{32}):([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\|\/image\|/g, (marker, sourceId, blockId) => {
    const index = imageMarkers.push({ marker, sourceId, blockId }) - 1;
    return `HERESHKOIMAGE${index}TOKEN`;
  });
  let usedMarkdownRenderer = false;

  if (window.marked && window.DOMPurify) {
    usedMarkdownRenderer = true;
    marked.setOptions({ breaks: true, gfm: true });
    // Hereshko supports bold with **double asterisks** only. Remove stray
    // single markers before Markdown parsing so they cannot leak into output.
    const normalizedMarkdown = sourceExcerpt
      ? renderText
      : renderText.replace(/(?<!\*)\*(?!\*)/g, "").replace(/\|\|\[(\d+)\]\|\|/g, "HERESHKOCITATION$1TOKEN");
    const template = document.createElement("template");
    const html = inline ? marked.parseInline(normalizedMarkdown) : marked.parse(normalizedMarkdown);
    template.innerHTML = DOMPurify.sanitize(html, {
      USE_PROFILES: { html: true },
    });
    for (const element of template.content.querySelectorAll("img[src], a[href]")) {
      const value = element.getAttribute(element.tagName === "IMG" ? "src" : "href");
      const match = /^HERESHKOIMAGE(\d+)TOKEN$/.exec(value);
      if (match && imageMarkers[Number(match[1])]) {
        element.replaceWith(document.createTextNode(value));
      }
    }
    target.appendChild(template.content);
  } else if (sourceExcerpt || inline) {
    target.textContent = renderText;
  } else {
    renderBasicFormatting(target, renderText);
  }

  if (mathExpressions.length) {
    const walker = document.createTreeWalker(target, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      walker.currentNode.nodeValue = walker.currentNode.nodeValue.replace(/HERESHKOMATH(\d+)TOKEN/g, (marker, index) => mathExpressions[Number(index)] ?? marker);
    }
  }
  if (imageMarkers.length) decorateImageMarkers(target, imageMarkers, images);
  if (!sourceExcerpt) decorateCitationMarkers(target, citations, images);
  if (usedMarkdownRenderer) {
    decorateTables(target);
  }

  if (window.renderMathInElement) {
    renderMathInElement(target, {
      delimiters: [
        { left: "$$", right: "$$", display: true },
        { left: "\\[", right: "\\]", display: true },
        { left: "$", right: "$", display: false },
        { left: "\\(", right: "\\)", display: false },
      ],
      throwOnError: false,
    });
  }
}

function decorateImageMarkers(root, markers, images) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const textNodes = [];
  while (walker.nextNode()) textNodes.push(walker.currentNode);

  for (const node of textNodes) {
    const parts = node.nodeValue.split(/HERESHKOIMAGE(\d+)TOKEN/g);
    if (parts.length === 1) continue;

    const fragment = document.createDocumentFragment();
    const literal = node.parentElement?.closest("a, button, code, pre, script, style, textarea");
    parts.forEach((part, index) => {
      const reference = index % 2 ? markers[Number(part)] : undefined;
      if (!reference) {
        fragment.appendChild(document.createTextNode(index % 2 ? `HERESHKOIMAGE${part}TOKEN` : part));
      } else if (literal) {
        fragment.appendChild(document.createTextNode(reference.marker));
      } else if (Object.hasOwn(images, reference.blockId) && images[reference.blockId] === reference.sourceId) {
        const image = document.createElement("img");
        image.className = "chat-source-image";
        image.alt = "Figure from the source document";
        image.loading = "lazy";
        image.src = `${apiBaseUrl}/sources/prepared/${reference.sourceId}/images/${reference.blockId}`;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "chat-source-image-button";
        button.setAttribute("aria-label", "Open source figure");
        button.setAttribute("aria-haspopup", "dialog");
        button.appendChild(image);
        button.addEventListener("click", () => openFigureDialog(reference, image.src));
        fragment.appendChild(button);
      }
    });
    node.replaceWith(fragment);
  }
}

const figureDialog = document.getElementById("figureDialog");
const figureImage = document.getElementById("figureDialogImage");
const figureViewport = document.getElementById("figureViewport");
const figureDescription = document.getElementById("figureDescription");
const figureZoom = document.getElementById("figureZoom");
const figureZoomValue = document.getElementById("figureZoomValue");

function updateFigureZoom() {
  const zoom = `${figureZoom.value}%`;
  figureImage.style.width = zoom;
  figureZoomValue.textContent = zoom;
  figureZoom.setAttribute("aria-valuetext", `${zoom} of fit`);
}

figureZoom.addEventListener("input", updateFigureZoom);

async function openFigureDialog(reference, imageUrl) {
  const controller = new AbortController();
  figureDialog.addEventListener("close", () => controller.abort(), { once: true });
  figureImage.src = imageUrl;
  figureZoom.value = "100";
  updateFigureZoom();
  figureDescription.textContent = "Loading description…";
  figureDialog.showModal();
  figureViewport.scrollTop = 0;
  figureViewport.scrollLeft = 0;

  try {
    const details = await apiRequest(`/chat/images/${reference.sourceId}/${reference.blockId}`, {
      signal: controller.signal,
    });
    if (!controller.signal.aborted && figureDialog.open) {
      figureDescription.textContent = details.description || "Description unavailable.";
    }
  } catch {
    if (!controller.signal.aborted && figureDialog.open) {
      figureDescription.textContent = "Description unavailable.";
    }
  }
}

function decorateTables(root) {
  root.querySelectorAll("table").forEach((table) => {
    const container = document.createElement("div");
    container.className = "table-scroll";
    container.tabIndex = 0;
    container.setAttribute("role", "region");
    container.setAttribute("aria-label", table.caption?.textContent.trim() || "Table; scroll horizontally to view all columns");
    table.parentNode.insertBefore(container, table);
    container.appendChild(table);
  });
}

function renderBasicFormatting(target, text) {
  const normalizedText = text.replace(/(?<!\*)\*(?!\*)/g, "").replace(/\|\|\[(\d+)\]\|\|/g, "HERESHKOCITATION$1TOKEN");
  normalizedText.split("\n").forEach((line, index) => {
    if (index) target.appendChild(document.createTextNode("\n"));
    const heading = line.match(/^\s{0,3}(#{1,3})\s+(.+?)\s*#*\s*$/);
    const container = heading ? document.createElement(`h${heading[1].length}`) : target;
    const tokens = (heading ? heading[2] : line).split(/(\*\*[\s\S]*?\*\*|\[\d+\])/g);

  tokens.forEach((token) => {
    if (!token) return;

    if (token.startsWith("**") && token.endsWith("**")) {
      const strong = document.createElement("strong");
      strong.textContent = token.slice(2, -2);
      container.appendChild(strong);
      return;
    }

    container.appendChild(document.createTextNode(token));
  });
    if (heading) target.appendChild(container);
  });
}

function decorateCitationMarkers(root, citations, images) {
  const citationByMarker = new Map(citations.map((citation) => [String(citation.marker), citation]));
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const textNodes = [];
  let current;

  while ((current = walker.nextNode())) textNodes.push(current);

  textNodes.forEach((node) => {
    if (!/HERESHKOCITATION\d+TOKEN|\[\d+\]/.test(node.nodeValue)) return;
    if (node.parentElement?.closest("a, button, code, pre, script, style")) return;

    const fragment = document.createDocumentFragment();
    node.nodeValue.split(/(HERESHKOCITATION\d+TOKEN|\[\d+\])/g).forEach((part) => {
      const match = part.match(/^HERESHKOCITATION(\d+)TOKEN$/) || part.match(/^\[(\d+)\]$/);
      const citation = match && citationByMarker.get(match[1]);
      if (citation) {
        const marker = document.createElement("button");
        marker.type = "button";
        marker.className = "citation-marker";
        marker.textContent = match[1];
        marker.title = citation.source_name || `Source ${match[1]}`;
        marker.setAttribute("aria-label", `Open source ${match[1]}: ${marker.title}`);
        marker.addEventListener("click", () => showBottomPanel(
          citation.source_name || `Source ${match[1]}`,
          citation.content || "No chunk text was returned for this citation.",
          citation,
          images,
        ));
        fragment.appendChild(marker);
      } else if (part) {
        fragment.appendChild(document.createTextNode(part.startsWith("HERESHKOCITATION") && match ? `||[${match[1]}]||` : part));
      }
    });

    node.parentNode.replaceChild(fragment, node);
  });
}

async function apiRequest(path, options = {}) {
  const response = await fetch(`${apiBaseUrl}${path}`, options);
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const payload = await response.json();
      message = payload.detail || message;
    } catch {
      // Keep the HTTP error when the server did not return JSON.
    }
    throw new Error(message);
  }
  return response.json();
}

function sourceClass(sourceType) {
  if (sourceType === "pdf") return "pdf";
  if (sourceType === "website") return "web";
  if (sourceType === "youtube") return "video";
  return "note";
}

function sourceMeta(source) {
  const metadata = source.metadata || {};
  if (metadata.pages_count) return `${metadata.pages_count} pages · Indexed`;
  if (metadata.slides_count) return `${metadata.slides_count} slides · Indexed`;
  if (source.source_type === "website") return "Website · Indexed";
  if (source.source_type === "youtube") return "YouTube · Indexed";
  return `${source.source_type.toUpperCase()} · Indexed`;
}

function renderSources(sources) {
  updateMindMapSources(sources);
  document.dispatchEvent(new CustomEvent("notebook-sources-updated", { detail: sources }));
  const pendingCards = [...elements.sourceList.querySelectorAll(".source-card.is-ingesting")];
  elements.sourceList.replaceChildren(...pendingCards);

  if (!sources.length) {
    if (!pendingCards.length) elements.sourceList.appendChild(elements.sourceEmpty);
    elements.sourceCount.textContent = pendingCards.length;
    return;
  }

  sources.forEach((source, index) => {
    const card = document.createElement("article");
    card.className = `source-card${index === 0 ? " active" : ""}`;

    const icon = document.createElement("span");
    icon.className = `file-icon ${sourceClass(source.source_type)}`;
    icon.textContent = source.source_type.slice(0, 3).toUpperCase();

    const details = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = source.title;
    const meta = document.createElement("small");
    meta.textContent = sourceMeta(source);
    details.append(title, meta);

    const include = document.createElement("input");
    include.type = "checkbox";
    include.className = "source-inclusion";
    include.setAttribute("aria-label", `Include ${source.title} in chat`);
    include.checked = !disabledSourceIds.has(source.document_id);
    include.addEventListener("click", (event) => event.stopPropagation());
    include.addEventListener("change", () => {
      if (include.checked) disabledSourceIds.delete(source.document_id);
      else disabledSourceIds.add(source.document_id);
      sessionStorage.setItem(disabledSourcesKey, JSON.stringify([...disabledSourceIds]));
    });

    const menu = document.createElement("button");
    menu.className = "source-menu";
    menu.type = "button";
    menu.setAttribute("aria-label", `Remove ${source.title}`);
    menu.title = `Remove ${source.title}`;
    menu.addEventListener("click", async (event) => {
      event.stopPropagation();
      if (!window.confirm(`Remove ${source.title} from this notebook?`)) return;

      menu.disabled = true;
      try {
        await apiRequest(`/notebooks/${notebookId}/sources/${source.document_id}`, {
          method: "DELETE",
        });
        elements.sourcePreview.hidden = true;
        await loadNotebook();
        showToast("Source removed");
      } catch (error) {
        menu.disabled = false;
        showToast(`Source removal failed: ${error.message}`);
      }
    });
    menu.textContent = "\u2715";

    card.append(icon, details, sessionId ? include : menu);
    card.addEventListener("click", () => {
      document.querySelectorAll(".source-card").forEach((item) => item.classList.remove("active"));
      card.classList.add("active");
      showBottomPanel(source.title, source.metadata?.preview_text || "No text preview is available for this source.");
    });
    elements.sourceList.appendChild(card);
  });

  elements.sourceCount.textContent = sources.length + pendingCards.length;
  elements.indexHealth.textContent = "Ready";
  elements.indexHealthBar.style.width = "100%";
}

document.getElementById("closeSourcePreview").addEventListener("click", () => {
  elements.sourcePreview.hidden = true;
  document.querySelectorAll(".source-card").forEach((item) => item.classList.remove("active"));
});

document.getElementById("deleteAllSources").addEventListener("click", async (event) => {
  if (!Number(elements.sourceCount.textContent)) {
    showToast("There are no sources to delete");
    return;
  }
  if (!window.confirm("Remove every source from this notebook?")) return;

  const button = event.currentTarget;
  button.disabled = true;
  try {
    await apiRequest(`/notebooks/${notebookId}/sources`, { method: "DELETE" });
    elements.sourcePreview.hidden = true;
    await loadNotebook();
    showToast("All sources removed");
  } catch (error) {
    showToast(`Source removal failed: ${error.message}`);
  } finally {
    button.disabled = false;
  }
});

async function loadNotebook() {
  const [notebook, sourcePayload] = await Promise.all([
    apiRequest(`/notebooks/${notebookId}`),
    apiRequest(`/notebooks/${notebookId}/sources`),
  ]);

  savedNotebookTitle = notebook.title;
  elements.notebookTitle.value = notebook.title;
  elements.sourceCount.textContent = notebook.source_count;
  elements.summarySourceCount.textContent = notebook.source_count;
  if (notebook.source_count === 0) {
    elements.generatedTitle.textContent = "Notebook overview";
    elements.indexHealth.textContent = "Waiting";
    elements.indexHealthBar.style.width = "0%";
  }
  notebookSources = sourcePayload.sources || [];
  renderSources(sessionSourceIds
    ? notebookSources.filter((source) => sessionSourceIds.has(source.document_id))
    : notebookSources);
  document.getElementById("newSession").disabled = false;

  if (notebook.source_count > 0) {
    refreshNotebookOverview({ force: false }).catch((error) => {
      console.warn(`Could not load notebook overview: ${error.message}`);
    });
  }
}

function notebookPageUrl(session = "") {
  const params = new URLSearchParams({ notebook_id: notebookId });
  if (session) params.set("session_id", session);
  return `?${params}`;
}

async function loadSessions() {
  const status = document.getElementById("sessionStatus");
  try {
    const { sessions } = await apiRequest(`/notebooks/${encodeURIComponent(notebookId)}/sessions`);
    const list = document.getElementById("sessionList");
    const cards = sessions.map((session) => {
      const item = document.createElement("article");
      item.className = "session-list-item";
      const link = document.createElement("a");
      link.className = "session-card";
      link.href = notebookPageUrl(session.session_id);
      link.textContent = session.name;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "icon-button session-delete";
      remove.setAttribute("aria-label", `Delete session ${session.name}`);
      remove.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 7h14M9 7V4h6v3m2 0-1 13H8L7 7m3 4v5m4-5v5" /></svg>';
      remove.addEventListener("click", async () => {
        if (!window.confirm(`Delete “${session.name}” and its chat history?`)) return;
        remove.disabled = true;
        try {
          await apiRequest(`/notebooks/${encodeURIComponent(notebookId)}/sessions/${encodeURIComponent(session.session_id)}`, {
            method: "DELETE",
          });
          sessionStorage.removeItem(`hereshko-disabled-sources-${notebookId}-${session.session_id}`);
          item.remove();
          if (!list.childElementCount) status.textContent = "No sessions yet.";
          document.getElementById("newSession").focus();
          showToast("Session deleted");
        } catch (error) {
          remove.disabled = false;
          showToast(`Could not delete session: ${error.message}`);
        }
      });
      item.append(link, remove);
      return item;
    });
    list.replaceChildren(...cards);
    status.textContent = cards.length ? "" : "No sessions yet.";
  } catch (error) {
    status.textContent = `Could not load sessions. ${error.message}`;
  }
}

async function openSavedSession() {
  const session = await apiRequest(
    `/notebooks/${encodeURIComponent(notebookId)}/sessions/${encodeURIComponent(sessionId)}`,
  );
  sessionSourceIds = new Set(session.source_ids);
  document.getElementById("activeSessionName").textContent = session.name;
  for (const id of ["sessionBar", "sessionComposer", "sessionStudio", "conversation"]) {
    document.getElementById(id).hidden = false;
  }
  if (session.messages.length) elements.empty.remove();
  for (const message of session.messages) {
    const { bubble } = createMessage(message.role, message.content);
    if (message.role === "assistant") {
      bubble.classList.remove("typing-bubble");
      renderFormattedText(bubble, message.content, message.metadata.sources || [], message.metadata.images || {});
    }
  }
  await loadNotebook();
}

const sessionDialog = document.getElementById("newSessionDialog");
const sessionForm = document.getElementById("newSessionForm");
const sessionError = document.getElementById("sessionFormError");
document.getElementById("backToSessions").href = notebookPageUrl();
document.getElementById("newSession").addEventListener("click", () => {
  sessionForm.reset();
  sessionError.textContent = "";
  const options = notebookSources.map((source) => {
    const label = document.createElement("label");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "source-inclusion";
    checkbox.name = "source_ids";
    checkbox.value = source.document_id;
    checkbox.checked = true;
    label.append(checkbox, source.title);
    return label;
  });
  document.getElementById("sessionSourceOptions").replaceChildren(...(options.length ? options : ["No indexed sources yet."]));
  sessionDialog.showModal();
});
document.getElementById("cancelNewSession").addEventListener("click", () => sessionDialog.close());
sessionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = sessionForm.querySelector('[type="submit"]');
  if (button.disabled) return;
  button.disabled = true;
  sessionError.textContent = "";
  try {
    const session = await apiRequest(`/notebooks/${encodeURIComponent(notebookId)}/sessions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: document.getElementById("sessionName").value.trim(),
        source_ids: new FormData(sessionForm).getAll("source_ids"),
      }),
    });
    window.location.assign(notebookPageUrl(session.session_id));
  } catch (error) {
    sessionError.textContent = error.message;
    button.disabled = false;
  }
});

const sourcesToggle = document.getElementById("toggleSources");
sourcesToggle.addEventListener("click", () => {
  const visible = document.getElementById("notebookSources").classList.toggle("mobile-open");
  sourcesToggle.setAttribute("aria-expanded", String(visible));
});

async function refreshNotebookOverview({ force = false } = {}) {
  elements.summaryText.classList.add("refreshing");

  try {
    const summaryUrl = `/notebooks/${notebookId}/summary`;
    if (!force) {
      const saved = await apiRequest(summaryUrl);
      if (saved) {
        elements.generatedTitle.textContent = saved.title;
        renderFormattedText(elements.summaryText, saved.summary);
        elements.summarySourceCount.textContent = saved.source_count;
        elements.summaryUpdated.textContent = `Updated ${new Date(saved.updated_at).toLocaleString()}`;
        return;
      }
    }
    const payload = await apiRequest(force ? `${summaryUrl}?force=true` : summaryUrl, {
      method: "POST",
    });
    elements.generatedTitle.textContent = "";
    elements.summaryText.textContent = "";
    await Promise.all([
      streamText(elements.generatedTitle, payload.title),
      streamText(elements.summaryText, payload.summary, true),
      streamText(elements.summaryUpdated, `Updated ${new Date(payload.updated_at).toLocaleString()}`),
    ]);
    renderFormattedText(elements.summaryText, payload.summary);
    elements.summarySourceCount.textContent = payload.source_count;
    if (force) showToast("Notebook summary refreshed");
  } finally {
    elements.summaryText.classList.remove("refreshing");
  }
}

elements.notebookTitle.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    elements.notebookTitle.blur();
  }
});
elements.notebookTitle.addEventListener("blur", saveNotebookTitle);
elements.renameNotebook.addEventListener("click", () => {
  elements.notebookTitle.focus();
  elements.notebookTitle.select();
});

function createL2Panel(row) {
  const panel = document.createElement("details");
  panel.className = "l2-research is-working";
  panel.open = true;
  const heading = document.createElement("summary");
  heading.textContent = "L2 · Planning questions…";
  heading.setAttribute("aria-live", "polite");
  const list = document.createElement("div");
  list.className = "l2-questions";
  panel.append(heading, list);
  row.prepend(panel);
  const questions = [];

  return {
    async update(event) {
      if (event.type === "planned") {
        heading.textContent = "L2 · Searching the notebook…";
        event.questions.forEach((question, index) => {
          const item = document.createElement("div");
          item.className = "l2-question";
          item.style.setProperty("--l2-order", index);
          const label = document.createElement("span");
          label.textContent = question;
          const status = document.createElement("small");
          status.textContent = "Waiting";
          item.append(label, status);
          list.appendChild(item);
          questions.push({ item, status, complete: false });
        });
      } else if (event.type === "retrieving") {
        questions[event.index].status.textContent = "Searching…";
        questions[event.index].item.classList.add("is-searching");
      } else if (event.type === "retrieved") {
        const question = questions[event.index];
        question.item.classList.remove("is-searching");
        question.status.textContent = event.chunk_count ? "Matches found" : "No matches";
        question.complete = true;
      } else if (event.type === "synthesizing") {
        heading.textContent = "L2 · Preparing final answer…";
      } else if (event.type === "done") {
        heading.textContent = "L2 · Search complete";
        panel.classList.remove("is-working");
        panel.open = false;
      }
    },
    fail(message) {
      panel.classList.remove("is-working");
      questions.forEach((question) => question.item.classList.remove("is-searching"));
      heading.textContent = `L2 · ${message}`;
      questions.filter((question) => !question.complete)
        .forEach((question) => { question.status.textContent = "Not completed"; });
    },
  };
}

function createL3Panel(row, followLatest, maxHops) {
  const panel = document.createElement("details");
  panel.className = "l3-research";
  panel.open = true;
  const heading = document.createElement("summary");
  heading.setAttribute("aria-live", "polite");
  const status = document.createElement("span");
  status.className = "l3-heading-status";
  const hops = document.createElement("span");
  hops.className = "l3-hops";
  heading.append(status, hops);
  const content = document.createElement("div");
  content.className = "l3-progress";
  panel.append(heading, content);
  row.prepend(panel);

  const stages = document.createElement("ol");
  stages.className = "l3-stages";
  stages.setAttribute("aria-label", "Research stages");
  const steps = ["Plan", "Retrieve"].map((label) => {
    const step = document.createElement("li");
    step.textContent = label;
    stages.appendChild(step);
    return step;
  });
  content.appendChild(stages);

  function setStage(index, message) {
    if (status.textContent !== message) {
      const label = document.createElement("span");
      label.className = "l3-status";
      label.textContent = message;
      status.replaceChildren(label);
    }
    steps.forEach((step, position) => {
      if (position === index) step.setAttribute("aria-current", "step");
      else step.removeAttribute("aria-current");
    });
  }

  function showHopCount(count) {
    const label = `Hops: ${count} / ${maxHops}`;
    if (hops.textContent === label) return;
    const value = document.createElement("span");
    value.textContent = label;
    hops.replaceChildren(value);
  }

  function createSection(title) {
    const section = document.createElement("section");
    section.className = "l3-evidence";
    section.hidden = true;
    const label = document.createElement("strong");
    label.textContent = title;
    const list = document.createElement("ul");
    section.append(label, list);
    content.appendChild(section);
    return (entries) => {
      const previous = Array.from(list.children);
      const placed = new Set();
      let newItems = 0;
      for (const [index, entry] of entries.entries()) {
        let item = previous.find((candidate) => candidate.textContent === entry && !placed.has(candidate));
        if (!item) {
          item = document.createElement("li");
          item.textContent = entry;
          item.style.setProperty("--l3-delay", `${Math.min(newItems, 4) * 28}ms`);
          newItems += 1;
        }
        placed.add(item);
        const current = list.children[index];
        if (item !== current) list.insertBefore(item, current || null);
      }
      for (const item of previous) {
        if (!placed.has(item)) item.remove();
      }
      section.hidden = entries.length === 0;
    };
  }

  const showQueries = createSection("Searches");
  const showRequirements = createSection("Open requirements");
  const showFacts = createSection("Facts");
  let answering = false;
  showHopCount(0);
  setStage(0, "L3 · Planning");

  return {
    update(event) {
      if (event.type === "graph_node") {
        if (event.node === "retrieve") {
          setStage(0, "L3 · Reviewing evidence");
        }
      } else if (event.type === "graph_state") {
        const follow = followLatest?.();
        maxHops = event.max_hops ?? maxHops;
        showHopCount(event.hop_count);
        if (event.current_queries.length) {
          showQueries(event.current_queries);
          setStage(1, "L3 · Retrieving");
        }
        showRequirements(event.requirements);
        showFacts(event.facts.map((fact) => fact.fact_description));
        follow?.();
      }
    },
    startAnswer() {
      if (answering) return;
      answering = true;
      setStage(-1, "L3 · Writing answer");
    },
    finish() {
      setStage(-1, "L3 · Complete");
    },
    fail(message) {
      setStage(-1, `L3 · ${message}`);
    },
  };
}

function createReasoningPanel(bubble) {
  const panel = document.createElement("details");
  panel.className = "chat-reasoning is-thinking";
  panel.hidden = true;
  const summary = document.createElement("summary");
  const label = document.createElement("span");
  label.textContent = "Thinking";
  summary.append(label);
  const content = document.createElement("div");
  content.className = "chat-reasoning-content";
  panel.append(summary, content);
  bubble.before(panel);

  let text = "";
  let renderTimer;
  function render() {
    clearTimeout(renderTimer);
    renderTimer = undefined;
    if (panel.open) renderFormattedText(content, text);
  }
  panel.addEventListener("toggle", render);

  return {
    append(delta) {
      text += delta;
      panel.hidden = !text.trim();
      if (panel.open && renderTimer === undefined) renderTimer = setTimeout(render, 100);
    },
    finish(finalText, title = "Reasoning") {
      if (finalText) text = finalText;
      panel.hidden = !text.trim();
      panel.classList.remove("is-thinking");
      label.textContent = title;
      render();
    },
  };
}

async function requestChatStream(body, panel, onDelta, onReasoningDelta) {
  const response = await fetch(`${apiBaseUrl}/chat/${body.mode}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`Request failed (${response.status})`);
  }
  if (!response.body) throw new Error("Chat stream is unavailable.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let payload;
  async function handleLine(line) {
    if (!line.trim()) return;
    const event = JSON.parse(line);
    if (event.type === "error") throw new Error(event.message);
    if (event.type === "delta") {
      panel?.startAnswer?.();
      onDelta(event.text);
      return;
    }
    if (event.type === "reasoning_delta") {
      panel?.startAnswer?.();
      if (typeof event.text === "string") onReasoningDelta?.(event.text);
      return;
    }
    if (event.type === "done") payload = event.response;
    await panel?.update(event);
  }
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) await handleLine(line);
      if (done) break;
    }
    await handleLine(buffer);
  } catch (error) {
    await reader.cancel().catch(() => {});
    throw error;
  } finally {
    reader.releaseLock();
  }
  if (!payload) throw new Error("Chat stream ended before the final answer.");
  return payload;
}

function createChatPreview(write) {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let pending = [];
  let charactersPerFrame = 0;
  let revealing = null;

  async function reveal() {
    while (pending.length) {
      write(pending.splice(0, charactersPerFrame).join(""));
      await wait(16);
    }
    revealing = null;
  }

  return {
    append(text) {
      if (!text) return;
      if (reducedMotion.matches) {
        write(pending.join("") + text);
        pending.length = 0;
        return;
      }
      pending = pending.concat(Array.from(text));
      charactersPerFrame = Math.max(2, Math.ceil(pending.length / 6));
      if (!revealing) revealing = reveal();
    },
    finish() {
      return revealing;
    },
    clear() {
      pending.length = 0;
    },
  };
}

async function submitPrompt(prompt) {
  const cleanPrompt = prompt.trim();
  if (!cleanPrompt || isStreaming || !sessionSourceIds) return;

  isStreaming = true;
  const web = elements.form.elements.web.value === "yes";
  const maxHops = chatMode === "l3" ? Number(elements.maxHops.value) : null;
  elements.modeButton.disabled = true;
  elements.web.disabled = true;
  elements.thinking.disabled = true;
  elements.maxHops.disabled = true;
  elements.maxQueries.disabled = true;
  elements.empty?.remove();
  createMessage("user", cleanPrompt);
  elements.input.value = "";
  autoResizeTextarea();
  scrollToLatest();
  const { row, bubble } = createMessage("assistant");
  function followL3Stream() {
    if (chatMode !== "l3") return;
    const scroll = elements.scroll;
    if (scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight > 100) return;
    return () => { scroll.scrollTop = scroll.scrollHeight; };
  }
  let research = null;
  if (chatMode === "l2") research = createL2Panel(row);
  if (chatMode === "l3") {
    row.classList.add("chat-row-l3");
    research = createL3Panel(row, followL3Stream, maxHops);
    bubble.hidden = true;
  }
  const thinking = elements.thinking.value;
  const reasoning = thinking === "off" ? null : createReasoningPanel(bubble);
  const preview = document.createTextNode("");
  const reveal = createChatPreview((text) => {
    const follow = followL3Stream();
    if (!preview.parentNode) {
      reasoning?.finish();
      bubble.hidden = false;
      bubble.classList.remove("typing-bubble");
      bubble.classList.add("chat-answer-enter");
      bubble.replaceChildren(preview);
    }
    preview.appendData(text);
    follow?.();
  });
  try {
    const body = {
      notebook_id: notebookId,
      query: cleanPrompt,
      session_id: sessionId,
      disabled_source_ids: [...disabledSourceIds],
      mode: chatMode,
      web,
      thinking,
    };
    if (maxHops !== null) body.max_hops = maxHops;
    if (chatMode === "l2") body.max_queries = Number(elements.maxQueries.value);
    const payload = await requestChatStream(body, research, reveal.append, reasoning?.append);
    reasoning?.finish(payload.reasoning);
    await reveal.finish();
    const answer = payload.answer || "The notebook returned an empty answer.";
    const follow = followL3Stream();
    bubble.hidden = false;
    bubble.classList.remove("typing-bubble");
    renderFormattedText(bubble, answer, payload.sources || [], payload.images || {});
    research?.finish?.();
    follow?.();
  } catch (error) {
    reveal.clear();
    reasoning?.finish(null, "Partial reasoning");
    research?.fail(error.message);
    bubble.hidden = false;
    bubble.classList.remove("typing-bubble");
    bubble.textContent = `Chat request failed: ${error.message}`;
    showToast("Chat request failed");
  } finally {
    isStreaming = false;
    elements.modeButton.disabled = false;
    elements.web.disabled = false;
    elements.thinking.disabled = false;
    elements.maxHops.disabled = false;
    elements.maxQueries.disabled = false;
  }
}

elements.form.addEventListener("submit", (event) => {
  event.preventDefault();
  submitPrompt(elements.input.value);
});

elements.modeButton.addEventListener("click", () => {
  const modes = ["l0", "l1", "l2", "l3"];
  chatMode = modes[(modes.indexOf(chatMode) + 1) % modes.length];
  elements.modeButton.classList.toggle("active", chatMode !== "l1");
  elements.modeButton.setAttribute("aria-pressed", String(chatMode !== "l1"));
  elements.modeLabel.textContent = chatMode.toUpperCase();
  elements.input.placeholder = chatMode === "l0" ? "Ask a question…" : "Ask your notebook anything…";
  elements.hopsControl.hidden = chatMode !== "l3";
  elements.queriesControl.hidden = chatMode !== "l2";
  showToast(`${chatMode.toUpperCase()} mode enabled`);
});

elements.thinking.addEventListener("click", () => {
  const levels = ["off", "low", "medium", "high"];
  const labels = ["No Thinking", "Low", "Medium", "High"];
  const next = (levels.indexOf(elements.thinking.value) + 1) % levels.length;
  elements.thinking.value = levels[next];
  elements.thinkingLabel.textContent = labels[next];
  elements.thinking.setAttribute("aria-label", `Thinking level: ${labels[next]}. Click to change.`);
});

elements.input.addEventListener("input", autoResizeTextarea);
elements.input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    elements.form.requestSubmit();
  }
});

document.querySelectorAll("[data-toast]").forEach((button) => {
  button.addEventListener("click", () => showToast(button.dataset.toast));
});

const fileInput = document.getElementById("fileInput");
const uploadZone = document.getElementById("uploadZone");

async function extractWithProgress(sourceId, status, ocrEnabled = false) {
  if (status) {
    status.hidden = false;
    status.textContent = "Extracting and indexing";
  }
  return apiRequest(`/sources/prepared/${sourceId}/extract?ocr_enabled=${ocrEnabled}`, { method: "POST" });
}

async function uploadFiles(files) {
  const ocrEnabled = document.getElementById("pdfOcrEnabled").checked;
  const pending = [];
  [...files].forEach((file) => {
    const card = document.createElement("article");
    card.className = "source-card is-ingesting";
    const extension = file.name.split(".").pop()?.toUpperCase() || "FILE";
    card.innerHTML = `
      <span class="file-icon note">${extension.slice(0, 3)}</span>
      <div><strong></strong><small class="ingestion-stage" role="status">Preparing upload</small></div>
      <button class="source-menu" type="button" aria-label="Uploading source" disabled>&#10005;</button>
    `;
    card.querySelector("strong").textContent = file.name;
    document.getElementById("sourceList").prepend(card);
    pending.push({ file, card });
  });

  const sourceCards = document.querySelectorAll(".source-card").length;
  document.getElementById("sourceCount").textContent = sourceCards;
  const results = await Promise.all(pending.map(async ({ file, card }) => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("notebook_id", notebookId);
    try {
      const source = await apiRequest("/sources/prepared/upload", { method: "POST", body: formData });
      await extractWithProgress(source.source_id, card.querySelector("small"), ocrEnabled);
      card.querySelector("small").textContent = "Indexed";
      return true;
    } catch (error) {
      card.querySelector("small").textContent = `Failed · ${error.message}`;
      showToast(`Could not index ${file.name}`);
      return false;
    } finally {
      card.classList.remove("is-ingesting");
    }
  }));
  await loadNotebook();
  const indexed = results.filter(Boolean).length;
  showToast(`${indexed} of ${files.length} sources indexed`);
}

fileInput.addEventListener("change", () => {
  if (fileInput.files.length) uploadFiles(fileInput.files);
});

["dragenter", "dragover"].forEach((eventName) => {
  uploadZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    uploadZone.classList.add("dragging");
  });
});

["dragleave", "drop"].forEach((eventName) => {
  uploadZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    uploadZone.classList.remove("dragging");
  });
});

uploadZone.addEventListener("drop", (event) => {
  if (event.dataTransfer.files.length) uploadFiles(event.dataTransfer.files);
});

document.getElementById("addYoutube").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const input = document.getElementById("youtubeInput");
  if (input.disabled) return;
  const url = input.value.trim();
  if (!url) {
    showToast("Paste a YouTube URL first");
    input.focus();
    return;
  }
  if (!input.reportValidity()) return;

  const box = document.getElementById("youtubeBox");
  const status = document.getElementById("youtubeExtractionStatus");
  const transcript = document.getElementById("youtubeTranscript");
  const noTranscript = document.getElementById("youtubeNoTranscript");
  const formData = new FormData();
  formData.append("url", url);
  formData.append("notebook_id", notebookId);
  formData.append("transcript", String(transcript.checked));
  box.classList.add("loading");
  box.setAttribute("aria-busy", "true");
  button.classList.add("loading");
  button.disabled = true;
  input.disabled = true;
  transcript.disabled = true;
  noTranscript.disabled = true;
  status.textContent = "Preparing YouTube source";
  status.hidden = false;

  try {
    const source = await apiRequest("/sources/prepared/youtube", { method: "POST", body: formData });
    await extractWithProgress(source.source_id, status);
    await loadNotebook();
    input.value = "";
    showToast("YouTube source indexed");
  } catch (error) {
    showToast(`YouTube ingestion failed: ${error.message}`);
  } finally {
    status.hidden = true;
    box.classList.remove("loading");
    box.setAttribute("aria-busy", "false");
    button.classList.remove("loading");
    button.disabled = false;
    input.disabled = false;
    transcript.disabled = false;
    noTranscript.disabled = false;
  }
});

async function ingestWebsite(endpoint, triggerButton) {
  const input = document.getElementById("websiteInput");
  if (input.disabled) return;
  const box = document.getElementById("websiteBox");
  const scrapeButton = document.getElementById("scrapeWebsite");
  const crawlButton = document.getElementById("crawlWebsite");
  const status = document.getElementById("websiteExtractionStatus");
  const url = input.value.trim();

  if (!url) {
    showToast("Paste a website URL first");
    input.focus();
    return;
  }

  const formData = new FormData();
  formData.append("url", url);
  formData.append("notebook_id", notebookId);
  box.classList.add("loading");
  box.setAttribute("aria-busy", "true");
  input.disabled = true;
  scrapeButton.disabled = true;
  crawlButton.disabled = true;
  triggerButton.classList.add("loading");

  try {
    const source = await apiRequest(endpoint, {
      method: "POST",
      body: formData,
    });
    await extractWithProgress(source.source_id, status);
    await loadNotebook();
    input.value = "";
    showToast("Website source indexed");
  } catch (error) {
    showToast(`Website ingestion failed: ${error.message}`);
  } finally {
    if (status) status.hidden = true;
    box.classList.remove("loading");
    box.setAttribute("aria-busy", "false");
    input.disabled = false;
    scrapeButton.disabled = false;
    crawlButton.disabled = false;
    triggerButton.classList.remove("loading");
  }
}

document.getElementById("scrapeWebsite").addEventListener("click", (event) => {
  ingestWebsite("/sources/prepared/website", event.currentTarget);
});

document.getElementById("crawlWebsite").addEventListener("click", (event) => {
  showToast("Website crawling is not available yet");
});

document.getElementById("refreshSummary").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;

  try {
    await refreshNotebookOverview({ force: true });
  } catch (error) {
    showToast(`Summary failed: ${error.message}`);
  } finally {
    button.disabled = false;
  }
});

function updateMindMapSources(sources) {
  const select = document.getElementById("mindMapSource");
  const previous = select.value;
  mindMapSources = sources;
  select.replaceChildren();
  sources.forEach((source) => {
    const option = document.createElement("option");
    option.value = source.document_id;
    option.textContent = source.title;
    select.appendChild(option);
  });
  if (sources.some((source) => source.document_id === previous)) select.value = previous;
  if (!sources.length) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "No sources yet";
    select.appendChild(option);
  }
  setMindMapBusy(mindMapBusy);
  if (select.value !== previous && elements.modal.classList.contains("open")) showSavedMindMaps();
}

function resetMapConcept() {
  elements.selectedConcept.textContent = "Choose a node";
  elements.conceptDescription.textContent = "Select a concept to read its summary and ask a question.";
  elements.prompt.value = "";
  elements.conceptSources.querySelector("small").textContent = "No node selected";
}

function showMapMessage(title, description, loading = false) {
  stopMapZoom();
  mindMapRoot = null;
  resetMapConcept();
  const state = document.createElement("div");
  state.className = `map-empty-state${loading ? " loading" : ""}`;
  if (loading) {
    const dots = document.createElement("span");
    dots.className = "chat-loading-dots";
    dots.setAttribute("role", "status");
    dots.setAttribute("aria-label", "Generating mind map");
    for (let index = 0; index < 3; index++) dots.appendChild(document.createElement("i"));
    state.appendChild(dots);
  } else {
    const heading = document.createElement("strong");
    heading.textContent = title;
    const text = document.createElement("p");
    text.textContent = description;
    state.append(heading, text);
  }
  elements.map.replaceChildren(state);
  mapZoom = 1;
  requestAnimationFrame(() => updateMapScale());
}

function mindMapTree(nodes) {
  const byId = new Map(nodes.map((node) => [node.id, { ...node, children: [] }]));
  const roots = [...byId.values()].filter((node) => node.parent_id === null);
  if (roots.length !== 1 || byId.size !== nodes.length) throw new Error("The generated map has an invalid structure. Try regenerating it.");
  for (const node of byId.values()) {
    if (node.parent_id === null) continue;
    const parent = byId.get(node.parent_id);
    if (!parent) throw new Error("The generated map has a missing branch. Try regenerating it.");
    parent.children.push(node);
  }
  const visited = new Set();
  function visit(node) {
    if (visited.has(node.id)) throw new Error("The generated map has a circular branch. Try regenerating it.");
    visited.add(node.id);
    node.children.forEach(visit);
  }
  visit(roots[0]);
  if (visited.size !== nodes.length) throw new Error("The generated map has disconnected branches. Try regenerating it.");
  return roots[0];
}

function selectMapNode(node, button) {
  elements.map.querySelectorAll(".map-node").forEach((item) => {
    item.classList.remove("selected");
    item.setAttribute("aria-pressed", "false");
  });
  button.classList.add("selected");
  button.setAttribute("aria-pressed", "true");
  elements.selectedConcept.textContent = node.title;
  elements.conceptDescription.textContent = node.summary;
  const source = mindMapSources.find((item) => item.document_id === document.getElementById("mindMapSource").value);
  elements.prompt.value = `Explain "${node.title}" using ${source?.title || "my notebook sources"}. Give a simple explanation, important details, and examples.`;
  elements.conceptSources.querySelector("small").textContent = source?.title || "Selected notebook source";
}

function renderMindMap(root) {
  stopMapZoom();
  mindMapRoot = root;
  resetMapConcept();
  const tree = document.createElement("ul");
  tree.appendChild(renderNode(root));
  elements.map.replaceChildren(tree);
  requestAnimationFrame(fitMindMap);
}

function renderNode(node, depth = 0, order = 0) {
  const li = document.createElement("li");
  li.className = depth === 0 ? "map-root" : depth === 1 ? "map-theme" : "map-subtopic";
  const card = document.createElement("div");
  card.className = `map-node-card${depth === 0 ? " map-root-card" : ""}`;
  const shade = Math.min(218, 18 + depth * 28);
  card.style.setProperty("--map-node-background", `rgb(${shade}, ${shade}, ${shade})`);
  card.style.setProperty("--map-node-text", shade >= 125 ? "#111" : "#f2f2f2");
  card.style.setProperty("--map-node-border", shade >= 125 ? "rgba(0, 0, 0, 0.2)" : "rgba(255, 255, 255, 0.2)");
  card.style.setProperty("--map-highlight", shade >= 125 ? "rgba(0, 0, 0, 0.65)" : "rgba(255, 255, 255, 0.65)");
  card.style.setProperty("--map-delay", `${Math.min(depth * 75 + order * 45, 360)}ms`);
  const button = document.createElement("button");
  button.className = "map-node";
  const label = document.createElement("span");
  label.className = "map-node-label";
  label.textContent = node.title;
  button.appendChild(label);
  button.title = node.title;
  button.setAttribute("aria-pressed", "false");
  button.addEventListener("click", () => selectMapNode(node, button));
  card.appendChild(button);
  li.appendChild(card);
  if (node.children.length) {
    const children = document.createElement("ul");
    children.className = depth === 0 ? "map-themes" : "map-subtopics";
    children.hidden = depth > 0;
    const toggle = document.createElement("button");
    toggle.className = "map-branch-toggle";
    const updateToggle = () => {
      toggle.textContent = children.hidden ? `+${node.children.length}` : "−";
      toggle.setAttribute("aria-expanded", String(!children.hidden));
      toggle.setAttribute("aria-label", `${children.hidden ? "Expand" : "Collapse"} ${node.title}`);
    };
    updateToggle();
    toggle.addEventListener("click", () => {
      stopMapZoom();
      const before = new Map([...elements.map.querySelectorAll(".map-node-card")]
        .filter((item) => item.offsetParent !== null)
        .map((item) => [item, item.getBoundingClientRect()]));
      children.hidden = !children.hidden;
      updateToggle();
      requestAnimationFrame(() => {
        updateMapScale();
        if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
        for (const [item, previous] of before) {
          if (item.offsetParent === null) continue;
          const current = item.getBoundingClientRect();
          const x = (previous.left - current.left) / mapZoom;
          const y = (previous.top - current.top) / mapZoom;
          if (Math.abs(x) + Math.abs(y) > 1) {
            item.animate([
              { transform: `translate(${x}px, ${y}px)` },
              { transform: "translate(0, 0)" },
            ], { duration: 360, easing: "cubic-bezier(.2,.8,.2,1)" });
          }
        }
      });
    });
    card.appendChild(toggle);
    node.children.forEach((child, index) => children.appendChild(renderNode(child, depth + 1, index)));
    li.appendChild(children);
  }
  return li;
}

function updateMapConnectors() {
  const positions = [...elements.map.querySelectorAll(".map-node-card")]
    .filter((card) => card.offsetParent !== null)
    .map((card) => {
      const branch = card.parentElement.querySelector(":scope > ul.map-subtopics");
      return {
        node: card.parentElement,
        middle: card.offsetHeight / 2,
        branch,
        parentCenter: branch && !branch.hidden ? card.offsetLeft + card.offsetWidth / 2 - branch.offsetLeft - 8 : null,
      };
    });
  for (const position of positions) {
    position.node.style.setProperty("--map-node-middle", `${position.middle}px`);
    if (position.parentCenter !== null) position.branch.style.setProperty("--map-parent-center", `${position.parentCenter}px`);
  }
}

function updateMapScale(zoom = mapZoom) {
  updateMapConnectors();
  mapZoom = Math.max(0.2, Math.min(2.5, zoom));
  const viewport = document.getElementById("mapViewport");
  const surface = document.getElementById("mapSurface");
  const width = Math.max(elements.map.offsetWidth * mapZoom, viewport.clientWidth);
  surface.style.width = `${width}px`;
  surface.style.height = `${Math.max(elements.map.offsetHeight * mapZoom, viewport.clientHeight)}px`;
  elements.map.style.transform = `scale(${mapZoom})`;
  elements.map.style.left = `${Math.max(0, (width - elements.map.offsetWidth * mapZoom) / 2)}px`;
  document.getElementById("mapScale").textContent = `${Math.round(mapZoom * 100)}%`;
}

function stopMapZoom() {
  if (mapZoomFrame !== null) cancelAnimationFrame(mapZoomFrame);
  mapZoomFrame = null;
  mapZoomTarget = mapZoom;
}

function zoomMapAt(zoom, point) {
  const viewport = document.getElementById("mapViewport");
  const x = (viewport.scrollLeft + point.x - (parseFloat(elements.map.style.left) || 0)) / mapZoom;
  const y = (viewport.scrollTop + point.y) / mapZoom;
  updateMapScale(zoom);
  viewport.scrollLeft = x * mapZoom + (parseFloat(elements.map.style.left) || 0) - point.x;
  viewport.scrollTop = y * mapZoom - point.y;
}

function animateMapZoom(zoom, point) {
  stopMapZoom();
  mapZoomTarget = Math.max(0.2, Math.min(2.5, zoom));
  const viewport = document.getElementById("mapViewport");
  const anchor = point || { x: viewport.clientWidth / 2, y: viewport.clientHeight / 2 };
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    zoomMapAt(mapZoomTarget, anchor);
    return;
  }
  const startZoom = mapZoom;
  let startTime;
  function frame(time) {
    startTime ??= time;
    const progress = Math.min(1, (time - startTime) / 180);
    const eased = 1 - (1 - progress) ** 3;
    zoomMapAt(startZoom + (mapZoomTarget - startZoom) * eased, anchor);
    mapZoomFrame = progress < 1 ? requestAnimationFrame(frame) : null;
  }
  mapZoomFrame = requestAnimationFrame(frame);
}

function fitMindMap() {
  stopMapZoom();
  const viewport = document.getElementById("mapViewport");
  if (!viewport.clientWidth) return;
  updateMapScale(Math.min(1, (viewport.clientWidth - 32) / elements.map.offsetWidth,
    (viewport.clientHeight - 24) / elements.map.offsetHeight));
  viewport.scrollLeft = 0;
  viewport.scrollTop = 0;
}

function setMindMapBusy(busy, busyLabel = "Generating…") {
  mindMapBusy = busy;
  const select = document.getElementById("mindMapSource");
  select.disabled = busy || !mindMapSources.length;
  elements.mapQuery.disabled = busy || !mindMapSources.length;
  document.getElementById("generateMap").disabled = busy || !mindMapSources.length;
  document.getElementById("generateMap").textContent = busy ? busyLabel : "Generate map";
  document.getElementById("regenerateMap").disabled = busy || !mindMapSources.length;
  elements.savedMap.disabled = busy || elements.savedMap.options.length <= 1;
  elements.mapSaveTitle.disabled = busy || !currentMindMap;
  document.getElementById("saveMindMap").disabled = busy || !currentMindMap;
  elements.map.setAttribute("aria-busy", String(busy));
}

function showMindMap(payload, sourceId, query = payload.query) {
  renderMindMap(mindMapTree(payload.nodes));
  currentMindMap = { sourceId, query, nodes: payload.nodes };
  elements.mapSaveTitle.value = payload.name || "";
  elements.mapSaveStatus.textContent = "";
  document.getElementById("mapHint").textContent =
    `${payload.nodes.length} concepts · Expand with + · Drag to pan · Scroll to move · Ctrl/⌘ + wheel to zoom`;
}

async function showSavedMindMaps(selectedName) {
  const source = document.getElementById("mindMapSource");
  const sourceId = source.value;
  const savedMap = elements.savedMap;
  const previous = selectedName ?? (savedMap.dataset.sourceId === sourceId ? savedMap.value : "");
  const mapIsOpen = currentMindMap?.sourceId === sourceId;
  savedMap.dataset.sourceId = sourceId;
  savedMap.replaceChildren(new Option("No saved maps", ""));
  savedMap.disabled = true;
  if (!mapIsOpen) {
    currentMindMap = null;
    elements.mapSaveTitle.value = "";
    elements.mapSaveStatus.textContent = "";
    setMindMapBusy(mindMapBusy);
    showMapMessage(sourceId ? "Break your sources down." : "Your map starts with a source",
      sourceId ? "Open a saved map or generate a new one." : "Add a document, website, or video to this notebook first.");
  }
  if (!sourceId) return;

  try {
    const path = `/notebooks/${notebookId}/sources/${encodeURIComponent(sourceId)}/maps`;
    const { maps } = await apiRequest(path);
    if (source.value !== sourceId) return;
    savedMap.replaceChildren(new Option(maps.length ? "Choose a map" : "No saved maps", ""),
      ...maps.map((name) => new Option(name, name)));
    savedMap.disabled = mindMapBusy || !maps.length;
    if (maps.includes(previous)) {
      savedMap.value = previous;
      if (!mapIsOpen) await loadSelectedMindMap();
    }
  } catch (error) {
    if (source.value === sourceId) showToast(`Could not load saved maps: ${error.message}`);
  }
}

async function loadSelectedMindMap() {
  const source = document.getElementById("mindMapSource");
  const sourceId = source.value;
  const name = elements.savedMap.value;
  if (!name) return;
  currentMindMap = null;
  elements.mapSaveTitle.value = "";
  setMindMapBusy(false);
  const isSelected = () => source.value === sourceId && elements.savedMap.value === name && !mindMapBusy;
  try {
    const path = `/notebooks/${notebookId}/sources/${encodeURIComponent(sourceId)}/maps/${encodeURIComponent(name)}`;
    const payload = await apiRequest(path);
    if (isSelected()) {
      elements.mapQuery.value = payload.query || "";
      showMindMap(payload, sourceId);
      setMindMapBusy(false);
    }
  } catch (error) {
    if (isSelected()) showMapMessage("Couldn't open this map", error.message);
  }
}

async function generateSelectedMindMap() {
  const sourceId = document.getElementById("mindMapSource").value;
  if (mindMapBusy || !sourceId) return;
  const query = elements.mapQuery.value.trim();
  const request = { document_id: sourceId };
  if (query) request.query = query;
  currentMindMap = null;
  elements.savedMap.value = "";
  elements.mapSaveTitle.value = "";
  elements.mapSaveStatus.textContent = "";
  setMindMapBusy(true);
  showMapMessage("Connecting the ideas", "Building a mind map from your selected source…", true);
  document.getElementById("mapHint").textContent = "";
  try {
    const payload = await apiRequest(`/notebooks/${notebookId}/mindmap`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
    if (document.getElementById("mindMapSource").value === sourceId) {
      showMindMap(payload, sourceId, query);
    }
  } catch (error) {
    showMapMessage("Couldn't generate this map", `${error.message} Try Generate map again.`);
    document.getElementById("mapHint").textContent = "Choose a source and try again.";
    showToast(`Mind map failed: ${error.message}`);
  } finally {
    setMindMapBusy(false);
  }
}

async function saveSelectedMindMap(event) {
  event.preventDefault();
  if (mindMapBusy || !currentMindMap) return;
  const { sourceId, query, nodes } = currentMindMap;
  const title = elements.mapSaveTitle.value.trim();
  if (!title) {
    elements.mapSaveStatus.textContent = "Enter a map title.";
    return;
  }
  setMindMapBusy(true, "Saving…");
  elements.mapSaveStatus.textContent = "";
  try {
    const payload = await apiRequest(`/notebooks/${notebookId}/sources/${encodeURIComponent(sourceId)}/save_map`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, query, nodes }),
    });
    if (currentMindMap?.sourceId !== sourceId) return;
    elements.mapSaveTitle.value = payload.name;
    elements.mapSaveStatus.textContent = `Saved ${payload.name}.`;
    await showSavedMindMaps(payload.name);
  } catch (error) {
    elements.mapSaveStatus.textContent = error.message;
  } finally {
    setMindMapBusy(false);
  }
}

function openMindMap() {
  elements.modal.classList.add("open");
  elements.modal.setAttribute("aria-hidden", "false");
  document.body.style.overflow = "hidden";
  if (!mindMapBusy) showSavedMindMaps();
  requestAnimationFrame(fitMindMap);
  document.getElementById("closeMindMap").focus();
}

function closeMindMap() {
  stopMapZoom();
  elements.modal.classList.remove("open");
  elements.modal.setAttribute("aria-hidden", "true");
  document.body.style.overflow = "";
  document.getElementById("graphweaverButton").focus();
}

document.getElementById("closeMindMap").addEventListener("click", closeMindMap);
elements.modal.addEventListener("click", (event) => {
  if (event.target === elements.modal) closeMindMap();
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && elements.modal.classList.contains("open")) closeMindMap();
});

document.getElementById("graphweaverButton").addEventListener("click", openMindMap);

const chapterDialog = document.getElementById("chapterSummariesModal");
const chapterSource = document.getElementById("chapterSummarySource");
const generateChapterSummaries = document.getElementById("generateChapterSummaries");
let chapterRequest;
let chapterView = "summaries";

async function showChapterSummaries(generate = false) {
  if (generate && !sessionSourceIds) return;
  chapterRequest?.abort();
  const controller = new AbortController();
  chapterRequest = controller;
  const source = mindMapSources.find((item) => item.document_id === chapterSource.value);
  const tree = document.getElementById("chapterSummaryTree");
  const status = document.getElementById("chapterSummaryStatus");
  const title = document.getElementById("chapterSummaryHeading");
  const locations = document.getElementById("chapterSummaryLocations");
  const text = document.getElementById("chapterSummaryText");
  tree.replaceChildren();
  text.replaceChildren();
  locations.hidden = true;
  const showFormulae = chapterView === "formulae";
  const showProcedures = chapterView === "procedures";
  title.textContent = showFormulae ? "Formulae" : showProcedures ? "Procedures" : "Select a section";
  generateChapterSummaries.disabled = true;
  generateChapterSummaries.textContent = generate ? "Generating…" : "Generate summaries";
  chapterSource.disabled = generate || !mindMapSources.length;
  status.textContent = source
    ? (generate ? "Generating study guide…" : "Loading summaries…")
    : "Add a source to view its study guide.";
  if (!source) return;

  try {
    const path = `/sources/${encodeURIComponent(source.document_id)}/summaries`;
    const sections = await apiRequest(path, { method: generate ? "POST" : "GET", signal: controller.signal });
    if (controller.signal.aborted) return;
    if (!sections.length) {
      status.textContent = sessionSourceIds ? "Generate summaries to build this source’s study guide." : "No deep summaries have been generated for this source.";
      return;
    }
    generateChapterSummaries.textContent = "Regenerate summaries";
    if (showProcedures) {
      let count = 0;
      for (const section of sections) {
        for (const procedure of section.procedures || []) {
          const card = document.createElement("article");
          card.className = "formula-sheet-entry";
          const name = document.createElement("h4");
          renderFormattedText(name, procedure.procedure_name);
          const reference = document.createElement("p");
          reference.className = "chapter-locations";
          reference.textContent = section.section_name;
          const steps = document.createElement("ol");
          for (const step of procedure.steps) {
            const item = document.createElement("li");
            renderFormattedText(item, step);
            steps.appendChild(item);
          }
          card.append(name, reference, steps);
          text.appendChild(card);
          count++;
        }
      }
      status.textContent = count ? `${count} ${count === 1 ? "procedure" : "procedures"}` : "No procedures found in this source.";
      return;
    }
    if (showFormulae) {
      let count = 0;
      for (const section of sections) {
        for (const formula of section.formulas) {
          const card = document.createElement("article");
          card.className = "formula-sheet-entry";
          const name = document.createElement("h4");
          name.textContent = formula.formula_name;
          const reference = document.createElement("p");
          reference.className = "chapter-locations";
          reference.textContent = formula.chapter_name || section.section_name;
          const expression = document.createElement("div");
          expression.className = "formula-sheet-expression";
          expression.textContent = formula.expression;
          if (window.katex && /[\\$=+*/^_<>≤≥≈×÷∑√−-]/.test(formula.expression)) {
            let latex = formula.expression.trim().replace(
              /^\$\$([\s\S]*)\$\$$|^\$([\s\S]*)\$$|^\\\[([\s\S]*)\\\]$|^\\\(([\s\S]*)\\\)$/,
              "$1$2$3$4",
            ).replace(/_\s*\{\s*_\s*\{([^{}]+)\}\s*\}/g, "_{$1}");
            if (/(?<!\\)&/.test(latex) && !/^\\begin\s*\{/.test(latex)) {
              latex = "\\begin{aligned}" + latex + "\\end{aligned}";
            }
            try {
              window.katex.render(latex, expression, { displayMode: true });
            } catch {
              expression.textContent = formula.expression;
            }
          }
          const description = document.createElement("p");
          description.textContent = formula.description;
          card.append(name, reference, expression, description);
          text.appendChild(card);
          count++;
        }
      }
      status.textContent = count ? `${count} ${count === 1 ? "formula" : "formulae"}` : "No formulae found in this source.";
      return;
    }
    status.textContent = `${sections.length} ${sections.length === 1 ? "section" : "sections"}`;
    const root = document.createElement("details");
    root.open = true;
    const label = document.createElement("summary");
    label.textContent = source.title;
    const list = document.createElement("ul");
    for (const section of sections) {
      const branch = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = section.section_name;
      button.setAttribute("aria-pressed", "false");
      button.addEventListener("click", () => {
        list.querySelector('[aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
        button.setAttribute("aria-pressed", "true");
        title.textContent = section.section_name;
        const range = section.character_range || section.token_range;
        const unit = section.character_range ? "Characters" : "Tokens";
        locations.textContent = `${unit} ${range[0].toLocaleString()}–${range[1].toLocaleString()}`;
        locations.hidden = false;
        renderFormattedText(text, section.description);
        text.parentElement.scrollTop = 0;
      });
      branch.appendChild(button);
      list.appendChild(branch);
    }
    root.append(label, list);
    tree.appendChild(root);
    list.querySelector("button")?.click();
  } catch (error) {
    if (!controller.signal.aborted) {
      status.textContent = `Could not ${generate ? "generate" : "load"} summaries. ${error.message}`;
      generateChapterSummaries.textContent = "Generate summaries";
    }
  } finally {
    if (!controller.signal.aborted) {
      generateChapterSummaries.disabled = false;
      chapterSource.disabled = false;
    }
  }
}

function openSourceGuide(view) {
  chapterView = view;
  generateChapterSummaries.hidden = !sessionSourceIds;
  document.getElementById("chapterSummariesTitle").textContent =
    view === "formulae" ? "Formulae sheet" : view === "procedures" ? "Procedures" : "Source summaries";
  const previous = chapterSource.value;
  chapterSource.replaceChildren(...mindMapSources.map((source) =>
    new Option(source.title, source.document_id)));
  chapterSource.disabled = !mindMapSources.length;
  if (!mindMapSources.length) chapterSource.add(new Option("No sources yet", ""));
  if (mindMapSources.some((source) => source.document_id === previous)) chapterSource.value = previous;
  chapterDialog.showModal();
  showChapterSummaries();
}
document.getElementById("deepSummaryButton").addEventListener("click", () => openSourceGuide("summaries"));
document.getElementById("chapterSummariesButton").addEventListener("click", () => openSourceGuide("summaries"));
document.getElementById("formulaeSheetButton").addEventListener("click", () => openSourceGuide("formulae"));
document.getElementById("proceduresSheetButton").addEventListener("click", () => openSourceGuide("procedures"));
generateChapterSummaries.addEventListener("click", () => showChapterSummaries(true));
chapterSource.addEventListener("change", () => showChapterSummaries());
chapterDialog.addEventListener("close", () => chapterRequest?.abort());

document.getElementById("mindMapForm").addEventListener("submit", (event) => {
  event.preventDefault();
  generateSelectedMindMap();
});
document.getElementById("regenerateMap").addEventListener("click", generateSelectedMindMap);
document.getElementById("mindMapSource").addEventListener("change", () => showSavedMindMaps());
elements.savedMap.addEventListener("change", loadSelectedMindMap);
document.getElementById("saveMindMapForm").addEventListener("submit", saveSelectedMindMap);
document.getElementById("mapZoomOut").addEventListener("click", () => animateMapZoom((mapZoomFrame === null ? mapZoom : mapZoomTarget) - 0.1));
document.getElementById("mapZoomIn").addEventListener("click", () => animateMapZoom((mapZoomFrame === null ? mapZoom : mapZoomTarget) + 0.1));
document.getElementById("mapFit").addEventListener("click", fitMindMap);
document.getElementById("mapCollapse").addEventListener("click", () => {
  if (mindMapRoot) renderMindMap(mindMapRoot);
});
window.addEventListener("resize", () => {
  if (elements.modal.classList.contains("open")) updateMapScale();
});

const mapViewport = document.getElementById("mapViewport");
let mapDrag = null;
let suppressMapClick = false;
mapViewport.addEventListener("wheel", (event) => {
  if (!mindMapRoot) return;
  if (event.ctrlKey || event.metaKey) {
    event.preventDefault();
    const bounds = mapViewport.getBoundingClientRect();
    const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? mapViewport.clientHeight : 1;
    const delta = Math.max(-120, Math.min(120, event.deltaY * unit));
    animateMapZoom((mapZoomFrame === null ? mapZoom : mapZoomTarget) * Math.exp(-delta * 0.0025),
      { x: event.clientX - bounds.left, y: event.clientY - bounds.top });
  } else if (event.shiftKey || (mapViewport.scrollHeight <= mapViewport.clientHeight && mapViewport.scrollWidth > mapViewport.clientWidth)) {
    event.preventDefault();
    const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? mapViewport.clientWidth : 1;
    mapViewport.scrollLeft += (event.deltaY || event.deltaX) * unit;
  }
}, { passive: false });
mapViewport.addEventListener("click", (event) => {
  if (!suppressMapClick) return;
  event.preventDefault();
  event.stopPropagation();
}, true);
mapViewport.addEventListener("pointerdown", (event) => {
  if (event.pointerType !== "mouse" || event.button !== 0 || event.target.closest(".map-branch-toggle")) return;
  stopMapZoom();
  suppressMapClick = false;
  mapDrag = { x: event.clientX, y: event.clientY, left: mapViewport.scrollLeft, top: mapViewport.scrollTop, moved: false };
});
mapViewport.addEventListener("pointermove", (event) => {
  if (!mapDrag) return;
  if (!mapDrag.moved && Math.hypot(event.clientX - mapDrag.x, event.clientY - mapDrag.y) < 5) return;
  if (!mapDrag.moved) {
    mapDrag.moved = true;
    suppressMapClick = true;
    mapViewport.setPointerCapture(event.pointerId);
    mapViewport.classList.add("dragging");
  }
  event.preventDefault();
  mapViewport.scrollLeft = mapDrag.left - event.clientX + mapDrag.x;
  mapViewport.scrollTop = mapDrag.top - event.clientY + mapDrag.y;
});
mapViewport.addEventListener("lostpointercapture", () => {
  mapDrag = null;
  mapViewport.classList.remove("dragging");
});
mapViewport.addEventListener("pointerup", (event) => {
  if (mapViewport.hasPointerCapture(event.pointerId)) mapViewport.releasePointerCapture(event.pointerId);
  mapDrag = null;
  mapViewport.classList.remove("dragging");
  setTimeout(() => { suppressMapClick = false; }, 0);
});
mapViewport.addEventListener("pointercancel", () => {
  mapDrag = null;
  suppressMapClick = false;
  mapViewport.classList.remove("dragging");
});
mapViewport.addEventListener("pointerleave", () => {
  if (mapDrag && !mapDrag.moved) mapDrag = null;
});

document.getElementById("askFromMap").addEventListener("click", () => {
  const prompt = elements.prompt.value.trim();
  if (!prompt) {
    showToast("Select a concept first");
    return;
  }
  closeMindMap();
  submitPrompt(prompt);
});

setMindMapBusy(false);
if (notebookId) {
  document.querySelector(".workspace").classList.toggle("notebook-home", !sessionId);
  document.querySelectorAll("[data-notebook-home]").forEach((element) => { element.hidden = Boolean(sessionId); });
  document.getElementById("sessionLibrary").hidden = Boolean(sessionId);
  const loading = sessionId ? openSavedSession() : Promise.all([loadNotebook(), loadSessions()]);
  loading.catch((error) => {
    if (sessionId) {
      document.getElementById("sessionBar").hidden = false;
      document.getElementById("activeSessionName").textContent = "Could not open session";
    }
    showToast(`Could not load notebook: ${error.message}`);
  });
  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState !== "visible" || !sessionSourceIds) return;
    try {
      const { sources } = await apiRequest(`/notebooks/${encodeURIComponent(notebookId)}/sources`);
      const selected = sources.filter((source) => sessionSourceIds.has(source.document_id));
      if (selected.length !== mindMapSources.length) {
        renderSources(selected);
        elements.sourcePreview.hidden = true;
      }
    } catch (error) {
      console.warn(error.message);
    }
  });
} else {
  window.location.replace("notebooks.html");
}
