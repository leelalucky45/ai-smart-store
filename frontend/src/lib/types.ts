export type Category = {
  id: string;
  name: string;
};

/** returnable: any reason. defects_only: damaged, defective or wrong items only. */
export type ReturnEligibility = "returnable" | "defects_only" | "non_returnable";
export type Resolution = "refund" | "replacement";

export type Product = {
  id: string;
  name: string;
  description: string;
  price: number;
  category_id: string;
  category_name: string;
  image_url: string | null;
  stock: number;
  return_eligibility: ReturnEligibility;
  return_window_days: number; // Counted from the delivery date.
  return_policy: string;
  allowed_resolutions: Resolution[];
  created_at: string;
};

export type ChatMessage = {
  role: "user" | "assistant";
  content: string;
};

export type ChatReply = {
  reply: string;
  products: Product[];
};

/** The fields an admin can edit. */
export type ProductInput = Omit<Product, "id" | "category_name" | "created_at">;

/** The signed-in customer or admin. The role is decided by the backend. */
export type User = {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  role: "customer" | "admin";
};
