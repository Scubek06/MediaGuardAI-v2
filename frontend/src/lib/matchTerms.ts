import type { ContractClause } from './api'
export function matchTerms(description: string, clause: ContractClause) {
  const words = description.toLowerCase().match(/[\p{L}\p{N}]{4,}/gu) ?? []
  const source = new Set(clause.text_span.toLowerCase().match(/[\p{L}\p{N}]+/gu))
  return [...new Set(words)].filter(w => !['this', 'with', 'image', 'from', 'that', 'scene', 'video'].includes(w) && source.has(w))
}

