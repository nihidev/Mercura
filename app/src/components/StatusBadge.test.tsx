import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StatusBadge } from './StatusBadge'

describe('StatusBadge', () => {
  it.each([
    ['pending', 'Pending'],
    ['processing', 'Processing'],
    ['completed', 'Completed'],
    ['error', 'Error'],
  ] as const)('renders %s label', (status, label) => {
    render(<StatusBadge status={status} />)
    const el = screen.getByText(label)
    expect(el).toHaveClass(`badge-${status}`)
  })
})
