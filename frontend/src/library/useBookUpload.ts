import { useEffect, useRef, useState } from 'react'
import { fetchIngestionJob, startUploadedScan, uploadPdf } from '../api/client'
import { isJobActive } from '../types'
import type { IngestionJob } from '../types'

const maxPdfBytes = 500 * 1024 * 1024

type UseBookUploadOptions = {
  onJobStarted: (job: IngestionJob) => void
  onActiveJobUpdated: (job: IngestionJob) => void
  onClearLibraryError: () => void
}

export type BookUploadState = {
  uploading: boolean
  progress: number
  message: string
  error: string
  uploadBooks: (selected: File[]) => Promise<void>
  showSelectionError: (message: string) => void
}

export function useBookUpload({
  onJobStarted,
  onActiveJobUpdated,
  onClearLibraryError,
}: UseBookUploadOptions): BookUploadState {
  const [uploading, setUploading] = useState(false)
  const [progress, setProgress] = useState(0)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  async function triggerUploadedScan() {
    while (mountedRef.current) {
      const scanResult = await startUploadedScan()
      if (!mountedRef.current) return
      if (scanResult.started) {
        onJobStarted(scanResult.job)
        return
      }
      setMessage('Waiting for the current scan to finish before scanning uploaded books...')
      while (mountedRef.current) {
        const active = await fetchIngestionJob(scanResult.activeJobId)
        if (!mountedRef.current) return
        onActiveJobUpdated(active)
        if (!isJobActive(active.status)) break
        await new Promise((resolve) => window.setTimeout(resolve, 3000))
      }
    }
  }

  async function uploadBooks(selected: File[]) {
    if (!selected.length) return
    const files = selected.filter((file) => file.name.toLowerCase().endsWith('.pdf'))
    setError('')
    setMessage('')
    if (!files.length) {
      setError('No PDF files found in the selection.')
      return
    }
    setUploading(true)
    setProgress(0)
    onClearLibraryError()
    let saved = 0
    let skipped = 0
    const errors: string[] = []
    try {
      for (const [index, file] of files.entries()) {
        if (file.size > maxPdfBytes) {
          errors.push(`${file.name}: exceeds the 500 MiB limit`)
        } else {
          try {
            const added = await uploadPdf(file, (loaded) => {
              if (!mountedRef.current) return
              setProgress(((index + Math.min(loaded / Math.max(file.size, 1), 1)) / files.length) * 100)
            })
            if (added) saved += 1
            else skipped += 1
          } catch (cause) {
            errors.push(`${file.name}: ${cause instanceof Error ? cause.message : 'Upload failed'}`)
          }
        }
        if (mountedRef.current) {
          setProgress(((index + 1) / files.length) * 100)
        }
      }
      const ignoredCount = selected.length - files.length
      const summary = `${saved} uploaded, ${skipped} already in library${
        ignoredCount > 0 ? `, ${ignoredCount} non-PDF files ignored` : ''
      }.`
      if (mountedRef.current) {
        setMessage(summary)
        if (errors.length) setError(errors.join('\n'))
      }
      if (saved + skipped > 0) {
        await triggerUploadedScan()
        if (mountedRef.current) setMessage(summary)
      }
    } catch (cause) {
      if (mountedRef.current) {
        const detail = cause instanceof Error ? cause.message : 'Could not start scan.'
        setError(
          `${errors.join('\n')}${errors.length ? '\n' : ''}${detail} Uploaded files remain in the library; use Scan library to retry.`,
        )
      }
    } finally {
      if (mountedRef.current) setUploading(false)
    }
  }

  function showSelectionError(selectionError: string) {
    setMessage('')
    setError(selectionError)
  }

  return { uploading, progress, message, error, uploadBooks, showSelectionError }
}
