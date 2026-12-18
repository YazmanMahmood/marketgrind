/**
 * The pieces every page is built from, one file each under components/ui.
 *
 * This file is the index, and it also keeps the names the pages used
 * before Stage 3 of the UI rebuild -- Chip, Stat, Empty, and their `Tone`
 * vocabulary -- so that nothing broke on the day the components changed.
 * Stage 4 moves each page to the new names and these aliases go.
 */
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { Kpi, type KpiTone } from "@/components/ui/kpi";

export { Badge, sentenceCase, type BadgeTone } from "@/components/ui/badge";
export { Button, type ButtonVariant } from "@/components/ui/button";
export { Card, CardBody, CardHeader } from "@/components/ui/card";
export { EmptyState } from "@/components/ui/empty-state";
export { EvidenceQuote } from "@/components/ui/evidence-quote";
export { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/field";
export { Kpi, isMissing, type KpiTone } from "@/components/ui/kpi";
export { ListRow, type RowTone } from "@/components/ui/list-row";
export { MoneyRange } from "@/components/ui/money-range";
export { EstimateFootnote, PageHeader } from "@/components/ui/page-header";
export { Segmented } from "@/components/ui/segmented";
export {
  Skeleton,
  SkeletonCard,
  SkeletonKpis,
  SkeletonRows,
  SkeletonTable,
} from "@/components/ui/skeleton";
export { TabPanel, Tabs } from "@/components/ui/tabs";
export { ToastProvider, useToast, type ToastInput } from "@/components/ui/toast";
export { Tooltip } from "@/components/ui/tooltip";

/* -- the old vocabulary ---------------------------------------------------- */

/** What a figure means, in the words the pages used before Stage 3. */
export type Tone = "neutral" | "cost" | "saving" | "caution";

const TONE_TO_BADGE: Record<Tone, BadgeTone> = {
  neutral: "neutral",
  cost: "negative",
  saving: "positive",
  caution: "attention",
};

const TONE_TO_KPI: Record<Tone, KpiTone> = TONE_TO_BADGE;

/** @deprecated Use Badge with a BadgeTone. Kept until Stage 4 moves the pages. */
export function Chip({ tone = "neutral", children }: { tone?: Tone; children: React.ReactNode }) {
  return <Badge tone={TONE_TO_BADGE[tone]}>{children}</Badge>;
}

/** @deprecated Use Kpi. A `value` of "—" is treated as no value. */
export function Stat({
  label,
  value,
  hint,
  tone = "neutral",
  href,
  flush = false,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  tone?: Tone;
  href?: string;
  flush?: boolean;
}) {
  return <Kpi label={label} value={value} caption={hint} tone={TONE_TO_KPI[tone]} href={href} flush={flush} />;
}

/** @deprecated Use EmptyState: one icon, one sentence, one action. */
export function Empty({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: React.ReactNode;
}) {
  return <EmptyState title={title} description={hint} action={action} />;
}
