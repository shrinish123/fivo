import { boldRuns, replyBlocks } from "@fivo/store";

/** A line with its **bold** runs set in bold. */
function Inline({ value }: { value: string }) {
  return (
    <>
      {boldRuns(value).map((run, i) =>
        run.bold ? (
          <strong key={i} className="font-semibold">
            {run.text}
          </strong>
        ) : (
          run.text
        ),
      )}
    </>
  );
}

/** An agent reply: paragraphs, bullet lists, headings and bold text (the
 * rules are in @fivo/store's reply-text, shared with the mobile app). */
export function ReplyText({ text, streaming = false }: { text: string; streaming?: boolean }) {
  return (
    <div className="flex flex-col gap-2 text-[14.5px] leading-7 text-on-surface">
      {replyBlocks(text, streaming).map((b, i) =>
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
