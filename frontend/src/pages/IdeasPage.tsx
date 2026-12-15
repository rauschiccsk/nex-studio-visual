// Nápady (DEV-318, docs/specs/ideas.md) — a new idea talked over with Poradca before any project exists.
//
// Director 06.11.2026: „Návrhy nových projektov sa mi zhromažďujú. Navrhni mi riešenie, aby som mohol tie návrhy robiť
// pokiaľ ty pracuješ nad kokpitom.“ — „Robiť nový projekt pod iným cudzím projektom, je nelogické.“ So this screen
// needs no pinned project. On the left my ideas (the admin account sees all) with where each stands; on the right the
// talk with Poradca — the same answers, attachments and live progress as in a project's Poradca — and, under the latest
// brief, the two ways it ends: a new project, or the brief added to an existing one. The address carries the idea
// (`/projektant/<id>`); bare `/napady` starts a new one. Director 06.11.2026 on the name: „Súhlasím, nazveme to Nápady“.
//
// DEV-580 — a talk is about a new project or a change of an existing one, chosen before its first message and named
// first wherever it is shown; a change pins its project in the menu. Director 01.12.2026: „na tejto obrazovke nie je na
// prvý pohľad (intuitívne) vidno, že ktorou aplikáciou pracujem.“

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { Lightbulb } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import IdeaMove from "@/components/poradca/IdeaMove";
import IdeaOutcomeActions from "@/components/poradca/IdeaOutcomeActions";
import IdeaProjectChoice, { NEW_PROJECT } from "@/components/poradca/IdeaProjectChoice";
import IdeaProjectTicket from "@/components/poradca/IdeaProjectTicket";
import PoradcaAnswer from "@/components/poradca/PoradcaAnswer";
import DedoQuestionCard from "@/components/poradca/DedoQuestionCard";
import PoradcaComposer, { AGREE, type IncomingQuestion } from "@/components/poradca/PoradcaComposer";
import PoradcaConversationItem, {
  type Removal,
} from "@/components/poradca/PoradcaConversationItem";
import QuestionAttachments from "@/components/poradca/QuestionAttachments";
import { draftKey } from "@/hooks/useDraft";
import { useFollowBottom } from "@/hooks/useFollowBottom";
import { usePoradcaConversation } from "@/hooks/usePoradcaConversation";
import {
  CHOOSE_SUBJECT,
  followUpStart,
  followUpTitle,
  ideaListLine,
  ideaReferencesWait,
  ideaStateLabel,
  ideaSubject,
} from "@/lib/ideas";
import { formatCost } from "@/lib/poradcaAnswer";
import { toUpload } from "@/lib/poradcaAttachments";
import {
  createIdeaApi,
  getIdeaApi,
  listIdeasApi,
  setIdeaProjectApi,
  throwAwayIdeaApi,
} from "@/services/api/ideas";
import { listProjectsApi } from "@/services/api/projects";
import { workable } from "@/lib/projectArchive";
import {
  askPoradcaApi,
  continueWithDedoApi,
  getPoradcaStatusApi,
  renamePoradcaConversationApi,
} from "@/services/api/poradca";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { isAdminAccount } from "@/services/permissions";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useAuthStore } from "@/store/authStore";
import { ideaStartedOnJourney, useJourneyStore } from "@/store/journeyStore";
import type { ProjectRead } from "@/types";
import type { Idea, IdeaDetail, PoradcaStatus } from "@/types/poradca";
import { formatDate } from "@/utils/format";
import { latestProposalId } from "@/lib/poradcaHandoff";

const NEW_IDEA_DRAFT = "nove";

/** DEV-331 — an idea that ended in a project leaves only the list; its talk stays with the project (Director 09.11.2026). */
function ideaRemoval(idea: Idea): Removal | undefined {
  if (idea.state !== "founded" && idea.state !== "added") return undefined;
  const where = idea.outcome_project_name
    ? `projektu ${idea.outcome_project_name}`
    : "projektu";
  return {
    question: `Odstrániť „${idea.title}“ zo zoznamu rozhovorov s Projektantom?`,
    note: idea.talk_in_project
      ? `Rozhovor ostane v Poradcovi ${where}.`
      : `Tiket ostane v evidencii ${where} v Plane.`,
    action: "Odstrániť",
  };
}

export default function IdeasPage() {
  const { ideaId } = useParams<{ ideaId: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  // DEV-350: a new idea opened from a founded one starts with what the cockpit knows — read once, then wiped.
  const [incoming, setIncoming] = useState<IncomingQuestion | null>(null);
  // DEV-580: a follow-up talk is a change of the project it follows.
  const [followedSlug, setFollowedSlug] = useState<string | null>(null);
  useEffect(() => {
    const state = location.state as { followUp?: string; projectSlug?: string } | null;
    if (ideaId || !state?.followUp) return;
    setIncoming({ question: state.followUp, held: null, fill: true });
    setFollowedSlug(state.projectSlug ?? null);
    window.history.replaceState({}, "");
  }, [ideaId, location.state]);
  const setSelectedProject = useActiveContextStore((s) => s.setSelectedProject);
  const pinnedSlug = useActiveContextStore((s) => s.selectedProject?.slug ?? null);
  const pinned = useRef(pinnedSlug);
  pinned.current = pinnedSlug;
  const journey = useJourneyStore((s) => s.current);
  // DEV-580: the projects a talk can change — loaded where it is chosen (a new talk, or „Zmeniť“ in the header).
  const [projects, setProjects] = useState<ProjectRead[] | null>(null);
  const [subject, setSubject] = useState("");
  const [changingProject, setChangingProject] = useState(false);
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [current, setCurrent] = useState<IdeaDetail | null>(null);
  const user = useAuthStore((s) => s.user);
  const [status, setStatus] = useState<PoradcaStatus | null>(null);
  const [loadError, setLoadError] = useState<HumanError | null>(null);
  // On a phone the list and the talk take turns, as in Poradca; from md up they stand side by side.
  const [pane, setPane] = useState<"list" | "talk">("talk");
  const conversationId = current?.conversation_id ?? null;
  const {
    detail,
    error: convError,
    setDetail,
  } = usePoradcaConversation(conversationId);

  const refreshList = useCallback(async () => {
    try {
      setIdeas(await listIdeasApi());
    } catch (e: unknown) {
      setLoadError(humanizeApiError(e, "Rozhovory s Projektantom sa nepodarilo načítať"));
    }
  }, []);

  // DEV-352: the idea the page shows now. An answer about one it has left is dropped (as usePoradcaConversation does
  // with a talk): it came late and would lock a follow-up opened from it, or show an idea the address does not name.
  const shownIdea = useRef(ideaId);
  shownIdea.current = ideaId;

  const refreshCurrent = useCallback(async () => {
    if (!ideaId) {
      setCurrent(null);
      return;
    }
    try {
      const fresh = await getIdeaApi(ideaId);
      if (shownIdea.current === ideaId) setCurrent(fresh);
    } catch (e: unknown) {
      if (shownIdea.current !== ideaId) return;
      setCurrent(null);
      setLoadError(humanizeApiError(e, "Rozhovor s Projektantom sa nepodarilo načítať"));
    }
  }, [ideaId]);

  useEffect(() => {
    void refreshList();
    getPoradcaStatusApi()
      .then(setStatus)
      .catch((e: unknown) =>
        setLoadError(
          humanizeApiError(e, "Stav Projektanta sa nepodarilo zistiť"),
        ),
      );
  }, [refreshList]);

  useEffect(() => {
    setLoadError(null);
    setChangingProject(false);
    void refreshCurrent();
  }, [refreshCurrent]);

  const needProjects = (!ideaId || changingProject) && projects === null;
  useEffect(() => {
    if (!needProjects) return;
    let live = true;
    listProjectsApi({ limit: 100 })
      .then((found) => live && setProjects(workable(found.items ?? [])))
      .catch((e: unknown) => live && setLoadError(humanizeApiError(e, "Projekty sa nepodarilo načítať")));
    return () => {
      live = false;
    };
  }, [needProjects]);

  // DEV-580: a new talk knows what it is about when the window already says it — the founded project it follows, or the
  // Sprievodca journey it starts on (the Manažér chose the project when he started „Úprava existujúceho projektu“).
  useEffect(() => {
    if (ideaId) {
      setSubject("");
      return;
    }
    if (followedSlug) {
      const followed = projects?.find((p) => p.slug === followedSlug);
      if (followed) setSubject(followed.id);
      return;
    }
    if (!journey || journey.idea_id) return;
    if (journey.kind === "change_app" && journey.project_id) setSubject(journey.project_id);
    else if (journey.kind === "new_app") setSubject(NEW_PROJECT);
  }, [ideaId, followedSlug, projects, journey]);

  // DEV-580: while a talk about a change is open, the menu has its project pinned — as the project's own page does.
  useEffect(() => {
    const slug = current?.project_slug;
    const name = current?.project_name;
    if (!slug || !name) return;
    if (pinned.current === slug) return;
    setSelectedProject({ slug, name });
  }, [current?.project_slug, current?.project_name, setSelectedProject]);

  // A finished answer may have brought a brief: where the idea stands is read again with the conversation.
  const lastMessage = detail?.messages?.[detail.messages.length - 1];
  const finishedAnswers = (detail?.messages ?? []).filter(
    (m) => m.author === "poradca" && m.status !== "running",
  ).length;
  useEffect(() => {
    if (finishedAnswers === 0) return;
    void refreshCurrent();
    void refreshList();
  }, [finishedAnswers, refreshCurrent, refreshList]);

  const thread = useFollowBottom<HTMLDivElement>(
    `${detail?.messages?.length ?? 0}:${lastMessage?.steps?.length ?? 0}:${lastMessage?.status ?? ""}`,
    conversationId,
  );
  const running = !!detail?.messages?.some((m) => m.status === "running");
  // DEV-766 — „Pokračovať s odpoveďou Deda“: the Projektant's next turn, opened by Dedo's answer.
  async function continueWithDedo() {
    if (!conversationId) return;
    thread.follow();
    setDetail(await continueWithDedoApi(conversationId));
  }
  // DEV-432 — only the newest proposal of the idea's conversation puts something into Riadiace centrum.
  const latestProposal = latestProposalId(detail?.messages ?? []);
  const notReady =
    status && !status.ready ? (status.problems ?? []).join("; ") : null;
  const concluded = current?.state === "founded" || current?.state === "added";
  const latestBrief = useMemo(
    () =>
      [...(detail?.messages ?? [])]
        .reverse()
        .find(
          (m) =>
            m.author === "poradca" &&
            m.status === "done" &&
            (m.idea_project || m.idea_addition),
        ) ?? null,
    [detail],
  );

  function openProjectPoradca() {
    if (!current?.outcome_project_slug) return;
    setSelectedProject({
      slug: current.outcome_project_slug,
      name: current.outcome_project_name ?? current.outcome_project_slug,
    });
    navigate(
      `/poradca?${new URLSearchParams({ c: current.conversation_id }).toString()}`,
    );
  }

  async function changeProject(value: string) {
    if (!current) return;
    try {
      setCurrent(await setIdeaProjectApi(current.id, value === NEW_PROJECT ? null : value));
      setChangingProject(false);
      void refreshList();
    } catch (e: unknown) {
      setLoadError(humanizeApiError(e, "Projekt rozhovoru sa nepodarilo zmeniť"));
    }
  }

  // DEV-331 — renamed and deleted in its row exactly as a Poradca conversation (Director 09.11.2026).
  async function rename(idea: Idea, title: string): Promise<boolean> {
    try {
      await renamePoradcaConversationApi(idea.conversation_id, title);
      await refreshList();
      if (idea.id === ideaId) void refreshCurrent();
      return true;
    } catch (e: unknown) {
      setLoadError(humanizeApiError(e, "Rozhovor sa nepodarilo premenovať"));
      return false;
    }
  }

  async function remove(idea: Idea): Promise<boolean> {
    try {
      await throwAwayIdeaApi(idea.id);
      if (idea.id === ideaId) navigate("/projektant");
      await refreshList();
      return true;
    } catch (e: unknown) {
      setLoadError(humanizeApiError(e, "Rozhovor sa nepodarilo vymazať"));
      return false;
    }
  }

  function open(path: string) {
    navigate(path);
    setPane("talk");
  }

  return (
    <div className="grid h-full grid-cols-1 grid-rows-[auto_minmax(0,1fr)] bg-[var(--color-canvas)] md:grid-cols-[260px_minmax(0,1fr)] md:grid-rows-1">
      <div
        role="tablist"
        aria-label="Čo ukázať"
        className="row-start-1 flex border-b border-[var(--color-border-default)] bg-[var(--color-surface)] md:hidden"
      >
        {(
          [
            ["list", "Rozhovory"],
            ["talk", "Rozhovor"],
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

      <aside
        className={`row-start-2 flex min-h-0 flex-col border-r border-[var(--color-border-default)] bg-[var(--color-surface)] md:col-start-1 md:row-start-1 ${
          pane === "list" ? "" : "max-md:hidden"
        }`}
      >
        <div className="flex items-center justify-between px-3 py-3">
          <h1 className="text-sm font-semibold text-[var(--color-text-primary)]">
            Projektant
          </h1>
          <button
            type="button"
            onClick={() => open("/projektant")}
            className="flex items-center gap-1 rounded-lg bg-primary-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-primary-500"
          >
            <Lightbulb className="h-3.5 w-3.5" /> Nový rozhovor
          </button>
        </div>
        <ul
          aria-label="Moje rozhovory s Projektantom"
          className="min-h-0 flex-1 space-y-1 overflow-y-auto px-2 pb-3"
        >
          {ideas.length === 0 && (
            <li className="px-2 text-xs text-[var(--color-text-muted)]">
              Zatiaľ žiadny rozhovor s Projektantom.
            </li>
          )}
          {ideas.map((i) => (
            <PoradcaConversationItem
              key={i.id}
              noun="projektant"
              conversation={{
                title: i.title,
                running: i.running,
                version_number: null,
                updated_at: i.updated_at,
              }}
              active={i.id === ideaId}
              busy={i.running}
              authorName={null}
              subtitle={ideaListLine(i, `${formatDate(i.updated_at)}${i.cost != null ? ` · ${formatCost(i.cost)}` : ""}`)}
              removal={ideaRemoval(i)}
              onSelect={() => open(`/projektant/${i.id}`)}
              onRename={(title) => rename(i, title)}
              onDelete={() => remove(i)}
            />
          ))}
        </ul>
      </aside>

      <section
        className={`row-start-2 flex min-h-0 min-w-0 flex-col md:col-start-2 md:row-start-1 ${
          pane === "talk" ? "" : "max-md:hidden"
        }`}
      >
        {current && (
          <header className="flex flex-shrink-0 flex-wrap items-center gap-3 border-b border-[var(--color-border-default)] px-4 py-2">
            <div className="min-w-0 flex-1">
              {/* DEV-580: what the talk is about comes first — the talk's own name is free text. */}
              <p className="flex flex-wrap items-center gap-2 text-sm font-bold text-[var(--color-accent-text)]">
                <span data-testid="idea-subject">{ideaSubject(current)}</span>
                {!concluded && !changingProject && (
                  <button
                    type="button"
                    onClick={() => setChangingProject(true)}
                    className="text-xs font-normal underline"
                  >
                    Zmeniť
                  </button>
                )}
              </p>
              {changingProject && !concluded && (
                <div className="my-1 flex flex-wrap items-end gap-2">
                  <IdeaProjectChoice
                    value={
                      current.project_slug
                        ? (projects?.find((p) => p.slug === current.project_slug)?.id ?? "")
                        : NEW_PROJECT
                    }
                    projects={projects ?? []}
                    disabled={projects === null}
                    onChange={(value) => void changeProject(value)}
                  />
                  <button
                    type="button"
                    onClick={() => setChangingProject(false)}
                    className="pb-2 text-xs underline"
                  >
                    Zrušiť
                  </button>
                </div>
              )}
              <h2 className="truncate text-sm font-semibold text-[var(--color-text-primary)]">
                {current.title}
              </h2>
              <p className="text-[11px] text-[var(--color-text-muted)]">
                {ideaStateLabel(current)} · {current.author_name}
              </p>
            </div>
            {/* DEV-542: the admin account moves the idea to another account; everyone sees how it moved. */}
            <IdeaMove
              ideaId={current.id}
              moves={current.moves ?? []}
              canMove={isAdminAccount(user)}
              onMoved={() => {
                void refreshList();
                void refreshCurrent();
              }}
            />
          </header>
        )}
        {current && concluded && (
          <div
            role="status"
            className="flex flex-shrink-0 flex-wrap items-center gap-3 border-b border-[var(--color-border-default)] bg-[var(--color-state-success-bg)] px-4 py-2 text-xs text-[var(--color-state-success-fg)]"
          >
            <span>
              {current.state === "founded"
                ? `Z rozhovoru vznikol projekt ${current.outcome_project_name}; zadanie je vo verzii 0.1.0.`
                : `Zadanie je tiketom projektu ${current.outcome_project_name}; verziu mu určí Manažér v Plane tiketoch.`}
              {current.plane_identifier
                ? ` Tiket v DEV: ${current.plane_identifier}.`
                : ""}{" "}
              {current.talk_in_project
                ? "Rozhovor pokračuje v Poradcovi projektu."
                : "Projekt vedie iný manažér — rozhovor ostáva tu v Projektantovi."}
            </span>
            {current.talk_in_project && (
              <>
                <button
                  type="button"
                  onClick={() =>
                    navigate(`/projects/${current.outcome_project_slug}`)
                  }
                  className="underline"
                >
                  Otvoriť projekt
                </button>
                <button
                  type="button"
                  onClick={openProjectPoradca}
                  className="underline"
                >
                  Pokračovať v Poradcovi projektu
                </button>
              </>
            )}
            {current.state === "founded" && (
              <button
                type="button"
                onClick={() =>
                  navigate("/projektant", {
                    state: {
                      followUp: followUpStart(current),
                      projectSlug: current.outcome_project_slug,
                    },
                  })
                }
                className="underline"
              >
                Nový rozhovor nadväzujúci na tento projekt
              </button>
            )}
          </div>
        )}
        {current && (
          <IdeaProjectTicket
            key={current.id}
            idea={current}
            onFiled={(outcome) =>
              setCurrent((prev) =>
                prev?.id === outcome.id ? { ...prev, ...outcome } : prev,
              )
            }
          />
        )}

        <div
          ref={thread.ref}
          onScroll={thread.onScroll}
          role="log"
          aria-label="Rozhovor s Projektantom"
          className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3"
        >
          <ErrorNote error={loadError} />
          {convError && (
            <p className="text-xs text-[var(--color-state-error-fg)]">
              {convError}
            </p>
          )}
          {!ideaId && (
            <div className="max-w-xl space-y-2 text-xs text-[var(--color-text-muted)]">
              <IdeaProjectChoice
                value={subject}
                projects={projects ?? []}
                disabled={projects === null}
                onChange={setSubject}
              />
              <p>
                Vlož svoj nápad na nový projekt alebo na zmenu existujúceho — kratší text napíš rovno sem,
                dlhší návrh (Markdown z Obsidianu, text alebo PDF) prilož
                sponkou vedľa poľa, aj s náčrtmi obrazoviek. Projektant si ho
                prečíta celý, pozrie, čo už máme, opýta sa ťa po jednej otázke a
                nakoniec napíše zadanie prvej verzie.
              </p>
              <p>
                Z hotového zadania založíš tlačidlom nový projekt, alebo ho
                pridáš do existujúceho projektu, keď sa ukáže, že tam patrí.
                Projektant sám nič nezaloží a nič nezmení.
              </p>
            </div>
          )}
          {(detail?.messages ?? []).map((m) =>
            m.author === "dedo" ? (
              <DedoQuestionCard
                key={m.id}
                message={m}
                agentName="Projektant"
                running={running}
                onContinue={continueWithDedo}
              />
            ) : m.author === "human" ? (
              <div
                key={m.id}
                className="ml-auto max-w-[80%] whitespace-pre-wrap rounded-lg border border-[var(--color-accent-primary)]/30 bg-[var(--color-accent-primary)]/10 px-3 py-2 text-sm text-[var(--color-text-primary)]"
              >
                {m.content}
                {conversationId && (m.attachments ?? []).length > 0 && (
                  <QuestionAttachments
                    conversationId={conversationId}
                    attachments={m.attachments ?? []}
                  />
                )}
              </div>
            ) : (
              <div key={m.id} className="space-y-2">
                <PoradcaAnswer
                  message={m}
                  scopeVersion={null}
                  projectVersions={[]}
                  agentName="Projektant"
                  latest={m.id === latestProposal}
                  referencesWaitFor={current ? ideaReferencesWait(current) : null}
                />
                {current && !concluded && latestBrief?.id === m.id && (
                  <IdeaOutcomeActions
                    idea={current}
                    message={m}
                    onEnded={(outcome) => {
                      setCurrent((prev) =>
                        prev?.id === outcome.id ? { ...prev, ...outcome } : prev,
                      );
                      void refreshList();
                    }}
                  />
                )}
              </div>
            ),
          )}
        </div>

        <PoradcaComposer
          draftKey={draftKey("ideas", ideaId ?? NEW_IDEA_DRAFT)}
          disabledReason={
            !ideaId && subject === ""
              ? CHOOSE_SUBJECT
              : concluded
              ? current?.talk_in_project
                ? "Rozhovor skončil v projekte — pokračuje v Poradcovi projektu."
                : "Rozhovor skončil — zadanie je tiketom projektu, ktorý vedie iný manažér."
              : notReady
                ? `Projektant teraz nevie bežať: ${notReady}`
                : running
                  ? "Projektant odpovedá — ďalšiu správu pošleš, keď dokončí."
                  : null
          }
          limits={status}
          incoming={ideaId ? null : incoming}
          placeholder={ideaId ? "Odpovedz Projektantovi…" : "Opíš, čo chceš postaviť alebo zmeniť…"}
          // DEV-408: Projektant asks so that „Súhlasím“ is a full answer — one click, once he has said something.
          quickReply={ideaId && lastMessage?.author === "poradca" ? AGREE : undefined}
          onAsk={async (question, files) => {
            thread.follow();
            const uploads = await Promise.all(files.map(toUpload));
            if (conversationId) {
              setDetail(await askPoradcaApi(conversationId, question, uploads));
            } else {
              // DEV-350: a follow-up idea is named by what the person wants, not by the cockpit's first sentence.
              const title = followUpTitle(question) ?? undefined;
              // DEV-580: a change names its project, so Projektant hears it with the first question.
              const projectId = subject !== NEW_PROJECT ? subject : undefined;
              const created = await createIdeaApi(question, uploads, title, projectId);
              // DEV-538: an idea started on a journey of Sprievodca belongs to it — its outcome moves the journey on.
              void ideaStartedOnJourney(created.id);
              navigate(`/projektant/${created.id}`);
            }
            void refreshList();
          }}
        />
      </section>
    </div>
  );
}
