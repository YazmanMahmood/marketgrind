# Morning report, 19 December 2026

Branch `overnight-2026-12-18`, pushed. Nothing was pushed to main, merged,
force-pushed or rewritten. Every commit passed `pytest` and `npm run check`.

**Read this first.** Three bugs from the Stage 1 commit (`981ca0f`) are on
**main** today and fixed only on this branch, in `0700e44`:

- the Prices page answers every request with a 500;
- the analysis pipeline fails on any article carrying a price figure, so no
  new prices have been stored since that commit (locally the newest is
  15 December);
- the business profiler fails after writing a brief.

Merging this branch, or cherry-picking `0700e44`, fixes all three. A new test
now fails on any undefined name in the backend.

## 1. Done

### Stage 2, interface (approved before the night)

| Commit | What |
|---|---|
| c2da47c | Command palette (Ctrl K), keyboard shortcuts, `/api/v1/search` |
| 699d2a1 | Feed items open in place |
| 1025b72 | "New since your last visit" |
| f051e5e | Sparklines and trend arrows |
| 7c7273b | Optimistic actions with Undo |
| b086acc | Onboarding asks for the market first, with a feed preview |
| 3883cc7 | Landing page for every launched market, real screenshot |

Accessibility pass: Lighthouse accessibility 100 on Today, Feed and the
landing page; j/k/o and Ctrl K checked live; no overflow at 390 px.

### Stage 3, features

| Commit | What |
|---|---|
| 93b2c39, 3ca5cc8 | What to watch next, from official calendars only |
| e70292f | Price watches with an alert when a price crosses a line |
| cde699e | What-if calculator |
| 7fd0613 | A page for every watched company |
| fdb64db | Weekly brief: emailed, printable to PDF, shareable for 7 days |
| 1733f67 | Teams: owner and members, own accounts, audit log |
| 32b4bf3 | Telegram for urgent alerts, off without a bot token |
| 2a84919 | Saved searches; watch a searched term |
| aa792c6 | CSV export of feed, prices and estimates |
| 831019f | Offline page; browser notifications, off without keys |

WhatsApp: research only, as asked (docs/research-2026-12-18.md has
Meta's per-message prices by market).

### Extra features a to j

| | Commit | What |
|---|---|---|
| a | 9059df2 | Useful / Not relevant, mutes with Undo, rule weights from the reader's own answers |
| b | d627768 | Regulation tracker (UK statutory instruments) feeding What to watch next |
| c | 87c9d0c | Open tenders matched to the business, reminders 7 and 2 days before closing |
| d | 61c3d51 | Alerts say "your supplier", "your customer" or "a competitor you watch" |
| e | f356d0e | Team notes, tags, and sharing with a teammate |
| f | f296548 | Daily or weekly digest, sections, quiet hours, on the business's clock |
| g | 1f6e8b9 | "Updated 2 hours ago"; Why this source |
| h | 3671b6c | Add a competitor from its website; CSV import |
| i | 8b47ff6 | Glossary tooltips (SRO, MPC, OGRA review, policy rate and 12 more) |
| j | 207c9e3, edc9b22 | Price of an item across 17 cities, from PBS's weekly SPI |

### Stage 4, markets: dce85cd

Sources, dependency catalogue, calendars and registry links for the UK,
Australia, Ireland and the US; Bangladesh and Kenya defined. None launched.
Table in section 4.

### Stage 5, billing: research only, below.

**Paddle is the recommendation.** It accepts Pakistani sellers and pays
by wire or Payoneer monthly ($100 minimum). It charges 5% + 50¢, and it is
the merchant of record, handling sales tax and VAT in the UK, EU, Australia
and the US. It supports trials, seat quantities and per-country prices.

- **Polar** is the backup: Pakistan is on its payout list and it is also
  merchant of record, but payouts go through Stripe Connect with
  cross-border fees.
- **Lemon Squeezy** takes no new sign-ups and shuts down on 31 March 2027.
- **FastSpring** quotes prices only on request.
- **No merchant of record takes Pakistani or Gulf local wallets.** For
  rupee payments by JazzCash, Easypaisa or Raast, Safepay charges
  2.9% + Rs 30, but it is not a merchant of record, so tax would be ours.

Sources and the full comparison are in docs/research-2026-12-18.md.

## 2. Decisions made without you

- **Sources for new markets are off.** Switching them on in production
  would start paid analysis calls before you choose to launch.
- **FBR is not used** for the Pakistan regulation tracker: its Terms of
  Use require FBR's permission before linking to its content.
- **PBS city prices are used** although pbs.gov.pk publishes no terms page.
  They are official statistics, shown exactly with the release and file linked.
- **Excluded for terms or unreadable terms:** Business Standard
  (Bangladesh), Central Bank of Kenya, RBA, CSO's RSS and BBC Business.
- **Tenders reuse the existing `tenders` table**, which was empty and
  unused, instead of adding a second one.
- **Invitations, shares and alerts never send real messages.** Invitations
  are links the owner sends; local email goes to the console provider.
- **Quiet hours hold urgent emails** until they end; Telegram and browser
  notifications for other alerts are silenced in those hours.
- **Rule weights** turn a matching rule off for a reader after five or more
  answers that are mostly Not relevant. Settings shows it and can undo it.
- **A throttle test was re-timed** from the first request's start, which is
  what the throttle measures; it failed under load before.
- **Glossary definitions hold no figures**, so they cannot go stale.

## 3. Needs Yazman

**Merge.** Merge this branch, or at least `0700e44`, to fix main. The
migrations are all additive; run `alembic upgrade head` (head
`e1f2a3b4c5d7`).

**Secrets and accounts I did not create:**

- `TELEGRAM_BOT_TOKEN` and `TELEGRAM_BOT_USERNAME`, from @BotFather.
- A VAPID key pair and contact (`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`,
  `VAPID_CONTACT`), plus `pip install ".[push]"`, for browser notifications.
- Free API keys: Companies House, ABN Lookup (GUID), EIA, SAM.gov.
- A named contact address for SEC EDGAR's API.

**Legal checks:**

- Ask FBR's permission to link to SROs; this unlocks the Pakistan
  regulation tracker.
- Confirm PBS figures may be shown commercially.
- Bank of England news is limited to headline, link and our own summary.
- BBC business RSS needs permission and may cost.

**Market launches:** the UK and US are ready, and Australia and Ireland
are ready but thin. To launch one: set `launched=True` in
`app/countries.py`, switch its sources on, and run `sync-sources`.

**Billing:** choose a provider; the recommendation is Paddle.

**WhatsApp:** decide whether to pay for it; it also needs Meta business
verification.

**Reverted:** nothing.

## 4. Market readiness

| Market | Sources (off) | Calendar | Registry | Status |
|---|---|---|---|---|
| United Kingdom | 6 official + regulations + tenders | BoE MPC, ONS CPI | Companies House | Ready |
| Australia | ABS | ABS CPI | ABN Lookup | Ready, thin |
| Ireland | CSO | none | CRO (named) | Ready, thin |
| United States | Fed, BLS, EIA | FOMC, BLS CPI | SEC EDGAR | Ready |
| Bangladesh | none usable | none | RJSC (named) | Not ready |
| Kenya | none usable | none | BRS | Not ready |

Details in docs/markets-readiness.md.

## 5. Tests and screenshots

| Suite | Passed |
|---|---|
| pytest | 1,690 |
| vitest | 430 |

Screenshots, light and dark at 1440 and 390 px:

- Stage 2: https://claude.ai/artifact/1bgS1U83rQrEp2VY7rwzPY
- Stage 3: https://claude.ai/artifact/86GMDnMubyGjzJnAYPwZSZ
- Extra features: https://claude.ai/artifact/Sr7dNHPbvtnq9S39ixasgM

Local demo account used for them: overnight-demo@marketgrind.test.
