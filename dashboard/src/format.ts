// Small helpers that turn raw values into the text shown on screen: money as
// $1,250.00, dates as Jun 24, 2026, and snake_case words as readable labels.
// Keeping them in one place means every page formats things the same way.

import type { DecisionKind, Status, TodoStatus } from "./api";

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

const day = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

const clock = new Intl.DateTimeFormat("en-US", {
  hour: "numeric",
  minute: "2-digit",
  second: "2-digit",
});

// $1250 -> "$1,250.00" (US dollars, as the brand guide asks).
export function money(amount: number): string {
  return dollars.format(amount);
}

// "2026-06-24" -> "Jun 24, 2026".
export function date(isoDate: string): string {
  return day.format(new Date(`${isoDate}T00:00:00Z`));
}

// A full timestamp -> the time of day, for the step list.
export function time(isoTime: string): string {
  return clock.format(new Date(isoTime));
}

// "trip_delay" -> "Trip delay".
export function label(code: string): string {
  const words = code.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

// The words shown for each claim state. The keys are the codes the backend uses.
export const statusLabels: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  waiting_for_sign_off: "Waiting for sign-off",
  decided: "Decided",
  left_for_handler: "Left for handler",
};

export const todoLabels: Record<TodoStatus, string> = {
  todo: "To do",
  in_progress: "In progress",
  done: "Done",
  left_for_handler: "Left for handler",
};

export const decisionLabels: Record<DecisionKind, string> = {
  approve: "Approved",
  decline: "Declined",
  refer: "Referred",
};

const addOnNames: Record<string, string> = {
  adventure_sports: "Adventure Sports",
  pre_existing_waiver: "Pre-Existing Condition Waiver",
  electronics_plus: "Electronics Plus",
};

export function addOnName(code: string): string {
  return addOnNames[code] ?? label(code);
}
