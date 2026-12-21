import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { getAudienceHistory, analyzeAudienceFile, analyzeAudienceJson, listAudienceInsights, type AudienceInsight } from '../lib/api'
import { AudienceModulePanel } from './AudienceModulePanel'

vi.mock('../lib/api', () => ({
  analyzeAudienceFile: vi.fn(),
  analyzeAudienceJson: vi.fn(),
  listAudienceInsights: vi.fn(),
  getAudienceHistory: vi.fn(async () => []),
  listMedia: vi.fn(async () => []),
}))

const insight: AudienceInsight = {
  content_id: 'content-1',
  insight_id: 'insight-1',
  project_id: 'project-1',
  platform: 'csv',
  external_content_id: 'upload-1',
  title: 'Launch comments',
  source: 'csv',
  period: 'uploaded-batch',
  dataset_size: 12,
  total_comments: 12,
  overall_sentiment: 'Positive',
  sentiment_counts: { positive: 6, negative: 3, neutral: 3 },
  sentiment_distribution: { positive: 50, neutral: 25, negative: 25 },
  positive_themes: ['music'],
  negative_themes: ['pacing'],
  trending_topics: ['music', 'trailer'],
  common_questions: ['When is the release?'],
  audience_interests: ['behind-the-scenes features'],
  recommendations: ['Publish a follow-up featurette'],
  topics: ['music', 'trailer'],
  aspects: [{ aspect: 'music', sentiment: 'positive', mention_count: 5 }],
  trend: [{ date: '2026-01-01', positive: 6, neutral: 3, negative: 3 }],
  complaints: ['Audio was too quiet'],
  suggestions: ['Add subtitles'],
  sample_comment_ids: ['comment-1'],
  language_mix: { en: 70, hi: 20, te: 10 },
  summary: 'The response is mostly positive.',
  limitations: 'English, Telugu, and Hindi samples are limited.',
  comments_preview: [{
    id: 'comment-1',
    text: 'Great trailer',
    language: 'en',
    sentiment: 'positive',
    sentiment_score: 0.9,
    likes: 4,
    is_spam: false,
    is_duplicate: false,
    source: 'csv',
  }],
  audit: { provider: 'local', model: 'xlm-r-local', host: 'localhost', degraded: false },
  created_at: '2026-01-01T00:00:00Z',
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(analyzeAudienceFile).mockResolvedValue(insight)
  vi.mocked(analyzeAudienceJson).mockResolvedValue(insight)
})
afterEach(() => cleanup())

describe('AudienceModulePanel', () => {
  it('compares distinct snapshots and separates video and comment likes', async () => {
    const engagement = { video_views: 20, video_likes: 0, comment_likes: 7, like_rate: 0 }
    vi.mocked(listAudienceInsights).mockResolvedValue([{...insight, engagement}])
    vi.mocked(getAudienceHistory).mockResolvedValueOnce([60, 40].map((positive, i) => ({
      content_id: String(i), date: '2026-01-0' + (2-i), dataset_size: 50,
      sentiment: {positive, negative: 100-positive}, topics: [], engagement
    })))
    render(<MemoryRouter><AudienceModulePanel projectId="project-1" /></MemoryRouter>)
    expect(await screen.findByText('Latest change +20.0 percentage points')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Compare distinct imports'), { target: { value: 'negative' } })
    expect(screen.getByText('Latest change -20.0 percentage points')).toBeInTheDocument()
    expect(screen.getByText('Video likes').parentElement).toHaveTextContent('0')
    expect(screen.getByText('Likes on valid comments').parentElement).toHaveTextContent('7')
  })

  it('shows loading, then empty state when no analyses exist', async () => {
    vi.mocked(listAudienceInsights).mockResolvedValue([])
    render(<MemoryRouter><AudienceModulePanel projectId="project-1" /></MemoryRouter>)

    expect(screen.getByRole('status')).toHaveTextContent('Loading audience analyses')
    expect(await screen.findByText('Import a CSV/JSON file or YouTube video to view insights.')).toBeInTheDocument()
  })

  it('renders only sentiment and audience fields returned by the backend', async () => {
    vi.mocked(listAudienceInsights).mockResolvedValue([insight])
    render(<MemoryRouter><AudienceModulePanel projectId="project-1" /></MemoryRouter>)

    expect((await screen.findAllByText('Launch comments')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('Common Aspects').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Reported Complaints').length).toBeGreaterThan(0)
    expect(screen.getByText('Audio was too quiet')).toBeInTheDocument()
    expect(screen.getByText('Audience Suggestions')).toBeInTheDocument()
    expect(screen.getByText('Add subtitles')).toBeInTheDocument()
    expect(screen.getByText(/Engagement totals are not provided/)).toBeInTheDocument()
  })

  it('submits pasted comments and displays structured AI results in the page', async () => {
    const firstResult: AudienceInsight = {
      ...insight,
      title: 'Pasted audience feedback',
      dataset_size: 2,
      total_comments: 2,
      overall_sentiment: 'Mixed',
      sentiment_counts: { positive: 1, negative: 1, neutral: 0 },
      sentiment_distribution: { positive: 50, negative: 50, neutral: 0 },
      positive_themes: ['visual effects'],
      negative_themes: ['audio mix'],
      trending_topics: ['launch trailer'],
      common_questions: ['When will it release?'],
      audience_interests: ['more character stories'],
      recommendations: ['Improve dialogue clarity'],
      summary: 'Viewers liked the visual effects but criticized the audio mix.',
    }
    const secondResult: AudienceInsight = {
      ...firstResult,
      title: 'Updated audience feedback',
      summary: 'The latest batch is mostly positive.',
      overall_sentiment: 'Positive',
    }
    vi.mocked(listAudienceInsights).mockResolvedValue([])
    vi.mocked(analyzeAudienceJson)
      .mockResolvedValueOnce(firstResult)
      .mockResolvedValueOnce(secondResult)
    render(<MemoryRouter><AudienceModulePanel projectId="project-1" /></MemoryRouter>)

    const commentsInput = screen.getByLabelText('Comments (up to 500)')
    fireEvent.change(commentsInput, {
      target: { value: 'The effects look amazing!\nThe dialogue is hard to hear.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Analyze pasted comments' }))

    const firstCard = await screen.findByRole('region', { name: 'Latest audience analysis' })
    expect(firstCard).toHaveTextContent('2 comments submitted · 2 valid comments analyzed')
    expect(firstCard).toHaveTextContent('Mixed')
    expect(firstCard).toHaveTextContent('1 comment')
    expect(firstCard).toHaveTextContent('50%')
    expect(firstCard).toHaveTextContent('visual effects')
    expect(firstCard).toHaveTextContent('audio mix')
    expect(firstCard).toHaveTextContent('When will it release?')
    expect(firstCard).toHaveTextContent('Improve dialogue clarity')
    expect(analyzeAudienceJson).toHaveBeenNthCalledWith(1, {
      project_id: 'project-1',
      title: 'Pasted YouTube comments',
      source: 'inline',
      comments: [
        { id: 'pasted-1', text: 'The effects look amazing!' },
        { id: 'pasted-2', text: 'The dialogue is hard to hear.' },
      ],
    })

    fireEvent.change(commentsInput, { target: { value: 'The new episode was excellent.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Analyze pasted comments' }))
    await waitFor(() => {
      expect(screen.getByRole('region', { name: 'Latest audience analysis' })).toHaveTextContent(
        'Updated audience feedback',
      )
    })
    expect(screen.getByRole('region', { name: 'Latest audience analysis' })).toHaveTextContent(
      'The latest batch is mostly positive.',
    )
  })

  it('rejects empty pasted comments without calling the analysis API', async () => {
    vi.mocked(listAudienceInsights).mockResolvedValue([])
    render(<MemoryRouter><AudienceModulePanel projectId="project-1" /></MemoryRouter>)

    fireEvent.click(screen.getByRole('button', { name: 'Analyze pasted comments' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Paste at least one non-empty comment to analyze.',
    )
    expect(analyzeAudienceJson).not.toHaveBeenCalled()
  })

  it('offers retry after an audience history load failure', async () => {
    vi.mocked(listAudienceInsights)
      .mockRejectedValueOnce(new Error('Audience service unavailable'))
      .mockResolvedValueOnce([])
    render(<MemoryRouter><AudienceModulePanel projectId="project-1" /></MemoryRouter>)

    expect(await screen.findByRole('alert')).toHaveTextContent('Audience service unavailable')
    fireEvent.click(screen.getByRole('button', { name: 'Retry loading analyses' }))

    expect(await screen.findByText('Import a CSV/JSON file or YouTube video to view insights.')).toBeInTheDocument()
  })
})
