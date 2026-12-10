// DEV-718 — a project's abbreviation in its colour, the same on every screen that names the project.
import { brandOf, type ProjectBrand } from "@/lib/projectBrand";
import { useProjectBrands } from "@/hooks/useProjectBrands";

interface Props {
  slug: string;
  name: string;
  /** A brand the caller already holds (the project list); otherwise the shared answer of GET /projects/brands. */
  brand?: Pick<ProjectBrand, "abbreviation" | "color">;
  size?: "xs" | "sm" | "base" | "md";
  className?: string;
}

const SIZES = {
  xs: "h-4 min-w-[1.75rem] px-1 text-[9px] rounded",
  sm: "h-5 min-w-[2rem] px-1.5 text-[10px] rounded-md",
  // DEV-722 — on a card of the board, where nothing reads smaller than 13 points.
  base: "h-6 min-w-[2.5rem] px-1.5 text-[13px] rounded-md",
  md: "h-10 min-w-[2.5rem] px-1.5 text-sm rounded-lg",
};

export default function ProjectBadge({ slug, name, brand, size = "sm", className = "" }: Props) {
  const known = useProjectBrands()?.get(slug);
  const look = brandOf({ slug, name, ...(known ?? {}), ...(brand ?? {}) });
  return (
    <span
      data-project-badge={slug}
      title={name}
      className={`inline-flex shrink-0 items-center justify-center border font-bold font-mono tracking-tight ${SIZES[size]} ${look.badge} ${className}`.trim()}
    >
      {look.abbreviation}
    </span>
  );
}
