// How the dashboard talks to the backend.
//
// The interfaces and types at the top describe the JSON the backend sends. They
// match the models in backend/models.py. If you change one, change the other.
//
// The `api` object at the bottom has one function per thing the dashboard asks
// for. Pages call those functions and never use fetch() directly.

export type Status =
  | "waiting"
  | "in_progress"
  | "waiting_for_sign_off"
  | "decided"
  | "left_for_handler";
export type TodoStatus = "todo" | "in_progress" | "done" | "left_for_handler";
export type DecisionKind = "approve" | "decline" | "refer";
export type StepKind = "tool_call" | "tool_result" | "message" | "failure";

export interface ClaimSummary {
  claim_id: string;
  customer_name: string;
  claim_type: string;
  summary: string;
  amount_claimed: number;
  submitted_on: string;
  status: Status;
  decision: DecisionKind | null;
  payout: number | null;
}

export interface Item {
  description: string;
  category: string;
  amount: number;
}

export interface ClaimDocument {
  name: string;
  type: string;
  content: string;
}

export interface Decision {
  decision: DecisionKind;
  payout: number;
  section: string;
  reason: string;
  decided_at: string;
}

export interface Payment {
  amount: number;
  paid_at: string;
  signed_off_by: string | null;
}

export interface SectionRead {
  document: string;
  number: number;
  title: string;
}

export interface Claim {
  claim_id: string;
  policy_id: string;
  customer_id: string;
  customer_name: string;
  claim_type: string;
  submitted_on: string;
  incident_date: string;
  incident_location: string;
  summary: string;
  story: string;
  items: Item[];
  amount_claimed: number;
  documents: ClaimDocument[];
  status: Status;
  thread_id: string | null;
  attempts: number;
  decision: Decision | null;
  payment: Payment | null;
  sections_read: SectionRead[];
}

export interface TodoItem {
  claim_id: string;
  text: string;
  status: TodoStatus;
}

export interface Run {
  run_id: number;
  cap: number;
  waiting_at_start: number;
  started_at: string;
  finished_at: string | null;
  summary: string | null;
  todos: TodoItem[];
}

export interface Policy {
  policy_id: string;
  customer_id: string;
  plan: string;
  add_ons: string[];
  purchased_on: string;
  sold_through: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
  status: string;
}

export interface PreviousClaim {
  claim_id: string;
  filed_on: string;
  incident_date: string;
  claim_type: string;
  summary: string;
  outcome: string;
  amount_paid: number;
}

export interface Instructions {
  queue: string;
  claim: string;
}

export interface Handler {
  handler_id: string;
  name: string;
  role: string;
  can_approve_over_limit: boolean;
}

export interface Step {
  step_id: number;
  thread_id: string;
  kind: StepKind;
  content: string;
  created_at: string;
}

// An error that remembers the HTTP status (404, 409 ...). Pages use it to tell
// "claim not found" apart from "the server is down".
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

// Send one request and return the JSON. If the backend answers with an error,
// throw an ApiError carrying the backend's explanation (the `detail` text).
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok) {
    const body = (await response.json()) as { detail?: unknown };
    const detail =
      typeof body.detail === "string" ? body.detail : "The request failed";
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

// The same as request, for a POST that sends a JSON body.
function post<T>(path: string, body: object): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

const claimPath = (claimId: string) =>
  `/api/claims/${encodeURIComponent(claimId)}`;

// One function per backend operation the dashboard uses. The agent has more
// operations than this, but the dashboard only reads, and signs off.
export const api = {
  listClaims: () => request<ClaimSummary[]>("/api/claims"),
  getClaim: (claimId: string) => request<Claim>(claimPath(claimId)),
  listSteps: (claimId: string) =>
    request<Step[]>(`${claimPath(claimId)}/steps`),
  getPolicy: (policyId: string) =>
    request<Policy>(`/api/policies/${encodeURIComponent(policyId)}`),
  getClaimHistory: (customerId: string) =>
    request<PreviousClaim[]>(
      `/api/customers/${encodeURIComponent(customerId)}/claims`,
    ),
  // There may be no run yet, which the backend reports as 404. For the to-do
  // list that is not an error, it just means "nothing to show", so we return null.
  getCurrentRun: async () => {
    try {
      return await request<Run>("/api/runs/current");
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }
  },
  getInstructions: () => request<Instructions>("/api/instructions"),
  listHandlers: () => request<Handler[]>("/api/handlers"),
  signOff: (claimId: string, handlerId: string) =>
    post<Claim>(`${claimPath(claimId)}/sign-off`, { handler_id: handlerId }),
};
