import axe from "axe-core";

/** A control must have a name, and a menu must hold menu items. */
const AXE_RULES = [
  "button-name",
  "link-name",
  "aria-required-children",
  "aria-required-parent",
  "aria-allowed-role",
];

const text = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();

/** The text a control shows: its own text, less anything hidden from
 * assistive technology (icon glyphs are `aria-hidden`). */
function shownText(el: Element): string {
  const clone = el.cloneNode(true) as Element;
  // (`aria-hidden="false"` hides nothing.)
  clone.querySelectorAll("[aria-hidden='true'], [aria-hidden='']").forEach((n) => n.remove());
  return text(clone.textContent ?? "");
}

/**
 * WCAG 2.5.3, label in name: a control with an `aria-label` must have
 * the text it shows inside that label, or saying what you see doesn't
 * click it. (axe's own rule for this needs real layout, which jsdom
 * doesn't have, so it is checked here.)
 */
function labelMismatches(container: Element): string[] {
  return Array.from(container.querySelectorAll("[aria-label]"))
    .filter((el) => el.matches("a, button, input, select, textarea, [role], [tabindex]"))
    .filter((el) => {
      const shown = shownText(el);
      return shown !== "" && !text(el.getAttribute("aria-label") ?? "").includes(shown);
    })
    .map(
      (el) =>
        `label-content-name-mismatch: ${el.outerHTML.replace(/\s+/g, " ").slice(0, 160)}`,
    );
}

/** What is wrong in `container`, one line each; empty when nothing is. */
export async function violations(container: Element): Promise<string[]> {
  const results = await axe.run(container, { runOnly: { type: "rule", values: AXE_RULES } });
  return [
    ...labelMismatches(container),
    ...results.violations.flatMap((v) =>
      v.nodes.map((n) => `${v.id}: ${n.html.replace(/\s+/g, " ").slice(0, 160)}`),
    ),
  ];
}
