"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { Check, ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm, type FieldValues, type Resolver } from "react-hook-form";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Chip,
} from "@/components/ui/primitives";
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
  type OnboardingValues,
} from "@/lib/onboarding-schema";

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
  const [step, setStep] = useState(0);
  const [values, setValues] = useState<Partial<OnboardingValues>>({});

  // Through the api client, which fetches and caches the CSRF token itself.
  // A hand-rolled fetch here would have to remember the header, the
  // credentials mode and the error shape -- three things it is the client's
  // job to know.
  const save = useMutation({
    mutationFn: (payload: Partial<OnboardingValues>) =>
      api.saveOnboarding(payload as Record<string, unknown>),
  });

  const steps = ["About you", "Your business", "How you operate", "What to watch", "Competitors"];

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">
          Tell us about your business
        </h1>
        <p className="mt-1 text-sm text-ink-muted">
          This is what makes the intelligence yours rather than a news feed. Four
          short steps; almost everything is optional and all of it can be changed
          later.
        </p>
      </header>

      {/* ------------------------------------------------------- progress */}
      <ol className="flex flex-wrap items-center gap-1.5 text-2xs">
        {steps.map((label, index) => (
          <li key={label} className="flex items-center gap-1.5">
            <span
              className={cn(
                "flex items-center gap-1.5 rounded-sm px-2 py-1",
                index === step
                  ? "bg-charcoal text-ivory"
                  : index < step
                    ? "bg-olive-soft text-olive-ink"
                    : "text-ink-subtle"
              )}
            >
              {index < step && <Check className="h-3 w-3" />}
              {label}
            </span>
            {index < steps.length - 1 && (
              <ChevronRight className="h-3 w-3 text-ink-subtle" />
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
              <Field label="Your name" required {...field("fullName")} />
              <Field label="Work email" required type="email" {...field("email")} />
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
          onNext={(data) => {
            setValues((previous) => ({ ...previous, ...data }));
            setStep(2);
          }}
        >
          {(field, form) => (
            <>
              <Field label="Business name" required {...field("companyName")} />
              <Select
                label="Industry"
                required
                options={INDUSTRIES.map((item) => ({ ...item }))}
                {...field("industry")}
                hint="This decides which price moves and which sector news reach you at all."
              />
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Sub-industry" {...field("subIndustry")} hint="Optional." />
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
                <Select
                  label="Country"
                  options={COUNTRIES.map((item) => ({ ...item }))}
                  {...field("country")}
                  hint="Pakistan for now. Other markets open when we have sources there."
                />
                <Field label="Primary city" {...field("primaryCity")} />
              </div>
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
              <Field
                label="Other places you operate"
                {...field("operatingRegions")}
                hint="Separate with commas. Local disruption follows these."
              />
              {form.formState.errors.website && (
                <p className="text-xs text-terracotta-ink">
                  {String(form.formState.errors.website.message)}
                </p>
              )}
            </>
          )}
        </StepForm>
      )}

      {step === 2 && (
        <StepForm
          title="How you operate"
          hint="All optional, and the most useful thing you can tell us."
          schema={modelSchema}
          defaults={values}
          onBack={() => setStep(1)}
          onNext={(data) => {
            setValues((previous) => ({ ...previous, ...data }));
            setStep(3);
          }}
        >
          {(field) => (
            <>
              <Area
                label="What your business does"
                {...field("description")}
                hint="A line or two in your own words. It carries detail no dropdown reaches."
              />
              <Field label="Products and services" {...field("products")} />
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Who you sell to" {...field("targetCustomers")} />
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
              <Field
                label="What you buy"
                {...field("commodities")}
                hint="The inputs you spend most on. We only price a commodity move when the commodity is one you listed."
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
              <Field label="Your main challenges" {...field("challenges")} />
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
                          "rounded-md border px-2.5 py-1 text-xs transition-colors",
                          on
                            ? "border-olive/30 bg-olive-soft text-olive-ink"
                            : "border-line bg-paper text-ink-muted hover:bg-ivory"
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

      {step === 4 && <DiscoveryStep onDone={() => router.push("/overview")} />}
    </div>
  );
}

/* -------------------------------------------------------------------------- */

function StepForm({
  title,
  hint,
  schema,
  defaults,
  onBack,
  onNext,
  busy,
  children,
}: {
  title: string;
  hint: string;
  schema: Parameters<typeof zodResolver>[0];
  defaults: Partial<OnboardingValues>;
  onBack: (() => void) | null;
  onNext: (data: FieldValues) => void | Promise<void>;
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
            <Button type="submit" variant="primary" disabled={busy}>
              {busy ? "Saving…" : "Continue"}
              {!busy && <ChevronRight className="h-3.5 w-3.5" />}
            </Button>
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
      <label htmlFor={name} className="block text-sm font-medium">
        {label}
        {required && <span className="ml-0.5 text-ink-subtle">*</span>}
      </label>
      <input
        id={name}
        type={type}
        {...register(name)}
        className="mt-1 w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none"
      />
      {error ? (
        <p className="mt-1 text-xs text-terracotta-ink">{error}</p>
      ) : hint ? (
        <p className="mt-1 text-xs text-ink-subtle">{hint}</p>
      ) : null}
    </div>
  );
}

function Area({ label, name, register, error, hint }: FieldProps) {
  return (
    <div>
      <label htmlFor={name} className="block text-sm font-medium">
        {label}
      </label>
      <textarea
        id={name}
        rows={2}
        {...register(name)}
        className="mt-1 w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none"
      />
      {error ? (
        <p className="mt-1 text-xs text-terracotta-ink">{error}</p>
      ) : hint ? (
        <p className="mt-1 text-xs text-ink-subtle">{hint}</p>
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
      <label htmlFor={name} className="block text-sm font-medium">
        {label}
        {required && <span className="ml-0.5 text-ink-subtle">*</span>}
      </label>
      <select
        id={name}
        {...register(name)}
        className="mt-1 w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none"
      >
        <option value="">Choose…</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      {error ? (
        <p className="mt-1 text-xs text-terracotta-ink">{error}</p>
      ) : hint ? (
        <p className="mt-1 text-xs text-ink-subtle">{hint}</p>
      ) : null}
    </div>
  );
}

/**
 * The last step: competitor discovery.
 *
 * Runs after the profile is saved, never before. It is a model call taking
 * several seconds and the brief is explicit that nothing a user waits on
 * should depend on Groq — so by the time this spinner appears their answers
 * are already safe, and a failure here costs them nothing but a suggestion.
 */
function DiscoveryStep({ onDone }: { onDone: () => void }) {
  const discover = useMutation({ mutationFn: api.suggestCompetitors });
  const [started, setStarted] = useState(false);

  return (
    <Card>
      <CardHeader
        title="Your competitors"
        hint="We look for companies in your sector that our collected articles have named."
      />
      <CardBody className="space-y-4">
        {!started ? (
          <>
            <p className="text-sm text-ink-muted">
              We will look through the Pakistani business reporting we have collected
              for companies in your sector, and propose the ones that look relevant —
              each with the article that named them, so you can check before agreeing.
            </p>
            <p className="text-xs text-ink-subtle">
              Where we have no articles for your sector yet, we will fall back to
              suggesting names from the model&rsquo;s own knowledge. Those are marked{" "}
              <Chip tone="caution">unverified</Chip> because nothing of ours stands
              behind them.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="primary"
                onClick={() => {
                  setStarted(true);
                  discover.mutate();
                }}
              >
                Find my competitors
              </Button>
              <Button variant="ghost" onClick={onDone}>
                Skip for now
              </Button>
            </div>
          </>
        ) : discover.isPending ? (
          <p className="flex items-center gap-2 text-sm text-ink-muted">
            <Loader2 className="h-4 w-4 animate-spin" />
            Reading what we have collected…
          </p>
        ) : (
          <>
            <p className="text-sm">
              {discover.data?.message ?? "Nothing to suggest just yet."}
            </p>
            <p className="text-xs text-ink-subtle">
              Nothing is watched until you say so. You can confirm or dismiss each one
              on the competitors page.
            </p>
            <Button variant="primary" onClick={onDone}>
              Go to my overview
            </Button>
          </>
        )}
      </CardBody>
    </Card>
  );
}
