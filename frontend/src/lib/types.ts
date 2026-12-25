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

// ---------------------------------------------------------------- ConnectDesk
export interface Ref {
  id: string;
  name: string;
}

export interface Contact {
  id: string;
  name: string;
  email: string;
  phone: string;
  company: Ref | null;
  tags: string[];
  /** The number shows only its last four digits (sales reps). */
  phone_masked?: boolean;
  language: string;
  notes: string;
  owner: Ref | null;
  created_at: string;
}

export interface TimelineEntry {
  kind: 'conversation' | 'ticket' | 'call' | 'note';
  id: string;
  title: string;
  text: string;
  at: string;
  link: string;
}

export interface ContactDetail extends Contact {
  timeline: TimelineEntry[];
  duplicates: Contact[];
}

export interface Company {
  id: string;
  name: string;
  domain: string;
  plan: string;
  size: number | null;
  contacts: number;
}

export type Channel = 'email' | 'chat' | 'phone' | 'form';
export type Priority = 'low' | 'normal' | 'high' | 'urgent';
export type TargetState = 'ok' | 'soon' | 'breached' | 'met';

/** Business seconds: `left` is negative once the target is missed. */
export interface Target {
  state: TargetState;
  left: number;
  target: number;
  due_at: string | null;
}

export interface Sla {
  state: TargetState | 'paused';
  paused: boolean;
  running: boolean;
  next: 'first_response' | 'resolution';
  first_response: Target | null;
  resolution: Target;
}

export interface Conversation {
  category?: string;
  id: string;
  channel: Channel;
  subject: string;
  status: 'open' | 'pending' | 'closed';
  priority: Priority;
  team: Ref;
  assignee: Ref | null;
  contact: Ref;
  tags: string[];
  unread: boolean;
  preview: string;
  merged_into: string | null;
  last_message_at: string;
  ticket: { id: string; number: string; status: string; sla: Sla | null } | null;
}

export interface Message {
  id: string;
  kind: 'incoming' | 'outgoing' | 'note';
  author: string | null;
  body: string;
  created_at: string;
}

export interface CallLog {
  id: string;
  direction: 'incoming' | 'outgoing';
  number: string;
  duration_seconds: number;
  outcome: string;
  outcome_label: string;
  notes: string;
  agent: string | null;
  started_at: string;
}

export interface ConversationDetail extends Omit<Conversation, 'contact'> {
  contact: Contact;
  messages: Message[];
  calls: CallLog[];
}

export interface Ticket {
  id: string;
  number: string;
  subject: string;
  status: string;
  status_label: string;
  priority: Priority;
  type: string;
  team: Ref;
  assignee: Ref | null;
  contact: Ref;
  channel: Channel;
  merged_into: { id: string; number: string } | null;
  created_at: string;
  sla: Sla;
}

export interface TicketDetail extends Ticket {
  conversation: ConversationDetail;
  survey: { rating: number; comment: string } | null;
  other_tickets: { id: string; number: string; subject: string; status_label: string }[];
}

export interface Team {
  id: string;
  name: string;
  auto_assign: boolean;
  members: (Ref & { away: boolean })[];
}

export interface Teams {
  results: Team[];
  mine: string[];
  people: (Ref & { any_team: boolean })[];
}

export interface Canned {
  id: string;
  title: string;
  body: string;
}

export interface DeskSettings {
  public_key: string;
  time_zone: string;
  hours: Record<string, [string, string]>;
  holidays: { date: string; name: string }[];
  greeting: string;
  default_team: string | null;
  targets: Record<Priority, { first_response_minutes: number; resolution_minutes: number }>;
}

export interface HomeItem {
  id: string;
  title: string;
  text: string;
  link: string;
  priority?: Priority;
  sla?: Sla;
  at?: string;
}

export interface Home {
  tiles: Tile[];
  charts: ChartData[];
  lists: { key: string; title: string; empty: string; items: HomeItem[] }[];
  no_team: boolean;
}
