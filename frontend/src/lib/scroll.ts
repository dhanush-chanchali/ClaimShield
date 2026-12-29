export type SectionId = "overview" | "planner" | "workspace" | "governance" | "metrics";

export function prefersReducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function scrollToElement(el: HTMLElement | null): void {
  el?.scrollIntoView({
    behavior: prefersReducedMotion() ? "auto" : "smooth",
    block: "start",
  });
}

export function scrollToSection(id: SectionId): void {
  scrollToElement(document.getElementById(id));
}
