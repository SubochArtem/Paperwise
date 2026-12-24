import { fireEvent, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import {
  demoUser,
  documentList,
  makeDocument,
  makeQuota,
  meResponse,
  packageList,
  stubApi,
} from '@/test/api'
import { renderApp } from '@/test/render'

function pdf(name: string) {
  return new File(['%PDF-1.7'], name, { type: 'application/pdf' })
}

describe('upload dropzone', () => {
  it('uploads chosen files and refreshes the list', async () => {
    let uploaded = false
    const fetchMock = stubApi((url, init) => {
      if (url.pathname !== '/api/documents') return undefined
      if (init.method === 'POST') {
        uploaded = true
        return Response.json({ ...makeDocument(), duplicate: false }, { status: 201 })
      }
      return documentList(uploaded ? [makeDocument()] : [])
    })
    renderApp()
    await screen.findByText('No documents yet.')

    await userEvent.upload(screen.getByLabelText('Choose files'), pdf('invoice.pdf'))

    expect(await screen.findByText('Uploaded')).toBeInTheDocument()
    const links = await screen.findAllByRole('link', { name: 'invoice.pdf' })
    for (const link of links) {
      expect(link).toHaveAttribute('href', '/documents/00000000-0000-0000-0000-000000000001')
    }
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST')
    expect(post?.[1]?.body).toBeInstanceOf(FormData)
  })

  it('reports duplicates and server rejections per file', async () => {
    stubApi((url, init) => {
      if (url.pathname !== '/api/documents') return undefined
      if (init.method !== 'POST') return documentList([])
      const file = (init.body as FormData).get('file') as File
      if (file.name === 'again.pdf')
        return Response.json({ ...makeDocument(), duplicate: true }, { status: 200 })
      if (file.name === 'huge.pdf') return Response.json({ detail: 'big' }, { status: 413 })
      return Response.json({ detail: 'nope' }, { status: 415 })
    })
    renderApp()
    await screen.findByText('No documents yet.')

    fireEvent.drop(screen.getByTestId('dropzone'), {
      dataTransfer: { files: [pdf('again.pdf'), pdf('huge.pdf'), pdf('fake.pdf')] },
    })

    expect(await screen.findByText('Already uploaded')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open the original' })).toHaveAttribute(
      'href',
      '/documents/00000000-0000-0000-0000-000000000001',
    )
    expect(await screen.findByText('File is too large')).toBeInTheDocument()
    expect(await screen.findByText('Only PDF, PNG and JPEG are supported')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Clear' }))
    expect(screen.queryByText('again.pdf')).not.toBeInTheDocument()
  })
  it('uploads files pasted with Ctrl+V and ignores pasted text', async () => {
    const names: string[] = []
    stubApi((url, init) => {
      if (url.pathname !== '/api/documents') return undefined
      if (init.method !== 'POST') return documentList([])
      names.push(((init.body as FormData).get('file') as File).name)
      return Response.json({ ...makeDocument(), duplicate: false }, { status: 201 })
    })
    renderApp()
    await screen.findByText('No documents yet.')

    fireEvent.paste(document, { clipboardData: { files: [], getData: () => 'text' } })
    const screenshot = new File(['png'], 'image.png', { type: 'image/png' })
    fireEvent.paste(document, { clipboardData: { files: [screenshot] } })

    expect(await screen.findByText('Uploaded')).toBeInTheDocument()
    expect(names).toEqual(['image.png'])
  })

  it('shows the demo quota, refreshes it after uploads and reports the limit', async () => {
    let used = 19
    stubApi((url, init) => {
      if (url.pathname === '/api/auth/me') {
        return meResponse(demoUser)
      }
      if (url.pathname === '/api/quota') return Response.json(makeQuota({ used }))
      if (url.pathname !== '/api/documents') return undefined
      if (init.method !== 'POST') return documentList([])
      if (used === 20) return Response.json({ detail: 'quota' }, { status: 403 })
      used += 1
      return Response.json({ ...makeDocument(), duplicate: false }, { status: 201 })
    })
    renderApp()
    expect(await screen.findByText('1 of 20 demo documents left')).toBeInTheDocument()

    await userEvent.upload(screen.getByLabelText('Choose files'), pdf('last.pdf'))
    expect(await screen.findByText('All 20 demo documents are used.')).toBeInTheDocument()

    await userEvent.upload(screen.getByLabelText('Choose files'), pdf('extra.pdf'))
    expect(await screen.findByText('No documents left')).toBeInTheDocument()
  })

  it('counts purchased documents and offers to buy more', async () => {
    stubApi((url, init) => {
      if (url.pathname === '/api/auth/me') return meResponse(demoUser)
      if (url.pathname === '/api/quota')
        return Response.json(makeQuota({ used: 20, purchased: 399 }))
      if (url.pathname === '/api/billing/packages') return packageList(true)
      if (url.pathname !== '/api/documents') return undefined
      if (init.method !== 'POST') return documentList([])
      return Response.json({ detail: 'quota' }, { status: 403 })
    })
    renderApp()
    expect(await screen.findByText(/399 documents left, 399 of them purchased/)).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'Buy documents' })).toHaveAttribute(
      'href',
      '/billing',
    )

    await userEvent.upload(screen.getByLabelText('Choose files'), pdf('extra.pdf'))
    expect(await screen.findByRole('link', { name: 'Buy' })).toHaveAttribute('href', '/billing')
  })

  it('reports the demo daily limit', async () => {
    stubApi((url, init) => {
      if (url.pathname !== '/api/documents') return undefined
      if (init.method !== 'POST') return documentList([])
      return Response.json({ detail: 'daily' }, { status: 429 })
    })
    renderApp()

    await userEvent.upload(await screen.findByLabelText('Choose files'), pdf('a.pdf'))
    expect(
      await screen.findByText('The demo has reached its daily limit, try again tomorrow'),
    ).toBeInTheDocument()
  })
})
