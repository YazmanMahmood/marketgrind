"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useForm, type FieldValues, type Resolver } from "react-hook-form";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Badge,
  PageHeader,
} from "@/components/ui/primitives";
import { OnboardingPreview } from "@/components/onboarding-preview";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  COUNTRIES,
  INDUSTRIES,
  MONITORING_PRIORITIES,
  accountSchema,
  identitySchema,
  modelSchema,
  prioritiesSchema,
  type OnboardingValues, marketCodes } from "@/lib/onboarding-schema";

/**
 * Progressive onboarding.
 *
 * Four short steps and then competitor discovery, rather than one long form.
 * Each step validates on its own as the reader leaves it, so a mistake is
 * caught where it was made instead of at the end.
 *
 * Almost everything is optional and every step says so. The only required
 * answers are a name, an email and an industry — the first two because the
 * account needs them, the third because it decides whether anything reaches
 * the reader at all.
 *
 * Discovery runs on its own step, after the profile is saved, for a reason
 * the brief insists on: it is a model call taking several seconds, and
 * nothing a user is waiting on should block on Groq. The profile is already
 * safe by the time the spinner appears, so a failure here costs them nothing.
 */
export default function OnboardingPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [step, setStep] = useState(0);
  const [values, setValues] = useState<Partial<OnboardingValues>>({});
  // The step being answered, as typed, for the preview beside the form.
  const [draft, setDraft] = useState<Record<string, unknown>>({});

  // Through the api client, which fetches and caches the CSRF token itself.
  // A hand-rolled fetch here would have to remember the header, the
  // credentials mode and the error shape -- three things it is the client's
  // job to know.
  const save = useMutation({
    mutationFn: (payload: Partial<OnboardingValues>) =>
      api.saveOnboarding({
        ...payload,
        // Picked by name on the form, stored by code.
        markets: marketCodes(payload.markets as string | undefined),
      } as Record<string, unknown>),
    // The shell read `/me` before this page opened, and the overview may
    // have been visited on the way in. Both are cached for a minute and
    // neither refetches on focus, so without this the sidebar would go on
    // showing no company and the overview an empty feed, after the profile
    // that fills both had been saved.
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ["me"] }),
        queryClient.invalidateQueries({ queryKey: ["overview"] }),
      ]),
  });

  // Competitor discovery, started as soon as the industry is known and read
  // two screens later. Hoisted here rather than owned by the last step so
  // that the waiting happens while somebody is still answering questions,
  // instead of in front of a spinner at the end.
  const discovery = useDiscovery();
  // Cities, the areas inside them, and the pick-lists for the operating
  // step: one copy, served, so that a city added in app/geo.py is offered
  // here without a second edit.
  const { data: geo } = useQuery({ queryKey: ["geo"], queryFn: api.geo, staleTime: Infinity });

  const steps = ["About you", "Your business", "How you operate", "What to watch", "Competitors"];
  // The count is read from the list, so the sentence cannot say "four"
  // above five markers again.
  const COUNT = ["one", "two", "three", "four", "five", "six", "seven"];

  return (
    <div className="mx-auto max-w-5xl lg:grid lg:grid-cols-[minmax(0,1fr)_18rem] lg:items-start lg:gap-8">
    <div className="min-w-0 space-y-5">
      <PageHeader
        title="Tell us about your business"
        lede={`${COUNT[steps.length - 1] ?? steps.length} short steps. Almost everything is optional and can be changed later.`}
      />

      {/* ------------------------------------------------------- progress */}
      <ol className="flex flex-wrap items-center gap-1.5 text-min">
        {steps.map((label, index) => (
          <li key={label} className="flex items-center gap-1.5">
            <span
              className={cn(
                "flex items-center gap-1.5 rounded-control px-2 py-1",
                index === step
                  ? "bg-primary text-on-primary"
                  : index < step
                    ? "bg-positive-soft text-positive-text"
                    : "text-text-subtle"
              )}
            >
              {index < step && <Check className="h-3 w-3" />}
              {label}
            </span>
            {index < steps.length - 1 && (
              <ChevronRight className="h-3 w-3 text-text-subtle" />
            )}
          </li>
        ))}
      </ol>

      {step === 0 && (
        <StepForm
          title="About you"
          hint="So we know who to write to."
          schema={accountSchema}
          defaults={values}
          onBack={null}
          onNext={(data) => {
            setValues((previous) => ({ ...previous, ...data }));
            setStep(1);
          }}
        >
          {(field) => (
            <>
              {/* No email field. Registration already has it, and asking
                  again invites a second, different address on the same
                  account -- which is a support conversation nobody wants. */}
              <Field label="Your name" required {...field("fullName")} />
              <Field label="Phone" {...field("phone")} hint="Optional." />
            </>
          )}
        </StepForm>
      )}

      {step === 1 && (
        <StepForm
          title="Your business"
          hint="The industry is the one answer we need."
          schema={identitySchema}
          defaults={values}
          onBack={() => setStep(0)}
          onNext={async (data) => {
            const merged = { ...values, ...data };
            setValues(merged);

            // Save now, with only the industry answered, and start looking
            // for competitors against it. Everything after this step is
            // optional, so there is no reason to make somebody finish the
            // form before the product starts working for them: this is also
            // what fills their feed, because the backend re-matches recent
            // articles whenever the profile changes.
            //
            // Deliberately not awaited. Discovery is a model call taking
            // several seconds, and the brief is explicit that nothing a user
            // waits on should depend on Groq. It runs while they answer the
            // next two screens and is simply ready when they arrive.
            try {
              await save.mutateAsync(merged);
              void discovery.start();
            } catch {
              // A failed early save is not worth stopping for: step 3 saves
              // the whole profile again, and that one is awaited.
            }
            setStep(2);
          }}
          busy={save.isPending}
        >
          {(field, form) => {
            const industry = (form.watch("industry") as string) || "";
            const country = (form.watch("country") as string) || "PK";
            const primaryCity = (form.watch("primaryCity") as string) || "";
            const market = geo?.countries.find((item) => item.code === country);
            const cityNames = market?.cities.map((city) => city.name) ?? [];
            const areaOptions =
              market?.cities.find((city) => city.name.toLowerCase() === primaryCity.toLowerCase())
                ?.areas ?? [];
            const otherCities = cityNames.filter((city) => city !== primaryCity);
            const set = (name: string, next: string) =>
              form.setValue(name, next, { shouldDirty: true });
            return (
              <>
                <MirrorInto form={form} onChange={setDraft} />
                {/* The market first: cities, currency and news all follow it. */}
                <Select
                  label="Country"
                  options={COUNTRIES.map((item) => ({ ...item }))}
                  {...field("country")}
                  hint="Your cities, currency and news follow it."
                />
                <Field label="Business name" required {...field("companyName")} />
                <Select
                  label="Industry"
                  required
                  options={INDUSTRIES.map((item) => ({ ...item }))}
                  {...field("industry")}
                  hint="This decides which price moves and which sector news reach you at all."
                />
                <div className="grid gap-3 sm:grid-cols-2">
                  <ChoiceOrOther
                    label="Sub-industry"
                    hint="Optional. Pick the closest, or type your own."
                    options={geo?.subIndustries?.[industry] ?? []}
                    value={(form.watch("subIndustry") as string) ?? ""}
                    onChange={(next) => set("subIndustry", next)}
                  />
                  <Select
                    label="Business type"
                    options={[
                      { value: "startup", label: "Startup" },
                      { value: "small_business", label: "Small business" },
                      { value: "medium_business", label: "Medium business" },
                      { value: "other", label: "Other" },
                    ]}
                    {...field("businessType")}
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <ChoiceOrOther
                    label="Primary city"
                    hint="We cover these cities. Pick the one you are based in."
                    options={cityNames}
                    value={primaryCity}
                    allowOther={false}
                    onChange={(next) => {
                      set("primaryCity", next);
                      // Areas belong to a city; a new city starts with none.
                      set("areas", "");
                    }}
                  />
                </div>
                {areaOptions.length > 0 && (
                  <PickMany
                    label={`Areas of ${primaryCity} you operate in`}
                    hint="Industrial estates and trade districts. Local disruption follows these."
                    placeholder="Add an area…"
                    options={areaOptions}
                    value={(form.watch("areas") as string) ?? ""}
                    onChange={(next) => set("areas", next)}
                  />
                )}
                <div className="grid gap-3 sm:grid-cols-2">
                  <Select
                    label="Size"
                    options={[
                      { value: "micro", label: "Under 10 people" },
                      { value: "small", label: "10–49" },
                      { value: "medium", label: "50–249" },
                      { value: "large", label: "250+" },
                    ]}
                    {...field("size")}
                  />
                  <Field label="Website" {...field("website")} hint="Optional." />
                </div>
                <PickMany
                  label="Other cities you operate in"
                  hint={`The other cities we cover in ${market?.name ?? "your market"}.`}
                  placeholder="Add a city…"
                  options={otherCities}
                  value={(form.watch("operatingRegions") as string) ?? ""}
                  onChange={(next) => set("operatingRegions", next)}
                />
                {COUNTRIES.length > 1 && (
                  <PickMany
                    label="Other markets you sell into or buy from"
                    hint="News from these markets reaches you too. Your costs stay in your own currency."
                    placeholder="Add a market…"
                    options={COUNTRIES.filter((item) => item.value !== country).map(
                      (item) => item.label
                    )}
                    value={(form.watch("markets") as string) ?? ""}
                    onChange={(next) => set("markets", next)}
                  />
                )}
                {form.formState.errors.website && (
                  <p className="text-small text-negative-text">
                    {String(form.formState.errors.website.message)}
                  </p>
                )}
              </>
            );
          }}
        </StepForm>
      )}

      {step === 2 && (
        <StepForm
          title="How you operate"
          hint="All optional, and the most useful thing you can tell us."
          schema={modelSchema}
          defaults={values}
          onBack={() => setStep(1)}
          onSkip={() => setStep(3)}
          onNext={(data) => {
            setValues((previous) => ({ ...previous, ...data }));
            setStep(3);
          }}
        >
          {(field, form) => (
            <>
              <MirrorInto form={form} onChange={setDraft} />
              <Area
                label="What your business does"
                {...field("description")}
                hint="A line or two in your own words. It carries detail no dropdown reaches."
              />
              <Field label="Products and services" {...field("products")} />
              <ChipsField
                label="Who you sell to"
                hint="Tick what fits; add anyone we have missed."
                options={geo?.customerTypes ?? []}
                value={(form.watch("targetCustomers") as string) ?? ""}
                onChange={(next) => form.setValue("targetCustomers", next, { shouldDirty: true })}
                allowOther
              />
              <div className="grid gap-3 sm:grid-cols-2">
                <Select
                  label="Sales model"
                  options={[
                    { value: "b2b", label: "To businesses (B2B)" },
                    { value: "b2c", label: "To consumers (B2C)" },
                    { value: "b2g", label: "To government (B2G)" },
                    { value: "mixed", label: "A mix" },
                  ]}
                  {...field("salesModel")}
                />
              </div>
              <CommodityPicker
                industry={values.industry}
                value={(form.watch("commodities") as string) ?? ""}
                onChange={(next) => form.setValue("commodities", next)}
              />
              <Field
                label="Other things you depend on"
                {...field("supplyDependencies")}
                hint="Power, water, imported parts — anything a disruption would reach you through."
              />
              <Field
                label="Your main suppliers"
                {...field("suppliers")}
                hint="Company names, separated by commas. Watched like competitors are, but a supplier winning a contract reads differently from a rival winning one."
              />
              <Field
                label="Competitors you already know of"
                {...field("knownCompetitors")}
                hint="Separate with commas. These are watched straight away — you do not need to confirm your own answer."
              />
              <ChipsField
                label="Your main challenges"
                hint="Each one is something the feed can watch for."
                options={geo?.challenges ?? []}
                value={(form.watch("challenges") as string) ?? ""}
                onChange={(next) => form.setValue("challenges", next, { shouldDirty: true })}
                allowOther
              />
              <Area
                label="What you are trying to achieve"
                {...field("objectives")}
                hint="Growth, a new city, a new line, margin. It shapes which opportunities we lead with."
              />
            </>
          )}
        </StepForm>
      )}

      {step === 3 && (
        <StepForm
          title="What to watch"
          hint="Leave it all unticked and we will use what matters to your industry."
          schema={prioritiesSchema}
          defaults={values}
          onBack={() => setStep(2)}
          onSkip={async () => {
            // Skipping still saves: the profile so far is what fills the
            // feed, and "skip" must never mean "lose what you typed".
            try {
              await save.mutateAsync(values);
            } catch {
              /* step 1 already saved the part that matters */
            }
            setStep(4);
          }}
          onNext={async (data) => {
            const merged = { ...values, ...data };
            setValues(merged);
            await save.mutateAsync(merged);
            setStep(4);
          }}
          busy={save.isPending}
        >
          {(field, form) => {
            const chosen: string[] = form.watch("priorities") ?? [];
            return (
              <>
                <div className="flex flex-wrap gap-1.5">
                  {MONITORING_PRIORITIES.map((priority) => {
                    const on = chosen.includes(priority.value);
                    return (
                      <button
                        key={priority.value}
                        type="button"
                        onClick={() =>
                          form.setValue(
                            "priorities",
                            on
                              ? chosen.filter((item: string) => item !== priority.value)
                              : [...chosen, priority.value]
                          )
                        }
                        className={cn(
                          "rounded-control border px-2.5 py-1 text-small transition-colors",
                          on
                            ? "border-positive/30 bg-positive-soft text-positive-text"
                            : "border-border bg-surface text-text-muted hover:bg-sunken"
                        )}
                      >
                        {priority.label}
                      </button>
                    );
                  })}
                </div>
                <Field
                  label="Anything else to watch for"
                  {...field("keywords")}
                  hint="Your own terms — a tender name, a port, a product. Separate with commas."
                />
              </>
            );
          }}
        </StepForm>
      )}

      {step === 4 && (
        <DiscoveryStep discovery={discovery} onDone={() => router.push("/overview")} />
      )}
    </div>
    <OnboardingPreview
      industry={(draft.industry as string | undefined) ?? values.industry}
      country={(draft.country as string | undefined) ?? values.country}
      city={(draft.primaryCity as string | undefined) ?? values.primaryCity}
      competitors={(draft.knownCompetitors as string | undefined) ?? values.knownCompetitors}
    />
    </div>
  );
}

/**
 * Copies a step form's answers up to the page as they are typed, so the
 * preview can follow them. Subscribes to react-hook-form's watch rather
 * than re-rendering the page on every keystroke through `form.watch()`.
 */
function MirrorInto({
  form,
  onChange,
}: {
  form: ReturnType<typeof useForm>;
  onChange: (values: Record<string, unknown>) => void;
}) {
  useEffect(() => {
    const subscription = form.watch((values) => onChange(values as Record<string, unknown>));
    return () => subscription.unsubscribe();
  }, [form, onChange]);
  return null;
}

/* -------------------------------------------------------------------------- */

function StepForm({
  title,
  hint,
  schema,
  defaults,
  onBack,
  onNext,
  onSkip,
  busy,
  children,
}: {
  title: string;
  hint: string;
  schema: Parameters<typeof zodResolver>[0];
  defaults: Partial<OnboardingValues>;
  onBack: (() => void) | null;
  onNext: (data: FieldValues) => void | Promise<void>;
  /** A step with nothing required says so with a button, not just a hint. */
  onSkip?: () => void;
  busy?: boolean;
  children: (
    field: (name: string) => { name: string; error?: string; register: ReturnType<typeof useForm>["register"] },
    form: ReturnType<typeof useForm>
  ) => React.ReactNode;
}) {
  const form = useForm({
    resolver: zodResolver(schema) as Resolver<FieldValues>,
    defaultValues: defaults as FieldValues,
    mode: "onBlur",
  });

  const field = (name: string) => ({
    name,
    register: form.register,
    error: form.formState.errors[name]?.message as string | undefined,
  });

  return (
    <Card>
      <CardHeader title={title} hint={hint} />
      <CardBody>
        <form onSubmit={form.handleSubmit(onNext)} className="space-y-3.5">
          {children(field, form)}
          <div className="flex items-center justify-between pt-1.5">
            {onBack ? (
              <Button type="button" variant="ghost" onClick={onBack}>
                <ChevronLeft className="h-3.5 w-3.5" /> Back
              </Button>
            ) : (
              <span />
            )}
            <div className="flex items-center gap-2">
              {onSkip && (
                <Button type="button" variant="ghost" onClick={onSkip} disabled={busy}>
                  Skip for now
                </Button>
              )}
              <Button type="submit" variant="primary" disabled={busy}>
                {busy ? "Saving…" : "Continue"}
                {!busy && <ChevronRight className="h-3.5 w-3.5" />}
              </Button>
            </div>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}

interface FieldProps {
  label: string;
  name: string;
  register: ReturnType<typeof useForm>["register"];
  error?: string;
  hint?: string;
  required?: boolean;
  type?: string;
}

function Field({ label, name, register, error, hint, required, type = "text" }: FieldProps) {
  return (
    <div>
      <label htmlFor={name} className="block text-body font-medium">
        {label}
        {required && <span className="ms-0.5 text-text-subtle">*</span>}
      </label>
      <input
        id={name}
        type={type}
        {...register(name)}
        className="mt-1 h-9 w-full rounded-control border border-border-control bg-sunken px-3 text-body text-text placeholder:text-text-subtle pointer-coarse:h-10"
      />
      {error ? (
        <p className="mt-1 text-small text-negative-text">{error}</p>
      ) : hint ? (
        <p className="mt-1 text-small text-text-subtle">{hint}</p>
      ) : null}
    </div>
  );
}

function Area({ label, name, register, error, hint }: FieldProps) {
  return (
    <div>
      <label htmlFor={name} className="block text-body font-medium">
        {label}
      </label>
      <textarea
        id={name}
        rows={2}
        {...register(name)}
        className="mt-1 h-9 w-full rounded-control border border-border-control bg-sunken px-3 text-body text-text placeholder:text-text-subtle pointer-coarse:h-10"
      />
      {error ? (
        <p className="mt-1 text-small text-negative-text">{error}</p>
      ) : hint ? (
        <p className="mt-1 text-small text-text-subtle">{hint}</p>
      ) : null}
    </div>
  );
}

function Select({
  label,
  name,
  register,
  error,
  hint,
  required,
  options,
}: FieldProps & { options: Array<{ value: string; label: string }> }) {
  return (
    <div>
      <label htmlFor={name} className="block text-body font-medium">
        {label}
        {required && <span className="ms-0.5 text-text-subtle">*</span>}
      </label>
      <select
        id={name}
        {...register(name)}
        className="mt-1 h-9 w-full rounded-control border border-border-control bg-sunken px-3 text-body text-text placeholder:text-text-subtle pointer-coarse:h-10"
      >
        <option value="">Choose…</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      {error ? (
        <p className="mt-1 text-small text-negative-text">{error}</p>
      ) : hint ? (
        <p className="mt-1 text-small text-text-subtle">{hint}</p>
      ) : null}
    </div>
  );
}

/**
 * Competitor discovery, started early and read late.
 *
 * It used to be a button on the last screen: four questions answered, then a
 * spinner, then competitors. The spinner was the problem — it is a model
 * call taking several seconds, and it was the first thing this product ever
 * asked somebody to wait for.
 *
 * Now it starts the moment the industry is known, which is the only answer
 * it needs, and runs while the next two screens are being filled in. By the
 * time anybody arrives here it has usually finished.
 *
 * `started` guards against a second call. A reader who goes back a step and
 * forward again would otherwise pay for discovery twice, and the second
 * answer would be the same as the first.
 */
function useDiscovery() {
  const [started, setStarted] = useState(false);
  const [recovered, setRecovered] = useState<string | null>(null);
  const run = useMutation({ mutationFn: api.suggestCompetitors });

  return {
    started,
    pending: run.isPending,
    done: run.isSuccess || recovered !== null,
    failed: run.isError && recovered === null,
    message: recovered ?? run.data?.message ?? "",
    start: async () => {
      if (started) return;
      setStarted(true);
      // Swallowed on purpose. A failure here costs a suggestion, not their
      // answers — those were saved before this was called.
      try {
        await run.mutateAsync();
      } catch {
        // The call can fail in the browser and succeed on the server: a
        // proxy gave up at thirty seconds while the backend went on to
        // store four suggestions, and the page told a reader it had found
        // nothing. So before saying so, ask what is actually stored. A
        // suggestion that exists is the answer, whatever the request said.
        try {
          const stored = await api.competitors();
          if (stored.suggested.length > 0) {
            setRecovered(
              `${stored.suggested.length} to look at. Nothing is watched until you say so.`
            );
          }
        } catch {
          /* reported through `failed` below */
        }
      }
    },
  };
}

type Discovery = ReturnType<typeof useDiscovery>;

function DiscoveryStep({
  discovery,
  onDone,
}: {
  discovery: Discovery;
  onDone: () => void;
}) {
  // What is actually on the watchlist now, not what discovery said when it
  // finished. It finished two screens ago, before the reader typed the
  // competitors they already knew of -- and a typed name confirms the
  // model's suggestion of the same company in place. The first account
  // driven through this read "1 to look at" above an empty card, because
  // the one had become theirs in the meantime.
  const stored = useQuery({
    queryKey: ["competitors", "onboarding"],
    queryFn: () => api.competitors(),
    enabled: discovery.done,
  });
  const suggested = stored.data?.suggested ?? [];
  const watched = stored.data?.confirmed ?? [];

  return (
    <Card>
      <CardHeader
        title="Your competitors"
        help="Companies in your sector that the reporting we have collected has named."
      />
      <CardBody className="space-y-4">
        {discovery.pending && (
          <p className="flex items-center gap-2 text-body text-text-muted">
            <Loader2 className="h-4 w-4 animate-spin" />
            Still reading what we have collected…
          </p>
        )}

        {discovery.done && !stored.data && (
          <p className="text-body">
            {discovery.message || "Nothing to suggest just yet."}
          </p>
        )}

        {discovery.done && stored.data && (
          <div className="space-y-3 text-body">
            {watched.length > 0 && (
              <p>
                Watching the {watched.length} you named:{" "}
                {watched.map((company) => company.name).join(", ")}.
              </p>
            )}
            {suggested.length > 0 ? (
              <>
                <p>
                  {suggested.length} more to look at. Nothing is watched until
                  you say so; decide on the competitors page.
                </p>
                <ul className="space-y-2">
                  {suggested.map((company) => (
                    <li key={company.id} className="rounded-control border border-border px-3 py-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium">{company.name}</span>
                        {company.evidenceLevel === "unverified" && (
                          <Badge tone="attention">unverified</Badge>
                        )}
                      </div>
                      {company.suggestionNote && (
                        <p className="mt-1 text-small text-text-muted">{company.suggestionNote}</p>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="text-text-muted">
                {watched.length > 0
                  ? "Nothing else to suggest just yet. Ask again from the competitors page once more reporting has been collected."
                  : "Nothing to suggest just yet. You can ask again from the competitors page."}
              </p>
            )}
          </div>
        )}

        {discovery.failed && (
          <p className="text-body text-text-muted">
            We could not look for competitors just now. Nothing is lost — your
            answers are saved, and you can ask again from the competitors page.
          </p>
        )}

        {!discovery.started && (
          <p className="text-body text-text-muted">
            We will look through the Pakistani business reporting we have
            collected for companies in your sector.
          </p>
        )}

        <p className="text-small text-text-subtle">
          Nothing is watched until you say so. Each suggestion carries the
          article that named it, so you can check before agreeing — and where
          we had no articles for your sector, the name came from the model&rsquo;s
          own knowledge and is marked <Badge tone="attention">unverified</Badge>,
          because nothing of ours stands behind it.
        </p>

        <Button variant="primary" onClick={onDone}>
          {discovery.pending ? "Skip ahead" : "Go to Today"}
        </Button>
      </CardBody>
    </Card>
  );
}

/**
 * What this business buys, as a list to tick.
 *
 * It was a text box, and a text box asks the wrong question. Somebody types
 * the three inputs they happened to think of; the catalogue knows the seven
 * that actually move their sector's costs, and the four they did not type
 * are the four whose price moves will quietly fail to be priced for them —
 * the extractor only estimates a commodity move when the commodity is one
 * this reader listed.
 *
 * Free text stays underneath, because a catalogue is a starting point and
 * not a limit. Somebody who buys something we have never heard of should be
 * able to say so, and what they add is kept exactly as they wrote it.
 */
const CHIP_ON = "rounded-control border px-2.5 py-1 text-small transition-colors border-primary bg-primary text-on-primary";
const CHIP_OFF =
  "rounded-control border px-2.5 py-1 text-small transition-colors border-border bg-surface text-text-muted hover:bg-sunken";
const INPUT =
  "mt-1 w-full rounded-control border border-border bg-surface px-2.5 py-1.5 text-body";

/** Split a comma-separated form value into its items, trimmed and non-empty. */
function items(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

/**
 * A list to pick from, with "Other…" opening a box for what the list
 * missed. The value is a plain string either way: what the reader chose,
 * or what they typed, and the server never knows which.
 */
function ChoiceOrOther({
  label,
  hint,
  options,
  value,
  onChange,
  allowOther = true,
}: {
  label: string;
  hint?: string;
  options: string[];
  value: string;
  onChange: (next: string) => void;
  /** False for a list that is the whole answer: the cities we cover. */
  allowOther?: boolean;
}) {
  const listed = options.includes(value);
  const [typing, setTyping] = useState(allowOther && Boolean(value) && !listed);
  const id = label.toLowerCase().replace(/[^a-z0-9]+/g, "-");
  return (
    <div>
      <label htmlFor={id} className="block text-body font-medium">
        {label}
      </label>
      <select
        id={id}
        value={typing ? "__other__" : listed ? value : ""}
        onChange={(event) => {
          if (event.target.value === "__other__") {
            setTyping(true);
            onChange("");
          } else {
            setTyping(false);
            onChange(event.target.value);
          }
        }}
        className={INPUT}
      >
        <option value="">Choose…</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
        {allowOther && <option value="__other__">Other…</option>}
      </select>
      {allowOther && typing && (
        <input
          aria-label={`${label} (other)`}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder="Type it here"
          className={INPUT}
        />
      )}
      {hint && <p className="mt-1 text-small text-text-subtle">{hint}</p>}
    </div>
  );
}

/**
 * Several from a list, as chips, with a box underneath for what the list
 * missed. Stored as one comma-separated string, which is what every field
 * it replaces already held -- a reader who typed "Korangi, Landhi" and one
 * who ticked them end up with the same profile.
 */
/**
 * Several from a long list: a dropdown that adds what you pick as a tag,
 * and nothing that is not on the list. A city may have twenty areas and
 * a market twenty cities; a row of twenty chips is a wall, a dropdown is
 * not. Same comma-separated string as `ChipsField`.
 */
function PickMany({
  label,
  hint,
  placeholder,
  options,
  value,
  onChange,
}: {
  label: string;
  hint?: string;
  placeholder: string;
  options: string[];
  value: string;
  onChange: (next: string) => void;
}) {
  const chosen = items(value).filter((item) => options.includes(item));
  const remaining = options.filter((item) => !chosen.includes(item));
  const id = label.toLowerCase().replace(/[^a-z0-9]+/g, "-");
  return (
    <div>
      <label htmlFor={id} className="block text-body font-medium">
        {label}
      </label>
      <select
        id={id}
        value=""
        onChange={(event) => {
          const item = event.target.value;
          if (item) onChange([...chosen, item].join(", "));
        }}
        className={INPUT}
        disabled={remaining.length === 0}
      >
        <option value="">{remaining.length === 0 ? "All added" : placeholder}</option>
        {remaining.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
      {chosen.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {chosen.map((item) => (
            <button
              key={item}
              type="button"
              title="Remove"
              aria-label={`Remove ${item}`}
              onClick={() => onChange(chosen.filter((entry) => entry !== item).join(", "))}
              className={CHIP_ON}
            >
              {item} ×
            </button>
          ))}
        </div>
      )}
      {hint && <p className="mt-1 text-small text-text-subtle">{hint}</p>}
    </div>
  );
}

function ChipsField({
  label,
  hint,
  options,
  value,
  onChange,
  allowOther = false,
}: {
  label: string;
  hint?: string;
  options: string[];
  value: string;
  onChange: (next: string) => void;
  allowOther?: boolean;
}) {
  const [extra, setExtra] = useState("");
  const chosen = items(value);
  const added = chosen.filter((item) => !options.includes(item));
  const toggle = (item: string) =>
    onChange(
      (chosen.includes(item) ? chosen.filter((entry) => entry !== item) : [...chosen, item]).join(
        ", "
      )
    );
  const add = () => {
    const item = extra.trim();
    if (item && !chosen.includes(item)) onChange([...chosen, item].join(", "));
    setExtra("");
  };
  return (
    <div>
      <span className="text-small font-medium text-text-muted">{label}</span>
      {hint && <p className="mt-0.5 text-min text-text-subtle">{hint}</p>}
      {options.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {options.map((item) => (
            <button
              key={item}
              type="button"
              aria-pressed={chosen.includes(item)}
              onClick={() => toggle(item)}
              className={chosen.includes(item) ? CHIP_ON : CHIP_OFF}
            >
              {item}
            </button>
          ))}
        </div>
      )}
      {added.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {added.map((item) => (
            <button key={item} type="button" title="Remove" onClick={() => toggle(item)} className={CHIP_ON}>
              {item} ×
            </button>
          ))}
        </div>
      )}
      {allowOther && (
        <div className="mt-2 flex gap-2">
          <input
            aria-label={`${label} (other)`}
            value={extra}
            onChange={(event) => setExtra(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                add();
              }
            }}
            placeholder="Something else"
            className="w-full rounded-control border border-border bg-surface px-2.5 py-1 text-small"
          />
          <Button type="button" variant="ghost" onClick={add}>
            Add
          </Button>
        </div>
      )}
    </div>
  );
}

function CommodityPicker({
  industry,
  value,
  onChange,
}: {
  industry: string | undefined;
  value: string;
  onChange: (next: string) => void;
}) {
  const { data: industries } = useQuery({
    queryKey: ["industries"],
    queryFn: api.industries,
    staleTime: Infinity,
  });
  const [extra, setExtra] = useState("");

  const chosen = value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  const offered = industries?.find((item) => item.value === industry)?.commodities ?? [];
  const added = chosen.filter((item) => !offered.includes(item));

  const toggle = (item: string) =>
    onChange(
      (chosen.includes(item)
        ? chosen.filter((entry) => entry !== item)
        : [...chosen, item]
      ).join(", ")
    );

  const add = () => {
    const item = extra.trim();
    if (item && !chosen.includes(item)) onChange([...chosen, item].join(", "));
    setExtra("");
  };

  return (
    <div>
      <span className="text-small font-medium text-text-muted">What you buy</span>
      <p className="mt-0.5 text-min text-text-subtle">
        We only price a commodity move when the commodity is one you picked.
      </p>

      {offered.length > 0 ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {offered.map((item) => (
            <button
              key={item}
              type="button"
              aria-pressed={chosen.includes(item)}
              onClick={() => toggle(item)}
              className={
                "rounded-control border px-2.5 py-1 text-small transition-colors " +
                (chosen.includes(item)
                  ? "border-primary bg-primary text-on-primary"
                  : "border-border bg-surface text-text-muted hover:bg-sunken")
              }
            >
              {item}
            </button>
          ))}
        </div>
      ) : (
        <p className="mt-2 text-min text-text-subtle">
          Pick an industry on the previous step and we will offer what it
          usually buys.
        </p>
      )}

      {added.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {added.map((item) => (
            <button
              key={item}
              type="button"
              title="Remove"
              onClick={() => toggle(item)}
              className="rounded-control border border-primary bg-primary px-2.5 py-1 text-small text-on-primary"
            >
              {item} ×
            </button>
          ))}
        </div>
      )}

      <div className="mt-2 flex gap-2">
        <input
          value={extra}
          onChange={(event) => setExtra(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter") return;
            event.preventDefault();
            add();
          }}
          aria-label="Something else you buy"
          placeholder="Something else you buy"
          className="w-full rounded-control border border-border bg-surface px-3 py-1.5 text-body focus:border-border-control"
        />
        <Button type="button" onClick={add}>
          Add
        </Button>
      </div>
    </div>
  );
}
