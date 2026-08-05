import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ConfidenceCallout } from './ConfidenceCallout'

describe('ConfidenceCallout', () => {
  it('renders nothing for high or missing confidence', () => {
    const { container: a } = render(<ConfidenceCallout confidence="high" />)
    expect(a).toBeEmptyDOMElement()
    const { container: b } = render(<ConfidenceCallout confidence={null} />)
    expect(b).toBeEmptyDOMElement()
  })

  it('shows review warning for low confidence', () => {
    render(<ConfidenceCallout confidence="low" />)
    expect(screen.getByRole('status')).toHaveTextContent(/Low confidence/i)
    expect(screen.getByText(/final authority/i)).toBeInTheDocument()
  })

  it('shows compact flag', () => {
    render(<ConfidenceCallout confidence="low" compact />)
    expect(screen.getByLabelText('Low confidence')).toHaveTextContent('Review')
  })
})
