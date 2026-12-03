import type { Page } from "./types";

export interface Lead {
  id: string;
  contact_name: string;
  company_name: string | null;
  email: string | null;
  phone: string | null;
  tax_number: string | null;
  source: string;
  status: string;
  unqualified_reason: string | null;
  duplicate_override_reason: string | null;
  owner_id: string | null;
  team_id: string | null;
  converted_customer_id: string | null;
  converted_at: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
  allowed_actions?: string[];
}

export interface LeadHistory {
  kind: "status" | "assignment";
  at: string;
  by: string | null;
  from_value: string | null;
  to_value: string | null;
  reason: string | null;
}

export interface DuplicateMatch {
  match_field: string;
  entity_type: string;
  id?: string;
  display_name?: string;
}

export interface Contact {
  id: string;
  full_name: string;
  title: string | null;
  email: string | null;
  phone: string | null;
  is_primary: boolean;
}

export interface Customer {
  id: string;
  type: "individual" | "corporate";
  display_name: string;
  first_name: string | null;
  last_name: string | null;
  company_name: string | null;
  tax_office: string | null;
  tax_number: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  city: string | null;
  owner_id: string;
  team_id: string | null;
  source_lead_id: string | null;
  created_at: string;
  updated_at: string;
  primary_contact?: Contact | null;
  allowed_actions?: string[];
}

export interface Category {
  id: string;
  name: string;
  description: string | null;
  is_active: boolean;
}

export interface Product {
  id: string;
  category_id: string;
  sku: string;
  name: string;
  description: string | null;
  type: "physical" | "service";
  unit_price: string;
  vat_rate: string;
  stock: number | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface StockMovement {
  id: number;
  movement_type: string;
  quantity_delta: number;
  stock_after: number;
  sale_id: string | null;
  reason: string | null;
  created_by: string | null;
  created_at: string;
}

export interface Interaction {
  id: string;
  type: string;
  occurred_at: string;
  subject: string;
  summary: string;
  created_by: string;
  created_at: string;
}

export interface Note {
  id: string;
  body: string;
  created_by: string;
  created_at: string;
}

export interface UserSummary {
  id: string;
  full_name: string;
  email: string;
  role: string;
  team_id: string | null;
  is_active: boolean;
}

export type { Page };

export interface QuoteLine {
  line_no: number;
  product_id: string;
  sku: string;
  product_name: string;
  product_type: string;
  category_name: string;
  quantity: number;
  unit_price: string;
  vat_rate: string;
  discount_rate: string;
  line_subtotal: string;
  line_discount: string;
  line_net: string;
  line_vat: string;
  line_total: string;
}

export interface QuoteVersion {
  version_no: number;
  status: string;
  valid_until: string;
  currency: string;
  header_discount_rate: string;
  subtotal: string;
  discount_total: string;
  net_total: string;
  vat_total: string;
  grand_total: string;
  effective_discount_rate: string;
  notes: string | null;
  approval_required: boolean | null;
  discount_threshold: string | null;
  decided_by: string | null;
  decided_at: string | null;
  decision_reason: string | null;
  created_by: string;
  created_at: string;
  lines?: QuoteLine[];
}

export interface Quote {
  id: string;
  quote_number: string;
  customer_id: string;
  owner_id: string;
  team_id: string | null;
  status: string;
  current_version_no: number;
  created_at: string;
  updated_at: string;
  current_version?: QuoteVersion;
  pdf_url?: string;
  allowed_actions?: string[];
}

export interface SaleLine {
  line_no: number;
  product_id: string;
  sku: string;
  product_name: string;
  product_type: string;
  quantity: number;
  unit_price: string;
  vat_rate: string;
  discount_rate: string;
  line_net: string;
  line_vat: string;
  line_total: string;
}

export interface Sale {
  id: string;
  sale_number: string;
  quote_id: string;
  customer_id: string;
  owner_id: string;
  team_id: string | null;
  status: "completed" | "cancelled";
  currency: string;
  subtotal: string;
  discount_total: string;
  net_total: string;
  vat_total: string;
  grand_total: string;
  effective_discount_rate: string;
  sold_at: string;
  cancelled_at: string | null;
  cancel_reason: string | null;
  lines?: SaleLine[];
  pdf_url?: string;
  allowed_actions?: string[];
}

export interface Task {
  id: string;
  title: string;
  description: string | null;
  type: string;
  priority: "low" | "medium" | "high";
  status: "open" | "done" | "cancelled";
  due_at: string;
  assignee_id: string;
  team_id: string | null;
  lead_id: string | null;
  customer_id: string | null;
  source: string;
  overdue_notified_at: string | null;
  completed_at: string | null;
  cancelled_at: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
  overdue: boolean;
}
