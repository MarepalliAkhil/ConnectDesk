import { brand } from '@/lib/product';

/** The placeholder logo and the product name. Replace public/logo.svg with your own (square) logo. */
export function BrandMark() {
  return (
    <span className="inline-flex min-h-11 items-center gap-2.5 whitespace-nowrap">
      <img src="/logo.svg" alt="" width={32} height={32} className="h-8 w-8 shrink-0" />
      <span className="font-display text-lg font-bold tracking-tight text-ink">{brand.name}</span>
    </span>
  );
}
