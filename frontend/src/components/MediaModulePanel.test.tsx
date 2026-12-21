import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import {
  getMediaAsset,
  getMediaSimilarity,
  listMedia,
  listReferenceAssets,
  uploadMedia,
  type MediaAsset,
} from '../lib/api'
import { MediaModulePanel } from './MediaModulePanel'
import { NotificationProvider } from './NotificationProvider'

vi.mock('../lib/api', () => ({
  getMediaAsset: vi.fn(),
  getMediaSimilarity: vi.fn(),
  getTaskStatus: vi.fn(),
  listMedia: vi.fn(),
  listReferenceAssets: vi.fn(),
  processMedia: vi.fn(),
  uploadMedia: vi.fn(),
  uploadReferenceAsset: vi.fn(),
}))

const asset: MediaAsset = {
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

function NavigationTarget() {
  const location = useLocation()
  const state = location.state as { focusAssetId?: string } | null
  return <p>Rights asset: {state?.focusAssetId ?? 'missing'}</p>
}

describe('MediaModulePanel workflow navigation', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(listMedia).mockResolvedValue([asset])
    vi.mocked(listReferenceAssets).mockResolvedValue([])
    vi.mocked(getMediaAsset).mockResolvedValue(asset)
    vi.mocked(getMediaSimilarity).mockResolvedValue({
      asset_id: asset.id,
      disclaimer: 'Indicator only.',
      matches: [],
    })
  })

  afterEach(() => cleanup())

  it('opens rights verification with the selected media asset in project context', async () => {
    render(
      <MemoryRouter initialEntries={['/projects/project-1/media']}>
        <NotificationProvider>
          <Routes>
            <Route path="/projects/:projectId/media" element={<MediaModulePanel projectId="project-1" />} />
            <Route path="/projects/:projectId/rights" element={<NavigationTarget />} />
          </Routes>
        </NotificationProvider>
      </MemoryRouter>,
    )

    fireEvent.click(await screen.findByRole('link', { name: 'Verify rights' }))

    expect(await screen.findByText('Rights asset: media-1')).toBeInTheDocument()
  })

  it('shows the uploaded image preview, metadata, and visual summary', async () => {
    const imageAsset: MediaAsset = {
      ...asset,
      id: 'image-1',
      filename: 'poster.png',
      file_type: 'image',
      mime_type: 'image/png',
      status: 'processed',
      file_size_bytes: 10,
      technical_metadata: { resolution: '640x480' },
      summary: 'A campaign poster with a bicycle against a city wall.',
      analysis_status: 'completed',
      content_profile: {
        summary: 'A campaign poster with a bicycle against a city wall.',
        summary_basis: 'full_image',
        summary_status: 'completed',
        analysis_status: 'completed',
        vision_invoked: true,
      },
    }
    vi.mocked(listMedia).mockResolvedValueOnce([]).mockResolvedValue([imageAsset])
    vi.mocked(getMediaAsset).mockResolvedValue(imageAsset)
    vi.mocked(uploadMedia).mockResolvedValue(imageAsset)
    const originalCreate = Object.getOwnPropertyDescriptor(URL, 'createObjectURL')
    const originalRevoke = Object.getOwnPropertyDescriptor(URL, 'revokeObjectURL')
    const createObjectURL = vi.fn().mockReturnValue('blob:poster-preview')
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: createObjectURL })
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() })

    try {
      render(
        <MemoryRouter initialEntries={['/projects/project-1/media']}>
          <NotificationProvider>
            <MediaModulePanel projectId="project-1" />
          </NotificationProvider>
        </MemoryRouter>,
      )
      fireEvent.change(screen.getByLabelText('Content title *'), {
        target: { value: 'Campaign poster' },
      })
      const file = new File(['fake-image'], 'poster.png', { type: 'image/png' })
      fireEvent.change(screen.getByLabelText(/Media file/), { target: { files: [file] } })
      fireEvent.click(screen.getByRole('button', { name: 'Upload or register media' }))

      expect(uploadMedia).toHaveBeenCalledOnce()
      expect(await screen.findByRole('img', { name: 'Preview of poster.png' })).toBeInTheDocument()
      expect(screen.getByText('A campaign poster with a bicycle against a city wall.')).toBeInTheDocument()
      expect(screen.getAllByText('640x480')).toHaveLength(1)
      expect(screen.getByText('10 B')).toBeInTheDocument()
      expect(
        screen.getByText('Uploaded "Campaign video" and generated its media summary.'),
      ).toBeInTheDocument()
      expect(screen.queryByText(/Media analysis is queued/)).not.toBeInTheDocument()
      expect(createObjectURL).toHaveBeenCalledWith(file)
    } finally {
      cleanup()
      if (originalCreate) Object.defineProperty(URL, 'createObjectURL', originalCreate)
      else Reflect.deleteProperty(URL, 'createObjectURL')
      if (originalRevoke) Object.defineProperty(URL, 'revokeObjectURL', originalRevoke)
      else Reflect.deleteProperty(URL, 'revokeObjectURL')
    }
  })

  it('shows a video preview and explicitly labels its sampled-frame summary', async () => {
    const videoAsset: MediaAsset = {
      ...asset,
      id: 'video-1',
      filename: 'sample.mp4',
      file_type: 'video',
      mime_type: 'video/mp4',
      status: 'processed',
      file_size_bytes: 3,
      technical_metadata: { duration_seconds: 95, resolution: '1920x1080' },
      summary: 'A presenter demonstrates a new camera.',
      analysis_status: 'completed',
      sampled_frames_notice: 'Summary uses 3 sampled frames; the full video was not analyzed.',
      content_profile: {
        summary: 'A presenter demonstrates a new camera.',
        summary_basis: 'sampled_frames',
        sampled_frames_notice: 'Summary uses 3 sampled frames; the full video was not analyzed.',
        summary_status: 'completed',
        analysis_status: 'completed',
        vision_invoked: true,
      },
    }
    vi.mocked(listMedia).mockResolvedValueOnce([]).mockResolvedValue([videoAsset])
    vi.mocked(getMediaAsset).mockResolvedValue(videoAsset)
    vi.mocked(uploadMedia).mockResolvedValue(videoAsset)
    const originalCreate = Object.getOwnPropertyDescriptor(URL, 'createObjectURL')
    const originalRevoke = Object.getOwnPropertyDescriptor(URL, 'revokeObjectURL')
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      value: vi.fn().mockReturnValue('blob:video-preview'),
    })
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() })

    try {
      render(
        <MemoryRouter initialEntries={['/projects/project-1/media']}>
          <NotificationProvider>
            <MediaModulePanel projectId="project-1" />
          </NotificationProvider>
        </MemoryRouter>,
      )
      fireEvent.change(screen.getByLabelText('Content title *'), {
        target: { value: 'Camera demonstration' },
      })
      const file = new File(['mp4'], 'sample.mp4', { type: 'video/mp4' })
      fireEvent.change(screen.getByLabelText(/Media file/), { target: { files: [file] } })
      fireEvent.click(screen.getByRole('button', { name: 'Upload or register media' }))

      expect(uploadMedia).toHaveBeenCalledOnce()
      expect(await screen.findByText('A presenter demonstrates a new camera.')).toBeInTheDocument()
      expect(document.querySelector('video[aria-label="Preview of sample.mp4"]')).toBeInTheDocument()
      expect(screen.getByText('1:35')).toBeInTheDocument()
      expect(screen.getByText('Summary uses 3 sampled frames; the full video was not analyzed.')).toBeInTheDocument()
    } finally {
      cleanup()
      if (originalCreate) Object.defineProperty(URL, 'createObjectURL', originalCreate)
      else Reflect.deleteProperty(URL, 'createObjectURL')
      if (originalRevoke) Object.defineProperty(URL, 'revokeObjectURL', originalRevoke)
      else Reflect.deleteProperty(URL, 'revokeObjectURL')
    }
  })

  it('clears a previously selected summary while a new upload is processing', async () => {
    const existingAsset: MediaAsset = {
      ...asset,
      id: 'existing-image',
      filename: 'existing.png',
      file_type: 'image',
      mime_type: 'image/png',
      summary: 'Summary for the previously selected image.',
      analysis_status: 'completed',
      content_profile: {
        summary: 'Summary for the previously selected image.',
        summary_status: 'completed',
      },
    }
    vi.mocked(listMedia).mockResolvedValue([existingAsset])
    vi.mocked(getMediaAsset).mockResolvedValue(existingAsset)
    vi.mocked(uploadMedia).mockImplementation(() => new Promise<MediaAsset>(() => {}))

    render(
      <MemoryRouter initialEntries={['/projects/project-1/media']}>
        <NotificationProvider>
          <MediaModulePanel projectId="project-1" />
        </NotificationProvider>
      </MemoryRouter>,
    )
    expect(await screen.findByText('Summary for the previously selected image.')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Content title *'), {
      target: { value: 'New image' },
    })
    fireEvent.change(screen.getByLabelText(/Media file/), {
      target: { files: [new File(['new-image'], 'new.png', { type: 'image/png' })] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Upload or register media' }))

    expect(screen.queryByText('Summary for the previously selected image.')).not.toBeInTheDocument()
  })
})
