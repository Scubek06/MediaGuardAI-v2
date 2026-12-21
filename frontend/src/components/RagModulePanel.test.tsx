import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import {
  askRagChat,
  listContracts,
  listKbChunks,
  retryContractKbSync,
  type ContractRecord,
  type KBChunkItem,
} from '../lib/api'
import { RagModulePanel } from './RagModulePanel'

vi.mock('../lib/api', () => ({
  askRagChat: vi.fn(),
  listContracts: vi.fn(),
  listKbChunks: vi.fn(),
  retryContractKbSync: vi.fn(),
}))

const failedContract = {
  id: 'contract-1',
  project_id: 'project-1',
  title: 'Sample licence',
  filename: 'licence.pdf',
  document_type: 'licence',
  extraction_method: 'local',
  page_count: 2,
  confidential: true,
  status: 'confirmed',
  parties: [],
  kb_sync_status: 'failed',
  kb_sync_error: 'Embedding provider unavailable',
  kb_synced_at: null,
  extracted_text_preview: '',
  clauses: [
    {
      clause_id: 'clause-1',
      document_id: 'contract-1',
      clause_type: 'territory',
      clause_text: 'Worldwide use',
      parties: [],
      owner: null,
      licence_type: null,
      territory: 'Worldwide',
      duration: null,
      start_date: null,
      end_date: null,
      exclusivity: null,
      permitted_media: [],
      commercial_rights: true,
      modification_rights: null,
      attribution: null,
      restrictions: null,
      renewal_termination: null,
      source_page: 3,
      text_span: 'Worldwide use',
      extraction_confidence: 0.9,
      review_status: 'confirmed',
      provider: 'local',
      model: 'test',
      degraded: false,
    },
  ],
  audit: { provider: 'local', model: 'test', host: 'localhost', degraded: false },
  created_at: '2026-01-01T00:00:00Z',
} satisfies ContractRecord

const chunk = {
  id: 'chunk-1',
  source_type: 'contract_clause',
  source_id: 'contract-1',
  content_id: null,
  document_type: 'licence',
  confidential: true,
  metadata_json: {
    contract_title: 'Sample licence',
    contract_filename: 'licence.pdf',
    clause_id: 'clause-1',
    page_number: 3,
    review_status: 'confirmed',
  },
  source_title: 'Sample licence',
  source_filename: 'licence.pdf',
  clause_id: 'clause-1',
  page_number: 3,
  text_span: 'Worldwide use',
  review_status: 'confirmed',
  chunk_index: 0,
  text: 'Worldwide use',
  embedding_model: 'BAAI/bge-m3',
  embedding_host: 'local',
  embedded_at: '2026-01-01T00:00:00Z',
} satisfies KBChunkItem

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(listKbChunks).mockResolvedValue([chunk])
  vi.mocked(listContracts).mockResolvedValue([])
})
afterEach(() => cleanup())

  function ContractRouteProbe() {
    const location = useLocation()
    const state = location.state as { focusContractId?: string; focusClauseId?: string } | null
    return <p>Source clause: {state?.focusContractId}/{state?.focusClauseId}</p>
  }

describe('RagModulePanel contract evidence', () => {
  it('explains sync retry permissions to users without the reviewer role', async () => {
    vi.mocked(listContracts).mockResolvedValue([failedContract])
    render(<RagModulePanel projectId="project-1" userRole="producer" />)

    expect(await screen.findAllByText('Sample licence')).toHaveLength(2)
    expect(screen.queryByRole('button', { name: 'Retry sync' })).not.toBeInTheDocument()
    expect(screen.getByText('Retry requires a rights officer or admin.')).toBeInTheDocument()
  })

  it('shows contract source references and retries failed synchronization', async () => {
    const syncedContract = { ...failedContract, kb_sync_status: 'synced', kb_sync_error: null }
    vi.mocked(listContracts)
      .mockResolvedValueOnce([failedContract])
      .mockResolvedValueOnce([syncedContract])
    vi.mocked(retryContractKbSync).mockResolvedValue(syncedContract)

    render(<RagModulePanel projectId="project-1" userRole="rights_officer" />)

    expect(await screen.findAllByText('Sample licence')).toHaveLength(2)
    expect(screen.getByText('Page 3')).toBeInTheDocument()
    expect(screen.getByText('Review: confirmed')).toBeInTheDocument()
    expect(screen.getByText('Embedding provider unavailable')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Retry sync' }))
    await waitFor(() => {
      expect(retryContractKbSync).toHaveBeenCalledWith('contract-1')
    })
    expect(
      await screen.findByText('Knowledge Base synchronization completed for "Sample licence".'),
    ).toBeInTheDocument()
  })

  it('opens the returned contract and clause citation in the same project', async () => {
    vi.mocked(askRagChat).mockResolvedValue({
      project_id: 'project-1',
      query: 'Where is this clause?',
      answer: 'The source evidence is shown below.',
      insufficient_evidence: false,
      cited_sources: [{
        chunk_id: 'chunk-123',
        source_type: 'contract_clause',
        source_id: 'contract-1',
        content_id: null,
        document_type: 'licence',
        text: 'Worldwide use',
        score: 0.9,
        embedding_model: 'test',
        embedding_host: 'local',
        confidential: false,
        metadata_json: {
          contract_id: 'contract-1',
          contract_title: 'Sample licence',
          clause_id: 'clause-1',
          page_number: 2,
          review_status: 'confirmed',
        },
      }],
      recommendations: [],
      retrieval_audit: { embedding_model: 'test', embedding_host: 'local', degraded: false },
      generation_audit: {
        provider: 'local',
        model: 'test',
        host: 'localhost',
        degraded: false,
      },
    })

    render(
      <MemoryRouter initialEntries={['/projects/project-1/knowledge-base']}>
        <Routes>
          <Route path="/projects/:projectId/knowledge-base" element={<RagModulePanel projectId="project-1" />} />
          <Route path="/projects/:projectId/contracts" element={<ContractRouteProbe />} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.change(screen.getByRole('textbox', { name: /Question about contracts/ }), {
      target: { value: 'Where is this clause?' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Ask grounded AI' }))
    fireEvent.click(await screen.findByRole('link', { name: 'Open cited contract clause' }))

    expect(await screen.findByText('Source clause: contract-1/clause-1')).toBeInTheDocument()
  })
})
