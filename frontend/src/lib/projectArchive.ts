// DEV-703 — an archived project is not developed: lists that offer projects to work on leave it out; the project
// list shows it apart, under „Archív“.
import type { ProjectRead } from "@/types";

export const ARCHIVE_WHAT_HAPPENS =
  "Projekt sa prestane vyvíjať: zmizne z lišty Rozpracované a v zozname Projekty sa presunie do časti Archív. " +
  "Novú verziu ani stavbu na ňom nezačneš, kým ho nevrátiš. Jeho inštalácie u zákazníkov bežia ďalej a ostanú " +
  "na stránke Inštalácie. Vlastník sa nemení.";
export const ARCHIVED_NOTE =
  "Projekt je archivovaný — nevyvíja sa. Novú verziu ani stavbu nezačneš, kým ho nevrátiš z archívu; jeho " +
  "inštalácie u zákazníkov bežia ďalej.";

export function isArchived(project: Pick<ProjectRead, "status">): boolean {
  return project.status === "archived";
}

/** The projects one may work on — every one but the archived. */
export function workable<T extends Pick<ProjectRead, "status">>(projects: T[]): T[] {
  return projects.filter((project) => !isArchived(project));
}
