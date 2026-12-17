import type {
  Category,
  ChatMessage,
  ChatReply,
  Product,
  ProductInput,
  User,
} from "./types";

// In the browser, calls go to this app's /api path, which Next.js forwards to FastAPI
// (see next.config.ts). On the server there is no "this app", so call FastAPI directly.
const baseUrl =
  typeof window === "undefined"
    ? (process.env.BACKEND_URL ?? "http://127.0.0.1:8000")
    : "";

export class ApiError extends Error {
  /** detail is the backend's own explanation, when it sent one as text. */
  constructor(
    public status: number,
    public detail = "",
  ) {
    super(`Request failed with status ${status}`);
  }
}

async function errorDetail(response: Response) {
  try {
    const body: unknown = await response.json();
    const detail = (body as { detail?: unknown })?.detail;
    return typeof detail === "string" ? detail : "";
  } catch {
    return "";
  }
}

// Every backend call goes through this helper so errors are handled in one place.
async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${baseUrl}/api${path}`, options);
  if (!response.ok) throw new ApiError(response.status, await errorDetail(response));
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
    body: JSON.stringify({ messages }),
  });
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
