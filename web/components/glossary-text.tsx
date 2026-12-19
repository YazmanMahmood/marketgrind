"use client";

import { useId } from "react";

import { Tooltip } from "@/components/ui/tooltip";
import { annotate, type GlossaryEntry } from "@/lib/glossary";

function Term({ text, entry }: { text: string; entry: GlossaryEntry }) {
  const id = useId();
  return (
    <>
      <Tooltip content={entry.meaning}>
        <button
          type="button"
          aria-describedby={id}
          className="cursor-help underline decoration-dotted decoration-text-subtle underline-offset-2"
        >
          {text}
        </button>
      </Tooltip>
      <span id={id} hidden>
        {entry.meaning}
      </span>
    </>
  );
}

/**
 * Text with its jargon explained: the first mention of each glossary term
 * (lib/glossary.ts) gets a dotted underline and a tooltip with its plain
 * meaning. The term is a button so the tooltip opens on focus and tap as
 * well as hover; the meaning is also its accessible description, from a hidden
 * element it points at.
 */
export function GlossaryText({ text }: { text: string | null | undefined }) {
  if (!text) return null;
  return (
    <>
      {annotate(text).map((piece, index) =>
        typeof piece === "string" ? (
          piece
        ) : (
          <Term key={index} text={piece.text} entry={piece.entry} />
        )
      )}
    </>
  );
}
