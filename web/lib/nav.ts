import {
  Banknote,
  Bell,
  CalendarDays,
  Globe2,
  MessageSquare,
  MoreHorizontal,
  Rss,
  Settings2,
  Swords,
  UserCircle,
  type LucideIcon,
} from "lucide-react";

/**
 * The navigation: six places, and tabs inside four of them.
 *
 * Six items is the whole sidebar. A reader opens MarketGrind to find out
 * what changed, what it costs them and what to do; everything else is a
 * tab inside one of those destinations or an entry in the account menu.
 * A sidebar that lists eighteen pages asks the reader to know the product
 * before using it, which is the thing we are not.
 *
 * `READY_ROUTES` is every route this file names, and `test/nav.test.tsx`
 * holds each one to a page on disk.
 */
export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  ready: boolean;
  /** A count shown beside the label. Only the feed carries one. */
  badge?: "unread";
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const NAV: NavGroup[] = [
  {
    label: "Main",
    items: [
      { href: "/overview", label: "Today", icon: CalendarDays, ready: true },
      { href: "/feed", label: "Feed", icon: Rss, ready: true, badge: "unread" },
      { href: "/competitors", label: "Competitors", icon: Swords, ready: true },
      { href: "/costs", label: "Costs & prices", icon: Banknote, ready: true },
      { href: "/market", label: "Market", icon: Globe2, ready: true },
      { href: "/ask", label: "Ask", icon: MessageSquare, ready: true },
    ],
  },
];

export interface SectionTab {
  href: string;
  label: string;
}

export interface Section {
  /** The route prefix every tab lives under. */
  root: string;
  label: string;
  tabs: SectionTab[];
}

/** The tabbed sections. The first tab is the section's own root. */
export const SECTIONS: Section[] = [
  {
    root: "/competitors",
    label: "Competitors",
    tabs: [
      { href: "/competitors", label: "Overview" },
      { href: "/competitors/companies", label: "Companies" },
      { href: "/competitors/analysis", label: "Analysis" },
    ],
  },
  {
    root: "/costs",
    label: "Costs & prices",
    tabs: [
      { href: "/costs", label: "What it costs you" },
      { href: "/costs/prices", label: "Prices" },
      { href: "/costs/buying", label: "What you buy" },
    ],
  },
  {
    root: "/market",
    label: "Market",
    tabs: [
      { href: "/market", label: "Markets" },
      { href: "/market/analysis", label: "Analysis" },
      { href: "/market/opportunities", label: "Opportunities" },
      { href: "/market/calendar", label: "What to watch next" },
      { href: "/market/regulations", label: "Regulations" },
      { href: "/market/brief", label: "Weekly brief" },
      { href: "/market/reports", label: "Reports" },
    ],
  },
  {
    root: "/settings",
    label: "Settings",
    tabs: [
      { href: "/settings", label: "Business profile" },
      { href: "/settings/alerts", label: "Alerts & email" },
      { href: "/settings/sources", label: "Sources" },
      { href: "/settings/account", label: "Account and devices" },
    ],
  },
];

/** The section a path belongs to, if any. `/feed/12` belongs to none. */
export function sectionFor(pathname: string): Section | null {
  return (
    SECTIONS.find(
      (section) => pathname === section.root || pathname.startsWith(`${section.root}/`)
    ) ?? null
  );
}

/** The tab a path is on: exact match first, then the longest prefix. */
export function tabFor(pathname: string): SectionTab | null {
  const section = sectionFor(pathname);
  if (!section) return null;
  const exact = section.tabs.find((tab) => tab.href === pathname);
  if (exact) return exact;
  return (
    [...section.tabs]
      .filter((tab) => pathname.startsWith(`${tab.href}/`))
      .sort((a, b) => b.href.length - a.href.length)[0] ?? section.tabs[0]
  );
}

/** The entries in the account menu, under the company name. */
export const ACCOUNT_MENU: Array<SectionTab & { icon: LucideIcon }> = [
  { href: "/settings", label: "Business profile", icon: UserCircle },
  { href: "/settings/alerts", label: "Alerts & email", icon: Bell },
  { href: "/settings/sources", label: "Sources", icon: Settings2 },
];

/** The phone's bottom bar: four destinations and a sheet for the rest. */
export const MOBILE_TABS: NavItem[] = NAV[0].items.slice(0, 4);
export const MOBILE_MORE_ICON: LucideIcon = MoreHorizontal;
/** What the More sheet lists: the two remaining destinations and settings. */
export const MOBILE_MORE_ITEMS: SectionTab[] = [
  { href: "/market", label: "Market" },
  { href: "/ask", label: "Ask" },
  { href: "/settings", label: "Settings" },
];

export const READY_ROUTES: string[] = Array.from(
  new Set([
    ...NAV.flatMap((group) => group.items.filter((item) => item.ready).map((item) => item.href)),
    ...SECTIONS.flatMap((section) => section.tabs.map((tab) => tab.href)),
    ...ACCOUNT_MENU.map((item) => item.href),
    ...MOBILE_MORE_ITEMS.map((item) => item.href),
  ])
);
