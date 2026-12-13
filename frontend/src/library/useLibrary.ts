import { useCallback, useEffect, useState } from 'react'
import { fetchBooks, fetchIngestionJob, startLibraryScan } from '../api/client'
import { isJobActive } from '../types'
import type { CatalogBook, IngestionJob } from '../types'

const activeJobStorageKey = 'custom-rag-active-ingestion-job'

export type LibraryState = {
  books: CatalogBook[]
  booksLoading: boolean
  error: string
  clearError: () => void
  job: IngestionJob | null
  setJob: (job: IngestionJob) => void
  startingScan: boolean
  scanActive: boolean
  hasPendingJobLookup: boolean
  startScan: () => Promise<void>
  trackJob: (startedJob: IngestionJob) => void
}

export function useLibrary(): LibraryState {
  const [books, setBooks] = useState<CatalogBook[]>([])
  const [booksLoading, setBooksLoading] = useState(true)
  const [error, setError] = useState('')
  const [jobId, setJobId] = useState(() => window.localStorage.getItem(activeJobStorageKey))
  const [job, setJob] = useState<IngestionJob | null>(null)
  const [startingScan, setStartingScan] = useState(false)

  useEffect(() => {
    let cancelled = false
    fetchBooks()
      .then((loadedBooks) => {
        if (!cancelled) setBooks(loadedBooks)
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : 'Could not load books.')
        }
      })
      .finally(() => {
        if (!cancelled) setBooksLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!jobId) return

    let cancelled = false
    let timer: number | undefined

    async function pollJob() {
      if (!jobId) return
      try {
        const updatedJob = await fetchIngestionJob(jobId)
        if (cancelled) return
        setJob(updatedJob)
        setError('')

        if (!isJobActive(updatedJob.status)) {
          window.localStorage.removeItem(activeJobStorageKey)
          setJobId(null)
          fetchBooks()
            .then(setBooks)
            .catch((cause: unknown) => {
              setError(cause instanceof Error ? cause.message : 'Could not refresh books.')
            })
          return
        }
        timer = window.setTimeout(pollJob, 3000)
      } catch (cause) {
        if (cancelled) return
        setError(cause instanceof Error ? cause.message : 'Could not read scan status.')
        timer = window.setTimeout(pollJob, 8000)
      }
    }

    void pollJob()
    return () => {
      cancelled = true
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [jobId])

  const trackJob = useCallback((startedJob: IngestionJob) => {
    window.localStorage.setItem(activeJobStorageKey, startedJob.id)
    setJob(startedJob)
    setJobId(startedJob.id)
  }, [])

  const clearError = useCallback(() => {
    setError('')
  }, [])

  async function startScan() {
    setStartingScan(true)
    setError('')
    try {
      const startedJob = await startLibraryScan()
      trackJob(startedJob)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not start scan.')
    } finally {
      setStartingScan(false)
    }
  }

  const scanActive = job !== null && isJobActive(job.status)
  const hasPendingJobLookup = jobId !== null && job === null

  return {
    books,
    booksLoading,
    error,
    clearError,
    job,
    setJob,
    startingScan,
    scanActive,
    hasPendingJobLookup,
    startScan,
    trackJob,
  }
}
