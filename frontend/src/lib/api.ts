export type HealthStatus = 'healthy' | 'degraded' | 'unhealthy'
export type UserRole = 'rights_officer' | 'producer' | 'audience_analyst' | 'admin'

export interface SubsystemStatus {
  name: string
  status: 'healthy' | 'degraded' | 'unconfigured' | 'unavailable'
  detail?: string | null
}

export interface ProviderStatusSnapshot {
  name: string
  capability: string
  model: string
  host: string
  enabled: boolean
  configured: boolean
  allows_confidential: boolean
  cost_tier: string
  circuit_open: boolean
  cooldown_remaining_seconds: number
  forced: boolean
  requests_today: number
  tokens_today: number
  audio_seconds_today: number
  neurons_today: number
  remaining_requests_estimate: number | null
  last_error: string | null
}

export interface CapabilityHealth {
  capability: string
  active_provider: string | null
  degraded: boolean
  providers: ProviderStatusSnapshot[]
}

export interface SystemHealth {
  status: HealthStatus
  app_name: string
  version: string
  environment: string
  api_prefix: string
  degraded_mode: boolean
  timestamp: string
  request_id: string
  decision_support_notice: string
  subsystems: SubsystemStatus[]
  capabilities?: CapabilityHealth[]
}

export interface UserProfile {
  id: string
  email: string
  full_name: string
  role: UserRole
  is_active: boolean
  created_at: string
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in_seconds: number
  user: UserProfile
}

export interface RegistrationResponse {
  message: string
  email: string
  dev_otp?: string
}

export interface EmailVerificationResponse {
  message: string
  email: string
}

export interface ProjectResponse {
  id: string
  name: string
  description: string | null
  owner_id: string
  status: string
  created_at: string
  updated_at: string
}

export interface ProjectSummary extends ProjectResponse {
  media_count: number
  contract_count: number
  open_flags_count: number
  clearance_status: string
  audience_summary: {
    dataset_size: number
    sentiment_distribution: Record<string, number>
    top_topics: string[]
    degraded: boolean
  } | null
}

export interface ProjectListResponse {
  items: ProjectSummary[]
  total: number
  limit: number
  offset: number
}

export interface MediaSimilarityMatch {
  id: string
  reference_asset_id: string
  score: number
  method: string
  timestamp_range?: string | null
  indicator_only: boolean
  disclaimer: string
}

export interface MediaSimilarityResponse {
  asset_id: string
  disclaimer: string
  matches: MediaSimilarityMatch[]
}

export interface MediaAsset {
  id: string
  project_id: string
  filename: string
  file_type: string
  mime_type: string
  file_path: string
  source_url: string | null
  checksum_sha256: string
  file_size_bytes: number
  confidential: boolean
  status: string
  summary?: string | null
  summary_status?: 'pending' | 'completed' | 'failed' | null
  analysis_status?: string | null
  sampled_frames_notice?: string | null
  technical_metadata: Record<string, unknown>
  content_profile: {
    summary?: string
    summary_basis?: string
    review_warnings?: string[]
    summary_status?: 'pending' | 'completed' | 'failed'
    analysis_status?: 'completed' | 'degraded'
    sampled_frame_count?: number
    sampled_frames_notice?: string | null
    vision_invoked?: boolean
    scene_count?: number
    transcript_segments_count?: number
    detected_elements?: Array<{
      asset_id: string
      asset_type: string
      timestamp_range?: string
      description: string
      source_module: string
      confidence: number
      similarity_matches?: Array<{
        reference_asset_id: string
        score: number
        method: string
        indicator_only: boolean
        disclaimer: string
      }>
    }>
  }
  project_metadata: {
    title?: string
    producer?: string
    territories?: string[]
    platforms?: string[]
    release_date?: string | null
    intended_use_period?: string | null
    intended_use?: {
      commercial?: boolean
      modification_planned?: boolean
      distribution_channels?: string[]
    }
  }
  transcripts: Array<{
    id: string
    segment_index: number
    start_seconds: number
    end_seconds: number
    text: string
    language?: string | null
    provider: string
    model: string
    degraded: boolean
  }>
  scenes: Array<{
    id: string
    scene_index: number
    start_seconds: number
    end_seconds: number
    frame_path?: string | null
    ocr_text?: string | null
  }>
  similarity_matches: MediaSimilarityMatch[]
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
    confidence_note?: string | null
  }
  task_id?: string | null
  created_at: string
}

export interface ReferenceAsset {
  id: string
  project_id: string
  name: string
  asset_type: string
  file_path: string
  perceptual_hash: string | null
  audio_fingerprint: string | null
  created_at: string
}

export interface ContractClause {
  clause_id: string
  document_id: string
  clause_type: string
  clause_text: string
  parties: string[]
  owner: string | null
  licence_type: string | null
  territory: string | null
  duration: string | null
  start_date: string | null
  end_date: string | null
  exclusivity: string | null
  permitted_media: string[]
  commercial_rights: boolean | null
  modification_rights: boolean | null
  attribution: string | null
  restrictions: string | null
  renewal_termination: string | null
  source_page: number
  text_span: string
  extraction_confidence: number
  review_status: 'extracted' | 'confirmed' | 'corrected'
  provider: string
  model: string
  degraded: boolean
}

export interface ContractRecord {
  id: string
  project_id: string
  title: string
  filename: string
  document_type: string
  extraction_method: string | null
  page_count: number
  confidential: boolean
  status: string
  parties: Array<{ party_name: string; party_role: string }>
  kb_sync_status: string
  kb_sync_error: string | null
  kb_synced_at: string | null
  extracted_text_preview: string
  clauses: ContractClause[]
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
  }
  created_at: string
}

export interface VerificationFlag {
  flag_id: string
  request_id: string
  asset_id: string
  clause_ids: string[]
  flag_type: string
  severity: string
  evidence: {
    document_id?: string | null
    page?: number | null
    span?: string | null
    media_timestamp?: string | null
  }
  explanation: string
  confidence_note?: string | null
  status: 'open' | 'confirmed' | 'dismissed'
  reviewer?: string | null
  decision_note?: string | null
  decision_time?: string | null
  provider: string
  model: string
  degraded: boolean
}

export interface VerificationResult {
  outdated?: boolean
  original_status?: string
  release_plan?: {
    index_status?: string
    element_clauses?: Record<string, string[]>
    grants?: ContractClause[]
    elements?: Array<{ asset_id: string; description: string }>
  }
  request_id: string
  project_id: string
  asset_id: string
  overall_status: string
  explanation: string
  confidence: number
  decision_support_notice: string
  flags: VerificationFlag[]
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
  }
  created_at: string
}

export interface Engagement {
  video_views: number | null
  video_likes: number | null
  comment_likes: number
  like_rate: number | null
}

export interface AudienceSnapshot {
  content_id: string
  date: string
  dataset_size: number
  sentiment: Record<string, number>
  engagement?: Engagement | null
  topics: string[]
}

export function getAudienceHistory(id: string) {
  return apiRequest<AudienceSnapshot[]>(`/audience/${encodeURIComponent(id)}/history`)
}

export interface AudienceInsight {
  engagement?: Engagement | null
  asset_id?: string | null
  content_id: string
  insight_id: string
  project_id: string
  platform: string
  external_content_id: string
  title: string | null
  source: string
  period: string
  dataset_size: number
  total_comments?: number
  retrieved_comment_count?: number
  overall_sentiment?: 'Positive' | 'Negative' | 'Neutral' | 'Mixed'
  sentiment_counts?: {
    positive: number
    negative: number
    neutral: number
  }
  sentiment_distribution: Record<string, number>
  positive_themes?: string[]
  negative_themes?: string[]
  trending_topics?: string[]
  common_questions?: string[]
  audience_interests?: string[]
  recommendations?: string[]
  topics: string[]
  aspects: Array<{ aspect?: string; sentiment?: string; mention_count?: number }>
  trend: Array<{ date: string; positive: number; neutral: number; negative: number }>
  complaints: string[]
  suggestions: string[]
  sample_comment_ids: string[]
  language_mix: Record<string, number>
  summary: string | null
  limitations: string | null
  comments_preview: Array<{
    id: string
    text: string
    language: string
    sentiment: string
    sentiment_score: number
    likes: number
    is_spam: boolean
    is_duplicate: boolean
    source: string
  }>
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
  }
  created_at: string
}

export interface RagChatResult {
  project_id: string
  query: string
  answer: string
  insufficient_evidence: boolean
  cited_sources: Array<{
    chunk_id: string
    source_type: string
    source_id: string
    content_id: string | null
    document_type: string | null
    text: string
    score: number
    embedding_model: string
    embedding_host: string
    confidential: boolean
    metadata_json: Record<string, unknown>
  }>
  recommendations: Array<{
    recommendation_id: string
    text: string
    supporting_evidence_ids: string[]
    insufficient_evidence: boolean
  }>
  retrieval_audit: {
    embedding_model: string
    embedding_host: string
    degraded: boolean
  }
  generation_audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
    confidential_evidence_used?: boolean
  }
}

export interface KBChunkItem {
  id: string
  source_type: string
  source_id: string
  content_id: string | null
  document_type: string | null
  confidential: boolean
  metadata_json: Record<string, unknown>
  source_title: string | null
  source_filename: string | null
  clause_id: string | null
  page_number: number | null
  text_span: string | null
  review_status: string | null
  chunk_index: number
  text: string
  embedding_model: string
  embedding_host: string
  embedded_at: string
}

export interface ReportItem {
  id: string
  project_id: string
  report_type: string
  format: string
  title: string
  file_path: string
  download_url: string
  summary_json: Record<string, unknown>
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
  }
  created_at: string
}

export interface ProjectHistory {
  project_id: string
  tasks: Array<{
    id: string
    task_type: string
    status: string
    progress: number
    status_message: string | null
    created_at: string
  }>
  verifications: Array<{
    id: string
    request_id: string
    overall_status: string
    provider: string
    model: string
    degraded: boolean
    created_at: string
  }>
  audience_insights: Array<{
    id: string
    content_id: string
    dataset_size: number
    sentiment_distribution: Record<string, number>
    degraded: boolean
    created_at: string
  }>
  reports: Array<{
    id: string
    title: string
    report_type: string
    format: string
    created_at: string
  }>
}

export interface TaskStatus {
  id: string
  project_id: string
  task_type: string
  status: string
  progress: number
  status_message: string | null
  result_payload: Record<string, unknown>
  error_message: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
  updated_at: string
}

export interface AuditLogItem {
  id: string
  user_id: string | null
  project_id: string | null
  action: string
  resource_type: string
  resource_id: string | null
  details: Record<string, unknown> | null
  ip_address: string | null
  created_at: string
}

export interface AdminAuditLogsResponse {
  items: AuditLogItem[]
  total: number
  limit: number
  offset: number
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api'
const TOKEN_STORAGE_KEY = 'mediaguard_access_token'
const REFRESH_TOKEN_STORAGE_KEY = 'mediaguard_refresh_token'
const SESSION_EXPIRED_EVENT = 'mediaguard:session-expired'

let refreshRequest: Promise<boolean> | null = null

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY)
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token)
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY)
    localStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY)
  }
}

export function setStoredSession(accessToken: string, refreshToken: string): void {
  localStorage.setItem(TOKEN_STORAGE_KEY, accessToken)
  localStorage.setItem(REFRESH_TOKEN_STORAGE_KEY, refreshToken)
}

export function clearStoredSession(): void {
  localStorage.removeItem(TOKEN_STORAGE_KEY)
  localStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY)
}

export function hasStoredSession(): boolean {
  return Boolean(getStoredToken() || localStorage.getItem(REFRESH_TOKEN_STORAGE_KEY))
}

function notifySessionExpired(): void {
  clearStoredSession()
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
  }
}

async function refreshStoredSession(): Promise<boolean> {
  if (refreshRequest) return refreshRequest

  refreshRequest = (async () => {
    try {
      const refreshToken = localStorage.getItem(REFRESH_TOKEN_STORAGE_KEY)
      if (!refreshToken) return false
      const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
      })
      if (!response.ok) return false
      const tokens = (await response.json()) as TokenResponse
      setStoredSession(tokens.access_token, tokens.refresh_token)
      return true
    } catch {
      return false
    } finally {
      refreshRequest = null
    }
  })()

  return refreshRequest
}

export async function restoreStoredSession(): Promise<boolean> {
  if (getStoredToken()) return true
  return refreshStoredSession()
}

function extractErrorMessage(body: unknown, fallback: string): string {
  if (typeof body !== 'object' || body === null) return fallback
  const payload = body as {
    error?: { message?: unknown; details?: unknown }
    detail?: unknown
  }
  const details = payload.error?.details
  if (Array.isArray(details)) {
    const messages = details
      .filter((issue): issue is { loc?: unknown; msg: string } =>
        typeof issue === 'object' && issue !== null && 'msg' in issue &&
        typeof issue.msg === 'string',
      )
      .map((issue) => {
        const location = Array.isArray(issue.loc)
          ? issue.loc.filter((part): part is string | number =>
              typeof part === 'string' || typeof part === 'number',
            )
          : []
        const field = location.filter((part) => part !== 'body').at(-1)
        const label = typeof field === 'string'
          ? field.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
          : 'Input'
        return `${label}: ${issue.msg}`
      })
      .slice(0, 3)
    if (messages.length) return messages.join('; ')
  }
  if (typeof payload.error?.message === 'string') return payload.error.message
  if (typeof payload.detail === 'string') return payload.detail
  return fallback
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
  options: { refreshOnUnauthorized?: boolean; retriedAfterRefresh?: boolean } = {},
): Promise<T> {
  const token = getStoredToken()
  const headers = new Headers(init.headers)
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(
      'Unable to reach the MediaGuard AI backend. Please ensure the backend is running and try again.',
      0,
    )
  }
  if (response.status === 401 && options.retriedAfterRefresh) {
    notifySessionExpired()
  } else if (response.status === 401 && options.refreshOnUnauthorized !== false) {
    const refreshed = await refreshStoredSession()
    if (refreshed) return apiRequest<T>(path, init, { refreshOnUnauthorized: false, retriedAfterRefresh: true })
    notifySessionExpired()
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      message = extractErrorMessage(await response.json(), message)
    } catch {
      // keep default status error message
    }
    throw new ApiError(message, response.status)
  }
  return (await response.json()) as T
}

export async function getSystemHealth(signal?: AbortSignal): Promise<SystemHealth> {
  return apiRequest<SystemHealth>('/system/health', { signal })
}

export async function registerUser(payload: {
  email: string
  password: string
  full_name: string
  role: UserRole
}): Promise<RegistrationResponse> {
  return apiRequest<RegistrationResponse>('/auth/register', {
    method: 'POST',
    body: JSON.stringify(payload),
  }, { refreshOnUnauthorized: false })
}

export async function verifyEmail(payload: { email: string; otp: string }): Promise<EmailVerificationResponse> {
  return apiRequest<EmailVerificationResponse>('/auth/verify-email', {
    method: 'POST',
    body: JSON.stringify(payload),
  }, { refreshOnUnauthorized: false })
}

export async function logoutUser(): Promise<void> {
  const refreshToken = localStorage.getItem(REFRESH_TOKEN_STORAGE_KEY)
  clearStoredSession()
  if (!refreshToken) return
  await apiRequest<{ message: string }>('/auth/logout', {
    method: 'POST',
    body: JSON.stringify({ refresh_token: refreshToken }),
  }, { refreshOnUnauthorized: false })
}

export async function resendVerification(email: string): Promise<RegistrationResponse> {
  return apiRequest<RegistrationResponse>('/auth/resend-verification', {
    method: 'POST',
    body: JSON.stringify({ email }),
  }, { refreshOnUnauthorized: false })
}

export async function loginUser(payload: { email: string; password: string }): Promise<TokenResponse> {
  const res = await apiRequest<TokenResponse>('/auth/login', {
    method: 'POST',
    body: JSON.stringify(payload),
  }, { refreshOnUnauthorized: false })
  setStoredSession(res.access_token, res.refresh_token)
  return res
}

export async function getMe(): Promise<UserProfile> {
  return apiRequest<UserProfile>('/auth/me')
}

export async function getProject(projectId: string): Promise<ProjectSummary> {
  return apiRequest<ProjectSummary>(`/projects/${encodeURIComponent(projectId)}`)
}

export async function getMediaAsset(assetId: string): Promise<MediaAsset> {
  return apiRequest<MediaAsset>(`/media/${encodeURIComponent(assetId)}`)
}

export async function getMediaSimilarity(assetId: string): Promise<MediaSimilarityResponse> {
  return apiRequest<MediaSimilarityResponse>(`/media/${encodeURIComponent(assetId)}/similarity`)
}

export async function getContract(contractId: string): Promise<ContractRecord> {
  return apiRequest<ContractRecord>(`/contracts/${encodeURIComponent(contractId)}`)
}

export async function getVerification(requestId: string): Promise<VerificationResult> {
  return apiRequest<VerificationResult>(`/rights/${encodeURIComponent(requestId)}`)
}

export async function getAudienceInsight(contentId: string): Promise<AudienceInsight> {
  return apiRequest<AudienceInsight>(`/audience/${encodeURIComponent(contentId)}`)
}

export async function getReport(reportId: string): Promise<ReportItem> {
  return apiRequest<ReportItem>(`/reports/${encodeURIComponent(reportId)}`)
}

export async function getTaskStatus(taskId: string): Promise<TaskStatus> {
  return apiRequest<TaskStatus>(`/tasks/${encodeURIComponent(taskId)}`)
}

export async function listProjects(limit = 50, offset = 0): Promise<ProjectListResponse> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  return apiRequest<ProjectListResponse>(`/projects?${query.toString()}`)
}

export async function createProject(payload: {
  name: string
  description?: string
}): Promise<ProjectResponse> {
  return apiRequest<ProjectResponse>('/projects', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function getProjectHistory(projectId: string): Promise<ProjectHistory> {
  return apiRequest<ProjectHistory>(`/projects/${projectId}/history`)
}

export async function uploadMedia(formData: FormData): Promise<MediaAsset> {
  return apiRequest<MediaAsset>('/media/upload', { method: 'POST', body: formData })
}

export async function listMedia(projectId: string): Promise<MediaAsset[]> {
  return apiRequest<MediaAsset[]>(`/media?project_id=${encodeURIComponent(projectId)}`)
}

export async function cancelMediaTask(id: string) {
  return apiRequest(`/tasks/${encodeURIComponent(id)}/cancel`, { method: 'POST' })
}

export async function processMedia(assetId: string): Promise<MediaAsset> {
  return apiRequest<MediaAsset>(`/media/${encodeURIComponent(assetId)}/process?queued=true`, { method: 'POST' })
}

export async function uploadReferenceAsset(formData: FormData): Promise<ReferenceAsset> {
  return apiRequest<ReferenceAsset>('/reference-assets', { method: 'POST', body: formData })
}

export async function listReferenceAssets(projectId: string): Promise<ReferenceAsset[]> {
  return apiRequest<ReferenceAsset[]>(`/reference-assets?project_id=${encodeURIComponent(projectId)}`)
}

export async function uploadContract(formData: FormData): Promise<ContractRecord> {
  return apiRequest<ContractRecord>('/contracts/upload', { method: 'POST', body: formData })
}

export async function listContracts(projectId: string): Promise<ContractRecord[]> {
  return apiRequest<ContractRecord[]>(`/contracts?project_id=${encodeURIComponent(projectId)}`)
}

export async function analyzeContract(contractId: string): Promise<ContractRecord> {
  return apiRequest<ContractRecord>(`/contracts/${contractId}/analyze`, { method: 'POST' })
}

export async function confirmContract(
  contractId: string,
  payload: {
    clauses: Array<{
      clause_id: string
      review_status: 'confirmed' | 'corrected'
      clause_type?: string | null
      parties?: string[] | null
      owner?: string | null
      licence_type?: string | null
      duration?: string | null
      territory?: string | null
      start_date?: string | null
      end_date?: string | null
      exclusivity?: string | null
      permitted_media?: string[] | null
      commercial_rights?: boolean | null
      modification_rights?: boolean | null
      attribution?: string | null
      restrictions?: string | null
      renewal_termination?: string | null
      text_span?: string | null
    }>
    confirm_all_remaining: boolean
  },
): Promise<ContractRecord> {
  return apiRequest<ContractRecord>(`/contracts/${contractId}/confirm`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function retryContractKbSync(contractId: string): Promise<ContractRecord> {
  return apiRequest<ContractRecord>(`/contracts/${encodeURIComponent(contractId)}/kb-sync`, {
    method: 'POST',
  })
}

export async function verifyRights(payload: {
  element_clauses: Record<string, string[]>
  project_id: string
  asset_id: string
  territories: string[]
  platforms: string[]
  publication_date?: string | null
  commercial?: boolean
  modification_planned?: boolean
  distribution_channels: string[]
}): Promise<VerificationResult> {
  return apiRequest<VerificationResult>('/rights/verify', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listVerifications(projectId: string): Promise<VerificationResult[]> {
  return apiRequest<VerificationResult[]>(`/rights?project_id=${encodeURIComponent(projectId)}`)
}

export async function submitFlagDecision(
  requestId: string,
  payload: { conflict_id: string; decision: 'confirmed' | 'dismissed'; note?: string },
): Promise<VerificationResult> {
  return apiRequest<VerificationResult>(`/rights/${requestId}/decision`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function analyzeAudienceFile(formData: FormData): Promise<AudienceInsight> {
  return apiRequest<AudienceInsight>('/audience/analyze', { method: 'POST', body: formData })
}

export async function analyzeAudienceJson(payload: {
  asset_id?: string
  project_id: string
  title?: string
  source: 'youtube' | 'inline'
  youtube_url_or_id?: string
  comments?: Array<{ id?: string; text: string; likes?: number; timestamp?: string }>
}): Promise<AudienceInsight> {
  return apiRequest<AudienceInsight>('/audience/analyze', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listAudienceInsights(projectId: string): Promise<AudienceInsight[]> {
  return apiRequest<AudienceInsight[]>(`/audience?project_id=${encodeURIComponent(projectId)}`)
}

export async function askRagChat(payload: {
  project_id: string
  query: string
  top_k?: number
  source_type?: string
  confidential?: boolean
}): Promise<RagChatResult> {
  return apiRequest<RagChatResult>('/ai/chat', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listKbChunks(projectId: string): Promise<KBChunkItem[]> {
  return apiRequest<KBChunkItem[]>(`/kb/chunks?project_id=${encodeURIComponent(projectId)}`)
}

export async function indexKbSource(payload: {
  project_id: string
  source_type?: string
  source_id: string
  text: string
  content_id?: string
  document_type?: string
  confidential?: boolean
}): Promise<{ indexed_chunks: number; embedding_model: string | null; embedding_host: string | null }> {
  return apiRequest('/kb/index', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function generateReport(payload: {
  asset_id?: string
  verification_request_id?: string
  insight_id?: string
  project_id: string
  report_type: 'rights' | 'audience' | 'combined'
  format: 'pdf' | 'docx'
  title?: string
}): Promise<ReportItem> {
  return apiRequest<ReportItem>('/reports/generate', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listReports(projectId: string): Promise<ReportItem[]> {
  return apiRequest<ReportItem[]>(`/reports?project_id=${encodeURIComponent(projectId)}`)
}

export async function downloadReportFile(reportId: string, filename: string): Promise<void> {
  const blob = await apiDownload(`/reports/${encodeURIComponent(reportId)}/download`)
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

async function apiDownload(path: string): Promise<Blob> {
  const token = getStoredToken()
  const headers = new Headers()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { headers })
    if (response.status === 401 && await refreshStoredSession()) {
      headers.set('Authorization', `Bearer ${getStoredToken()}`)
      response = await fetch(`${API_BASE_URL}${path}`, { headers })
      if (response.status === 401) notifySessionExpired()
    } else if (response.status === 401) {
      notifySessionExpired()
    }
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(
      'Unable to download this file because the MediaGuard AI backend could not be reached.',
      0,
    )
  }
  if (!response.ok) {
    let message = `Download failed (${response.status})`
    try {
      message = extractErrorMessage(await response.json(), message)
    } catch {
      // Keep the status-based download error.
    }
    throw new ApiError(message, response.status)
  }
  return response.blob()
}

export async function getAdminProviders(): Promise<{
  embedding_policy: Record<string, unknown>
  capabilities: CapabilityHealth[]
}> {
  return apiRequest('/admin/providers')
}

export async function probeAdminProviders(): Promise<{
  results: Array<{
    capability: string
    provider: string
    model: string
    healthy: boolean
    detail: string
  }>
}> {
  return apiRequest('/admin/providers/probe', { method: 'POST' })
}

export async function overrideAdminProvider(
  capability: string,
  payload: {
    disable_providers?: string[]
    enable_providers?: string[]
    force_provider?: string | null
    clear_force?: boolean
    reset_circuits?: boolean
  },
): Promise<unknown> {
  return apiRequest(`/admin/providers/${encodeURIComponent(capability)}/override`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listAdminUsers(limit = 50, offset = 0): Promise<{ items: UserProfile[]; total: number; limit: number; offset: number }> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  return apiRequest(`/admin/users?${query.toString()}`)
}

export async function listAdminAuditLogs(limit = 50, offset = 0, search = ''): Promise<AdminAuditLogsResponse> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  if(search.trim()) query.set('search',search.trim())
  return apiRequest(`/admin/audit-logs?${query.toString()}`)
}

export async function updateAdminUser(
  userId: string,
  payload: { role?: UserRole; is_active?: boolean },
): Promise<UserProfile> {
  return apiRequest(`/admin/users/${userId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}
