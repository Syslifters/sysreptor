import type { CvssVersion } from "./cvss/base";
import type { RouteLocationRaw } from '#vue-router';

export type BaseModel = {
  id: string;
  created: string;
  updated: string;
};

export type PaginatedResponse<T> = {
  readonly next: string | null;
  readonly prev: string | null;
  readonly results: T[];
}

export type UserShortInfo = {
  id: string;
  is_active: boolean;

  username: string;
  color: string|null;
  title_before: string | null;
  first_name: string | null;
  middle_name: string | null;
  last_name: string | null;
  title_after: string | null;
  readonly name: string | null;
};

export type User = UserShortInfo & BaseModel & {
  readonly created: string;
  readonly updated: string;
  readonly last_login: string|null;
  readonly is_mfa_enabled: boolean;
  readonly has_password: boolean;
  readonly can_login_sso: boolean;
  
  can_login_local: boolean;
  must_change_password: boolean;

  email: string|null;
  phone: string|null;
  mobile: string|null;

  is_superuser: boolean;
  is_system_user: boolean;
  roles: string[];
  readonly is_admin: boolean;
  readonly effective_permissions: (UserPermission|string)[];
};

export enum UserPermission {
  PROJECT_READ = 'project.read',
  PROJECT_CREATE = 'project.create',
  PROJECT_IMPORT = 'project.import',
  PROJECT_EXPORT = 'project.export',
  PROJECT_EDIT_CONTENT = 'project.edit_content',
  PROJECT_UPDATE_SETTINGS = 'project.update_settings',
  PROJECT_SHARE_NOTES = 'project.share_notes',
  PROJECT_DELETE = 'project.delete',
  PROJECT_ARCHIVE = 'project.archive',
  PROJECT_RESTORE = 'project.restore',
  ADMIN_ACCESS_ALL_PROJECTS = 'admin.access_all_projects',
  ARCHIVE_ALWAYS_ADD_ARCHIVING_KEY_TO_PROJECT = 'archive.always_add_archiving_key_to_project',
  TEMPLATE_READ = 'template.read',
  TEMPLATE_CREATE = 'template.create',
  TEMPLATE_EDIT = 'template.edit',
  TEMPLATE_DELETE = 'template.delete',
  TEMPLATE_IMPORT = 'template.import',
  TEMPLATE_EXPORT = 'template.export',
  DESIGN_GLOBAL_READ = 'design.global.read',
  DESIGN_GLOBAL_CREATE = 'design.global.create',
  DESIGN_GLOBAL_EDIT = 'design.global.edit',
  DESIGN_GLOBAL_DELETE = 'design.global.delete',
  DESIGN_GLOBAL_IMPORT = 'design.global.import',
  DESIGN_GLOBAL_EXPORT = 'design.global.export',
  USER_LIST_ALL = 'user.list_all',
  USER_CREATE = 'user.create',
  USER_EDIT = 'user.edit',
  USER_DELETE = 'user.delete',
}

export type RoleDefinition = {
  readonly id: string;
  readonly name: string;
  readonly description?: string|null;
  readonly permissions: (UserPermission|string)[];
  readonly is_predefined: boolean;
};

export type LockInfo = {
  created: string;
  updated: string;
  last_ping: string;
  expires: string;
  user: User;
};

export interface Lockable {
  lock_info: LockInfo|null,
}

export enum LicenseType {
    community = 'community',
    professional = 'professional',
}

export type Language = {
    code: string,
    name: string,
    spellcheck: boolean,
    enabled: boolean,
}

export type ReviewStatusDefinition = {
  id: string;
  label: string;
  icon?: string|null;
  allowed_next_statuses?: string[]|null;
}

export enum AuthProviderType {
    LOCAL = 'local',
    REMOTEUSER = 'remoteuser',
    OIDC = 'oidc'
}

export type AuthProvider = {
    type: AuthProviderType,
    id: string,
    name: string
}

export type AuthIdentity = BaseModel & {
  provider: string;
  identifier: string;
}

export type PluginConfig = {
  id: string;
  name: string;
  frontend_entry: string|null;
  frontend_settings: Record<string, any>;
}

export enum PluginRouteScope {
  MAIN = 'main',
  PROJECT = 'project',
  PUBLIC = 'public',
}

export type PluginMenuEntry = {
  title: string;
  icon?: string;
  attrs?: Record<string, any>;
  permission?: UserPermission|string;
  scope: PluginRouteScope;
  to: { name: string };
  pluginConfig: PluginConfig;
}

export type ApiSettings = {
  // Public settings
  readonly auth_providers: AuthProvider[];
  readonly default_auth_provider: string|null;
  readonly default_reauth_provider: string|null;
  readonly elastic_apm_rum_config: any|null;
  readonly languages: Language[];
  readonly license: {
      readonly type: LicenseType;
      readonly error: string|null;
  };
  readonly plugins: PluginConfig[];

  // Authenticated settings
  readonly statuses: ReviewStatusDefinition[];
  readonly project_member_roles?: {
    readonly role: string;
    readonly default: boolean;
  }[];
  readonly archiving_threshold?: number;
  readonly ai_agent_disclaimer?: string;
  readonly ai_agent_models?: { id: string; label: string }[];
  readonly features: {
    readonly websockets: boolean;
    readonly forgot_password: boolean;

    readonly private_designs?: boolean;
    readonly spellcheck?: boolean;
    readonly archiving?: boolean;
    readonly permissions?: boolean;
    readonly backup?: boolean;
    readonly sharing?: boolean;
    readonly ai_agent?: boolean;
  };
  readonly permissions: {
    readonly roles?: RoleDefinition[];
    readonly default_user_roles?: string[];
  };
}

export type LicenseInfoDetails = {
  readonly type: LicenseType;
  readonly error: string | null,
  readonly name?: string;
  readonly valid_from?: string;
  readonly valid_until?: string;
  readonly users: number;
  readonly active_users: number;
  readonly software_version: string;
  readonly database_version: string;
  readonly plugins: string[];
}

export enum MfaMethodType {
  FIDO2 = 'fido2',
  TOTP = 'totp',
  BACKUP = 'backup',
}

export type MfaMethod = {
  readonly id: string;
  readonly method_type: MfaMethodType;
  name: string;
  is_primary: boolean;
};

export const mfaMethodChoices = Object.freeze([
  { value: MfaMethodType.FIDO2, text: 'Security Key (FIDO2)', icon: 'mdi-key' },
  { value: MfaMethodType.TOTP, text: 'Authenticator App (TOTP)', icon: 'mdi-cellphone-key' },
  { value: MfaMethodType.BACKUP, text: 'Backup Codes', icon: 'mdi-lock-reset' },
]);

export type ApiToken = BaseModel & {
  name: string;
  expire_date: string|null;
  last_used: string|null;
  admin_permissions_enabled: boolean;
  permissions: string[]|null;
  projects: { id: string; name: string }[]|null;
  token?: string;
}

export type UserPublicKey = BaseModel & {
  name: string;
  enabled: boolean;
  public_key: string;
  public_key_info: any;
}

export enum LoginResponseStatus {
  SUCCESS = 'success',
  MFA_REQUIRED = 'mfa-required',
  PASSWORD_CHANGE_REQUIRED = 'password-change-required',
}

export type LoginResponse = {
  status: LoginResponseStatus,
  first_login?: boolean,
  mfa?: MfaMethod[],
  license?: LicenseInfoDetails,
}

export type UserNotification = BaseModel & {
  type: string;
  read: boolean;
  created_by: UserShortInfo|null;
  readonly content: {
    title: string;
    text: string;
    link_url: string | null;
    project_id?: string;
    project_name?: string;
  },
}

export type DocumentSelectionPosition = {
  from: number;
  to: number;
}

export enum PdfDesignerTab {
  LAYOUT = 'layout',
  HTML = 'html',
  CSS = 'css',
  ASSETS = 'assets',
  PREVIEW_DATA = 'preview-data',
}

export enum EditMode {
  READONLY = 'READONLY',
  EDIT = 'EDIT',
}

export enum MarkdownEditorMode {
    MARKDOWN = 'markdown',
    PREVIEW = 'preview',
    MARKDOWN_AND_PREVIEW = 'markdown-preview',
}

export enum SourceEnum {
  CREATED = 'created',
  IMPORTED = 'imported',
  IMPORTED_DEPENDENCY = 'imported_dependency',
  CUSTOMIZED = 'customized',
  SNAPSHOT = 'snapshot',
}

export enum ReviewStatus {
  IN_PROGRESS = 'in-progress',
  READY_FOR_REVIEW = 'ready-for-review',
  NEEDS_IMPROVEMENT = 'needs-improvement',
  FINISHED = 'finished',
  DEPRECATED = 'deprecated',
}

export enum CommentStatus {
  OPEN = 'open',
  RESOLVED = 'resolved',
};

export type CommentAnswer = BaseModel & {
  text: string;
  user: UserShortInfo|null;
};

export type Comment = BaseModel & {
  text: string;
  user: UserShortInfo|null;
  status: CommentStatus;
  path: string;
  text_range: {from: number, to: number}|null;
  text_original: string|null;
  answers: CommentAnswer[];

  // Internal properties used by frontend
  collabPath?: string;
}

export type ProjectMember = UserShortInfo & {
  roles: string[];
}

export type PentestProject = BaseModel & {
  readonly source: SourceEnum;
  readonly copy_of: string|null;

  name: string;
  project_type: string;
  language: string;
  tags: string[];
  readonly: boolean;
  override_finding_order: boolean;
  members: ProjectMember[];
  imported_members: ProjectMember[];
  delete_date: string|'never'|null;
}

export type ReportSection = BaseModel & {
  readonly label: string;
  readonly fields: string[];
  readonly project: string;
  readonly project_type: string;
  readonly language: string;

  assignee: UserShortInfo|null;
  status: string|null;
  data: Record<string, any>;
}

export type PentestFinding = BaseModel & {
  readonly label: string;
  readonly fields: string[];
  readonly project: string;
  readonly project_type: string;
  readonly language: string;
  readonly template: string|null;

  order: number;
  assignee: UserShortInfo|null;
  status: string|null;
  data: Record<string, any>;
};

export enum NoteType {
  TEXT = 'text',
  EXCALIDRAW = 'excalidraw',
}

export type NoteBase = {
  id: string;
  parent: string|null;
  order: number;
  type: NoteType;
  title: string;
  text: string;
  checked: boolean|null;
  icon_emoji: string|null;
  is_shared?: boolean;
  has_pending_share_files?: boolean;
}

export type ProjectNote = BaseModel & NoteBase & {
  assignee: UserShortInfo|null;
  is_shared: boolean;
  has_pending_share_files: boolean;
};

export type UserNote = BaseModel & NoteBase & {
  is_shared: boolean;
  has_pending_share_files: boolean;
};

export type ArchivedProjectKeyPart = BaseModel & {
  user: UserShortInfo;
  is_decrypted: boolean;
  decrypted_at: string|null;
  warnings: string[];
}

export type ArchivedProject = BaseModel & {
  readonly reencrypt_key_parts_after_inactivity_date: string|null;
  name: string;
  size: string;
  tags: string[];
  threshold: number;
  key_parts: ArchivedProjectKeyPart[];
  delete_date: string|'never'|null;
};

export type ArchivedProjectPublicKeyEncryptedKeyPart = BaseModel & {
  public_key: UserPublicKey;
  encrypted_data: string;
}

export type ArchiveCheckResult = {
  users: (UserShortInfo & {
    readonly is_project_member: boolean;
    readonly is_global_archiver: boolean;
    readonly has_public_keys: boolean;
    readonly has_permissions: boolean;
    readonly can_restore: boolean;
    readonly warnings: string[];
  })[];
}

export enum RiskLevel {
  INFO = 'info',
  LOW = 'low',
  MEDIUM = 'medium',
  HIGH = 'high',
  CRITICAL = 'critical',
}

export type FindingTemplateTranslation = BaseModel & {
  readonly risk_score: number;
  readonly risk_level: RiskLevel;

  language: string;
  status: string|null;
  is_main: boolean;
  data: {
    title: string,
    [key: string]: any
  },
}

export type FindingTemplate = BaseModel & Lockable & {
  readonly usage_count: number;
  readonly source: SourceEnum;
  tags: string[];
  translations: FindingTemplateTranslation[];
}

export enum ProjectTypeScope {
  GLOBAL = 'global',
  PRIVATE = 'private',
  PROJECT = 'project',
}

export enum FieldDataType {
  STRING = 'string',
  MARKDOWN = 'markdown',
  CVSS = 'cvss',
  CWE = 'cwe',
  DATE = 'date',
  NUMBER = 'number',
  BOOLEAN = 'boolean',
  ENUM = 'enum',
  COMBOBOX = 'combobox',
  JSON = 'json',
  USER = 'user',
  OBJECT = 'object',
  LIST = 'list',
}

export enum FieldOrigin {
  CORE = 'core',
  PREDEFINED = 'predefined',
  CUSTOM = 'custom',
}

export type EnumFieldChoiceDefinition = {
  value: string|null;
  label: string;
};

export type FieldDefinition = {
  id: string;
  type: FieldDataType;
  label: string;
  origin: FieldOrigin;
  help_text?: string|null;
  default?: any|null;
  required?: boolean;
  spellcheck?: boolean;
  pattern?: string|null;
  cvss_version?: CvssVersion;
  suggestions?: string[];
  choices?: EnumFieldChoiceDefinition[];
  minimum?: number|null;
  maximum?: number|null;
  schema?: any|null;
  properties?: FieldDefinition[];
  items?: FieldDefinition;
}

export type TemplateFieldDefinition = FieldDefinition & { 
  visible: boolean;
  used_in_designs: boolean;
};

export enum SortOrder {
  ASC = 'asc',
  DESC = 'desc'
}

export type FindingOrderingDefinition = {
    field: string;
    order: SortOrder;
};

export type ReportSectionDefinition = {
    id: string;
    label: string;
    fields: FieldDefinition[];
};

export type ProjectType = BaseModel & Lockable & {
  readonly source: SourceEnum;
  readonly scope: ProjectTypeScope;
  readonly usage_count: number;
  readonly copy_of: string|null;

  name: string;
  language: string;
  status: string|null;
  tags: string[];

  report_template: string;
  report_styles: string;
  report_preview_data: {
    report: Record<string, any>;
    findings: {
      title: string;
      [key: string]: any;
    }[];
  };
  report_sections: ReportSectionDefinition[];
  finding_fields: FieldDefinition[];
  finding_ordering: FindingOrderingDefinition[];
  finding_grouping: FindingOrderingDefinition[]|null;
  default_notes: NoteBase[];
}

export type HistoryTimelineRecord = {
  readonly history_type: '+' | '~' | '-';
  readonly history_date: string;
  readonly history_user: UserShortInfo|null;
  readonly history_change_reason: string|null;
  readonly history_model: string;
  readonly history_title: string;
  readonly id: string;
}

export enum MessageLevel {
  ERROR = 'error',
  WARNING = 'warning',
  INFO = 'info',
  DEBUG = 'debug',
}

export enum MessageLocationType {
  FINDING = 'finding',
  PROJECT = 'project',
  SECTION = 'section',
  DESIGN = 'design',
  OTHER = 'other',
}

export type ErrorMessage = {
  level: MessageLevel;
  message: string;
  details?: string|null;
  location?: {
    type:MessageLocationType;
    id: string|null;
    name: string|null;
    path: string|null;
  };
};

export type PdfResponse = {
  pdf: string|null;
  messages: ErrorMessage[];
  timings: Record<string, number>;
  filename: string|null;
}

export enum UploadedFileType {
  IMAGE = 'image',
  FILE = 'file',
  ASSET = 'asset',
}

export type UploadedFileInfo = BaseModel & {
  name: string;
  original: string|null;
  resource_type: UploadedFileType;
}

export type StringChange = {from: number, deleteCount: number, add: string};
export type CodeChange = StringChange & {type: string};

export type Breadcrumb = {
  title?: string;
  icon?: string;
  to?: RouteLocationRaw;
};
export type Breadcrumbs = Breadcrumb[];

export enum SyncState {
  SYNCING = 'syncing',
  SAVED = 'saved',
  DISCONNECTED = 'disconnected',
};


export type PreviewImage = {
  src: string;
  caption?: string|null;
  markdown?: string|null;
};

export type CWE = {
  id: number;
  name: string;
  description: string;
  parent: number|null;
};

export enum BackupLogType {
  SETUP = 'setup',
  BACKUP_STARTED = 'backup_started',
  BACKUP_FINISHED = 'backup_finished',
  RESTORE = 'restore',
}

export type BackupLog = BaseModel & {
  type: BackupLogType;
  user: string|null;
}

export type OrderingOption = {
  id: string;
  title: string;
  value: string;
}

export type ShareInfo = BaseModel & {
  readonly shared_by?: UserShortInfo|null;
  expire_date: string;
  is_revoked: boolean;
  permissions_write: boolean;
  password: string|null;
  comment: string|null;
  pending_file_ids?: string[];
}

export type ShareInfoPublic = BaseModel & {
  readonly expire_date: string;
  readonly permissions_write: boolean;
  readonly password_required: boolean;
  readonly password_verified: boolean;
  readonly note_id: string;
}

export type MaybePromiseCallable<T> = T | Promise<T> | (() => Promise<T>) | (() => T);

export type FilterType = "select" | "text" | "daterange" | "timerange" | "combobox";

export type FilterProperties = {
  id: string,
  name: string,
  icon?: string,
  multiple: boolean,
  options: MaybePromiseCallable<string[] | any[]>,
  type: FilterType,
  allow_exclude: boolean,
  allow_regex?: boolean,
  default: string | string[],
}

export type FilterValue = {
  id: string,
  value: string | string[],
  exclude: boolean,
  regex?: boolean,
  isPinned?: boolean,
  internalId?: string,
}

export type DateRange = 'last24Hours' | 'last7Days' | 'last30Days' | 'last90Days' | 'last12Months' | 'last24Months' | 'last5Years';
export type TimeRange = 'last15Min' | 'lastHour' | 'last3Hours' | 'last12Hours' | 'last24Hours' | 'last7Days' | 'last30Days';

export enum ReportingSidebarType {
  NONE = 'none',
  COMMENTS = 'comments',
  AICHAT = 'aichat',
}

export type ImageEditorSettings = {
  color: string;
  strokeWidth: number;
}

export enum AiAgentMode {
  PROJECT_ASK = 'project_ask',
  PROJECT_AGENT = 'project_agent',
}
