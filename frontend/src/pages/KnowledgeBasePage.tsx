/**
 * Knowledge Base — filesystem browser + viewer + editor + creator.
 *
 * Ported 1:1 from NEX Command `frontend/src/components/rag/KnowledgeBrowser.tsx`
 * (747 lines) per Director mandate 2026-05-07 (M1.D milestone).
 * Page wraps the browser at route ``/kb`` (see App.tsx).
 *
 * Adaptations for NEX Studio:
 *
 * * API style — NEX Studio's ``api`` wrapper returns ``T`` directly
 *   (NEX Command returns ``{ data: T }`` axios-like envelope).
 * * API prefix — ``/api/v1/knowledge/*`` (NEX Studio convention) vs
 *   NEX Command ``/api/knowledge/*``.
 * * AuthUser shape — NEX Studio has ``role: 'ri' | 'ha' | 'shu'``;
 *   NEX Command had ``role`` + ``shuhari_phase``. Mapping:
 *     ``isDirector`` (NEX Command "director" role) → ``role === 'ri'``
 *     ``canWrite`` (NEX Command ``shuhari_phase !== 'shu'``) → ``role !== 'shu'``
 * * RAG endpoints (``/api/v1/rag/search``, ``/api/v1/rag/document``)
 *   wired up in M3 — vector search shows ranked Qdrant matches in the
 *   document list. Cross-tenant ``/stats`` panel still M8 (Audit).
 * * AuditDashboard "Quality" sub-tab is dropped in M1 — comes back in
 *   M8 (Audit/Reports milestone).
 */

import { useState, useEffect, useCallback, useRef } from "react";

import { KbIndexStatusLine } from "@/components/kb/KbIndexStatusLine";
import {
  Search,
  FileText,
  FolderOpen,
  RefreshCw,
  Database,
  Plus,
  Pencil,
  Trash2,
  Save,
  X,
  Eye,
  Loader2,
  Copy,
  Check,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api } from "@/services/api";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { useAuthStore } from "@/store/authStore";
import { useSessionStore } from "@/store/sessionStore";
import { useCopyToClipboard } from "@/hooks/useCopyToClipboard";
import { RESTORED_DRAFT_LABEL, draftKey, useDraft } from "@/hooks/useDraft";
import { CodeBlock } from "@/components/markdown/CodeBlock";
import { KbTree } from "@/components/KbTree";
import type { KnowledgeDoc } from "@/types/knowledge";

// --- Interfaces ---

interface SearchResult {
  source_file: string;
  title: string;
  category: string;
  snippet: string;
  score: number;
}

// --- Helpers ---

function makeTitle(filename: string): string {
  let name = filename;
  if (name.endsWith(".md")) name = name.slice(0, -3);
  return name.replace(/[-_]/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function titleToFilename(title: string): string {
  return (
    title
      .trim()
      .toUpperCase()
      .replace(/\s+/g, "_")
      .replace(/[^A-Z0-9_]/g, "") + ".md"
  );
}

function extractProjectFromPath(relativePath: string): string | null {
  // Pre "Všetky" view: extract <slug> z "projects/<slug>/STATUS.md".
  const parts = relativePath.split("/");
  if (parts.length >= 2 && parts[0] === "projects" && parts[1]) {
    return parts[1];
  }
  return null;
}

// --- Component ---

/** What a create, save or delete answers — why the change did not reach GitHub, when it did not (DEV-94). */
interface WriteResult {
  unpublished?: string | null;
}

/** DEV-94: the copy of the Knowledge Base on MAGER reads GitHub — a change that stayed here is said, not hidden. */
function unpublishedNotice(reason: string): string {
  return `Zmena je uložená na ANDROSe, ale na GitHub sa nedostala — kópia Znalostnej bázy na MAGERi ju zatiaľ nemá. ${reason}`;
}

export default function KnowledgeBasePage() {
  const user = useAuthStore((s) => s.user);
  const isDirector = user?.role === "ri";
  const canWrite = user?.role !== "shu";

  const sessionRestored = useRef(false);

  // List state
  const [documents, setDocuments] = useState<KnowledgeDoc[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  // selectedCategory was the active filter in the previous two-column
  // layout; after the unified-tree refactor, every list view (tree,
  // flat-all, search) always works against the full document set, so
  // we no longer track it as state. The "Nový" doc creation form uses
  // a static default category ("icc") — see line below.
  // Note: the legacy `knowledgeCategory` slot in sessionStore is kept
  // intact for now (no migration), simply unused by this page.
  const [loading, setLoading] = useState(false);

  // View mode: 'tree' (hierarchical browser, default) or 'all'
  // (flat list of all documents — toggle "Všetky dokumenty" above tree).
  const [viewMode, setViewMode] = useState<"tree" | "all">("tree");

  // Viewer state
  const [selectedDoc, setSelectedDoc] = useState<KnowledgeDoc | null>(null);
  const [docContent, setDocContent] = useState("");
  const [loadingContent, setLoadingContent] = useState(false);

  // Mode: 'browse' | 'edit' | 'create'
  const [mode, setMode] = useState<"browse" | "edit" | "create">("browse");
  // DEV-62: a phone has room for one column — the list or the document, switched by the tabs on top. Opening a
  // document or starting a new one shows it. From the tablet up both stand side by side.
  const [pane, setPane] = useState<"zoznam" | "dokument">("zoznam");

  // Edit state
  const [editContent, setEditContent] = useState("");
  const [saving, setSaving] = useState(false);

  // DEV-32: a half-written document survives leaving the screen — it comes back when he opens the editor again
  // („Nový" or „Upraviť"). One draft for a new document, one per edited document; a successful save forgets it.
  const newDraft = useDraft(draftKey("kb-novy-dokument", "znalostna-baza"));
  const editDraft = useDraft(
    selectedDoc ? draftKey(`kb-uprava.${selectedDoc.relative_path}`, "znalostna-baza") : null,
  );

  // Create state
  const [newTitle, setNewTitle] = useState("");
  const [newCategory, setNewCategory] = useState("icc");
  const [newFilename, setNewFilename] = useState("");
  const [newContent, setNewContent] = useState("");

  // Delete state
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  // Search state — RAG wired in M3 (Qdrant vector search)
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResult[] | null>(null);
  const [searchInfo, setSearchInfo] = useState<string | null>(null);

  // Copy
  const [copyDoc, isDocCopied] = useCopyToClipboard();

  // Error — plain-Slovak HumanError (never a raw English backend detail).
  const [error, setError] = useState<HumanError | null>(null);
  const [unpublished, setUnpublished] = useState<string | null>(null);

  // --- API calls ---

  const loadCategories = useCallback(async () => {
    try {
      const data = await api.get<{ categories: string[] }>("/knowledge/categories");
      setCategories(data.categories);
    } catch {
      /* silent */
    }
  }, []);

  const loadDocuments = useCallback(async (category?: string | null) => {
    setLoading(true);
    setError(null);
    try {
      const params = category ? { category } : {};
      const data = await api.get<{ documents: KnowledgeDoc[]; count: number }>(
        "/knowledge/documents",
        { params },
      );
      setDocuments(data.documents);
    } catch (e) {
      setError(humanizeApiError(e, "Načítanie dokumentov zlyhalo"));
    }
    setLoading(false);
  }, []);

  const loadDocContent = async (doc: KnowledgeDoc) => {
    setLoadingContent(true);
    setError(null);
    try {
      const data = await api.get<{ relative_path: string; content: string }>(
        "/knowledge/documents/content",
        { params: { relative_path: doc.relative_path } },
      );
      setDocContent(data.content);
      setSelectedDoc(doc);
      setMode("browse");
      setSearchInfo(null);
      setSearchResults(null);
      useSessionStore.getState().setKnowledgeDocPath(doc.relative_path);
    } catch (e) {
      setError(humanizeApiError(e, "Načítanie dokumentu zlyhalo"));
    }
    setLoadingContent(false);
  };

  // Fallback for search hits whose ``source_file`` doesn't match a doc on
  // disk — load full document straight from Qdrant chunks (e.g. orphan
  // vectors from a previous index that points at a renamed file).
  const loadDocContentByPath = async (filePath: string) => {
    setLoadingContent(true);
    setError(null);
    const filename = filePath.replace(/\\/g, "/").split("/").pop() || filePath;
    try {
      const data = await api.get<{ relative_path: string; content: string }>(
        "/knowledge/documents/content",
        { params: { relative_path: filePath } },
      );
      setDocContent(data.content);
      setSelectedDoc({ relative_path: filePath, filename, category: "", size_bytes: 0 });
      setMode("browse");
      setSearchResults(null);
      useSessionStore.getState().setKnowledgeDocPath(filePath);
    } catch {
      try {
        const data = await api.get<{ content?: string; source_file?: string }>(
          "/rag/document",
          { params: { tenant: "icc", source_file: filePath } },
        );
        setDocContent(data.content || "");
        setSelectedDoc({ relative_path: filePath, filename, category: "", size_bytes: 0 });
        setMode("browse");
        setSearchResults(null);
        useSessionStore.getState().setKnowledgeDocPath(filePath);
      } catch (e) {
        setError(humanizeApiError(e, "Načítanie dokumentu zlyhalo"));
      }
    }
    setLoadingContent(false);
  };

  const doSearch = async () => {
    if (!searchQuery.trim()) {
      setSearchResults(null);
      setSearchInfo(null);
      return;
    }
    setLoading(true);
    setError(null);
    setSearchInfo(null);
    try {
      const data = await api.get<{ results: SearchResult[]; count: number }>(
        "/rag/search",
        { params: { tenant: "icc", query: searchQuery } },
      );
      setSearchResults(data.results);
      setSelectedDoc(null);
      setDocContent("");
      setMode("browse");
    } catch (e) {
      setError(humanizeApiError(e, "Vyhľadávanie zlyhalo"));
    }
    setLoading(false);
  };

  const refresh = useCallback(async () => {
    await Promise.all([loadDocuments(null), loadCategories()]);
  }, [loadDocuments, loadCategories]);

  const handleCreate = async () => {
    if (!newTitle.trim() || !newCategory || !newContent.trim()) return;
    setSaving(true);
    setError(null);
    setUnpublished(null);
    const filename = newFilename.trim() || titleToFilename(newTitle);
    try {
      const saved = await api.post<WriteResult>("/knowledge/documents", {
        category: newCategory,
        filename,
        content: newContent,
        tenant: "icc",
      });
      setUnpublished(saved?.unpublished ?? null);
      setMode("browse");
      setNewTitle("");
      setNewCategory("icc");
      setNewFilename("");
      setNewContent("");
      newDraft.clear();
      await refresh();
    } catch (e) {
      setError(humanizeApiError(e, "Vytvorenie dokumentu zlyhalo"));
    }
    setSaving(false);
  };

  const handleUpdate = async () => {
    if (!selectedDoc || !editContent.trim()) return;
    setSaving(true);
    setError(null);
    setUnpublished(null);
    try {
      const saved = await api.put<WriteResult>("/knowledge/documents", {
        relative_path: selectedDoc.relative_path,
        content: editContent,
        tenant: "icc",
      });
      setUnpublished(saved?.unpublished ?? null);
      setDocContent(editContent);
      editDraft.clear();
      setMode("browse");
      await refresh();
    } catch (e) {
      setError(humanizeApiError(e, "Uloženie zlyhalo"));
    }
    setSaving(false);
  };

  const handleDelete = async () => {
    if (!selectedDoc) return;
    setDeleting(true);
    setError(null);
    setUnpublished(null);
    try {
      const deleted = await api.delete<WriteResult>("/knowledge/documents", {
        params: { relative_path: selectedDoc.relative_path, tenant: "icc" },
      });
      setUnpublished(deleted?.unpublished ?? null);
      setSelectedDoc(null);
      setDocContent("");
      setConfirmDelete(false);
      setMode("browse");
      useSessionStore.getState().setKnowledgeDocPath(null);
      await refresh();
    } catch (e) {
      setError(humanizeApiError(e, "Zmazanie zlyhalo"));
    }
    setDeleting(false);
  };

  // --- Effects ---

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    loadDocuments(null);
    if (sessionRestored.current) {
      setSelectedDoc(null);
      setDocContent("");
    }
    setMode("browse");
    setSearchInfo(null);
    setSearchResults(null);
    setSearchQuery("");
  }, [loadDocuments]);

  useEffect(() => {
    if (sessionRestored.current || documents.length === 0) return;
    sessionRestored.current = true;
    const savedDocPath = useSessionStore.getState().knowledgeDocPath;
    if (savedDocPath) {
      const doc = documents.find((d) => d.relative_path === savedDocPath);
      if (doc) {
        loadDocContent(doc);
      }
    }
  }, [documents]);

  useEffect(() => {
    if (newTitle.trim()) {
      setNewFilename(titleToFilename(newTitle));
    }
  }, [newTitle]);

  useEffect(() => {
    if (selectedDoc || mode !== "browse") setPane("dokument");
  }, [selectedDoc, mode]);

  // --- Render ---

  return (
    <div className="flex h-[calc(100vh-100px)] flex-col bg-[var(--color-canvas)] rounded-xl border border-[var(--color-border-default)] overflow-hidden md:flex-row">
      <div
        role="tablist"
        aria-label="Čo ukázať"
        className="flex shrink-0 border-b border-[var(--color-border-default)] bg-[var(--color-surface)] md:hidden"
      >
        {(
          [
            ["zoznam", "Dokumenty"],
            ["dokument", "Dokument"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={pane === id}
            onClick={() => setPane(id)}
            className={`flex-1 py-2 text-xs font-medium ${
              pane === id
                ? "border-b-2 border-[var(--color-accent-primary)] text-[var(--color-text-primary)]"
                : "text-[var(--color-text-muted)]"
            }`}
          >
            {label}
          </button>
        ))}
      </div>
      {/* KB Tree column — unified hierarchical browser (replaces former
          categories sidebar + documents list) */}
      <div
        className={`min-h-0 flex-1 bg-[var(--color-surface)] border-r border-[var(--color-border-default)] flex flex-col min-w-0 md:w-80 md:flex-none ${
          pane === "zoznam" ? "" : "max-md:hidden"
        }`}
      >
        {/* Header */}
        <div className="p-3 border-b border-[var(--color-border-default)]">
          <h2 className="text-base font-semibold flex items-center gap-2 text-[var(--color-text-primary)]">
            <FolderOpen size={18} />
            Dokumentácia
          </h2>
          <div className="mt-2 flex items-center gap-1.5 text-xs text-[var(--color-text-secondary)]">
            <Database size={12} />
            <span>{documents.length} dokumentov</span>
          </div>
          <KbIndexStatusLine />
        </div>

        {/* Toolbar — Search + Hľadať + Refresh + Strom/Všetky toggle + Nový */}
        <div className="p-3 border-b border-[var(--color-border-default)] flex flex-col gap-2">
          <div className="flex gap-1.5">
            <div className="flex-1 relative">
              <Search
                className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--color-text-secondary)]"
                size={14}
              />
              <input
                spellCheck={false}
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && doSearch()}
                placeholder="Hľadať..."
                className="w-full pl-8 pr-2 py-1.5 bg-[var(--color-canvas)] border border-[var(--color-border-default)] rounded text-xs text-[var(--color-text-primary)] placeholder:text-[var(--color-text-muted)] focus:outline-none focus:ring-1 focus:ring-[var(--color-accent-focus)]"
              />
            </div>
            <button
              onClick={doSearch}
              className="px-2 py-1.5 bg-[var(--color-surface-active)] text-[var(--color-text-secondary)] rounded hover:bg-[var(--color-surface-hover)] text-xs transition-colors"
            >
              Hľadať
            </button>
            <button
              onClick={() => {
                setSearchQuery("");
                setSearchInfo(null);
                setSearchResults(null);
                refresh();
              }}
              className="p-1.5 bg-[var(--color-surface-active)] text-[var(--color-text-secondary)] rounded hover:bg-[var(--color-surface-hover)] transition-colors"
              title="Obnoviť"
            >
              <RefreshCw size={14} />
            </button>
          </div>
          <div className="flex gap-1.5">
            <button
              onClick={() =>
                setViewMode((m) => (m === "tree" ? "all" : "tree"))
              }
              className={`flex-1 px-2 py-1.5 rounded text-xs font-medium transition-colors ${
                viewMode === "all"
                  ? "bg-[var(--color-accent-primary)] text-white hover:bg-[var(--color-accent-primary-hover)]"
                  : "bg-[var(--color-surface-active)] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)]"
              }`}
              title="Prepínať medzi hierarchickým stromom a plochým zoznamom"
            >
              {viewMode === "tree" ? "Všetky dokumenty" : "← Strom"}
            </button>
            {canWrite && (
              <button
                aria-expanded={mode === "create"}
                onClick={() => {
                  setMode("create");
                  setSelectedDoc(null);
                  setDocContent("");
                  setNewTitle("");
                  setNewCategory("icc");
                  setNewFilename("");
                  setNewContent(newDraft.text);
                  setError(null);
                }}
                className="flex items-center gap-1 px-2 py-1.5 bg-[var(--color-accent-primary)] text-white rounded hover:bg-[var(--color-accent-primary-hover)] text-xs font-medium transition-colors"
              >
                <Plus size={14} /> Nový
              </button>
            )}
          </div>
        </div>

        {searchInfo && (
          <div className="px-3 py-2 bg-[var(--color-state-info-bg)] border-b border-[var(--color-border-default)] text-[var(--color-state-info-fg)] text-xs flex items-center justify-between">
            <span className="truncate">{searchInfo}</span>
            <button
              onClick={() => setSearchInfo(null)}
              className="text-[var(--color-state-info-fg)] hover:opacity-80 ml-2"
            >
              <X size={12} />
            </button>
          </div>
        )}

        {error && (
          <div className="px-3 py-2 bg-[var(--color-state-error-bg)] border-b border-[var(--color-border-default)] text-[var(--color-state-error-fg)] text-xs flex items-center justify-between">
            <span className="truncate">{error.message}</span>
            <button onClick={() => setError(null)} className="text-[var(--color-state-error-fg)] hover:opacity-80 ml-2">
              <X size={12} />
            </button>
          </div>
        )}

        {unpublished && (
          <div
            role="status"
            className="px-3 py-2 bg-[var(--color-state-warning-bg)] border-b border-[var(--color-border-default)] text-[var(--color-state-warning-fg)] text-xs flex items-start justify-between gap-2"
          >
            <span>{unpublishedNotice(unpublished)}</span>
            <button
              aria-label="Zavrieť upozornenie"
              onClick={() => setUnpublished(null)}
              className="text-[var(--color-state-warning-fg)] hover:opacity-80 shrink-0"
            >
              <X size={12} />
            </button>
          </div>
        )}

        {/* Tree / search results / flat-all list */}
        <div className="flex-1 overflow-y-auto py-1">
          {loading ? (
            <div className="p-4 flex items-center gap-2 text-[var(--color-text-secondary)] text-sm">
              <Loader2 size={14} className="animate-spin" /> Načítavam...
            </div>
          ) : searchResults !== null ? (
            searchResults.length === 0 ? (
              <div className="p-4 text-[var(--color-text-muted)] text-xs">Žiadne výsledky</div>
            ) : (
              searchResults.map((r) => (
                <button
                  key={r.source_file}
                  onClick={() => {
                    const norm = (s: string) => s.replace(/\\/g, "/");
                    const match = documents.find(
                      (d) =>
                        d.relative_path === r.source_file ||
                        norm(d.relative_path) === norm(r.source_file) ||
                        d.relative_path.endsWith(r.source_file) ||
                        r.source_file.endsWith(d.relative_path),
                    );
                    if (match) {
                      loadDocContent(match);
                    } else {
                      loadDocContentByPath(r.source_file);
                    }
                  }}
                  className="w-full text-left p-3 border-b border-[var(--color-border-default)] hover:bg-[var(--color-surface-hover)] transition-colors"
                >
                  <div className="flex items-center gap-2">
                    <Search size={12} className="text-[var(--color-text-link)] flex-shrink-0" />
                    <span className="font-medium truncate text-xs text-[var(--color-text-primary)]">{r.title}</span>
                  </div>
                  <div className="text-[10px] text-[var(--color-text-muted)] mt-1">
                    {r.category} · zhoda {Math.round(r.score * 100)} %
                  </div>
                  {r.snippet && (
                    <div className="text-[10px] text-[var(--color-text-muted)] mt-1 line-clamp-2">{r.snippet}</div>
                  )}
                </button>
              ))
            )
          ) : viewMode === "all" ? (
            documents.length === 0 ? (
              <div className="p-4 text-[var(--color-text-muted)] text-xs">Žiadne dokumenty</div>
            ) : (
              documents.map((doc) => {
                const project = extractProjectFromPath(doc.relative_path);
                return (
                  <button
                    key={doc.relative_path}
                    onClick={() => loadDocContent(doc)}
                    className={`w-full text-left p-2 border-b border-[var(--color-border-default)] hover:bg-[var(--color-surface-hover)] transition-colors ${
                      selectedDoc?.relative_path === doc.relative_path ? "bg-[var(--color-surface-active)]" : ""
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <FileText size={12} className="text-[var(--color-text-secondary)] flex-shrink-0" />
                      <span className="font-medium truncate text-xs text-[var(--color-text-primary)]">
                        {makeTitle(doc.filename)}
                      </span>
                    </div>
                    <div className="text-[10px] text-[var(--color-text-muted)] mt-0.5">
                      {project && (
                        <span className="text-[var(--color-text-link)] mr-1.5">[{project}]</span>
                      )}
                      {doc.category} · <span className="text-[var(--color-role-number,currentColor)]">{(doc.size_bytes / 1024).toFixed(1)}</span> kB
                    </div>
                  </button>
                );
              })
            )
          ) : (
            <KbTree
              documents={documents}
              selectedPath={selectedDoc?.relative_path ?? null}
              onSelect={loadDocContent}
              hideCredentials={!isDirector}
            />
          )}
        </div>
      </div>

      {/* Main content area — viewer / editor / creator */}
      <div className={`min-h-0 flex-1 flex flex-col min-w-0 ${pane === "dokument" ? "" : "max-md:hidden"}`}>
        {/* Viewer / Editor / Creator */}
        <div className="flex-1 flex flex-col overflow-hidden">
            {mode === "create" ? (
              <div className="flex-1 flex flex-col p-4 overflow-y-auto">
                <h2 className="text-lg font-semibold text-[var(--color-text-primary)] mb-4">Nový dokument</h2>
                <div className="space-y-3 mb-4">
                  <div>
                    <label className="block text-xs font-medium text-[var(--color-text-secondary)] mb-1">
                      Názov dokumentu
                    </label>
                    <input
                      lang="sk"
                      spellCheck={false}
                      type="text"
                      value={newTitle}
                      onChange={(e) => setNewTitle(e.target.value)}
                      placeholder="Popisný názov..."
                      className="w-full px-3 py-2 bg-[var(--color-surface)] border border-[var(--color-border-default)] rounded-lg text-sm text-[var(--color-text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--color-accent-focus)]"
                    />
                  </div>
                  <div className="flex gap-3">
                    <div className="flex-1">
                      <label className="block text-xs font-medium text-[var(--color-text-secondary)] mb-1">
                        Kategória
                      </label>
                      <select
                        value={newCategory}
                        onChange={(e) => setNewCategory(e.target.value)}
                        className="w-full sm:w-auto sm:max-w-md px-3 py-2 bg-[var(--color-surface)] border border-[var(--color-border-default)] rounded-lg text-sm text-[var(--color-text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--color-accent-focus)]"
                      >
                        {categories.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="flex-1">
                      <label className="block text-xs font-medium text-[var(--color-text-secondary)] mb-1">
                        Názov súboru
                      </label>
                      <input
                        spellCheck={false}
                        type="text"
                        value={newFilename}
                        onChange={(e) => setNewFilename(e.target.value)}
                        placeholder="NAZOV.md"
                        className="w-full px-3 py-2 bg-[var(--color-surface)] border border-[var(--color-border-default)] rounded-lg text-sm text-[var(--color-text-primary)] font-mono focus:outline-none focus:ring-2 focus:ring-[var(--color-accent-focus)]"
                      />
                    </div>
                  </div>
                </div>
                <label className="block text-xs font-medium text-[var(--color-text-secondary)] mb-1">
                  Obsah (text)
                </label>
                {newDraft.restored && newContent === newDraft.text && (
                  <p className="mb-1 text-[11px] text-[var(--color-text-muted)]">{RESTORED_DRAFT_LABEL}</p>
                )}
                <textarea
                  data-draft="kb-novy-dokument"
                  lang="sk"
                  spellCheck={true}
                  value={newContent}
                  onChange={(e) => {
                    setNewContent(e.target.value);
                    newDraft.setText(e.target.value);
                  }}
                  placeholder="# Názov dokumentu&#10;&#10;Text dokumentu..."
                  className="flex-1 min-h-[200px] px-3 py-2 bg-[var(--color-canvas)] border border-[var(--color-border-default)] rounded-lg text-sm text-[var(--color-text-primary)] font-mono resize-none focus:outline-none focus:ring-2 focus:ring-[var(--color-accent-focus)]"
                />
                <div className="flex gap-2 mt-4">
                  <button
                    onClick={handleCreate}
                    disabled={saving || !newTitle.trim() || !newContent.trim()}
                    className="flex items-center gap-1.5 px-4 py-2 bg-[var(--color-accent-primary)] text-white rounded-lg hover:bg-[var(--color-accent-primary-hover)] text-sm font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                    Uložiť
                  </button>
                  <button
                    onClick={() => setMode("browse")}
                    className="flex items-center gap-1.5 px-4 py-2 bg-[var(--color-surface-active)] text-[var(--color-text-secondary)] rounded-lg hover:bg-[var(--color-surface-hover)] text-sm transition-colors"
                  >
                    <X size={16} /> Zrušiť
                  </button>
                </div>
              </div>
            ) : selectedDoc ? (
              mode === "edit" ? (
                <div className="flex-1 flex flex-col p-4 overflow-hidden">
                  <div className="flex items-center justify-between mb-3">
                    <h2 className="text-lg font-semibold text-[var(--color-text-primary)]">
                      {makeTitle(selectedDoc.filename)}
                    </h2>
                    <span className="text-xs text-[var(--color-text-muted)]">{selectedDoc.relative_path}</span>
                  </div>
                  {editDraft.restored && editContent === editDraft.text && (
                    <p className="mb-1 text-[11px] text-[var(--color-text-muted)]">{RESTORED_DRAFT_LABEL}</p>
                  )}
                  <textarea
                    data-draft="kb-uprava"
                    lang="sk"
                    spellCheck={false}
                    value={editContent}
                    onChange={(e) => {
                      setEditContent(e.target.value);
                      editDraft.setText(e.target.value === docContent ? "" : e.target.value);
                    }}
                    className="flex-1 px-3 py-2 bg-[var(--color-canvas)] border border-[var(--color-border-default)] rounded-lg text-sm text-[var(--color-text-primary)] font-mono resize-none focus:outline-none focus:ring-2 focus:ring-[var(--color-accent-focus)]"
                  />
                  <div className="flex gap-2 mt-3">
                    <button
                      onClick={handleUpdate}
                      disabled={saving}
                      className="flex items-center gap-1.5 px-4 py-2 bg-[var(--color-accent-primary)] text-white rounded-lg hover:bg-[var(--color-accent-primary-hover)] text-sm font-medium transition-colors disabled:opacity-50"
                    >
                      {saving ? (
                        <Loader2 size={16} className="animate-spin" />
                      ) : (
                        <Save size={16} />
                      )}
                      Uložiť zmeny
                    </button>
                    <button
                      onClick={() => setMode("browse")}
                      className="flex items-center gap-1.5 px-4 py-2 bg-[var(--color-surface-active)] text-[var(--color-text-secondary)] rounded-lg hover:bg-[var(--color-surface-hover)] text-sm transition-colors"
                    >
                      <X size={16} /> Zrušiť
                    </button>
                  </div>
                </div>
              ) : (
                <div className="flex-1 flex flex-col overflow-hidden">
                  <div className="p-4 border-b border-[var(--color-border-default)] flex items-center justify-between">
                    <div>
                      <h2 className="text-lg font-semibold text-[var(--color-text-primary)]">
                        {makeTitle(selectedDoc.filename)}
                      </h2>
                      <div className="text-xs text-[var(--color-text-muted)] mt-1 flex gap-3">
                        <span>{selectedDoc.category}</span>
                        <span><span className="text-[var(--color-role-number,currentColor)]">{(selectedDoc.size_bytes / 1024).toFixed(1)}</span> kB</span>
                        <span className="font-mono text-[var(--color-role-code,currentColor)]">{selectedDoc.relative_path}</span>
                      </div>
                    </div>
                    <div className="flex gap-2">
                      <button
                        onClick={() => copyDoc(docContent)}
                        className="flex items-center gap-1.5 px-3 py-1.5 bg-[var(--color-surface-active)] text-[var(--color-text-secondary)] rounded hover:bg-[var(--color-surface-hover)] text-sm transition-colors"
                        title={isDocCopied ? "Skopírované!" : "Kopírovať obsah"}
                      >
                        {isDocCopied ? (
                          <>
                            <Check size={14} className="text-[var(--color-status-success)]" />
                            <span className="text-[var(--color-status-success)]">Skopírované</span>
                          </>
                        ) : (
                          <>
                            <Copy size={14} /> Kopírovať
                          </>
                        )}
                      </button>
                      {canWrite && (
                        <>
                          <button
                            onClick={() => {
                              setEditContent(editDraft.text || docContent);
                              setMode("edit");
                            }}
                            className="flex items-center gap-1.5 px-3 py-1.5 bg-[var(--color-surface-active)] text-[var(--color-text-secondary)] rounded hover:bg-[var(--color-surface-hover)] text-sm transition-colors"
                          >
                            <Pencil size={14} /> Upraviť
                          </button>
                          {!confirmDelete ? (
                            <button
                              onClick={() => setConfirmDelete(true)}
                              className="flex items-center gap-1.5 px-3 py-1.5 bg-[var(--color-state-error-bg)] text-[var(--color-state-error-fg)] rounded hover:opacity-90 text-sm transition-colors"
                            >
                              <Trash2 size={14} /> Zmazať
                            </button>
                          ) : (
                            <div className="flex items-center gap-2">
                              <span className="text-xs text-[var(--color-status-error)]">Naozaj zmazať?</span>
                              <button
                                onClick={handleDelete}
                                disabled={deleting}
                                className="flex items-center gap-1 px-2 py-1 bg-[var(--color-danger-solid)] text-white rounded text-xs hover:bg-[var(--color-danger-solid-hover)] disabled:opacity-50"
                              >
                                {deleting ? (
                                  <Loader2 size={12} className="animate-spin" />
                                ) : (
                                  "Áno"
                                )}
                              </button>
                              <button
                                onClick={() => setConfirmDelete(false)}
                                className="px-2 py-1 bg-[var(--color-surface-active)] text-[var(--color-text-secondary)] rounded text-xs hover:bg-[var(--color-surface-hover)]"
                              >
                                Nie
                              </button>
                            </div>
                          )}
                        </>
                      )}
                    </div>
                  </div>

                  <div className="flex-1 overflow-y-auto p-6">
                    {loadingContent ? (
                      <div className="flex items-center gap-2 text-[var(--color-text-secondary)]">
                        <Loader2 size={16} className="animate-spin" /> Načítavam obsah...
                      </div>
                    ) : (
                      <div className="prose prose-sm dark:prose-invert max-w-none prose-headings:text-[var(--color-text-primary)] prose-p:text-[var(--color-text-primary)] prose-strong:text-[var(--color-text-primary)] prose-li:text-[var(--color-text-primary)] prose-code:text-[var(--color-text-primary)] prose-a:text-[var(--color-text-link)] prose-td:text-[var(--color-text-primary)] prose-th:text-[var(--color-text-primary)] prose-table:border prose-table:border-[var(--color-border-strong)] prose-td:border prose-td:border-[var(--color-border-default)] prose-td:px-3 prose-td:py-1 prose-th:border prose-th:border-[var(--color-border-strong)] prose-th:px-3 prose-th:py-1 prose-th:bg-[var(--color-surface)]">
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm]}
                          components={{
                            code({ className, children, ...props }) {
                              const match = /language-(\w+)/.exec(className || "");
                              const isInline =
                                !className &&
                                typeof children === "string" &&
                                !children.includes("\n");
                              if (!isInline && match) {
                                return (
                                  <CodeBlock language={match[1]}>{String(children)}</CodeBlock>
                                );
                              }
                              if (
                                !isInline &&
                                typeof children === "string" &&
                                children.includes("\n")
                              ) {
                                return <CodeBlock>{String(children)}</CodeBlock>;
                              }
                              return (
                                <code
                                  className="bg-[var(--color-surface)] px-1.5 py-0.5 rounded text-sm"
                                  {...props}
                                >
                                  {children}
                                </code>
                              );
                            },
                            pre({ children }) {
                              return <>{children}</>;
                            },
                          }}
                        >
                          {docContent}
                        </ReactMarkdown>
                      </div>
                    )}
                  </div>
                </div>
              )
            ) : (
              <div className="flex-1 flex flex-col items-center justify-center text-[var(--color-text-muted)]">
                <Eye size={48} className="mb-4 text-[var(--color-text-muted)]" />
                <p className="text-sm">Vyber dokument zo zoznamu alebo vytvor nový</p>
              </div>
            )}
          </div>
      </div>
    </div>
  );
}
