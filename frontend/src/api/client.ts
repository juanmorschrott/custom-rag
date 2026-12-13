import type { CatalogBook, IngestionJob, SearchResponse } from '../types'

export type UploadedScanResult =
  | { started: true; job: IngestionJob }
  | { started: false; activeJobId: string }

export async function searchBooks(query: string): Promise<SearchResponse> {
  const result = await fetch('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query }),
  })
  if (!result.ok) {
    throw new Error(
      `Search failed (${result.status}). Check that the backend and local models are available.`,
    )
  }
  return (await result.json()) as SearchResponse
}

export async function fetchBooks(): Promise<CatalogBook[]> {
  const response = await fetch('/api/books')
  if (!response.ok) throw new Error(`Could not load books (${response.status}).`)
  return (await response.json()) as CatalogBook[]
}

export async function startLibraryScan(): Promise<IngestionJob> {
  const result = await fetch('/api/ingestion/jobs', { method: 'POST' })
  if (!result.ok) throw new Error(`Could not start scan (${result.status}).`)
  return (await result.json()) as IngestionJob
}

export async function startUploadedScan(): Promise<UploadedScanResult> {
  const result = await fetch('/api/ingestion/uploads/scan', { method: 'POST' })
  if (result.ok) {
    return { started: true, job: (await result.json()) as IngestionJob }
  }
  if (result.status !== 409) {
    throw new Error(`Could not start scan (${result.status}).`)
  }
  const body: unknown = await result.json()
  if (
    typeof body !== 'object' ||
    body === null ||
    !('detail' in body) ||
    typeof body.detail !== 'object' ||
    body.detail === null ||
    !('activeJobId' in body.detail) ||
    typeof body.detail.activeJobId !== 'string'
  ) {
    throw new Error('Could not read the active scan status.')
  }
  return { started: false, activeJobId: body.detail.activeJobId }
}

export async function fetchIngestionJob(jobId: string): Promise<IngestionJob> {
  const result = await fetch(`/api/ingestion/jobs/${jobId}`)
  if (!result.ok) throw new Error(`Could not read scan status (${result.status}).`)
  return (await result.json()) as IngestionJob
}

export function uploadPdf(file: File, onProgress: (loaded: number) => void): Promise<boolean> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', '/api/ingestion/uploads')
    request.upload.onprogress = (event) => onProgress(event.loaded)
    request.onerror = () => reject(new Error('Network error during upload.'))
    request.onload = () => {
      try {
        const body: unknown = JSON.parse(request.responseText)
        if (
          request.status >= 200 &&
          request.status < 300 &&
          typeof body === 'object' &&
          body !== null &&
          'saved' in body &&
          typeof body.saved === 'boolean'
        ) {
          resolve(body.saved)
        } else if (
          typeof body === 'object' &&
          body !== null &&
          'detail' in body &&
          typeof body.detail === 'string'
        ) {
          reject(new Error(body.detail))
        } else {
          reject(new Error(`Upload failed (${request.status}).`))
        }
      } catch {
        reject(new Error(`Upload failed (${request.status}).`))
      }
    }
    const form = new FormData()
    form.append('file', file, file.name)
    request.send(form)
  })
}
