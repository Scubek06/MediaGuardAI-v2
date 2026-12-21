type WorkflowStatusGroup =
  | 'pending'
  | 'processing'
  | 'completed'
  | 'failed'
  | 'degraded'
  | 'review'
  | 'neutral'

function normalizeStatus(status: string): string {
  return status.trim().toLowerCase().replace(/[\s-]+/g, '_')
}

function groupStatus(status: string): WorkflowStatusGroup {
  const normalized = normalizeStatus(status)
  if (['pending', 'queued', 'registered', 'uploaded'].includes(normalized)) return 'pending'
  if (['running', 'processing', 'syncing', 'indexing'].includes(normalized)) return 'processing'
  if (['completed', 'complete', 'confirmed', 'corrected', 'dismissed', 'healthy', 'active'].includes(normalized) || normalized.startsWith('clear_based')) return 'completed'
  if (['failed', 'error', 'unavailable', 'unhealthy', 'disabled'].includes(normalized)) return 'failed'
  if (['degraded', 'unconfigured'].includes(normalized)) return 'degraded'
  if (
    ['open', 'extracted', 'extracted_pending_review', 'pending_review', 'potential_conflict', 'restricted', 'expired_licence', 'missing_information', 'needs_review'].includes(normalized)
  ) return 'review'
  return 'neutral'
}

function displayStatus(status: string, group: WorkflowStatusGroup): string {
  if (group === 'review') {
    const label = status.trim().replaceAll('_', ' ')
    return `${label.charAt(0).toUpperCase()}${label.slice(1)} · requires human review`
  }
  const label = status.trim().replaceAll('_', ' ')
  const formatted = `${label.charAt(0).toUpperCase()}${label.slice(1)}`
  const normalized = normalizeStatus(status)
  if (group === 'pending' && normalized !== 'pending') return `${formatted} · pending`
  if (group === 'processing' && normalized !== 'processing') return `${formatted} · processing`
  if (group === 'failed' && normalized !== 'failed') return `${formatted} · failed`
  if (group === 'degraded' && normalized !== 'degraded') return `${formatted} · degraded`
  return formatted
}

export function WorkflowStatus({ status, className = '' }: { status: string; className?: string }) {
  const group = groupStatus(status)
  return (
    <span className={`status-chip workflow-status status-${group} ${className}`.trim()}>
      {displayStatus(status, group)}
    </span>
  )
}
