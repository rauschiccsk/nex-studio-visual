/**
 * ControlCenterPage — the Riadiace centrum, the SPINE of NEX Studio v2 (spine STEP 1).
 *
 * Replaces the old Vývoj phase-automaton board + the AI Agent tab with ONE
 * screen: a live 1:1 conversation between the Manažér and the AI partner — exactly how the Director talks to
 * Dedo. A thin, HONEST FE over the backend spine: the conversation IS `board.recent_messages` streamed live
 * over the EXISTING pipeline WS; sends go through the EXISTING single-writer relay. No new WS client, no new
 * mutating call.
 *
 * Layout (CSS grid, single screen, three regions):
 *   - PhaseBar — read-only phase marker across the top of the conversation column.
 *   - ConversationThread — the centre (the only min-h-0 overflow region), with HonestStatusStrip pinned above.
 *   - ConversationComposer — the relay send box at the bottom.
 *   - TaskPlanRail — the right rail (placeholder; the real task-plan lands in step 3, same cell, no churn).
 *
 * Permissions: the pipeline is owner-or-``ri``. Any authenticated user reaches this route (the project list
 * is deliberately wider — a Medior sees every project and can pin one), so a refusal is a NORMAL state here,
 * not an impossible one: `usePipelineWs` latches it (`accessDenied`) and this page SAYS it, with the way out.
 * Project- + version-scoped (follows the pin); the transcript + relay are keyed on the selected version.
 */

import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { FolderOpen, Lock } from "lucide-react";
import { ResizeHandle, useWideScreen } from "nex-shared";

import { useActiveContextStore } from "@/store/activeContextStore";
import { useUserLayoutStore } from "@/store/userLayoutStore";
import { usePipelineWs } from "@/hooks/usePipelineWs";
import { toUpload } from "@/lib/poradcaAttachments";
import {
  relayPipelineMessageApi,
  postPipelineActionApi,
} from "@/services/api/pipeline";
import ConversationThread from "@/components/controlCenter/ConversationThread";
import ConversationComposer from "@/components/controlCenter/ConversationComposer";
import SpecApprovalBar from "@/components/controlCenter/SpecApprovalBar";
import ApproveBar from "@/components/controlCenter/ApproveBar";
import AgreementBar from "@/components/controlCenter/AgreementBar";
import { useAgreementDialog } from "@/hooks/useAgreementDialog";
import BlockRecoveryBar from "@/components/controlCenter/BlockRecoveryBar";
import SchemaApprovalBar from "@/components/controlCenter/SchemaApprovalBar";
import PrivateFilesPanel from "@/components/controlCenter/PrivateFilesPanel";
import { blockRecoveryOwnsInput, inputOwner } from "@/components/controlCenter/blockRecovery";
import { composerOffersRevise } from "@/components/controlCenter/reviseControl";
import { actionLabel } from "@/components/controlCenter/actionLabel";
import CockpitFaultBar from "@/components/controlCenter/CockpitFaultBar";
import ProjectWaitBar from "@/components/controlCenter/ProjectWaitBar";
import ReportAgainBar from "@/components/controlCenter/ReportAgainBar";
import RepeatConsultationBar from "@/components/controlCenter/RepeatConsultationBar";
import ContinueAfterFixBar from "@/components/controlCenter/ContinueAfterFixBar";
import DedoProposalBar from "@/components/controlCenter/DedoProposalBar";
import ReverifyBar from "@/components/controlCenter/ReverifyBar";
import MoveToRegularVersionBar from "@/components/controlCenter/MoveToRegularVersionBar";
import ReturnToPripravaBar from "@/components/controlCenter/ReturnToPripravaBar";
import ReverifyNoFixBar from "@/components/controlCenter/ReverifyNoFixBar";
import StartBuildBar from "@/components/controlCenter/StartBuildBar";
import CiGateBar from "@/components/controlCenter/CiGateBar";
import AskPoradcaBar from "@/components/controlCenter/AskPoradcaBar";
import PhaseBar from "@/components/controlCenter/PhaseBar";
import LivePreviewBar from "@/components/controlCenter/LivePreviewBar";
import { useVizualPreview } from "@/hooks/useVizualPreview";
import { vizualPreviewStanding } from "@/lib/vizualPreviewReady";
import BuildStatus from "@/components/controlCenter/BuildStatus";
import { useBuildStatus } from "@/components/controlCenter/useBuildStatus";
import HonestStatusStrip from "@/components/controlCenter/HonestStatusStrip";
import ShownVersionBar from "@/components/controlCenter/ShownVersionBar";
import TaskPlanRail from "@/components/controlCenter/TaskPlanRail";
import { guidesVersion } from "@/lib/guidePlace";
import { useJourneyStore } from "@/store/journeyStore";

/** DEV-601 — the phases in which the build's CI decides something the Manažér does: the gate of Verifikácia, the deploy. */
function ciDecides(state: { current_stage?: string | null; status?: string | null } | null): boolean {
  return state?.current_stage === "verifikacia" || state?.current_stage === "done" || state?.status === "done";
}

export default function ControlCenterPage() {
  const navigate = useNavigate();

  const selectedProject = useActiveContextStore((s) => s.selectedProject);
  const selectedVersion = useActiveContextStore((s) => s.selectedVersion);
  const versionId = selectedVersion?.versionId ?? null;
  // DEV-599: the bar of Sprievodca above shows this version's phases — the phase row would say them twice.
  const journey = useJourneyStore((s) => (s.activeId ? s.current : null));
  const guided = guidesVersion(journey, versionId, selectedProject?.slug ?? null);

  // The event-rendered transcript + live activity, streamed over the EXISTING pipeline WS (INVARIANT: no new
  // WS client — live streaming already reaches the FE over this hook).
  const {
    board,
    activity,
    reconnecting,
    error,
    accessDenied,
    versionGone,
    setBoard,
  } = usePipelineWs(versionId);
  // DEV-51: the build's CI, read ONCE — the phase-bar line, the status strip and the rail all show the same answer.
  const ci = useBuildStatus(versionId);
  // DEV-553: the dialog of the Staviteľ and Poradca, drawn in the conversation as it happens.
  const agreementTopics = useAgreementDialog(versionId ?? undefined, board?.recent_messages?.length ?? 0);
  // DEV-127: the live preview of the Vizuál step as it really is — the strip and „Schváliť vizuál“ read the same answer.
  const vizualPreview = useVizualPreview(versionId, board?.state?.current_stage);
  // DEV-62: a phone has room for one column — the conversation or the task plan, switched by the tabs on top.
  // From the tablet up both stand side by side and the tabs are not there.
  const [pane, setPane] = useState<"rozhovor" | "plan">("rozhovor");
  // DEV-483: Poradca's word per card from the summary of the fast path — shown on the cards left to decide.
  const conversationOnPhone = pane === "rozhovor" ? "" : "max-md:hidden";
  const planOnPhone = pane === "plan" ? "" : "max-md:hidden";
  // DEV-84 — a link to one task (`?uloha=20.1.1` from the repository tab) shows the plan, also on a phone.
  const [searchParams] = useSearchParams();
  const focusTask = searchParams.get("uloha");
  useEffect(() => {
    if (focusTask) setPane("plan");
  }, [focusTask]);
  // DEV-82: on a computer the task plan is as wide as the person left it (kept on the server); its left edge is the
  // handle. Until the layout arrives — and on a tablet or a phone — the column keeps its default from the classes.
  const wide = useWideScreen();
  const layout = useUserLayoutStore((s) => s.layout);
  const saveLayout = useUserLayoutStore((s) => s.save);
  const [planDragged, setPlanDragged] = useState<number | null>(null);
  const planLimit = wide ? layout?.limits.plan_width : undefined;
  const planWidth = planLimit ? (planDragged ?? layout?.plan_width ?? planLimit.default) : undefined;

  async function handleSend(text: string, images: File[] = []): Promise<{ deferred: boolean }> {
    if (!versionId) throw new Error("Najprv vyber verziu (pin v Projektoch).");
    // DEV-351: a version that has not started is started by „Spustiť tvorbu špecifikácie“ (StartBuildBar) — never by a
    // message. The first message used to start it as a conversation, without the five phases (a mode no build ever
    // used); the box is locked until the start is pressed, and this guard keeps it so.
    if (!board?.state) throw new Error("Verzia ešte nebeží — spusti tvorbu špecifikácie tlačidlom vyššie.");
    // Pipeline already exists → the SOLE mutating call is the single-writer relay (Model B): the engine, not
    // this page, writes the turn (enqueued behind an in-flight turn when ``deferred``).
    // DEV-534: the screenshots pasted into the message go with it, as Poradca's do.
    const res = await relayPipelineMessageApi(versionId, text, await Promise.all(images.map(toUpload)));
    return { deferred: res.deferred };
  }

  // DEV-297: „Uprav“ from the conversation box — the engine's ``uprav`` with the text as its comment.
  async function handleUprav(comment: string, images: File[] = []): Promise<void> {
    if (!versionId) throw new Error("Najprv vyber verziu (pin v Projektoch).");
    const uploads = await Promise.all(images.map(toUpload));
    const payload = uploads.length ? { comment, images: uploads } : { comment };
    setBoard(await postPipelineActionApi(versionId, { action: "uprav", payload }));
  }

  // --- Render guards (salvaged from the retired AI Agent tab) ---
  // v4.0.35: no role gate here — any authenticated user reaches Riadiace centrum; the backend authz layer
  // scopes a Junior to their OWN project's pipeline (they can only pin/drive projects they created).

  if (!selectedProject) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 bg-[var(--color-canvas)] p-6 text-center">
        <FolderOpen className="h-10 w-10 text-[var(--color-text-muted)]" />
        <h2 className="text-sm font-semibold text-[var(--color-text-secondary)]">
          Nemáš vybraný projekt
        </h2>
        <p className="max-w-md text-xs text-[var(--color-text-muted)]">
          Riadiace centrum beží nad konkrétnym projektom. Otvor{" "}
          <span className="font-mono">Projekty</span> a pripni projekt (a
          verziu).
        </p>
        <button
          onClick={() => navigate("/projects")}
          className="rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500"
        >
          → Otvor Projekty
        </button>
      </div>
    );
  }

  if (!versionId) {
    // Project pinned but no version sub-selection — the transcript + relay are version-scoped.
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 bg-[var(--color-canvas)] p-6 text-center">
        <p className="max-w-md text-xs text-[var(--color-text-muted)]">
          Vyber verziu projektu{" "}
          <span className="font-medium">{selectedProject.name}</span> (pin v
          Projektoch) — Riadiace centrum pracuje a komunikuje nad konkrétnou
          verziou.
        </p>
        <button
          onClick={() => navigate("/projects")}
          className="rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500"
        >
          → Otvor Projekty
        </button>
      </div>
    );
  }

  if (accessDenied) {
    // A permission refusal, said out loud. Every pipeline read for this version is owner-or-ri, but the
    // project list shows a Medior EVERY project — so he can pin one he does not own and land here. Before
    // this, the board simply stayed empty and the status strip read a calm "Voľný" while the socket retried
    // a door that never opens: the screen lied, and there was no way out without a terminal.
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 bg-[var(--color-canvas)] p-6 text-center">
        <Lock className="h-10 w-10 text-[var(--color-text-muted)]" />
        <h2 className="text-sm font-semibold text-[var(--color-text-secondary)]">
          Nemáš prístup k tomuto projektu
        </h2>
        <p className="max-w-md text-xs text-[var(--color-text-muted)]">
          Projekt <span className="font-medium">{selectedProject.name}</span>{" "}
          patrí niekomu inému, preto ti jeho Riadiace centrum nevieme otvoriť —
          nezobrazuje sa žiadny priebeh ani rozhovor. Riadiť ho môže jeho
          vlastník alebo Manažér; popros o to niekoho z nich, alebo si v
          Projektoch pripni vlastný projekt.
        </p>
        <button
          onClick={() => navigate("/projects")}
          className="rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500"
        >
          → Otvor Projekty
        </button>
      </div>
    );
  }

  if (versionGone) {
    // The pin lives in activeContextStore, so reopening Riadiace centrum after somebody deletes the pinned
    // version is an ordinary path, not an exotic one. Say what happened and offer the way out; before this
    // the socket simply reconnected once a second, forever, behind a board that never filled.
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 bg-[var(--color-canvas)] p-6 text-center">
        <h2 className="text-sm font-semibold text-[var(--color-text-secondary)]">
          Táto verzia už neexistuje
        </h2>
        <p className="max-w-md text-xs text-[var(--color-text-muted)]">
          Verzia, ktorú máš pripnutú, bola medzitým zmazaná, takže jej Riadiace
          centrum sa nedá otvoriť. Vyber si v projekte inú verziu.
        </p>
        <button
          onClick={() => navigate("/projects")}
          className="rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500"
        >
          → Otvor Projekty
        </button>
      </div>
    );
  }

  const working = board?.state?.status === "agent_working";
  // A framework_issue block (a NEX-Studio bug) locks the composer — the Manažér cannot chat their way out of it;
  // ReportAgainBar carries the one concrete move + the "technical team is on it" explanation.
  const frameworkBlocked =
    board?.state?.status === "blocked" &&
    board?.state?.block_reason === "framework_issue";
  // DEV-663: the version waits for its checks on GitHub — said once, in the bar beside the held step; nothing else.
  const checksPending = board?.ci_gate?.state === "pending";
  // Category I: when a BlockRecoveryBar (a blocked QUESTION / ERROR) owns the input above, de-emphasise the
  // always-open composer so there is ONE obvious input. Mirrors BlockRecoveryBar's own render gate (question +
  // the three error reasons); framework_issue / decision_needed have their own dedicated bars, excluded here.
  // ICCINT-43: ASK the bar which blocks it owns instead of hand-copying its list — the copy drifted the
  // moment a new reason was added, leaving the composer competing with a bar that had already claimed it.
  const blockRecoveryActive = blockRecoveryOwnsInput(board?.state);

  return (
    <div
      className="grid min-h-full grid-cols-1 grid-rows-[auto_auto_minmax(16rem,1fr)_auto_auto] md:h-full bg-[var(--color-canvas)] md:grid-cols-[minmax(0,1fr)_320px] md:grid-rows-[auto_minmax(0,1fr)_auto_auto]"
      style={planWidth ? { gridTemplateColumns: `minmax(0,1fr) ${planWidth}px` } : undefined}
    >
      {/* DEV-62: on a phone, the switch between the conversation and the task plan. */}
      <div
        role="tablist"
        aria-label="Čo ukázať"
        className="col-start-1 row-start-1 flex border-b border-[var(--color-border-default)] bg-[var(--color-surface)] md:hidden"
      >
        {(
          [
            ["rozhovor", "Rozhovor"],
            ["plan", "Plán úloh"],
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

      {/* Top — read-only phase bar (conversation column). */}
      <div className={`col-start-1 row-start-2 min-w-0 md:row-start-1 ${conversationOnPhone}`}>
        {/* DEV-1100: which version this is, and the one the project stands at when it is another. */}
        {selectedVersion && (
          <ShownVersionBar
            projectSlug={selectedProject.slug}
            projectName={selectedProject.name}
            versionId={selectedVersion.versionId}
            versionNumber={selectedVersion.versionNumber}
          />
        )}
        {!guided && <PhaseBar board={board ?? null} />}
        {/* DEV-600: „Kde sme skončili“ is gone from here — nobody wrote it from Riadiace centrum (one note since
            DEV-151); the note at a pause stays, and Prehľad shows the last one. */}
        {/* DEV-601: the build's CI decides from Verifikácia on — its gate, then the deploy (ICCINT-129). Before, the
            Staviteľ commits all the time and the row only said „CI ešte beží“; a red gate says the status strip. */}
        {/* DEV-663: while the checks run, the bar beside the held step names them (CiGateBar) — not this row too. */}
        {ciDecides(board?.state ?? null) && !checksPending && <BuildStatus stav={ci} />}
        {/* DEV-120: the live preview in its own window, during the Vizuál step — the Vizuál tab is gone. */}
        <LivePreviewBar
          board={board ?? null}
          preview={vizualPreview.preview}
          restarting={vizualPreview.restarting}
          error={vizualPreview.error}
          onRestart={vizualPreview.restart}
          startingTooLong={vizualPreview.startingTooLong}
        />
      </div>

      {/* Centre — the SPINE: honest status pinned above the live conversation thread (the overflow region). */}
      {/* DEV-547: what does not fit a squeezed row is cut off here, never drawn under the decisions below. */}
      <div
        className={`col-start-1 row-start-3 flex min-h-0 min-w-0 flex-col overflow-hidden md:row-start-2 ${conversationOnPhone}`}
      >
        <HonestStatusStrip
          state={board?.state ?? null}
          projectName={selectedProject.name}
          versionNumber={selectedVersion?.versionNumber ?? ""}
          reconnecting={reconnecting}
          error={error}
          verifiedProvenance={board?.verified_provenance}
          ci={ci}
          ciGate={board?.ci_gate}
          guided={guided}
        />
        <ConversationThread
          versionId={versionId}
          messages={board?.recent_messages ?? []}
          activity={activity}
          working={!!working}
          topics={agreementTopics}
          preview={vizualPreviewStanding(board?.state?.current_stage, vizualPreview.preview)}
        />
      </div>

      {/* Approval / change-request moment — sits between the thread and the relay send box. All bars are
          honest-by-construction (render null unless applicable) and mutually exclusive in practice:
          SpecApprovalBar on a settled Príprava (approve_spec, STEP 2); ApproveBar on a Návrh gate awaiting
          the Manažér (schvalit — advances to Programovanie); AgreementBar, and through it DecisionCardsBar,
          on a consultation blocker (decide — one Decision Card at a time, CR-V2-041); ReverifyBar on a settled
          version whose verified green drifted past HEAD (overit_znovu — CR-V2-057). */}
      {/* DEV-553: the bars under the conversation take at most about half the screen (a third on a phone) and scroll
          inside — the conversation, where the dialog of the Staviteľ and Poradca stands, never shrinks away under them;
          on a phone it keeps at least 16rem and the page scrolls. */}
      <div
        className={`col-start-1 row-start-4 max-h-[30vh] min-w-0 overflow-y-auto md:row-start-3 md:max-h-[45vh] ${conversationOnPhone}`}
      >
        {/* DEV-540: where the agreement of the Staviteľ and Poradca stands (their conversation is the thread above), and
            the decision cards — the ones left to the Manažér with Poradca's proposal; without the agreement, one by one. */}
        <AgreementBar board={board} versionId={versionId} onBoard={setBoard} />
        {/* ICCINT-25: right under the cards, because it is the same surface failing — when the cards could
            not be built, this is how you ask for them again instead of being left with the raw findings. */}
        <RepeatConsultationBar
          board={board}
          versionId={versionId}
          onBoard={setBoard}
        />
        {/* DEV-7: a database change waiting for Ri — „Schváliť" here, the answer box right below it. */}
        <SchemaApprovalBar
          board={board}
          versionId={versionId}
          onBoard={setBoard}
        />
        <BlockRecoveryBar
          board={board}
          versionId={versionId}
          onBoard={setBoard}
        />
        {/* DEV-44: what lies in private/ for the agent — seen and deletable without a terminal. */}
        <PrivateFilesPanel board={board} versionId={versionId} />
        <ReportAgainBar
          board={board}
          versionId={versionId}
          onBoard={setBoard}
        />
        {/* DEV-549: stopped on a fault of the cockpit Poradca filed a ticket for — the ticket, where it stands, and
            „Prečítaj odpoveď v tikete“. Exclusive with ReportAgainBar: the board offers one or the other. */}
        <CockpitFaultBar board={board} versionId={versionId} onBoard={setBoard} />
        {/* DEV-571: the build stands on another project of the cockpit — its ticket, where it stands, „Pokračovať“. */}
        <ProjectWaitBar board={board} versionId={versionId} onBoard={setBoard} />
        {/* ICCINT-13: the same story's next beat — ReportAgainBar says "our technical team is on it";
            once they have fixed it and released the build, this is the ONE button that carries it on.
            The two are mutually exclusive by construction (blocked vs. settled-after-fix). */}
        <ContinueAfterFixBar
          board={board}
          versionId={versionId}
          onBoard={setBoard}
        />
        {/* ICCINT-24: a finding our technical team left for the Manažér — editable, and sent to the agent
            only by his click, through the ordinary verb it names. Renders only when one is open. */}
        <DedoProposalBar
          board={board}
          versionId={versionId}
          onBoard={setBoard}
        />
        <SpecApprovalBar
          board={board}
          versionId={versionId}
          onBoard={setBoard}
        />
        <ApproveBar
          board={board}
          versionId={versionId}
          onBoard={setBoard}
          previewDown={
            !!vizualPreview.preview?.needed &&
            (vizualPreview.preview.state === "stopped" || vizualPreview.preview.state === "missing")
          }
          previewFailing={!!vizualPreview.preview?.needed && vizualPreview.preview.state === "failing"}
          previewStarting={!!vizualPreview.preview?.needed && vizualPreview.preview.state === "starting"}
        />
        {/* DEV-367: the whole Návrh / Vizuál is wrong — the version goes back to Príprava, after a second question. */}
        <ReturnToPripravaBar board={board} versionId={versionId} onBoard={setBoard} />
        {/* DEV-351: a version that has not started — its start, where the work happens. */}
        <StartBuildBar board={board} versionId={versionId} onBoard={setBoard} />
        {/* DEV-261: after Programovanie the step to Verifikácia waits for the CI of the pushed commit — the reason, or the
            fix of a red one, stands where „Prejsť na overenie" would. */}
        <CiGateBar board={board} versionId={versionId} onBoard={setBoard} ci={ci} />
        <ReverifyBar board={board} versionId={versionId} onBoard={setBoard} />
        {/* ICCINT-139: rýchla oprava, ktorá tam nepatrí, sa dá preniesť do riadnej verzie. */}
        <MoveToRegularVersionBar board={board} versionId={versionId} onBoard={setBoard} />
        <ReverifyNoFixBar
          board={board}
          versionId={versionId}
          onBoard={setBoard}
        />
      </div>

      {/* Bottom — the relay send box; on a FINISHED version „Opýtaj sa Poradcu" instead (ICCINT-167): no agent
          works on a done version, so a message there would go unanswered (the engine refuses it). */}
      <div className={`col-start-1 row-start-5 min-w-0 md:row-start-4 ${conversationOnPhone}`}>
        {board?.state?.current_stage === "done" ? (
          <AskPoradcaBar
            versionId={versionId}
            projectName={selectedProject.name}
            versionNumber={selectedVersion?.versionNumber ?? ""}
          />
        ) : (
          <ConversationComposer
            versionId={versionId}
            onRelay={handleSend}
            disabled={!versionId}
            frameworkBlocked={frameworkBlocked}
            blockedAbove={blockRecoveryActive}
            inputReady={!!board}
            owner={inputOwner(board?.state)}
            atVizual={board?.state?.current_stage === "vizual"}
            offersUprav={composerOffersRevise(board)}
            onUprav={handleUprav}
            upravLabel={actionLabel(board, "uprav")}
            notStarted={!!board && !board.state}
            checksPending={checksPending}
          />
        )}
      </div>

      {/* Right rail — the Plán úloh three-layer manager map (STEP 3), spanning the full height. Reads the live
          board (available_actions gates the "Zostaviť plán" trigger; recent_messages drives tree-freshness). */}
      <div
        className={`relative col-start-1 row-start-2 row-span-4 min-h-0 md:col-start-2 md:row-start-1 md:row-span-4 ${planOnPhone}`}
      >
        {planLimit && planWidth && (
          <ResizeHandle
            value={planWidth}
            min={planLimit.min}
            max={planLimit.max}
            defaultValue={planLimit.default}
            panel="right"
            onResize={setPlanDragged}
            onResizeEnd={(w) => {
              setPlanDragged(null);
              if (w !== (layout?.plan_width ?? planLimit.default))
                void saveLayout({ plan_width: w === planLimit.default ? null : w });
            }}
            label="Šírka Plánu úloh"
            className="absolute inset-y-0 left-0"
          />
        )}
        <TaskPlanRail
          versionId={versionId}
          messages={board?.recent_messages ?? []}
          board={board}
          onBoard={setBoard}
          ci={ci}
          focusTask={focusTask}
        />
      </div>
    </div>
  );
}
