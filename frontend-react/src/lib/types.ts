export type RoleType = 'owner' | 'super_admin' | 'teacher' | 'student';
export type PortalType = 'landing' | 'owner' | 'admin' | 'student' | 'student_dashboard' | 'exam';
export type PreviewModeType = 'read_only' | 'authorized_action';

export type ModuleKey =
  | 'live_monitoring'
  | 'verification_queue'
  | 'department_roster'
  | 'coding_module'
  | 'screen_share_capture'
  | 'audit_reports';

export type AdminCapabilityKey =
  | 'exams.manage'
  | 'students.assign'
  | 'verification.review'
  | 'proctoring.remote_actions'
  | 'proctoring.override_verdict'
  | 'reports.export'
  | 'settings.manage';

export type StudentCapabilityKey =
  | 'portal.dashboard'
  | 'portal.reports'
  | 'portal.profile_edit'
  | 'portal.unassigned_entry';

export interface TenantPolicy {
  modules: Record<ModuleKey, boolean>;
  permissions: {
    admin: Record<AdminCapabilityKey, boolean>;
    teacher: Record<AdminCapabilityKey, boolean>;
    student: Record<StudentCapabilityKey, boolean>;
  };
  proctoring_thresholds: {
    flag_threshold: number;
    tab_weight: number;
    screen_share_required: boolean;
    phone_confirmation_frames: number;
    cooldown_seconds: number;
  };
}

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: RoleType;
  tenant_id?: string | null;
}

export interface PreviewContextState {
  tenantId: string;
  tenantName: string;
  tenantSlug: string;
  portalType: 'admin' | 'student';
  mode: PreviewModeType;
  policy?: TenantPolicy;
  branding?: Record<string, any>;
}

export interface TenantSummary {
  id: string;
  name: string;
  slug: string;
  domain?: string | null;
  is_active: boolean;
  max_students: number;
  branding: Record<string, any>;
  policy?: TenantPolicy;
  user_count: number;
  student_count?: number;
  admin_count?: number;
  created_at?: string;
}

export interface HierarchyUser {
  id: string;
  email: string;
  full_name: string;
  role: RoleType;
  is_active: boolean;
  is_verified: boolean;
  enrollment_id?: string | null;
  verification_status?: string;
  created_at?: string | null;
}

export interface ExamQuestion {
  id: string;
  question: string;
  type?: 'mcq' | 'coding';
  points?: number;
  options?: { key: string; text: string }[];
  correct?: string;
  starter_code?: string;
  test_cases?: { input: string; expected: string; hidden?: boolean; points?: number }[];
}

export interface ExamItem {
  id: string;
  tenant_id?: string;
  title: string;
  code: string;
  duration_mins: number;
  total_marks: number;
  pass_marks: number;
  description?: string;
  status?: string;
  questions: ExamQuestion[];
  question_count?: number;
  total_submissions?: number;
  avg_score?: number | null;
  flagged_count?: number;
  created_at?: string;
}

export interface SessionItem {
  id: string;
  tenant_id?: string;
  candidate_name: string;
  student_id?: string | null;
  student_email?: string | null;
  exam_code: string;
  exam_title?: string;
  started_at: string;
  ended_at?: string | null;
  status: string;
  risk_score: number;
  score?: number | null;
  max_score?: number | null;
  percentage?: number | null;
  cheating_status: string;
  violation_count?: number;
  tab_switch_count?: number;
  device_detected_count?: number;
  photo_url?: string | null;
  id_card_url?: string | null;
  enrollment_id?: string | null;
  verification_status?: string;
  events?: any[];
}

export interface VerificationItem {
  student_id: string;
  profile_id: string;
  full_name: string;
  email: string;
  enrollment_id?: string | null;
  department?: string | null;
  class_name?: string;
  photo_url?: string | null;
  id_card_url?: string | null;
  verification_status: string;
  rejection_reason?: string | null;
  verified_at?: string | null;
}

export interface AuditLogItem {
  id: string;
  tenant_id?: string | null;
  actor_email?: string | null;
  actor_role?: string | null;
  action: string;
  resource_type?: string | null;
  resource_id?: string | null;
  details_json: Record<string, any>;
  created_at: string;
}
