import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { documentList, makeDocument, stubApi } from '@/test/api'
import { renderApp } from '@/test/render'

const RERUN_PATH = '/api/documents/00000000-0000-0000-0000-000000000001/extraction/rerun'

describe('rerun button', () => {
  it('reruns a failed document and refreshes the list', async () => {
    let rerun = false
    stubApi((url, init) => {
      if (url.pathname === RERUN_PATH && init.method === 'POST') {
        rerun = true
        return new Response(null, { status: 202 })
      }
      if (url.pathname !== '/api/documents') return undefined
      return documentList([makeDocument({ status: rerun ? 'extracting' : 'failed' })])
    })
    renderApp('/documents')

    await userEvent.click(await screen.findByRole('button', { name: 'Rerun' }))

    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Rerun' })).not.toBeInTheDocument()
    })
    expect(rerun).toBe(true)
  })

  it('shows an error when the rerun is rejected', async () => {
    stubApi((url, init) => {
      if (url.pathname === RERUN_PATH && init.method === 'POST') {
        return Response.json({ detail: 'Only failed documents can be rerun' }, { status: 409 })
      }
      if (url.pathname !== '/api/documents') return undefined
      return documentList([makeDocument({ status: 'failed' })])
    })
    renderApp('/documents')

    await userEvent.click(await screen.findByRole('button', { name: 'Rerun' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not rerun')
  })

  it('says when the attempts are used up', async () => {
    stubApi((url, init) => {
      if (url.pathname === RERUN_PATH && init.method === 'POST') {
        return Response.json({ detail: 'rerun_limit_reached' }, { status: 409 })
      }
      if (url.pathname !== '/api/documents') return undefined
      return documentList([makeDocument({ status: 'failed' })])
    })
    renderApp('/documents')

    await userEvent.click(await screen.findByRole('button', { name: 'Rerun' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('No attempts left for this document')
  })

  it('is shown only for failed documents', async () => {
    stubApi((url) =>
      url.pathname === '/api/documents'
        ? documentList([makeDocument({ status: 'validating' })])
        : undefined,
    )
    renderApp('/documents')

    await screen.findByText('invoice.pdf')
    expect(screen.queryByRole('button', { name: 'Rerun' })).not.toBeInTheDocument()
  })
})
