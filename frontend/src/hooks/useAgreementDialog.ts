// DEV-553 — the dialog of the Staviteľ and Poradca of a build, kept current for the conversation of Riadiace centrum.
import { useCallback, useEffect, useState } from "react";

import { getAgreementDialogApi, type AgreementTopic } from "@/services/api/agreement";

/** How often the dialog asks again while Poradca answers. */
const DIALOG_POLL_MS = 3000;

/** DEV-553 — the dialog of a build, kept current: read when the conversation moves, and every few seconds while
 *  Poradca answers. A dialog that cannot be read leaves the conversation as it is. */
export function useAgreementDialog(versionId: string | undefined, seen: number): AgreementTopic[] | null {
  const [topics, setTopics] = useState<AgreementTopic[] | null>(null);

  const load = useCallback(async () => {
    if (!versionId) return;
    try {
      setTopics(await getAgreementDialogApi(versionId));
    } catch {
      setTopics(null);
    }
  }, [versionId]);

  useEffect(() => {
    setTopics(null);
  }, [versionId]);

  useEffect(() => {
    void load();
  }, [load, seen]);

  const answering = (topics ?? []).some((t) => t.status === "poradca");
  useEffect(() => {
    if (!answering) return;
    const timer = window.setInterval(() => void load(), DIALOG_POLL_MS);
    return () => window.clearInterval(timer);
  }, [answering, load]);

  return topics;
}
