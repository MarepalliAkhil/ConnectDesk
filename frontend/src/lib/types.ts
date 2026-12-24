import type { Role } from './product';

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  role_label: string;
  org: { id: string; name: string; is_demo: boolean };
  org_count: number;
  is_platform_admin: boolean;
  dashboard: string;
}

export interface QuietHours {
  quiet_enabled: boolean;
  quiet_start: string;
  quiet_end: string;
  digest_time: string;
  time_zone: string;
}

export interface Profile extends User {
  job_title: string;
  phone: string;
  notification_categories: { key: string; label: string; on: boolean }[];
  quiet_hours: QuietHours;
}

export interface OrgSummary {
  id: string;
  name: string;
  role: Role;
  role_label: string;
  is_demo: boolean;
  current: boolean;
}

export interface Member {
  id: string;
  user_id: string;
  full_name: string;
  email: string;
  role: Role;
  role_label: string;
  is_active: boolean;
  joined_at: string;
  can_edit: boolean;
}

export interface Invite {
  id: string;
  email: string;
  role: Role;
  role_label: string;
  invited_by: string | null;
  expires_at: string;
  expired: boolean;
}

export interface StoredFile {
  id: string;
  name: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
}

export interface Note {
  id: string;
  title: string;
  body: string;
  pinned: boolean;
  author: string | null;
  attachment: StoredFile | null;
  created_at: string;
  updated_at: string;
  can_edit: boolean;
}

export interface NotificationItem {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string;
  read: boolean;
  created_at: string;
}

export interface AuditEntry {
  id: string;
  action: string;
  actor: string | null;
  target_type: string;
  target_id: string;
  created_at: string;
}

export interface EmailLogEntry {
  id: string;
  to_email: string;
  kind: string;
  subject: string;
  body: string;
  created_at: string;
  sent_at: string | null;
  status: string;
  status_label: string;
  attempts: number;
  last_error: string;
  hold_reason: string;
}

export interface Tile {
  key: string;
  label: string;
  value: number | string;
  link?: string;
}

export interface ChartData {
  key: string;
  title: string;
  x_label: string;
  y_label: string;
  points: { x: string; y: number }[];
}
