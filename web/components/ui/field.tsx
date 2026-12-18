"use client";

import * as RadixCheckbox from "@radix-ui/react-checkbox";
import { Check } from "lucide-react";
import { createContext, useContext, useId } from "react";

import { cn } from "@/lib/cn";

interface FieldContext {
  id: string;
  describedBy: string | undefined;
  invalid: boolean;
}

const Ctx = createContext<FieldContext | null>(null);

/**
 * A labelled control.
 *
 * The label sits above, help below in `text-subtle`, an error in
 * `negative-text`, and the control between them finds its ids through
 * context: `<Field label="Email" help="..."><Input /></Field>` is wired
 * for a screen reader without the page naming a single id. The error
 * replaces the help rather than stacking under it, because the reader
 * who has just got something wrong needs one sentence, not two.
 */
export function Field({
  label,
  help,
  error,
  required = false,
  className,
  children,
}: {
  label: string;
  help?: React.ReactNode;
  error?: string | null;
  required?: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  const id = useId();
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;
  const invalid = Boolean(error);
  const describedBy = invalid ? errorId : help ? helpId : undefined;
  return (
    <Ctx.Provider value={{ id, describedBy, invalid }}>
      <div className={cn("space-y-1.5", className)}>
        <label htmlFor={id} className="block text-body font-medium text-text">
          {label}
          {required && (
            <span className="ms-0.5 text-negative-text" aria-hidden="true">
              *
            </span>
          )}
        </label>
        {children}
        {invalid ? (
          <p id={errorId} role="alert" className="text-small text-negative-text">
            {error}
          </p>
        ) : (
          help && (
            <p id={helpId} className="text-small text-text-subtle">
              {help}
            </p>
          )
        )}
      </div>
    </Ctx.Provider>
  );
}

function useField() {
  return useContext(Ctx);
}

export const CONTROL =
  "w-full rounded-control border border-border-control bg-sunken px-3 text-body text-text placeholder:text-text-subtle " +
  "transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-negative";

export function Input({ className, ...props }: React.InputHTMLAttributes<HTMLInputElement>) {
  const field = useField();
  return (
    <input
      id={field?.id}
      aria-describedby={field?.describedBy}
      aria-invalid={field?.invalid || undefined}
      {...props}
      className={cn(CONTROL, "h-9 pointer-coarse:h-10", className)}
    />
  );
}

export function Select({ className, children, ...props }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  const field = useField();
  return (
    <select
      id={field?.id}
      aria-describedby={field?.describedBy}
      aria-invalid={field?.invalid || undefined}
      {...props}
      className={cn(CONTROL, "h-9 pointer-coarse:h-10", className)}
    >
      {children}
    </select>
  );
}

export function Textarea({ className, ...props }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const field = useField();
  return (
    <textarea
      id={field?.id}
      aria-describedby={field?.describedBy}
      aria-invalid={field?.invalid || undefined}
      rows={4}
      {...props}
      className={cn(CONTROL, "min-h-24 py-2 leading-relaxed", className)}
    />
  );
}

/**
 * A checkbox with its label beside it and its help beneath. The box is
 * 20px on a 40px row, so the finger has the row and the eye has the box.
 */
export function Checkbox({
  label,
  help,
  checked,
  onCheckedChange,
  disabled,
  className,
}: {
  label: React.ReactNode;
  help?: React.ReactNode;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  disabled?: boolean;
  className?: string;
}) {
  const id = useId();
  const helpId = `${id}-help`;
  return (
    <div className={cn("flex min-h-10 items-start gap-2.5 py-1", className)}>
      <RadixCheckbox.Root
        id={id}
        checked={checked}
        disabled={disabled}
        onCheckedChange={(value) => onCheckedChange(value === true)}
        aria-describedby={help ? helpId : undefined}
        className={cn(
          "mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-control border border-border-control bg-sunken",
          "transition-colors duration-150 data-[state=checked]:border-primary data-[state=checked]:bg-primary",
          "disabled:cursor-not-allowed disabled:opacity-50"
        )}
      >
        <RadixCheckbox.Indicator>
          <Check className="h-3.5 w-3.5 text-on-primary" strokeWidth={2.5} aria-hidden="true" />
        </RadixCheckbox.Indicator>
      </RadixCheckbox.Root>
      <div className="min-w-0">
        <label htmlFor={id} className="block text-body text-text">
          {label}
        </label>
        {help && (
          <p id={helpId} className="text-small text-text-subtle">
            {help}
          </p>
        )}
      </div>
    </div>
  );
}
