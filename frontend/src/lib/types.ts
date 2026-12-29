export interface User {
  id: number;
  email: string;
  full_name: string;
  phone: string;
  role: string;
  is_staff: boolean;
}

export interface Business {
  id: number;
  name: string;
  description: string;
  address: string;
  phone: string;
  image: string | null;
  status: string;
}

export interface Category {
  id: number;
  name: string;
  is_active: boolean;
}

export interface Service {
  id: number;
  business: number;
  category: number | null;
  category_name: string | null;
  name: string;
  description: string;
  duration_minutes: number;
  price: string;
  is_active: boolean;
}

export interface WorkingHour {
  weekday: number;
  start_time: string;
  end_time: string;
}

export interface Slot {
  start_time: string;
  end_time: string;
  start_time_jalali: string;
  end_time_jalali: string;
}

export interface SlotResponse {
  service_id: number;
  date: string;
  date_jalali: string;
  slots: Slot[];
}

export interface Appointment {
  id: number;
  user: number;
  business: number;
  service: number;
  status: string;
  price: string;
  duration_minutes: number;
  start_time: string;
  end_time: string;
  start_time_jalali: string;
  end_time_jalali: string;
  date_jalali: string;
  payment_deadline: string;
  note: string;
  cancel_reason: string;
  created_at: string;
  updated_at: string;
}

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface AdminStats {
  users_count: number;
  businesses_by_status: Record<string, number>;
  appointments_by_status: Record<string, number>;
  appointments_today: number;
}
