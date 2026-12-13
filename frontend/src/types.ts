export type ActiveView = 'search' | 'library'

export type SearchResult = {
  bookTitle: string
  chapter: string
  pageStart: number
  pageEnd: number
  excerpt: string
  relevance: number | null
}

export type SearchResponse = {
  query: string
  answer: string
  results: SearchResult[]
}

export type BookStatus = 'PENDING' | 'PROCESSING' | 'INDEXED' | 'FAILED'

export type CatalogBook = {
  id: string
  title: string
  sourceFilename: string
  status: BookStatus
  createdAt: string
}

export type IngestionJobStatus =
  | 'QUEUED'
  | 'RUNNING'
  | 'COMPLETED'
  | 'COMPLETED_WITH_ERRORS'
  | 'FAILED'

export type IngestionJob = {
  id: string
  status: IngestionJobStatus
  totalFiles: number
  processedFiles: number
  indexedFiles: number
  skippedFiles: number
  failedFiles: number
  currentFilename: string | null
  lastError: string | null
  createdAt: string
  startedAt: string | null
  finishedAt: string | null
}

export function formatStatusLabel(status: BookStatus | IngestionJobStatus): string {
  return status.toLowerCase().replaceAll('_', ' ')
}

export function isJobActive(status: IngestionJobStatus): boolean {
  return status === 'QUEUED' || status === 'RUNNING'
}
