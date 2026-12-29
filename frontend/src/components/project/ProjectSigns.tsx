// DEV-1038 — the two signs of a project: the icon of its step and, beside it, whose turn it is; each says itself in
// words on hover and to a screen reader (the words its line writes).
import { stepSign, TURN_SIGNS, type Turn } from "@/lib/projectSigns";

interface Props {
  /** The step — a build's stage or the step after the build (:type:`StepKey`). */
  step: string;
  turn: Turn;
  /** Whose turn it is, in words — „agent pracuje“, „čaká na teba“, „čaká na GitHub“ … */
  turnLabel: string;
}

export default function ProjectSigns({ step, turn, turnLabel }: Props) {
  const { Icon: StepIcon, label } = stepSign(step);
  const { Icon: TurnIcon, tone, spin } = TURN_SIGNS[turn];
  return (
    <span className="flex shrink-0 items-center gap-0.5">
      <span role="img" aria-label={label} title={label} data-step={step} className="text-[var(--color-text-secondary)]">
        <StepIcon className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
      <span role="img" aria-label={turnLabel} title={turnLabel} data-turn={turn} className={tone}>
        <TurnIcon className={`h-3.5 w-3.5${spin ? " animate-spin" : ""}`} aria-hidden="true" />
      </span>
    </span>
  );
}
