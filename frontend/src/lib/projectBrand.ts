// DEV-718 — a project's abbreviation and colour are data of the project, the same on every screen (the card and list of
// Projekty, the strip of work in progress, the left panel, Inštalácie, the project's page). 10.12.2026 the Director:
// „Karty projektu chcem mať farebné prehľadné …“ — the colours are nex-shared's accent and six category colours, readable
// in every theme and mode (backend/services/project_brand.py PALETTE holds the same keys).

export const PROJECT_COLOURS = [
  "accent",
  "category-1",
  "category-2",
  "category-3",
  "category-4",
  "category-5",
  "category-6",
] as const;
export type ProjectColour = (typeof PROJECT_COLOURS)[number];

/** The classes of a colour: a tinted badge, the solid stripe of a card, a dot. Written out whole so Tailwind sees them. */
const CLASSES: Record<ProjectColour, { badge: string; stripe: string; dot: string }> = {
  accent: {
    badge: "bg-primary-600/20 border-primary-600/30 text-primary-700 dark:text-primary-400",
    stripe: "bg-primary-600",
    dot: "bg-primary-600",
  },
  "category-1": {
    badge: "bg-[var(--color-category-1-solid)]/20 border-[var(--color-category-1-solid)]/30 text-[var(--color-category-1)]",
    stripe: "bg-[var(--color-category-1-solid)]",
    dot: "bg-[var(--color-category-1-solid)]",
  },
  "category-2": {
    badge: "bg-[var(--color-category-2-solid)]/20 border-[var(--color-category-2-solid)]/30 text-[var(--color-category-2)]",
    stripe: "bg-[var(--color-category-2-solid)]",
    dot: "bg-[var(--color-category-2-solid)]",
  },
  "category-3": {
    badge: "bg-[var(--color-category-3-solid)]/20 border-[var(--color-category-3-solid)]/30 text-[var(--color-category-3)]",
    stripe: "bg-[var(--color-category-3-solid)]",
    dot: "bg-[var(--color-category-3-solid)]",
  },
  "category-4": {
    badge: "bg-[var(--color-category-4-solid)]/20 border-[var(--color-category-4-solid)]/30 text-[var(--color-category-4)]",
    stripe: "bg-[var(--color-category-4-solid)]",
    dot: "bg-[var(--color-category-4-solid)]",
  },
  "category-5": {
    badge: "bg-[var(--color-category-5-solid)]/20 border-[var(--color-category-5-solid)]/30 text-[var(--color-category-5)]",
    stripe: "bg-[var(--color-category-5-solid)]",
    dot: "bg-[var(--color-category-5-solid)]",
  },
  "category-6": {
    badge: "bg-[var(--color-category-6-solid)]/20 border-[var(--color-category-6-solid)]/30 text-[var(--color-category-6)]",
    stripe: "bg-[var(--color-category-6-solid)]",
    dot: "bg-[var(--color-category-6-solid)]",
  },
};

/** The colours' names for the colour choice in the project's settings. */
export const COLOUR_LABELS: Record<ProjectColour, string> = {
  accent: "Modrá",
  "category-1": "Farba 1",
  "category-2": "Farba 2",
  "category-3": "Farba 3",
  "category-4": "Farba 4",
  "category-5": "Farba 5",
  "category-6": "Farba 6",
};

export interface ProjectBrand {
  slug: string;
  name: string;
  abbreviation?: string | null;
  color?: string | null;
}

function isColour(value: string | null | undefined): value is ProjectColour {
  return (PROJECT_COLOURS as readonly string[]).includes(value ?? "");
}

/** A project without its own colour yet still keeps one colour everywhere — derived from its slug. */
function colourOf(slug: string, color?: string | null): ProjectColour {
  if (isColour(color)) return color;
  let hash = 0;
  for (const ch of slug) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return PROJECT_COLOURS[hash % PROJECT_COLOURS.length]!;
}

/** The words' first letters of a name (NEX Team Calendar → NTC) — a project without an abbreviation yet. */
function initialsOf(name: string): string {
  return (name.match(/[A-Za-z0-9]+/g) ?? []).map((w) => w[0]!.toUpperCase()).join("").slice(0, 4) || "?";
}

export interface Brand {
  abbreviation: string;
  colour: ProjectColour;
  badge: string;
  stripe: string;
  dot: string;
}

export function brandOf(project: ProjectBrand): Brand {
  const colour = colourOf(project.slug, project.color);
  return {
    abbreviation: project.abbreviation || initialsOf(project.name || project.slug),
    colour,
    ...CLASSES[colour],
  };
}
