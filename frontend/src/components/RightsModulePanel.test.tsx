import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  analyzeContract,
  confirmContract,
  listContracts,
  listMedia,
  listVerifications,
  retryContractKbSync,
  submitFlagDecision,
  uploadContract,
  verifyRights,
  type ContractRecord,
  type MediaAsset,
} from '../lib/api'
import { RightsModulePanel } from './RightsModulePanel'

vi.mock('../lib/api', () => ({
  analyzeContract: vi.fn(),
  confirmContract: vi.fn(),
  listContracts: vi.fn(),
  listMedia: vi.fn(),
  listVerifications: vi.fn(),
  retryContractKbSync: vi.fn(),
  submitFlagDecision: vi.fn(),
  uploadContract: vi.fn(),
  verifyRights: vi.fn(),
}))

const contract = {
  id: 'contract-1',
  project_id: 'project-1',
  title: 'Sample licence',
  filename: 'licence.pdf',
  document_type: 'licence',
  extraction_method: 'local',
  page_count: 1,
  confidential: true,
  status: 'extracted_pending_review',
  parties: [],
  kb_sync_status: 'pending_review',
  kb_sync_error: null,
  kb_synced_at: null,
  extracted_text_preview: '',
  clauses: [
    {
      clause_id: 'clause-1',
      document_id: 'contract-1',
      clause_type: 'territory',
      clause_text: 'Worldwide use',
      parties: ['Studio'],
      owner: 'Studio',
      licence_type: 'sync',
      territory: 'Worldwide',
      duration: null,
      start_date: null,
      end_date: null,
      exclusivity: null,
      permitted_media: ['video'],
      commercial_rights: true,
      modification_rights: null,
      attribution: null,
      restrictions: null,
      renewal_termination: null,
      source_page: 1,
      text_span: 'Worldwide use',
      extraction_confidence: 0.9,
      review_status: 'extracted',
      provider: 'local',
      model: 'test',
      degraded: false,
    },
  ],
  audit: { provider: 'local', model: 'test', host: 'localhost', degraded: false },
  created_at: '2026-01-01T00:00:00Z',
} satisfies ContractRecord

const mediaAsset: MediaAsset = {
  id: 'media-1',
  project_id: 'project-1',
  filename: 'campaign.mp4',
  file_type: 'mp4',
  mime_type: 'video/mp4',
  file_path: 'projects/project-1/campaign.mp4',
  source_url: null,
  checksum_sha256: 'checksum',
  file_size_bytes: 10,
  confidential: false,
  status: 'completed',
  technical_metadata: {},
  content_profile: {},
  project_metadata: { title: 'Campaign video' },
  transcripts: [],
  scenes: [],
  similarity_matches: [],
  audit: { provider: 'local', model: 'test', host: 'localhost', degraded: false },
  task_id: null,
  created_at: '2026-01-01T00:00:00Z',
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(listMedia).mockResolvedValue([])
  vi.mocked(listVerifications).mockResolvedValue([])
})
afterEach(() => cleanup())

describe('RightsModulePanel contract review', () => {
  it('hides contract review actions from producer-role users', async () => {
    vi.mocked(listContracts).mockResolvedValue([contract])
    render(<MemoryRouter><RightsModulePanel projectId="project-1" userRole="producer" /></MemoryRouter>)

    await screen.findByText('Sample licence')
    expect(screen.queryByText('Review or correct')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm all extracted clauses' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm clause' })).not.toBeInTheDocument()
  })

  it('submits reviewer corrections and displays Knowledge Base sync status', async () => {
    const updated = {
      ...contract,
      status: 'confirmed',
      kb_sync_status: 'synced',
      clauses: [
        {
          ...contract.clauses[0],
          territory: 'Canada',
          review_status: 'corrected',
        },
      ],
    } satisfies ContractRecord
    vi.mocked(listContracts).mockResolvedValueOnce([contract]).mockResolvedValueOnce([updated])
    vi.mocked(confirmContract).mockResolvedValue(updated)

    render(<MemoryRouter><RightsModulePanel projectId="project-1" userRole="rights_officer" /></MemoryRouter>)
    await screen.findByText('Sample licence')
    fireEvent.click(screen.getByText('Review or correct'))
    fireEvent.change(screen.getByLabelText('Territory'), { target: { value: 'Canada' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save corrections & approve clause' }))

    await waitFor(() => {
      expect(confirmContract).toHaveBeenCalledWith('contract-1', {
        clauses: [
          expect.objectContaining({
            clause_id: 'clause-1',
            review_status: 'corrected',
            territory: 'Canada',
            parties: ['Studio'],
            text_span: 'Worldwide use',
          }),
        ],
        confirm_all_remaining: false,
      })
    })
    expect(await screen.findByText(/Approved clauses are synchronized/)).toBeInTheDocument()
    expect(analyzeContract).not.toHaveBeenCalled()
    expect(uploadContract).not.toHaveBeenCalled()
    expect(retryContractKbSync).not.toHaveBeenCalled()
    expect(submitFlagDecision).not.toHaveBeenCalled()
    expect(verifyRights).not.toHaveBeenCalled()
  })

  it('shows renewal warnings and compares two clause versions', async () => {
    vi.mocked(listContracts).mockResolvedValue([{...contract, clauses: [
      {...contract.clauses[0], end_date: '2001-01-01', review_status:'confirmed'},
    ]}, {...contract, id:'revised', title:'Amendment two', clauses:[
      {...contract.clauses[0],text_span:'Canada only', clause_id:'new'}
    ]}])
    render(<MemoryRouter><RightsModulePanel projectId="project-1" userRole="producer" /></MemoryRouter>)
    expect(await screen.findByText('Expired 2001-01-01')).toBeInTheDocument()
    fireEvent.click(screen.getByText('Compare contract versions'))
    fireEvent.change(screen.getByLabelText('Original document'),{target:{value:contract.id}})
    fireEvent.change(screen.getByLabelText('Amendment'),{target:{value:'revised'}})
    expect(screen.getByText('New or revised')).toBeInTheDocument()
  })

  it('hides rights decision controls from producer-role users', async () => {
    vi.mocked(listContracts).mockResolvedValue([])
    vi.mocked(listVerifications).mockResolvedValue([{
      request_id: 'request-1',
      project_id: 'project-1',
      asset_id: 'asset-1',
      overall_status: 'potential_conflict',
      explanation: 'A potential conflict requires review.',
      confidence: 0.7,
      decision_support_notice: 'This is decision support, not legal advice.',
      flags: [{
        flag_id: 'flag-1',
        request_id: 'request-1',
        asset_id: 'asset-1',
        clause_ids: ['clause-1'],
        flag_type: 'territory',
        severity: 'warning',
        evidence: { document_id: 'contract-1', page: 1, span: 'Worldwide use', media_timestamp: null },
        explanation: 'Review this territory term.',
        confidence_note: null,
        status: 'open',
        reviewer: null,
        decision_note: null,
        decision_time: null,
        provider: 'local',
        model: 'test',
        degraded: false,
      }],
      audit: { provider: 'local', model: 'test', host: 'localhost', degraded: false },
      created_at: '2026-01-01T00:00:00Z',
    }])

    render(<MemoryRouter><RightsModulePanel projectId="project-1" userRole="producer" /></MemoryRouter>)

    expect(await screen.findByText('A potential conflict requires review.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm flag' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Dismiss' })).not.toBeInTheDocument()
    expect(screen.getByText('Reviewer decisions require a rights officer or administrator.')).toBeInTheDocument()
  })

  it('navigates from a rights flag to its source clause', async () => {
    vi.mocked(listContracts).mockResolvedValue([contract])
    vi.mocked(listVerifications).mockResolvedValue([{
      request_id: 'request-2',
      project_id: 'project-1',
      asset_id: 'asset-1',
      overall_status: 'Potential conflict',
      explanation: 'A source clause should be reviewed.',
      confidence: 0.7,
      decision_support_notice: 'This is decision support, not legal advice.',
      flags: [{
        flag_id: 'flag-2',
        request_id: 'request-2',
        asset_id: 'asset-1',
        clause_ids: ['clause-1'],
        flag_type: 'territory_mismatch',
        severity: 'medium',
        evidence: { document_id: 'contract-1', page: 1, span: 'Worldwide use', media_timestamp: null },
        explanation: 'Check the referenced territory.',
        confidence_note: null,
        status: 'open',
        reviewer: null,
        decision_note: null,
        decision_time: null,
        provider: 'local',
        model: 'test',
        degraded: false,
      }],
      audit: { provider: 'local', model: 'test', host: 'localhost', degraded: false },
      created_at: '2026-01-01T00:00:00Z',
    }])

    render(<MemoryRouter><RightsModulePanel projectId="project-1" userRole="producer" /></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: 'View referenced clause · page 1' }))

    expect(document.getElementById('clause-clause-1')).toHaveFocus()
  })

  it('submits only approved grants explicitly linked to a detected element', async () => {
    vi.mocked(listContracts).mockResolvedValue([{ ...contract, clauses: [
      { ...contract.clauses[0], review_status: 'corrected' },
      { ...contract.clauses[0], clause_id: 'pending', text_span: 'Unreviewed draft' },
    ] }])
    vi.mocked(listMedia).mockResolvedValue([{ ...mediaAsset, content_profile: {
      detected_elements: [{ asset_id: 'clip', asset_type: 'footage', description: 'Opening scene',
        source_module: 'media', confidence: 0.95 }],
    } }])
    render(<MemoryRouter><RightsModulePanel projectId="project-1" userRole="producer" /></MemoryRouter>)
    await screen.findByRole('option', { name: /Campaign video/ })
    fireEvent.change(screen.getByLabelText('Target media asset'), { target: { value: 'media-1' } })
    expect(screen.queryByRole('checkbox', { name: /Unreviewed draft/ })).toBeNull()
    const grant = screen.getByRole('checkbox', { name: /Worldwide use/ })
    expect(grant).not.toBeChecked()
    fireEvent.click(grant)
    fireEvent.click(screen.getByRole('button', { name: 'Run rights verification' }))
    await waitFor(() => expect(verifyRights).toHaveBeenCalledWith(expect.objectContaining({
      element_clauses: { clip: ['clause-1'] },
    })))
  })

  it('selects the related media asset passed through project navigation', async () => {
    vi.mocked(listContracts).mockResolvedValue([])
    vi.mocked(listMedia).mockResolvedValue([mediaAsset])
    vi.mocked(listVerifications).mockResolvedValue([])

    render(
      <MemoryRouter initialEntries={[{
        pathname: '/projects/project-1/rights',
        state: { focusAssetId: 'media-1' },
      }]}>
        <RightsModulePanel projectId="project-1" userRole="producer" />
      </MemoryRouter>,
    )

    await waitFor(() => expect(screen.getByLabelText('Target media asset')).toHaveValue('media-1'))
  })
})
