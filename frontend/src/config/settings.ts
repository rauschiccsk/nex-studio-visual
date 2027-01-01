/**
 * Runtime configuration of the cockpit frontend (KB icc/CLEAN_CODE.md §4) — intervals and limits in one place.
 */
export const SETTINGS = {
  /**
   * DEV-63: how often an open window asks the server whether a newer cockpit version is out — besides asking at load,
   * when the person switches to the window and when its connection to the server comes back. `/version.json` is a
   * tiny static file; a window left on screen learns about a deploy within a minute, not fifteen.
   */
  VERSION_CHECK_INTERVAL_MS: 60 * 1000,
  /**
   * DEV-780: how long the cockpit waits for an app's tab to answer that it loads the next opening itself, before it
   * opens a new tab instead (an app on an older template does not answer). The answer comes within milliseconds; the
   * new tab must still open while the browser counts the click as the person's own (Chromium: 5 s after the click).
   */
  APP_TAB_ANSWER_WAIT_MS: 1500,
  /**
   * DEV-378: how many installations the „Inštalácie“ page asks at once whether they live — a few at a time, never all
   * fifty customers' servers in one burst; the server shares each answer for a while.
   */
  INSTALLATION_STATUS_CONCURRENCY: 4,
  /**
   * DEV-714: after how long a question an agent put to Dedo, still unanswered, is shown to the Manažér as overdue — so
   * he decides whether to wait or go on without the answer.
   */
  DEDO_QUESTION_OVERDUE_HOURS: 4,
  /**
   * DEV-830: how often the bar of the subscription's limit in the top bar asks the server for the last measured state.
   * The server only reads its table — the state itself comes from the agents' turns and from „Prekontroluj teraz“.
   */
  SUBSCRIPTION_USAGE_REFRESH_MS: 60 * 1000,
  /**
   * DEV-1112: how often the indicator of Tester UAT in the top bar asks for the runs going and waiting — a run starts or
   * ends at any moment, and the list shows which card each one tries.
   */
  SKUSAC_QUEUE_REFRESH_MS: 10 * 1000,
  /**
   * DEV-1113: how often the UAT page reads its customers again while a run of Tester UAT holds a deploy back, so the
   * greyed-out actions light up without a reload when the run ends or is stopped.
   */
  UAT_TESTER_BUSY_POLL_MS: 10 * 1000,
  /**
   * DEV-1101: how soon Riadiace centrum asks again for the runs a version waits for, when the server did not answer —
   * an answer says itself how often to ask (``refresh_seconds``, how often the server asks GitHub).
   */
  CI_GATE_RUNS_RETRY_MS: 30 * 1000,
  /**
   * DEV-1329: how long „Nová verzia“ waits after the Zadanie gains or loses its words before it asks the proposal
   * again — a marked ticket, „Výrazná zmena“ or an upgrade kept or left out ask at once.
   */
  PROPOSAL_INTENT_PAUSE_MS: 500,
} as const;
