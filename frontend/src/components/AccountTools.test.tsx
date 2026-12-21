import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { it, vi, expect } from 'vitest'
import { Recovery, ShareSummary } from './AccountTools'
import { apiRequest } from '../lib/api'

vi.mock('../lib/api',()=>({apiRequest:vi.fn()}))

it('uses a separate reset code and clears password after success',async()=>{
  vi.mocked(apiRequest).mockResolvedValueOnce({message:'Sent'}).mockResolvedValueOnce({message:'Changed'})
  render(<Recovery/>)
  fireEvent.click(screen.getByText('Forgot password?'))
  fireEvent.change(screen.getByLabelText('Account email'),{target:{value:'a@example.com'}})
  fireEvent.click(screen.getByText('Send reset code'))
  fireEvent.change(await screen.findByLabelText('Reset code'),{target:{value:'012345'}})
  fireEvent.change(screen.getByLabelText('New password'),{target:{value:'example123'}})
  fireEvent.click(screen.getByText('Reset password'))
  expect(await screen.findByText('Changed')).toBeInTheDocument()
  expect(screen.queryByLabelText('New password')).toBeNull()
})

it('shows review notes and revokes access',async()=>{
  vi.mocked(apiRequest).mockResolvedValueOnce([{id:'u',email:'a@example.com',note:'Check music'}]).mockResolvedValueOnce({}).mockResolvedValueOnce([])
  render(<ShareSummary id="p"/>)
  fireEvent.click(screen.getByText('Share project summary'))
  expect(await screen.findByText(/Check music/)).toBeInTheDocument()
  fireEvent.click(screen.getByText('Revoke access'))
  expect(await screen.findByText('Access revoked.')).toBeInTheDocument()
  expect(apiRequest).toHaveBeenCalledWith('/projects/p/shares/u',{method:'DELETE'})
})
