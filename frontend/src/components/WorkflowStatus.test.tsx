import '@testing-library/jest-dom/vitest'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { WorkflowStatus } from './WorkflowStatus'

describe('WorkflowStatus', () => {
  it('distinguishes processing and failed backend states', () => {
    const { rerender } = render(<WorkflowStatus status="running" />)
    expect(screen.getByText('Running · processing')).toHaveClass('status-processing')

    rerender(<WorkflowStatus status="failed" />)
    expect(screen.getByText('Failed')).toHaveClass('status-failed')
  })

  it('calls out statuses requiring human review', () => {
    render(<WorkflowStatus status="potential_conflict" />)
    expect(screen.getByText('Potential conflict · requires human review')).toHaveClass('status-review')
  })
})
