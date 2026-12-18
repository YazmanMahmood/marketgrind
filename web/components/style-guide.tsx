"use client";

import { Search } from "lucide-react";
import { useState } from "react";

import { TopicBreakdownChart } from "@/components/charts";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  Checkbox,
  EmptyState,
  EvidenceQuote,
  Field,
  Input,
  Kpi,
  ListRow,
  MoneyRange,
  PageHeader,
  Segmented,
  Select,
  SkeletonCard,
  SkeletonKpis,
  SkeletonRows,
  SkeletonTable,
  TabPanel,
  Tabs,
  Textarea,
  Tooltip,
  useToast,
} from "@/components/ui/primitives";
import { cn } from "@/lib/cn";

/**
 * The style guide: each component in the light frame and again in a
 * `.dark` frame, side by side, so one screenshot shows both. The dark
 * frame is a real `.dark` subtree -- the tokens cascade from the class --
 * so what it shows is what the dark theme paints, not an imitation.
 */
export function StyleGuide() {
  return (
    <div className="min-h-screen bg-bg text-text">
      <div className="mx-auto w-full max-w-[1120px] px-4 py-8 md:px-8">
        <PageHeader title="Style guide" lede="Every component, every state, in both themes." />
        <div className="mt-8 grid gap-6 lg:grid-cols-2">
          <Frame label="Light" />
          <Frame label="Dark" dark />
        </div>
      </div>
    </div>
  );
}

function Frame({ label, dark = false }: { label: string; dark?: boolean }) {
  return (
    <div className={cn(dark && "dark", "rounded-card border border-border bg-bg p-5 text-text")}>
      <p className="text-overline font-semibold tracking-[0.06em] text-text-subtle uppercase">{label}</p>
      <div className="mt-4 space-y-8">
        <Buttons />
        <Fields />
        <Cards />
        <Rows />
        <Badges />
        <Kpis />
        <Controls />
        <Empties />
        <Loaders />
        <Overlays />
        <Figures />
        {!dark && <Chart />}
      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-h3 font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function Buttons() {
  return (
    <Section title="Button">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary">Save</Button>
        <Button>Cancel</Button>
        <Button variant="ghost">Open</Button>
        <Button variant="destructive">Remove</Button>
        <Button variant="primary" loading>
          Save
        </Button>
        <Button disabled>Disabled</Button>
        <Button size="sm">Small</Button>
      </div>
    </Section>
  );
}

function Fields() {
  const [agree, setAgree] = useState(true);
  return (
    <Section title="Field, input, select, textarea, checkbox">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Company" help="As it appears on your invoices." required>
          <Input placeholder="Indus Precast Builders" />
        </Field>
        <Field label="Email" error="That does not look like an address.">
          <Input defaultValue="someone@" />
        </Field>
        <Field label="Digest hour" help="In your local time.">
          <Select defaultValue="08:00">
            <option>07:00</option>
            <option>08:00</option>
            <option>09:00</option>
          </Select>
        </Field>
        <Field label="Notes">
          <Textarea placeholder="Anything we should know." />
        </Field>
      </div>
      <Checkbox
        label="Urgent alerts"
        help="Sent as they happen, not held for the digest."
        checked={agree}
        onCheckedChange={setAgree}
      />
    </Section>
  );
}

function Cards() {
  return (
    <Section title="Card">
      <Card>
        <CardHeader
          title="Needs your attention"
          hint="5 of 31 this week"
          help="Urgent items first, then by how recent they are."
          action={<Button size="sm">See all</Button>}
        />
        <CardBody>
          <p className="text-body text-text-muted">The body of the card. Padding 20 by 12.</p>
        </CardBody>
      </Card>
    </Section>
  );
}

function Rows() {
  return (
    <Section title="List row">
      <Card>
        <CardBody className="py-1">
          <ListRow
            href="#urgent"
            tone="urgent"
            title="SBP holds policy rate at 12%"
            why="Your working-capital loan reprices in March, and the rate did not move."
            meta={["Interest rate", "Dawn", "2d ago"]}
            aside={<MoneyRange low={6200} high={9600} currency="PKR" per="month" tone="negative" />}
          />
          <ListRow
            href="#favourable"
            tone="favourable"
            title="Govt cuts diesel by Rs5 per litre"
            why="Your deliveries run on diesel. This is a saving."
            meta={["Fuel", "The Express Tribune", "3d ago"]}
            aside={<MoneyRange low={1800} high={2400} currency="PKR" per="month" tone="positive" />}
          />
          <ListRow
            href="#normal"
            tone="normal"
            title="Fecto Cement approves 5 MW solar plant"
            why="A competitor cutting its power cost."
            meta={["Energy tariffs", "Business Recorder", "4d ago"]}
          />
        </CardBody>
      </Card>
    </Section>
  );
}

function Badges() {
  return (
    <Section title="Badge">
      <div className="flex flex-wrap gap-2">
        <Badge>Normal</Badge>
        <Badge tone="negative">URGENT</Badge>
        <Badge tone="positive">in your favour</Badge>
        <Badge tone="attention">Needs a detail</Badge>
        <Badge>USD/PKR</Badge>
      </div>
    </Section>
  );
}

function Kpis() {
  return (
    <Section title="KPI tile">
      <div className="grid grid-cols-2 divide-y divide-border rounded-card border border-border bg-surface md:grid-cols-4 md:divide-x md:divide-y-0">
        <Kpi flush label="Needs attention" value="31" caption="within days" />
        <Kpi flush label="Cost exposure" value={<MoneyRange low={6200} high={9600} currency="PKR" />} caption="this month" tone="negative" />
        <Kpi flush label="In your favour" value="0" caption="changes that save you money" />
        <Kpi flush label="Cost exposure" caption="Add your costs to see this" href="#settings" />
      </div>
    </Section>
  );
}

function Controls() {
  const [period, setPeriod] = useState(90);
  const [tab, setTab] = useState("prices");
  return (
    <Section title="Segmented control and tabs">
      <Segmented
        label="Period"
        value={period}
        onChange={setPeriod}
        options={[
          { value: 30, label: "30 days" },
          { value: 90, label: "3 months" },
          { value: 180, label: "6 months" },
          { value: 365, label: "1 year" },
        ]}
      />
      <Tabs
        label="Example"
        value={tab}
        onChange={setTab}
        items={[
          { value: "prices", label: "Prices" },
          { value: "buying", label: "What you buy" },
        ]}
      >
        <TabPanel value="prices">
          <p className="text-body text-text-muted">Prices, as a panel.</p>
        </TabPanel>
        <TabPanel value="buying">
          <p className="text-body text-text-muted">What you buy, as a panel.</p>
        </TabPanel>
      </Tabs>
    </Section>
  );
}

function Empties() {
  return (
    <Section title="Empty state">
      <EmptyState
        icon={Search}
        title="Nothing matched. Try a shorter search."
        action={<Button>Clear search</Button>}
      />
    </Section>
  );
}

function Loaders() {
  return (
    <Section title="Skeletons">
      <SkeletonKpis />
      <div className="grid gap-4 sm:grid-cols-2">
        <SkeletonCard />
        <Card>
          <CardBody>
            <SkeletonRows rows={3} />
          </CardBody>
        </Card>
      </div>
      <SkeletonTable rows={3} cols={3} />
    </Section>
  );
}

function Overlays() {
  const toast = useToast();
  return (
    <Section title="Toast and tooltip">
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => toast({ title: "Saved", description: "Your email settings.", tone: "positive" })}>
          Show a toast
        </Button>
        <span className="flex items-center gap-1 text-body text-text-muted">
          How we know this
          <Tooltip content="Every figure here was read out of an article and checked against its text before it was stored." />
        </span>
      </div>
    </Section>
  );
}

function Figures() {
  return (
    <Section title="Range and evidence">
      <p className="text-body">
        Cost this month: <MoneyRange low={6200} high={9600} currency="PKR" per="month" tone="negative" />
        {" · "}exact: <MoneyRange low={4000} high={4000} currency="PKR" />
      </p>
      <EvidenceQuote
        quote="Following the revision, petrol will cost Rs311.00 per litre, while diesel will retail at Rs323.00 per litre on Dec 15."
        sourceName="Dawn"
        sourceUrl="https://www.dawn.com/"
        when="15 Dec 2026"
      />
    </Section>
  );
}

function Chart() {
  return (
    <Section title="Chart">
      <Card>
        <CardHeader title="By topic" help="Developments on each topic this week; the darker part is urgent." />
        <CardBody>
          <TopicBreakdownChart
            rows={[
              { topic: "commodity_prices", label: "Commodity Prices", count: 6, urgent: 2 },
              { topic: "interest_rate_sbp", label: "Interest Rate Sbp", count: 4, urgent: 4 },
              { topic: "fuel", label: "Fuel", count: 3, urgent: 1 },
              { topic: "regulation_secp", label: "Regulation Secp", count: 1, urgent: 0 },
            ]}
          />
        </CardBody>
      </Card>
      <p className="text-small text-text-subtle">
        The chart reads the theme of the page, so it is drawn once; flip the theme to see it repaint.
      </p>
    </Section>
  );
}
