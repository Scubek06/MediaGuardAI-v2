import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useParams } from 'react-router-dom'
import { createProject, listProjects } from '../lib/api'
import { ProjectsPage } from './WorkspacePages'

vi.mock('../lib/api', () => ({
  createProject: vi.fn(),
  getProjectHistory: vi.fn(),
  getTaskStatus: vi.fn(),
  listProjects: vi.fn(),
}))

vi.mock('./useSession', () => ({
  useSession: () => ({
    user: {
      id: 'user-1',
      email: 'producer@example.com',
      full_name: 'Media Producer',
      role: 'producer',
      is_active: true,
      created_at: '2026-01-01T00:00:00Z',
    },
  }),
}))

function ProjectRoute() {
  const { projectId } = useParams()
  return <p>Opened project {projectId}</p>
}

function renderProjectsPage() {
  return render(
    <MemoryRouter initialEntries={['/projects']}>
      <Routes>
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/projects/:projectId" element={<ProjectRoute />} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('ProjectsPage workflow', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(listProjects).mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 })
  })

  afterEach(() => cleanup())

  it('validates names and creates/navigates using the backend response', async () => {
    const created = {
      id: 'project-1',
      name: 'Spring campaign',
      description: null,
      owner_id: 'user-1',
      status: 'active',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    }
    vi.mocked(createProject).mockResolvedValue(created)
    renderProjectsPage()

    await screen.findByText('Your project list is empty')
    const projectName = screen.getByRole('textbox', { name: /Project name/ })
    fireEvent.change(projectName, { target: { value: '   ' } })
    fireEvent.submit(projectName.closest('form')!)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Project name must contain at least 2 non-space characters.',
    )
    expect(createProject).not.toHaveBeenCalled()

    fireEvent.change(projectName, { target: { value: ' Spring campaign ' } })
    fireEvent.submit(projectName.closest('form')!)
    await waitFor(() => expect(screen.getByText('Opened project project-1')).toBeInTheDocument())
    expect(createProject).toHaveBeenCalledWith({ name: 'Spring campaign', description: undefined })
  })
})
