export type Role = "admin" | "manager" | "sales_rep";

export interface Me {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  team_id: string | null;
  is_active: boolean;
  last_login_at: string | null;
  permissions: string[];
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: Me;
}

export interface Page<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
}
