import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { UploadPanel } from './UploadPanel'

const mutateAsync = vi.fn()

vi.mock('../hooks/useDocuments', () => ({
  useUploadDocuments: () => ({
    mutateAsync,
    isPending: false,
  }),
}))

function wrap(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

function pdfFile(name: string, size: number): File {
  const blob = new Blob([new Uint8Array(8)], { type: 'application/pdf' })
  const f = new File([blob], name, { type: 'application/pdf' })
  Object.defineProperty(f, 'size', { value: size })
  return f
}

describe('UploadPanel', () => {
  beforeEach(() => {
    mutateAsync.mockReset()
    mutateAsync.mockResolvedValue({ documents: [] })
  })

  it('shows client error and skips upload for non-PDF', async () => {
    wrap(<UploadPanel />)
    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
    fireEvent.change(fileInput, {
      target: { files: [new File(['x'], 'notes.txt', { type: 'text/plain' })] },
    })
    expect(await screen.findByText(/Not PDF/i)).toBeInTheDocument()
    expect(mutateAsync).not.toHaveBeenCalled()
  })

  it('uploads accepted PDFs', async () => {
    wrap(<UploadPanel />)
    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
    fireEvent.change(fileInput, { target: { files: [pdfFile('spec.pdf', 100)] } })
    await waitFor(() => expect(mutateAsync).toHaveBeenCalledTimes(1))
    const arg = mutateAsync.mock.calls[0][0]
    expect(arg.files).toHaveLength(1)
    expect(arg.files[0].name).toBe('spec.pdf')
  })
})
