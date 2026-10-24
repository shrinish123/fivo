/**
 * Top of every app page: a compact title, an optional one-line
 * description and right-aligned actions, closed off by a hairline.
 */
export function PageHeader({
  title,
  description,
  actions,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4 border-b border-outline-variant pb-5">
      <div className="min-w-0">
        <h1 className="font-headline text-[22px] font-semibold leading-tight tracking-[-0.02em] text-on-surface">
          {title}
        </h1>
        {description && (
          <p className="mt-1 text-[14px] text-on-surface-variant">{description}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
