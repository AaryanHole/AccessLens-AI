import type { Demo } from "@/api/types";

import { DemoCard } from "./DemoCard";

interface DemoCatalogProps {
  demos: Demo[];
  selectedSlug: string | null;
  onSelect: (slug: string) => void;
}

export function DemoCatalog({ demos, selectedSlug, onSelect }: DemoCatalogProps) {
  return (
    <section aria-label="Demo catalogue" className="grid gap-3 sm:grid-cols-2">
      {demos.map((demo) => (
        <DemoCard
          key={demo.slug}
          demo={demo}
          selected={demo.slug === selectedSlug}
          onSelect={() => onSelect(demo.slug)}
        />
      ))}
    </section>
  );
}
