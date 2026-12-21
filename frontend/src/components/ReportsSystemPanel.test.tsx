import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import {
  downloadReportFile,
  generateReport,
  getProjectHistory,
  getReport,
  listReports,
  type ProjectHistory,
  type ReportItem,
} from '../lib/api'
import { NotificationProvider } from './NotificationProvider'
import { ReportsSystemPanel } from './ReportsSystemPanel'

vi.mock('../lib/api', () => ({
  downloadReportFile: vi.fn(),
  generateReport: vi.fn(),
  getProjectHistory: vi.fn(),
  getReport: vi.fn(),
  listReports: vi.fn(),
  listMedia: vi.fn(async () => [{ id: "a", filename: "trailer.mp4" }]),
}))

const report: ReportItem = {
  id: 'report-1',
  project_id: 'project-1',
  report_type: 'combined',
  format: 'pdf',
  title: 'Project review',
  file_path: 'reports/report-1.pdf',
  download_url: '/api/reports/report-1/download',
  summary_json: { overall_status: 'Potential conflict', flags_count: 1, dataset_size: 12 },
  audit: { provider: 'local', model: 'test', host: 'localhost', degraded: false },
  created_at: '2026-01-01T00:00:00Z',
}

const history: ProjectHistory = {
  project_id: 'project-1',
  tasks: [{
    id: 'task-1',
    task_type: 'rights_verification',
    status: 'completed',
    progress: 100,
    status_message: 'Verification completed.',
    created_at: '2026-01-01T00:00:00Z',
  }],
  verifications: [],
  audience_insights: [],
  reports: [],
}

describe('ReportsSystemPanel traceability', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(listReports).mockResolvedValue([report])
    vi.mocked(getReport).mockResolvedValue(report)
    vi.mocked(getProjectHistory).mockResolvedValue(history)
    vi.mocked(downloadReportFile).mockResolvedValue()
  })

  afterEach(() => cleanup())

  it('loads report detail metadata, identifies its project and confirms download completion', async () => {
    render(
      <NotificationProvider>
        <MemoryRouter initialEntries={[{
          pathname: '/projects/project-1/reports',
          state: { reportType: 'audience' },
        }]}>
          <ReportsSystemPanel
            projectId="project-1"
            health={null}
            healthError={false}
            healthLoading={false}
            onRefreshHealth={vi.fn()}
          />
        </MemoryRouter>
      </NotificationProvider>,
    )

    expect(await screen.findByText('report-1')).toBeInTheDocument()
    expect(screen.getByText('project-1')).toBeInTheDocument()
    expect(screen.getByLabelText('Report scope')).toHaveValue('audience')
    await waitFor(() => expect(getReport).toHaveBeenCalledWith('report-1'))
    expect(screen.getByRole('link', { name: 'rights_verification' })).toHaveAttribute(
      'href',
      '/projects/project-1/rights',
    )

    fireEvent.click(screen.getByRole('button', { name: 'Download' }))
    expect(await screen.findByText('Download started for "Project review".')).toBeInTheDocument()
  })

  it('announces report generation only after the backend returns a report', async () => {
    vi.mocked(generateReport).mockResolvedValue(report)
    render(
      <NotificationProvider>
        <MemoryRouter>
          <ReportsSystemPanel
            projectId="project-1"
            health={null}
            healthError={false}
            healthLoading={false}
            onRefreshHealth={vi.fn()}
          />
        </MemoryRouter>
      </NotificationProvider>,
    )

    await screen.findByRole('option', { name: 'trailer.mp4' })
    fireEvent.change(screen.getByLabelText('Media included'), { target: { value: 'a' } })
    fireEvent.click(await screen.findByRole('button', { name: 'Generate & store report' }))

    expect(await screen.findByText('Generated PDF report "Project review".')).toBeInTheDocument()
    expect(generateReport).toHaveBeenCalledWith({
      asset_id: 'a',
      project_id: 'project-1',
      report_type: 'combined',
      format: 'pdf',
      title: undefined,
    })
  })
})
