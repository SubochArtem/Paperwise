import { type QueryClient, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import {
  getGetDocumentQueryKey,
  getListDocumentsQueryKey,
  type listDocumentsResponse,
} from '@/api/generated/documents/documents'
import type { DocumentStatus } from '@/api/generated/model'
import { getListExportsQueryKey } from '@/api/generated/export/export'
import { getGetDocumentExtractionQueryKey } from '@/api/generated/extraction/extraction'
import { getGetDocumentReviewQueryKey, getListReviewsQueryKey } from '@/api/generated/review/review'
import { getGetIssuesQueryKey } from '@/api/generated/validation/validation'

export const DOCUMENT_STREAM_URL = '/api/documents/stream'

// Bursts of status events collapse into a single list refetch.
const REFETCH_DELAY_MS = 300

// Mirrors `DocumentStatusChanged` in backend `documents/notifications.py`; the stream is not in OpenAPI.
export interface DocumentStatusChanged {
  document_id: string
  owner_id: string | null
  status: DocumentStatus
  previous_status: DocumentStatus | null
}

const listKey = getListDocumentsQueryKey()
// Review tasks appear and complete with document status changes.
const reviewListKey = getListReviewsQueryKey()
// Export jobs complete together with the move to `exported`.
const exportListKey = getListExportsQueryKey()

function invalidateLists(queryClient: QueryClient) {
  for (const queryKey of [listKey, reviewListKey, exportListKey]) {
    void queryClient.invalidateQueries({ queryKey })
  }
}

function patchLists(queryClient: QueryClient, change: DocumentStatusChanged) {
  queryClient.setQueriesData<listDocumentsResponse>({ queryKey: listKey }, (old) => {
    if (old?.status !== 200) return old
    const items = old.data.items.map((item) =>
      item.id === change.document_id ? { ...item, status: change.status } : item,
    )
    return { ...old, data: { ...old.data, items } }
  })
}

export function useDocumentStatusStream() {
  const queryClient = useQueryClient()

  useEffect(() => {
    const source = new EventSource(DOCUMENT_STREAM_URL)
    let timer: ReturnType<typeof setTimeout> | undefined

    const refetchLists = () => {
      clearTimeout(timer)
      timer = setTimeout(() => {
        invalidateLists(queryClient)
      }, REFETCH_DELAY_MS)
    }

    // `ready` arrives on every (re)connect: anything missed while disconnected is reloaded.
    source.addEventListener('ready', () => {
      invalidateLists(queryClient)
    })
    source.addEventListener('status', (event: MessageEvent<string>) => {
      const change = JSON.parse(event.data) as DocumentStatusChanged
      patchLists(queryClient, change)
      for (const queryKey of [
        getGetDocumentQueryKey(change.document_id),
        getGetDocumentReviewQueryKey(change.document_id),
        getGetDocumentExtractionQueryKey(change.document_id),
        getGetIssuesQueryKey(change.document_id),
      ]) {
        void queryClient.invalidateQueries({ queryKey })
      }
      refetchLists()
    })

    return () => {
      clearTimeout(timer)
      source.close()
    }
  }, [queryClient])
}
