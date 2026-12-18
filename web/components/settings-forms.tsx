"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2, TriangleAlert } from "lucide-react";
import { useId, useState } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Badge,
  PageHeader,
  Skeleton,
} from "@/components/ui/primitives";
import { TeamCard } from "@/components/team-card";
import { PushCard } from "@/components/push-card";
import { RelevanceCard } from "@/components/relevance-card";
import { TelegramCard } from "@/components/telegram-card";
import { ApiError, api } from "@/lib/api";
import { fullDate } from "@/lib/format";
import type { Brief, Settings } from "@/lib/types";

/**
 * Settings.
 *
 * Seven forms sharing a screen, saved one at a time. That is how the Jinja
 * page had it and the reason has not changed: saving one must not overwrite
 * another, and a single payload would let a form clear a field it never
 * showed. Each card owns its own draft state, its own save button and its
 * own result line, so a failure in one says nothing about the other six.
 *
 * Nothing here auto-saves. Several of these figures feed the impact
 * estimator and one of them changes a password; a page that wrote as you
 * typed would make both of those happen by accident.
 */
/** Which cards a settings route shows. */
export type SettingsSection = "profile" | "email" | "account";

/**
 * The settings forms. One component, three routes: /settings shows the
 * business cards, /settings/alerts shows the email card above the alert
 * record, /settings/account shows password and devices. Each card is its
 * own form and saves on its own, so a section is only a choice of which
 * to draw; no card ever syncs its draft from props, so switching sections
 * cannot wipe an unsaved edit in another.
 */
export function SettingsForms({ section = "profile" }: { section?: SettingsSection }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["settings"],
    queryFn: api.settings,
  });

  if (isLoading) {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-48 w-full" />
        <Skeleton className="h-48 w-full" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <Card>
        <CardBody>
          <p className="text-body">Settings could not be loaded.</p>
          <p className="mt-1 text-small text-text-subtle">{(error as Error)?.message}</p>
        </CardBody>
      </Card>
    );
  }

  if (section === "email") {
    return (
      <div className="space-y-5">
        <EmailCard settings={data} />
        <TelegramCard />
        <PushCard />
        <RelevanceCard />
      </div>
    );
  }
  if (section === "account") {
    return (
      <div className="mx-auto max-w-3xl space-y-5">
        <PageHeader title="Account and devices" lede="Your password, and everywhere you are signed in." />
        <PasswordCard />
        <SessionsCard settings={data} />
        <TeamCard />
        <DeleteAccountCard />
      </div>
    );
  }
  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <PageHeader
        title="Business profile"
        lede="What we watch for you and what we know about your business."
      />
      <BusinessCard settings={data} />
      <InterestsCard settings={data} />
      <CostsCard settings={data} />
      <BriefCard settings={data} />
    </div>
  );
}

/* -- one form's worth of machinery ----------------------------------------- */

/**
 * The save button and the line underneath it.
 *
 * Every card has exactly this, which is why it is a component: seven
 * hand-written copies would drift, and the one that drifted would be the one
 * that stopped reporting a failure.
 */
function SaveRow({
  pending,
  done,
  error,
  label = "Save",
  onSave,
}: {
  pending: boolean;
  done: boolean;
  error: unknown;
  label?: string;
  onSave: () => void;
}) {
  const message =
    error instanceof ApiError ? error.message : error ? "That did not save." : null;

  return (
    <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-border pt-3">
      <Button variant="primary" onClick={onSave} disabled={pending}>
        {pending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
        {label}
      </Button>
      {done && !error && (
        <span className="inline-flex items-center gap-1 text-small text-positive-text">
          <Check className="h-3.5 w-3.5" />
          Saved
        </span>
      )}
      {message && (
        <span role="alert" className="text-small text-negative-text">
          {message}
        </span>
      )}
    </div>
  );
}

/**
 * Every card saves the same way: send it, re-read, and take back what the
 * server actually stored.
 *
 * The re-read matters. The server coerces what it is given — a percentage is
 * clamped, an out-of-range figure is dropped — so a card that kept its own
 * draft as the truth would go on showing a number the database does not hold.
 *
 * `adopt` is given the fresh settings and updates *this* card's draft, which
 * is the part worth being careful about. Syncing drafts from props in an
 * effect would have been shorter, and would have meant any card's save
 * wiping unsaved edits in the other six — a refetch updates the whole query,
 * and every card watching it would have reset. Whoever lost a half-typed
 * cost profile that way would never have worked out why.
 */
function useSave<T>(
  mutationFn: (payload: T) => Promise<unknown>,
  adopt?: (settings: Settings) => void
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: async () => {
      const fresh = await queryClient.fetchQuery({
        queryKey: ["settings"],
        queryFn: api.settings,
      });
      adopt?.(fresh);
      // Saving interests or the business re-matches the reader on the
      // server, so what the feed, the overview and the monitoring page hold
      // is now a minute-old answer to a different question. Marked stale
      // after every card's save rather than the two that need it: an extra
      // refetch costs nothing, and a card that forgot would cost a reader
      // who changed what they watch and saw no change.
      await Promise.all(
        [["feed"], ["overview"], ["monitoring"], ["me"]].map((queryKey) =>
          queryClient.invalidateQueries({ queryKey })
        )
      );
    },
  });
}

/**
 * A heading for a group of chips. No single control answers to it, which is
 * why it is a span and not a `<label>`: a label pointing at nothing is read
 * out as nothing.
 */
function Label({ children, hint }: { children: React.ReactNode; hint?: string }) {
  return (
    <div>
      <span className="text-small font-medium text-text-muted">{children}</span>
      {hint && <p className="mt-0.5 text-min text-text-subtle">{hint}</p>}
    </div>
  );
}

/**
 * A label and the one control it names.
 *
 * The control is rendered by the caller with the id this hands it, so the
 * `<label htmlFor>` and the input agree without either having to know the
 * other's name. That is the difference between "Company" and "edit text"
 * to a screen reader, and between finding a field and guessing at its
 * current value to a test. The id comes from React, so seven cards' worth
 * of fields cannot collide and the server and the browser produce the same
 * one.
 */
function Field({
  label,
  hint,
  className,
  children,
}: {
  label: React.ReactNode;
  hint?: string;
  className?: string;
  children: (control: { id: string; "aria-describedby"?: string }) => React.ReactNode;
}) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  return (
    <div className={className}>
      <label htmlFor={id} className="text-small font-medium text-text-muted">
        {label}
      </label>
      {hint && (
        <p id={hintId} className="mt-0.5 text-min text-text-subtle">
          {hint}
        </p>
      )}
      {children({ id, "aria-describedby": hintId })}
    </div>
  );
}

function TextInput({
  value,
  onChange,
  ...props
}: {
  value: string;
  onChange: (value: string) => void;
} & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  return (
    <input
      {...props}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      className="mt-1 h-9 w-full rounded-control border border-border-control bg-sunken px-3 text-body text-text placeholder:text-text-subtle pointer-coarse:h-10"
    />
  );
}

function Select({
  value,
  onChange,
  options,
  placeholder,
  ...props
}: {
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
  placeholder?: string;
} & Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange">) {
  return (
    <select
      {...props}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      className="mt-1 h-9 w-full rounded-control border border-border-control bg-sunken px-3 text-body text-text placeholder:text-text-subtle pointer-coarse:h-10"
    >
      {placeholder && <option value="">{placeholder}</option>}
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
  );
}

function Toggle({
  checked,
  onChange,
  label,
  hint,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  hint?: string;
}) {
  return (
    <label className="flex items-start gap-2.5">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5"
      />
      <span>
        <span className="text-body">{label}</span>
        {hint && <span className="mt-0.5 block text-min text-text-subtle">{hint}</span>}
      </span>
    </label>
  );
}

/** Toggle membership of a list. Every chip group here does this. */
function toggled(list: string[], value: string): string[] {
  return list.includes(value)
    ? list.filter((item) => item !== value)
    : [...list, value];
}

function Chips({
  options,
  chosen,
  onToggle,
}: {
  options: { value: string; label: string }[];
  chosen: string[];
  onToggle: (value: string) => void;
}) {
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={chosen.includes(option.value)}
          onClick={() => onToggle(option.value)}
          className={
            "rounded-control border px-2.5 py-1 text-small transition-colors " +
            (chosen.includes(option.value)
              ? "border-primary bg-primary text-on-primary"
              : "border-border bg-surface text-text-muted hover:bg-sunken")
          }
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

/* -- email ----------------------------------------------------------------- */

function EmailCard({ settings }: { settings: Settings }) {
  const [draft, setDraft] = useState(settings.email);
  const save = useSave(api.saveEmailSettings, (fresh) => setDraft(fresh.email));

  return (
    <Card>
      <CardHeader title="Email" hint="When we write to you, and whether we do." />
      <CardBody>
        <div className="space-y-3">
          <Toggle
            label="Digest"
            hint="One message with what moved, daily or weekly."
            checked={draft.digestEnabled}
            onChange={(digestEnabled) => setDraft({ ...draft, digestEnabled })}
          />
          <Toggle
            label="Urgent alerts"
            hint="Sent as they happen, not held for the digest."
            checked={draft.immediateAlertsEnabled}
            onChange={(immediateAlertsEnabled) =>
              setDraft({ ...draft, immediateAlertsEnabled })
            }
          />
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Digest hour" hint={`On your clock: ${draft.timezoneLabel}.`}>
              {(control) => (
                <Select
                  {...control}
                  value={String(draft.digestHour)}
                  onChange={(value) => setDraft({ ...draft, digestHour: Number(value) })}
                  options={Array.from({ length: 24 }, (_, hour) => ({
                    value: String(hour),
                    label: `${String(hour).padStart(2, "0")}:00`,
                  }))}
                />
              )}
            </Field>
            <Field
              label="Timezone"
              hint="Where the business keeps its hours. Set from your city; change it if that is wrong."
            >
              {(control) => (
                <Select
                  {...control}
                  value={draft.timezone}
                  onChange={(timezone) => setDraft({ ...draft, timezone })}
                  options={draft.timezoneChoices.map((zone) => ({ value: zone, label: zone }))}
                />
              )}
            </Field>
          </div>

          <DigestSchedule draft={draft} setDraft={setDraft} />

          {/* A bounce is the address being broken, not a preference. Turning
              email back on does not clear it, so the page says so rather than
              letting somebody tick a box that will not take effect. */}
          {settings.email.suppressedReason === "bounced" && (
            <p className="rounded-control border border-attention/25 bg-attention-soft px-3 py-2 text-small text-attention-text">
              Mail to your address bounced, so we stopped sending. Fix the
              address or get in touch — turning these back on will not restart
              it on its own.
            </p>
          )}
        </div>

        <SaveRow
          pending={save.isPending}
          done={save.isSuccess}
          error={save.error}
          onSave={() =>
            save.mutate({
              digestEnabled: draft.digestEnabled,
              immediateAlertsEnabled: draft.immediateAlertsEnabled,
              digestHour: draft.digestHour,
              timezone: draft.timezone !== settings.email.timezone ? draft.timezone : undefined,
              digestFrequency: draft.digestFrequency ?? "daily",
              digestWeekday: draft.digestWeekday ?? 0,
              ...(draft.digestSections ? { digestSections: draft.digestSections } : {}),
              setQuiet: true,
              quietStart: draft.quietStart ?? null,
              quietEnd: draft.quietEnd ?? null,
            })
          }
        />
      </CardBody>
    </Card>
  );
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const HOURS = Array.from({ length: 24 }, (_, hour) => ({
  value: String(hour),
  label: `${String(hour).padStart(2, "0")}:00`,
}));

type EmailDraft = Settings["email"];

/**
 * Daily or weekly, which sections, and quiet hours: all on the business's
 * clock. Urgent items are always in the digest whatever is unticked, and
 * quiet hours hold urgent alerts rather than drop them.
 */
export function DigestSchedule({
  draft,
  setDraft,
}: {
  draft: EmailDraft;
  setDraft: (next: EmailDraft) => void;
}) {
  const choices = draft.sectionChoices ?? [];
  const chosen = draft.digestSections ?? choices.map((row) => row.key);
  const quiet = draft.quietStart != null && draft.quietEnd != null;
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="How often">
          {(control) => (
            <Select
              {...control}
              value={draft.digestFrequency ?? "daily"}
              onChange={(value) => setDraft({ ...draft, digestFrequency: value as "daily" | "weekly" })}
              options={[
                { value: "daily", label: "Every day" },
                { value: "weekly", label: "Once a week" },
              ]}
            />
          )}
        </Field>
        {(draft.digestFrequency ?? "daily") === "weekly" && (
          <Field label="On">
            {(control) => (
              <Select
                {...control}
                value={String(draft.digestWeekday ?? 0)}
                onChange={(value) => setDraft({ ...draft, digestWeekday: Number(value) })}
                options={WEEKDAYS.map((day, index) => ({ value: String(index), label: day }))}
              />
            )}
          </Field>
        )}
      </div>
      {choices.length > 0 && (
        <fieldset className="space-y-1.5">
          <legend className="text-small font-medium text-text">In the digest</legend>
          {choices.map((row) => (
            <label key={row.key} className="flex items-center gap-2 text-small text-text">
              <input
                type="checkbox"
                checked={chosen.includes(row.key)}
                disabled={chosen.length === 1 && chosen.includes(row.key)}
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    digestSections: event.target.checked
                      ? [...chosen, row.key]
                      : chosen.filter((key) => key !== row.key),
                  })
                }
              />
              {row.label}
            </label>
          ))}
          <p className="text-min text-text-subtle">Urgent items are always included.</p>
        </fieldset>
      )}
      <div className="space-y-2">
        <Toggle
          label="Quiet hours"
          hint="No urgent alerts, Telegram messages or browser notifications in these hours. Held alerts go when they end."
          checked={quiet}
          onChange={(on) => setDraft({ ...draft, quietStart: on ? 22 : null, quietEnd: on ? 7 : null })}
        />
        {quiet && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="From">
              {(control) => (
                <Select
                  {...control}
                  value={String(draft.quietStart)}
                  onChange={(value) => setDraft({ ...draft, quietStart: Number(value) })}
                  options={HOURS}
                />
              )}
            </Field>
            <Field label="Until" hint={`On your clock: ${draft.timezoneLabel}.`}>
              {(control) => (
                <Select
                  {...control}
                  value={String(draft.quietEnd)}
                  onChange={(value) => setDraft({ ...draft, quietEnd: Number(value) })}
                  options={HOURS}
                />
              )}
            </Field>
          </div>
        )}
      </div>
    </div>
  );
}

/* -- interests ------------------------------------------------------------- */

function InterestsCard({ settings }: { settings: Settings }) {
  const { topics, chosenTopics, commonCities, chosenCities } = settings.interests;

  const [picked, setPicked] = useState<string[]>(chosenTopics);
  const [cities, setCities] = useState<string[]>(chosenCities);
  const [other, setOther] = useState("");

  const save = useSave(api.saveInterests, (fresh) => {
    setPicked(fresh.interests.chosenTopics);
    setCities(fresh.interests.chosenCities);
  });

  const addCity = () => {
    const city = other.trim();
    if (city && !cities.includes(city)) setCities([...cities, city]);
    setOther("");
  };

  // Free text sits beside the shortlist rather than replacing it: somebody in
  // Hub or Nooriabad should not have to pick Karachi.
  const extras = cities.filter((city) => !commonCities.includes(city));

  return (
    <Card>
      <CardHeader
        title="What to watch"
        help="Unticking something means we stop sending it."
      />
      <CardBody>
        <Label>Topics</Label>
        <Chips
          options={topics}
          chosen={picked}
          onToggle={(value) => setPicked(toggled(picked, value))}
        />

        <div className="mt-4">
          <Label>Cities</Label>
          <Chips
            options={commonCities.map((city) => ({ value: city, label: city }))}
            chosen={cities}
            onToggle={(value) => setCities(toggled(cities, value))}
          />

          {extras.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {extras.map((city) => (
                <button
                  key={city}
                  type="button"
                  title="Remove"
                  onClick={() => setCities(cities.filter((item) => item !== city))}
                  className="rounded-control border border-primary bg-primary px-2.5 py-1 text-small text-on-primary"
                >
                  {city} ×
                </button>
              ))}
            </div>
          )}

          <div className="mt-2 flex gap-2">
            <TextInput
              value={other}
              onChange={setOther}
              aria-label="Another city"
              placeholder="Somewhere else"
              onKeyDown={(event) => {
                if (event.key !== "Enter") return;
                event.preventDefault();
                addCity();
              }}
            />
            <Button onClick={addCity}>Add</Button>
          </div>
        </div>

        <SaveRow
          pending={save.isPending}
          done={save.isSuccess}
          error={save.error}
          onSave={() => save.mutate({ topics: picked, cities })}
        />
      </CardBody>
    </Card>
  );
}

/* -- the business ---------------------------------------------------------- */

function BusinessCard({ settings }: { settings: Settings }) {
  const [draft, setDraft] = useState(settings.business);
  const save = useSave(api.saveBusinessSettings, (fresh) => setDraft(fresh.business));
  const set = (key: keyof typeof draft) => (value: string) =>
    setDraft({ ...draft, [key]: value });
  const toggleMarket = (code: string) =>
    setDraft({ ...draft, markets: toggled(draft.markets, code) });

  return (
    <Card>
      <CardHeader title="Your business" hint="What we match the news against." />
      <CardBody>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Your name">
            {(control) => (
              <TextInput {...control} value={draft.fullName ?? ""} onChange={set("fullName")} />
            )}
          </Field>
          <Field label="Company">
            {(control) => (
              <TextInput
                {...control}
                value={draft.companyName ?? ""}
                onChange={set("companyName")}
              />
            )}
          </Field>
          <Field label="Phone">
            {(control) => (
              <TextInput {...control} value={draft.phone ?? ""} onChange={set("phone")} />
            )}
          </Field>
          <Field label="Industry">
            {(control) => (
              <Select
                {...control}
                value={draft.industry ?? ""}
                onChange={set("industry")}
                options={settings.industries}
                placeholder="Choose one"
              />
            )}
          </Field>
          <Field label="Size">
            {(control) => (
              <Select
                {...control}
                value={draft.size ?? ""}
                onChange={set("size")}
                options={settings.sizes}
                placeholder="Choose one"
              />
            )}
          </Field>
          <Field label="Revenue">
            {(control) => (
              <Select
                {...control}
                value={draft.revenueRange ?? ""}
                onChange={set("revenueRange")}
                options={settings.revenueRanges}
                placeholder="Rather not say"
              />
            )}
          </Field>
        </div>

        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <Field label="Main products" hint="What you sell.">
            {(control) => (
              <TextInput
                {...control}
                value={draft.mainProducts ?? ""}
                onChange={set("mainProducts")}
              />
            )}
          </Field>
          <Field label="Main materials" hint="What you buy to make them.">
            {(control) => (
              <TextInput
                {...control}
                value={draft.mainMaterials ?? ""}
                onChange={set("mainMaterials")}
              />
            )}
          </Field>
        </div>
        {draft.marketChoices.length > 0 && (
          <div className="mt-3">
            <Label hint="News from these markets reaches you too. Your costs stay in your own currency.">
              Other markets you follow
            </Label>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {draft.marketChoices.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  aria-pressed={draft.markets.includes(option.value)}
                  onClick={() => toggleMarket(option.value)}
                  className={
                    "rounded-control border px-2.5 py-1 text-small transition-colors " +
                    (draft.markets.includes(option.value)
                      ? "border-primary bg-primary text-on-primary"
                      : "border-border bg-surface text-text-muted hover:bg-sunken")
                  }
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>
        )}


        <SaveRow
          pending={save.isPending}
          done={save.isSuccess}
          error={save.error}
          onSave={() => save.mutate({ ...draft })}
        />
      </CardBody>
    </Card>
  );
}

/* -- the cost profile ------------------------------------------------------ */

const COST_FIELDS = [
  { key: "pctRawMaterials", label: "Raw materials" },
  { key: "pctFuelTransport", label: "Fuel and transport" },
  { key: "pctEnergy", label: "Energy" },
  { key: "pctLabour", label: "Labour" },
  { key: "pctOther", label: "Everything else" },
  { key: "pctImportedMaterials", label: "Of materials, imported" },
  { key: "pctUsdExposure", label: "Of costs, priced in USD" },
] as const;

function CostsCard({ settings }: { settings: Settings }) {
  const [draft, setDraft] = useState(settings.costs);
  const save = useSave(api.saveCostProfile, (fresh) => setDraft(fresh.costs));

  // The first five are a mix and should total about a hundred. Shown, not
  // enforced: the estimator names any shortfall in its assumptions, and a
  // form that refuses to save until the figures are exact is a form people
  // abandon halfway with nothing saved at all.
  const mix =
    draft.pctRawMaterials +
    draft.pctFuelTransport +
    draft.pctEnergy +
    draft.pctLabour +
    draft.pctOther;

  return (
    <Card id="costs">
      <CardHeader
        title="Your costs"
        help="Every box answered here turns a “we cannot estimate this” into a number."
      />
      <CardBody>
        <div className="grid gap-3 sm:grid-cols-2">
          {COST_FIELDS.map((field) => (
            <Field key={field.key} label={`${field.label} (%)`}>
              {(control) => (
                <TextInput
                  {...control}
                  type="number"
                  min={0}
                  max={100}
                  value={String(draft[field.key] ?? 0)}
                  onChange={(value) =>
                    setDraft({ ...draft, [field.key]: Number(value) || 0 })
                  }
                />
              )}
            </Field>
          ))}
        </div>

        <p className="mt-2 text-min text-text-subtle">
          The first five add up to{" "}
          <span className={mix > 100 ? "text-negative-text" : "text-text-muted"}>
            {Math.round(mix)}%
          </span>
          . They do not have to total exactly a hundred — whatever is missing is
          named in the estimate&rsquo;s assumptions rather than guessed at.
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <Field
            label={`Monthly revenue (${draft.currency})`}
            hint="Left empty means “we have not asked”, which is not zero."
          >
            {(control) => (
              <TextInput
                {...control}
                type="number"
                min={0}
                value={draft.monthlyRevenue === null ? "" : String(draft.monthlyRevenue)}
                onChange={(value) =>
                  setDraft({
                    ...draft,
                    monthlyRevenue: value === "" ? null : Number(value),
                  })
                }
              />
            )}
          </Field>
          <Field
            label={`Borrowings (${draft.currency})`}
            hint="What you owe. Blank is different from nothing."
          >
            {(control) => (
              <TextInput
                {...control}
                type="number"
                min={0}
                value={draft.borrowings === null ? "" : String(draft.borrowings)}
                onChange={(value) =>
                  setDraft({ ...draft, borrowings: value === "" ? null : Number(value) })
                }
              />
            )}
          </Field>
        </div>

        <div className="mt-3">
          <Toggle
            label="Some of that borrowing is in foreign currency"
            hint="Changes what a rupee move does to your repayments."
            checked={draft.hasForeignDebt}
            onChange={(hasForeignDebt) => setDraft({ ...draft, hasForeignDebt })}
          />
        </div>

        <SaveRow
          pending={save.isPending}
          done={save.isSuccess}
          error={save.error}
          onSave={() => save.mutate({ ...draft })}
        />
      </CardBody>
    </Card>
  );
}

/* -- our reading of the business ------------------------------------------- */

function BriefCard({ settings }: { settings: Settings }) {
  const queryClient = useQueryClient();
  const brief: Brief | null = settings.brief;

  const [keywords, setKeywords] = useState<string[]>([]);
  const [commodities, setCommodities] = useState<string[]>([]);

  const generate = useMutation({
    mutationFn: api.generateBrief,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["settings"] }),
  });
  // Clear the ticks once they have been taken. Leaving them ticked would
  // invite somebody to press Accept twice and wonder which one counted.
  const accept = useSave(api.acceptBrief, () => {
    setKeywords([]);
    setCommodities([]);
  });

  const generateError =
    generate.error instanceof ApiError
      ? generate.error.message
      : generate.error
        ? "We could not produce a reading just now."
        : null;

  return (
    <Card>
      <CardHeader
        title="Our reading of your business"
        help="Generated from what you told us. Nothing here is used until you accept it."
      />
      <CardBody>
        {!settings.briefAvailable && !brief && (
          <p className="text-small text-text-subtle">
            This needs an analysis key, which is not set on this deployment.
          </p>
        )}

        {settings.briefAvailable && !brief && (
          <div>
            <p className="text-small text-text-subtle">
              We can read your answers back to you — what we think you depend on
              and what is worth watching. You correct anything we get wrong, and
              only what you accept changes your alerts.
            </p>
            <div className="mt-3">
              <Button onClick={() => generate.mutate()} disabled={generate.isPending}>
                {generate.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Read my business back to me
              </Button>
            </div>
          </div>
        )}

        {brief && (
          <div className="space-y-3">
            {brief.awaitingReview && (
              <div className="rounded-control border border-attention/25 bg-attention-soft px-3 py-2">
                <p className="text-small font-medium text-attention-text">Awaiting your review</p>
                <p className="mt-0.5 text-min text-attention-text">
                  This is our reading, not a fact about you. Tick what is right
                  and ignore the rest — nothing changes until you do.
                </p>
              </div>
            )}

            {brief.summary && <p className="text-body leading-relaxed">{brief.summary}</p>}

            {brief.commodities.length > 0 && (
              <div>
                <Label hint="Accepted ones are added to what you buy, so a price move in them reaches you.">
                  Things we think you buy
                </Label>
                <Chips
                  options={brief.commodities.map((item) => ({
                    value: item,
                    label: item,
                  }))}
                  chosen={commodities}
                  onToggle={(value) => setCommodities(toggled(commodities, value))}
                />
              </div>
            )}

            {brief.keywords.length > 0 && (
              <div>
                <Label>Terms we think are worth watching</Label>
                <Chips
                  options={brief.keywords.map((item) => ({ value: item, label: item }))}
                  chosen={keywords}
                  onToggle={(value) => setKeywords(toggled(keywords, value))}
                />
              </div>
            )}

            {brief.risks.length > 0 && (
              <div>
                <Label>Risks we read into it</Label>
                <ul className="mt-1.5 space-y-1.5">
                  {brief.risks.map((risk) => (
                    <li key={risk.title} className="text-small">
                      <span className="font-medium">{risk.title}</span>
                      {risk.why && <span className="text-text-subtle"> — {risk.why}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3 border-t border-border pt-3">
              {/* Nothing ticked means nothing to accept. Disabled rather than
                  hidden, so the button still says what the next step is. */}
              <Button
                variant="primary"
                disabled={
                  accept.isPending ||
                  (keywords.length === 0 && commodities.length === 0)
                }
                onClick={() => accept.mutate({ keywords, commodities })}
              >
                {accept.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Accept what I ticked
              </Button>
              <Button onClick={() => generate.mutate()} disabled={generate.isPending}>
                Read it again
              </Button>
              {accept.isSuccess && !accept.error && (
                <span className="text-small text-positive-text">Saved</span>
              )}
              {brief.generatedAt && (
                <span className="text-min text-text-subtle">
                  Read {fullDate(brief.generatedAt)}
                </span>
              )}
            </div>
          </div>
        )}

        {generateError && (
          <p role="alert" className="mt-2 text-small text-negative-text">
            {generateError}
          </p>
        )}
      </CardBody>
    </Card>
  );
}

/* -- password -------------------------------------------------------------- */

function PasswordCard() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");

  const change = useMutation({
    mutationFn: () => api.changePassword(current, next),
    onSuccess: () => {
      setCurrent("");
      setNext("");
    },
  });

  return (
    <Card>
      <CardHeader
        title="Password"
        help="Changing it signs out every other device, which is the point of it."
      />
      <CardBody>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Current password">
            {(control) => (
              <TextInput
                {...control}
                type="password"
                autoComplete="current-password"
                value={current}
                onChange={setCurrent}
              />
            )}
          </Field>
          <Field label="New password" hint="At least 12 characters. Length is what matters.">
            {(control) => (
              <TextInput
                {...control}
                type="password"
                autoComplete="new-password"
                value={next}
                onChange={setNext}
              />
            )}
          </Field>
        </div>

        <SaveRow
          label="Change password"
          pending={change.isPending}
          done={change.isSuccess}
          error={change.error}
          onSave={() => change.mutate()}
        />
        {change.isSuccess && (
          <p className="mt-1 text-small text-positive-text">
            Password changed. Other devices have been signed out.
          </p>
        )}
      </CardBody>
    </Card>
  );
}

/* -- sessions -------------------------------------------------------------- */

function SessionsCard({ settings }: { settings: Settings }) {
  const end = useSave(() => api.endOtherSessions());
  const others = settings.sessions.filter((session) => !session.current);

  return (
    <Card>
      <CardHeader
        title="Where you are signed in"
        hint="Ending a session takes effect immediately."
      />
      <CardBody>
        <ul className="space-y-2">
          {settings.sessions.map((session) => (
            <li
              key={session.id}
              className="flex items-start justify-between gap-3 border-b border-border pb-2 last:border-0 last:pb-0"
            >
              <div className="min-w-0">
                <p className="truncate text-small">
                  {session.userAgent ?? "Unknown device"}
                </p>
                <p className="mt-0.5 text-min text-text-subtle">
                  {session.ipAddress ?? "address not recorded"} · started{" "}
                  {fullDate(session.createdAt)}
                </p>
              </div>
              {session.current && <Badge>This one</Badge>}
            </li>
          ))}
        </ul>

        {others.length === 0 ? (
          <p className="mt-3 text-min text-text-subtle">Nothing else is signed in.</p>
        ) : (
          <SaveRow
            label={`Sign out ${others.length} other session(s)`}
            pending={end.isPending}
            done={end.isSuccess}
            error={end.error}
            onSave={() => end.mutate(undefined)}
          />
        )}
      </CardBody>
    </Card>
  );
}

/* -- deletion -------------------------------------------------------------- */

/**
 * The account, gone. Its own card at the foot of the page rather than a
 * line in the password card, because the two should not be confused by a
 * reader skimming for the one they came for.
 *
 * Two things stand between the button and the deletion: the password, so a
 * page left open on a shared machine is not enough, and a box that says
 * what goes. There is no dialog on top of that; a third confirmation
 * teaches people to click through confirmations.
 */
function DeleteAccountCard() {
  const [password, setPassword] = useState("");
  const [understood, setUnderstood] = useState(false);
  const remove = useMutation({
    mutationFn: () => api.deleteAccount(password),
    // A full load, not a router push: everything this tab holds belongs
    // to an account that no longer exists.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load is the point: see above.
    onSuccess: () => window.location.assign("/"),
  });
  const message =
    remove.error instanceof ApiError
      ? remove.error.message
      : remove.error
        ? "That did not go through."
        : null;

  return (
    <Card>
      <CardHeader title="Delete this account" hint="Immediate, and there is no undo." />
      <CardBody>
        <p className="text-small text-text-muted">
          Everything made from the account goes with it: your business profile, the companies
          you watch, your estimates, alerts and signed-in devices. Nothing is kept back.
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <Field label="Your password" hint="So we know it is you.">
            {(control) => (
              <TextInput
                {...control}
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={setPassword}
              />
            )}
          </Field>
        </div>
        <div className="mt-3">
          <Toggle
            checked={understood}
            onChange={setUnderstood}
            label="I understand this deletes the account and everything made from it."
          />
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-border pt-3">
          <Button
            variant="destructive"
            onClick={() => remove.mutate()}
            disabled={!understood || password.length === 0}
            loading={remove.isPending}
          >
            <TriangleAlert className="h-3.5 w-3.5" aria-hidden="true" />
            Delete my account
          </Button>
          {message && (
            <span role="alert" className="text-small text-negative-text">
              {message}
            </span>
          )}
        </div>
      </CardBody>
    </Card>
  );
}
