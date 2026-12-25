import { Fragment } from 'react';
import { inlinePieces, parseMarkdown } from '@/lib/deskai';

function Inline({ text }: { text: string }) {
  return (
    <>
      {inlinePieces(text).map((p, i) =>
        p.kind === 'b' ? (
          <strong key={i}>{p.text}</strong>
        ) : p.kind === 'i' ? (
          <em key={i}>{p.text}</em>
        ) : p.kind === 'code' ? (
          <code key={i} className="rounded bg-canvas-deep px-1 text-[0.9em]">
            {p.text}
          </code>
        ) : (
          <Fragment key={i}>{p.text}</Fragment>
        ),
      )}
    </>
  );
}

/** Headings, paragraphs and lists of an article. Text only: nothing in it is ever treated as HTML. */
export function Markdown({ text, headingLevel = 2 }: { text: string; headingLevel?: 2 | 3 }) {
  return (
    <div className="flex flex-col gap-3 text-ink">
      {parseMarkdown(text).map((b, i) => {
        if (b.kind === 'h') {
          const level = Math.min(6, headingLevel + b.level - 2);
          const Tag = `h${level}` as 'h2';
          return (
            <Tag key={i} className="mt-2 font-display text-lg font-semibold text-ink">
              <Inline text={b.text} />
            </Tag>
          );
        }
        if (b.kind === 'p') {
          return (
            <p key={i} className="break-words leading-relaxed text-ink-soft">
              <Inline text={b.text} />
            </p>
          );
        }
        const List = b.kind;
        return (
          <List key={i} className={`flex flex-col gap-1 pl-6 text-ink-soft ${b.kind === 'ul' ? 'list-disc' : 'list-decimal'}`}>
            {b.items.map((item, j) => (
              <li key={j} className="break-words">
                <Inline text={item} />
              </li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
