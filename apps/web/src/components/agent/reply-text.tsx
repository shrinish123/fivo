import { Fragment } from "react";

type Block =
  | { kind: "p"; text: string }
  | { kind: "heading"; text: string }
  | { kind: "ul"; items: string[] };

/** The reply's lines as paragraphs, headings and bullet lists. */
function blocksOf(text: string): Block[] {
  const blocks: Block[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const last = blocks[blocks.length - 1];
    const bullet = /^\s*[-•*]\s+(.*)$/.exec(line);
    const heading = /^\s*#{1,6}\s+(.*)$/.exec(line);
    if (bullet) {
      if (last?.kind === "ul") last.items.push(bullet[1]);
      else blocks.push({ kind: "ul", items: [bullet[1]] });
    } else if (heading) {
      blocks.push({ kind: "heading", text: heading[1] });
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

/** A line with its **bold** runs set in bold. A reply is model text, so
 * the markers are never shown: a pair that isn't closed yet (the reply is
 * still streaming, or the model slipped) is dropped and its words stay. */
function Inline({ value }: { value: string }) {
  return (
    <>
      {value.split(/(\*\*[^*\n]+\*\*)/g).map((part, i) =>
        part.length > 4 && part.startsWith("**") && part.endsWith("**") ? (
          <strong key={i} className="font-semibold">
            {part.slice(2, -2)}
          </strong>
        ) : (
          <Fragment key={i}>{part.replaceAll("**", "")}</Fragment>
        ),
      )}
    </>
  );
}

/**
 * An agent reply. Replies are plain text with a little Markdown: "- item"
 * lines for several things, **bold** for the figure that matters, now and
 * then a "## heading". Those are drawn as a list, bold text and a heading;
 * nothing else is interpreted.
 */
export function ReplyText({ text, streaming = false }: { text: string; streaming?: boolean }) {
  return (
    <div className="flex flex-col gap-2 text-[14.5px] leading-7 text-on-surface">
      {blocksOf(text).map((b, i) =>
        b.kind === "p" ? (
          <p key={i} className="whitespace-pre-wrap">
            <Inline value={b.text} />
          </p>
        ) : b.kind === "heading" ? (
          <p key={i} className="font-semibold">
            <Inline value={b.text} />
          </p>
        ) : (
          <ul key={i} className="ml-1 flex flex-col">
            {b.items.map((item, j) => (
              <li key={j} className="flex gap-2.5">
                <span
                  className="mt-[11px] size-1 shrink-0 rounded-full bg-on-surface-variant"
                  aria-hidden
                />
                <span className="ui-num">
                  <Inline value={item} />
                </span>
              </li>
            ))}
          </ul>
        ),
      )}
      {streaming ? (
        <span className="inline-block h-4 w-1.5 animate-pulse bg-on-surface-variant" aria-hidden />
      ) : null}
    </div>
  );
}
