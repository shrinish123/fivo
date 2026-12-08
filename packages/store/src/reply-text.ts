/**
 * How an agent reply is laid out, for both apps.
 *
 * Replies are plain text with a little Markdown: "- item" lines for
 * several things, **bold** for the figure that matters, now and then a
 * "## heading". Those are drawn as a list, bold text and a heading;
 * everything else is shown as written.
 */

export type ReplyBlock =
  | { kind: "p"; text: string }
  | { kind: "heading"; text: string }
  | { kind: "ul"; items: string[] };

// **bold**: two asterisks hugging the words on both sides, and not part of
// a longer run of asterisks. "****1234" (a masked account number) and
// "5 ** 2" are not bold and are shown as written.
const BOLD = /(?<!\*)\*\*(?![\s*])([^*\n]+?)(?<![\s*])\*\*(?!\*)/g;

/**
 * What to show of a reply that is still arriving. A bold marker comes in
 * pieces ("*", then "*Housing*", then "*"), so the end of the text can
 * hold half a marker, or an opening one whose close has not come yet.
 * Those are left out until they are complete, so no stray asterisk
 * flashes by.
 */
export function withoutHalfMarkers(text: string): string {
  // A lone "*" at the very end is the first half of a marker.
  let shown = /(?<!\*)\*$/.test(text) ? text.slice(0, -1) : text;
  // An opening "**" in the last line with nothing closing it yet.
  const lineStart = shown.lastIndexOf("\n") + 1;
  const line = shown.slice(lineStart).replace(BOLD, "");
  if (/(?<!\*)\*\*(?![\s*])[^*\n]*\*?$/.test(line)) {
    const at = shown.lastIndexOf("**");
    shown = shown.slice(0, at) + shown.slice(at + 2).replace(/\*$/, "");
  }
  return shown;
}

/** The reply's lines as paragraphs, headings and bullet lists. Pass
 * `streaming` while the reply is still arriving. */
export function replyBlocks(text: string, streaming = false): ReplyBlock[] {
  const blocks: ReplyBlock[] = [];
  for (const raw of (streaming ? withoutHalfMarkers(text) : text).split("\n")) {
    const line = raw.trimEnd();
    const last = blocks[blocks.length - 1];
    const bullet = /^\s*[-•*]\s+(.*)$/.exec(line);
    // "## Heading", as the model writes one. A single "#" is left alone:
    // "# of payments left: 3" is a sentence.
    const heading = /^\s*#{2,6}\s+(.*)$/.exec(line);
    if (bullet) {
      const item = bullet[1] ?? "";
      if (last?.kind === "ul") last.items.push(item);
      else blocks.push({ kind: "ul", items: [item] });
    } else if (heading) {
      blocks.push({ kind: "heading", text: heading[1] ?? "" });
    } else if (line.trim() === "") {
      continue;
    } else if (last?.kind === "p") {
      last.text += `\n${line}`;
    } else {
      blocks.push({ kind: "p", text: line });
    }
  }
  return blocks;
}

/** A line cut into runs of plain and bold text, in order. */
export function boldRuns(line: string): Array<{ text: string; bold: boolean }> {
  const runs: Array<{ text: string; bold: boolean }> = [];
  let from = 0;
  for (const match of line.matchAll(BOLD)) {
    if (match.index > from) runs.push({ text: line.slice(from, match.index), bold: false });
    runs.push({ text: match[1] ?? "", bold: true });
    from = match.index + match[0].length;
  }
  if (from < line.length) runs.push({ text: line.slice(from), bold: false });
  return runs;
}
