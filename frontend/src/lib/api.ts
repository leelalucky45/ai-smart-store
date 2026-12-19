import type {
  AdminOrder,
  AdminOrderPage,
  AdminPayment,
  AdminRefund,
  AdminReturnDetail,
  AdminReturnPage,
  Category,
  ChatMessage,
  ChatReply,
  Product,
  CheckoutConfig,
  DeliveryDetails,
  OrderEligibility,
  Evidence,
  ItemEligibility,
  Order,
  OrderStatus,
  ReturnChoice,
  ReturnDetail,
  ReturnStatus,
  ReturnSummary,
  OrderSummary,
  PaymentMethod,
  ProductInput,
  ReturnPolicyOverview,
  Quote,
  QuoteProblem,
  SavedAddress,
  User,
  WorkflowActionName,
  WorkflowView,
} from "./types";
import { chatSessionId } from "./chatSession";

// In the browser, calls go to this app's /api path, which Next.js forwards to FastAPI
// (see next.config.ts). On the server there is no "this app", so call FastAPI directly.
const baseUrl =
  typeof window === "undefined"
    ? (process.env.BACKEND_URL ?? "http://127.0.0.1:8000")
    : "";

/** What the backend sends with some refusals, e.g. {code: "price_changed", ...}. */
export type ErrorInfo = { code?: string; message?: string; problems?: QuoteProblem[] };

export class ApiError extends Error {
  /** detail is the backend's own explanation, when it sent one as text. */
  constructor(
    public status: number,
    public detail = "",
    public info: ErrorInfo = {},
  ) {
    super(`Request failed with status ${status}`);
  }
}

async function readError(response: Response) {
  try {
    const body: unknown = await response.json();
    const detail = (body as { detail?: unknown })?.detail;
    if (typeof detail === "string") return new ApiError(response.status, detail);
    if (detail && typeof detail === "object" && !Array.isArray(detail)) {
      const info = detail as ErrorInfo;
      return new ApiError(response.status, info.message ?? "", info);
    }
  } catch {
    // Not JSON: the status alone will do.
  }
  return new ApiError(response.status);
}

// Every backend call goes through this helper so errors are handled in one place.
async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${baseUrl}/api${path}`, options);
  if (!response.ok) throw await readError(response);
  // 204 means success with nothing to return, for example after a delete.
  return response.status === 204 ? (undefined as T) : response.json();
}

export function getCategories() {
  return request<Category[]>("/categories");
}

export function getProducts(filters: { search?: string; category?: string } = {}) {
  const query = new URLSearchParams();
  if (filters.search) query.set("search", filters.search);
  if (filters.category) query.set("category_id", filters.category);
  // Searching also finds products that are similar in meaning, not just in wording.
  const path = filters.search ? "/products/search" : "/products";
  return request<Product[]>(`${path}?${query}`);
}

export function getRecommendations(productId: string) {
  return request<Product[]>(`/products/${productId}/recommendations`);
}

/** Returns null when the product doesn't exist. */
export async function getProduct(id: string) {
  try {
    return await request<Product>(`/products/${encodeURIComponent(id)}`);
  } catch (error) {
    // 404 = no such product, 422 = the id isn't a valid UUID.
    if (error instanceof ApiError && [404, 422].includes(error.status)) return null;
    throw error;
  }
}

/** Sends the conversation so far, ending with the customer's new question. */
export function sendChat(messages: ChatMessage[]) {
  return request<ChatReply>("/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages, session_id: chatSessionId() }),
  });
}

/** The chatbot's return in progress, so the chat can continue after a refresh. */
export function getReturnWorkflow() {
  return request<WorkflowView>("/assistant/return", { cache: "no-store" });
}

/** One step (a button press) in the chatbot's return workflow. */
export function sendReturnStep(action: WorkflowActionName, value = "") {
  return request<WorkflowView>("/assistant/return", sendJson("POST", { action, value, session_id: chatSessionId() }));
}

// Accounts. The session is kept in httpOnly cookies that the browser sends with
// every /api call, so these functions never see or store a token.

function sendJson(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export function login(email: string, password: string) {
  return request<User>("/auth/login", sendJson("POST", { email, password }));
}

export function register(details: {
  full_name: string;
  email: string;
  password: string;
  phone: string | null;
}) {
  return request<User>("/auth/register", sendJson("POST", details));
}

export function logout() {
  return request<void>("/auth/logout", { method: "POST" });
}

/** The signed-in user, or null when nobody is signed in. */
export async function getMe() {
  try {
    return await request<User | null>("/auth/session", { cache: "no-store" });
  } catch (error) {
    // 403: an account this server refuses, such as a disabled demo admin.
    if (error instanceof ApiError && error.status === 403) return null;
    throw error;
  }
}

export function updateProfile(details: { full_name: string; phone: string | null }) {
  return request<User>("/auth/me", sendJson("PATCH", details));
}

// Admin calls. The backend checks every one of them. An empty key means the
// admin signed in with their account, so the session cookie is enough.

function adminHeaders(key: string): Record<string, string> {
  return key ? { "X-Admin-Key": key } : {};
}

export function checkAdminKey(key: string) {
  return request<void>("/admin/check", { headers: adminHeaders(key) });
}

/** Updates the product with this id, or creates a new one when there is no id. */
export function saveProduct(key: string, product: ProductInput, id?: string) {
  return request<Product>(id ? `/products/${id}` : "/products", {
    method: id ? "PUT" : "POST",
    headers: { "Content-Type": "application/json", ...adminHeaders(key) },
    body: JSON.stringify(product),
  });
}

export function deleteProduct(key: string, id: string) {
  return request<void>(`/products/${id}`, {
    method: "DELETE",
    headers: adminHeaders(key),
  });
}

// Checkout and orders.

export function getCheckoutConfig() {
  return request<CheckoutConfig>("/checkout/config");
}

export type CartLine = { product_id: string; quantity: number };

/** Prices the cart with current database prices. Changes nothing. */
export function getQuote(items: CartLine[]) {
  return request<Quote>("/checkout/quote", sendJson("POST", { items }));
}

export function getSavedAddress() {
  return request<SavedAddress | null>("/checkout/address", { cache: "no-store" });
}

export type PlaceOrderResult =
  | { kind: "placed"; order: Order }
  | { kind: "payment_failed"; detail: string };

export async function placeOrder(details: {
  idempotency_key: string;
  items: CartLine[];
  delivery: DeliveryDetails;
  payment: { method: PaymentMethod; simulate: "success" | "failure" };
  expected_total: number;
  save_address: boolean;
}): Promise<PlaceOrderResult> {
  try {
    // Send the total as text with two decimals, the way the backend compares it.
    const body = { ...details, expected_total: details.expected_total.toFixed(2) };
    return { kind: "placed", order: await request<Order>("/orders", sendJson("POST", body)) };
  } catch (error) {
    // 402: the simulated payment failed. Nothing was ordered.
    if (error instanceof ApiError && error.status === 402) {
      return { kind: "payment_failed", detail: error.detail };
    }
    throw error;
  }
}

/** Returns null when there is no such order for this customer. */
export async function getOrder(id: string) {
  try {
    return await request<Order>(`/orders/${encodeURIComponent(id)}`, { cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) return null;
    throw error;
  }
}

/** The signed-in customer's orders, newest first. */
export function getMyOrders() {
  return request<OrderSummary[]>("/orders", { cache: "no-store" });
}

/** Whether each item of one of your orders can be returned, and until when. */
export function getReturnEligibility(orderId: string) {
  return request<OrderEligibility>(`/orders/${encodeURIComponent(orderId)}/return-eligibility`, {
    cache: "no-store",
  });
}

/** The store's return rules: reasons, photo rules and each category's window. */
export function getReturnPolicy() {
  return request<ReturnPolicyOverview>("/returns/policy", { cache: "no-store" });
}

// Return requests.

/** Checks a return before submitting. Nothing is saved. */
export function checkReturn(choice: ReturnChoice & { evidence_count: number }) {
  return request<ItemEligibility>("/returns/check", sendJson("POST", choice));
}

export function submitReturn(details: ReturnChoice & { idempotency_key: string; evidence_ids: string[] }) {
  return request<ReturnDetail>("/returns", sendJson("POST", details));
}

export function getMyReturns() {
  return request<ReturnSummary[]>("/returns", { cache: "no-store" });
}

/** Returns null when there is no such return request for this customer. */
export async function getMyReturn(id: string) {
  try {
    return await request<ReturnDetail>(`/returns/${encodeURIComponent(id)}`, { cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) return null;
    throw error;
  }
}

/** Answer the store's request for more information about a return. */
export function respondToReturn(id: string, details: { comments: string; evidence_ids: string[] }) {
  return request<ReturnDetail>(`/returns/${encodeURIComponent(id)}/respond`, sendJson("POST", details));
}

/** Photos uploaded for this item that haven't been submitted yet. */
export function getDraftEvidence(orderItemId: string) {
  return request<Evidence[]>(`/returns/evidence?order_item_id=${encodeURIComponent(orderItemId)}`, {
    cache: "no-store",
  });
}

export function deleteEvidence(id: string) {
  return request<void>(`/returns/evidence/${encodeURIComponent(id)}`, { method: "DELETE" });
}

/**
 * Uploads one photo as the raw request body. Uses XMLHttpRequest because fetch
 * can't report upload progress. onProgress gets a number from 0 to 1.
 */
export function uploadEvidence(orderItemId: string, file: File, onProgress: (done: number) => void) {
  return new Promise<Evidence>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/returns/evidence?order_item_id=${encodeURIComponent(orderItemId)}`);
    xhr.setRequestHeader("Content-Type", file.type || "application/octet-stream");
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total);
    };
    xhr.onload = () => {
      // Reuse the fetch error handling by wrapping the answer in a Response.
      const response = new Response(xhr.status === 204 ? null : xhr.responseText, { status: xhr.status });
      if (xhr.status >= 200 && xhr.status < 300) resolve(response.json());
      else readError(response).then(reject, reject);
    };
    xhr.onerror = () => reject(new ApiError(0, "The upload was interrupted."));
    xhr.send(file);
  });
}

// Admin order management.

export function getAdminOrders(
  key: string,
  filters: { status?: OrderStatus | ""; search?: string; limit: number; offset: number },
) {
  const query = new URLSearchParams({ limit: String(filters.limit), offset: String(filters.offset) });
  if (filters.status) query.set("status", filters.status);
  if (filters.search) query.set("search", filters.search);
  return request<AdminOrderPage>(`/admin/orders?${query}`, {
    cache: "no-store",
    headers: adminHeaders(key),
  });
}

export function getAdminOrder(key: string, id: string) {
  return request<AdminOrder>(`/admin/orders/${encodeURIComponent(id)}`, {
    cache: "no-store",
    headers: adminHeaders(key),
  });
}

export function updateOrderStatus(key: string, id: string, status: OrderStatus, note: string) {
  return request<AdminOrder>(`/admin/orders/${encodeURIComponent(id)}/status`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...adminHeaders(key) },
    body: JSON.stringify({ status, note }),
  });
}

// Admin return management, payments and refunds.

export function getAdminReturns(
  key: string,
  filters: { status?: ReturnStatus | ""; search?: string; limit: number; offset: number },
) {
  const query = new URLSearchParams({ limit: String(filters.limit), offset: String(filters.offset) });
  if (filters.status) query.set("status", filters.status);
  if (filters.search) query.set("search", filters.search);
  return request<AdminReturnPage>(`/admin/returns?${query}`, { cache: "no-store", headers: adminHeaders(key) });
}

export function getAdminReturn(key: string, id: string) {
  return request<AdminReturnDetail>(`/admin/returns/${encodeURIComponent(id)}`, {
    cache: "no-store",
    headers: adminHeaders(key),
  });
}

export function updateReturnStatus(
  key: string,
  id: string,
  change: { status: ReturnStatus; note: string; rejection_reason?: string; pickup_date?: string },
) {
  return request<AdminReturnDetail>(`/admin/returns/${encodeURIComponent(id)}/status`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...adminHeaders(key) },
    body: JSON.stringify(change),
  });
}

export function getAdminPayments(key: string, filters: { status?: string; limit: number; offset: number }) {
  const query = new URLSearchParams({ limit: String(filters.limit), offset: String(filters.offset) });
  if (filters.status) query.set("status", filters.status);
  return request<{ payments: AdminPayment[]; total: number }>(`/admin/payments?${query}`, {
    cache: "no-store",
    headers: adminHeaders(key),
  });
}

export function getAdminRefunds(key: string, filters: { status?: string; limit: number; offset: number }) {
  const query = new URLSearchParams({ limit: String(filters.limit), offset: String(filters.offset) });
  if (filters.status) query.set("status", filters.status);
  return request<{ refunds: AdminRefund[]; total: number }>(`/admin/refunds?${query}`, {
    cache: "no-store",
    headers: adminHeaders(key),
  });
}
