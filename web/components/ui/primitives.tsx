/**
 * The pieces every page is built from, one file each under components/ui.
 *
 * This file is the index. Every page imports from here, so a component
 * can move without a page noticing.
 */
export { Badge, sentenceCase, type BadgeTone } from "@/components/ui/badge";
export { Button, type ButtonVariant } from "@/components/ui/button";
export { Card, CardBody, CardHeader } from "@/components/ui/card";
export { EmptyState } from "@/components/ui/empty-state";
export { EvidenceQuote } from "@/components/ui/evidence-quote";
export { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/field";
export { Kpi, isMissing, type KpiTone } from "@/components/ui/kpi";
export { ListRow, type RowTone } from "@/components/ui/list-row";
export { MoneyRange } from "@/components/ui/money-range";
export { NewDivider, dividerIndex } from "@/components/ui/new-divider";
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
