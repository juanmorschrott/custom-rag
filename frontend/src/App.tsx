import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, DragEvent, FormEvent } from 'react'
import './App.css'

type SearchResult = {
  bookTitle: string
  chapter: string
  pageStart: number
  pageEnd: number
  excerpt: string
  relevance: number | null
}

type SearchResponse = {
  query: string
  answer: string
  results: SearchResult[]
}

type BookStatus = 'PENDING' | 'PROCESSING' | 'EXTRACTED' | 'INDEXED' | 'FAILED'

type CatalogBook = {
  id: string
  title: string
  sourceFilename: string
  status: BookStatus
  createdAt: string
}

type IngestionJobStatus = 'QUEUED' | 'RUNNING' | 'COMPLETED' | 'COMPLETED_WITH_ERRORS' | 'FAILED'

type IngestionJob = {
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

const activeJobStorageKey = 'custom-rag-active-ingestion-job'
const maxPdfBytes = 500 * 1024 * 1024

function uploadPdf(file: File, onProgress: (loaded: number) => void): Promise<boolean> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', '/api/ingestion/uploads')
    request.upload.onprogress = (event) => onProgress(event.loaded)
    request.onerror = () => reject(new Error('Network error during upload.'))
    request.onload = () => {
      try {
        const body: unknown = JSON.parse(request.responseText)
        if (request.status >= 200 && request.status < 300 && typeof body === 'object' && body !== null && 'saved' in body && typeof body.saved === 'boolean') {
          resolve(body.saved)
        } else if (typeof body === 'object' && body !== null && 'detail' in body && typeof body.detail === 'string') {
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

async function requestBooks(): Promise<CatalogBook[]> {
  const response = await fetch('/api/books')
  if (!response.ok) throw new Error(`Could not load books (${response.status}).`)
  return response.json() as Promise<CatalogBook[]>
}

function statusLabel(status: BookStatus | IngestionJobStatus) {
  return status.toLowerCase().replaceAll('_', ' ')
}

function App() {
  const [activeView, setActiveView] = useState<'search' | 'library'>('search')
  const [query, setQuery] = useState('')
  const [response, setResponse] = useState<SearchResponse | null>(null)
  const [responseTime, setResponseTime] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [books, setBooks] = useState<CatalogBook[]>([])
  const [booksLoading, setBooksLoading] = useState(true)
  const [libraryError, setLibraryError] = useState('')
  const [jobId, setJobId] = useState(() => window.localStorage.getItem(activeJobStorageKey))
  const [job, setJob] = useState<IngestionJob | null>(null)
  const [startingScan, setStartingScan] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [uploadMessage, setUploadMessage] = useState('')
  const [uploadError, setUploadError] = useState('')
  const [draggingFiles, setDraggingFiles] = useState(false)
  const dragDepth = useRef(0)
  const filesInput = useRef<HTMLInputElement>(null)
  const folderInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (activeView !== 'library') return
    function preventFileNavigation(event: globalThis.DragEvent) {
      if (event.dataTransfer?.types.includes('Files')) event.preventDefault()
    }
    window.addEventListener('dragover', preventFileNavigation)
    window.addEventListener('drop', preventFileNavigation)
    return () => {
      window.removeEventListener('dragover', preventFileNavigation)
      window.removeEventListener('drop', preventFileNavigation)
    }
  }, [activeView])

  useEffect(() => {
    let cancelled = false
    requestBooks()
      .then((loadedBooks) => {
        if (!cancelled) setBooks(loadedBooks)
      })
      .catch((cause: unknown) => {
        if (!cancelled) setLibraryError(cause instanceof Error ? cause.message : 'Could not load books.')
      })
      .finally(() => {
        if (!cancelled) setBooksLoading(false)
      })
    return () => { cancelled = true }
  }, [])

  useEffect(() => {
    if (!jobId) return

    let cancelled = false
    let timer: number | undefined

    async function pollJob() {
      try {
        const result = await fetch(`/api/ingestion/jobs/${jobId}`)
        if (!result.ok) throw new Error(`Could not read scan status (${result.status}).`)
        const updatedJob = await result.json() as IngestionJob
        if (cancelled) return
        setJob(updatedJob)
        setLibraryError('')

        const finished = ['COMPLETED', 'COMPLETED_WITH_ERRORS', 'FAILED'].includes(updatedJob.status)
        if (finished) {
          window.localStorage.removeItem(activeJobStorageKey)
          setJobId(null)
          requestBooks().then(setBooks).catch((cause: unknown) => {
            setLibraryError(cause instanceof Error ? cause.message : 'Could not refresh books.')
          })
          return
        }
        timer = window.setTimeout(pollJob, 3000)
      } catch (cause) {
        if (cancelled) return
        setLibraryError(cause instanceof Error ? cause.message : 'Could not read scan status.')
        timer = window.setTimeout(pollJob, 8000)
      }
    }

    void pollJob()
    return () => {
      cancelled = true
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [jobId])

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const normalizedQuery = query.trim()
    if (!normalizedQuery) return

    setLoading(true)
    setError('')
    setResponse(null)
    setResponseTime(null)
    const startedAt = performance.now()
    try {
      const result = await fetch('/api/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: normalizedQuery }),
      })
      if (!result.ok) throw new Error(`Search failed (${result.status}). Check that the backend and local models are available.`)
      const body = await result.json() as SearchResponse
      setResponseTime((performance.now() - startedAt) / 1000)
      setResponse(body)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Search failed. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  async function startScan() {
    setStartingScan(true)
    setLibraryError('')
    try {
      const result = await fetch('/api/ingestion/jobs', { method: 'POST' })
      if (!result.ok) throw new Error(`Could not start scan (${result.status}).`)
      const startedJob = await result.json() as IngestionJob
      window.localStorage.setItem(activeJobStorageKey, startedJob.id)
      setJob(startedJob)
      setJobId(startedJob.id)
    } catch (cause) {
      setLibraryError(cause instanceof Error ? cause.message : 'Could not start scan.')
    } finally {
      setStartingScan(false)
    }
  }

  async function startUploadedScan() {
    for (;;) {
      const result = await fetch('/api/ingestion/uploads/scan', { method: 'POST' })
      if (result.ok) {
        const startedJob = await result.json() as IngestionJob
        window.localStorage.setItem(activeJobStorageKey, startedJob.id)
        setJob(startedJob)
        setJobId(startedJob.id)
        return
      }
      if (result.status !== 409) throw new Error(`Could not start scan (${result.status}).`)
      const body: unknown = await result.json()
      if (typeof body !== 'object' || body === null || !('detail' in body) || typeof body.detail !== 'object' || body.detail === null || !('activeJobId' in body.detail) || typeof body.detail.activeJobId !== 'string') {
        throw new Error('Could not read the active scan status.')
      }
      const activeId = body.detail.activeJobId
      setUploadMessage('Waiting for the current scan to finish before scanning uploaded books...')
      for (;;) {
        const response = await fetch(`/api/ingestion/jobs/${activeId}`)
        if (!response.ok) throw new Error(`Could not read scan status (${response.status}).`)
        const active = await response.json() as IngestionJob
        setJob(active)
        if (!['QUEUED', 'RUNNING'].includes(active.status)) break
        await new Promise((resolve) => window.setTimeout(resolve, 3000))
      }
    }
  }

  async function uploadBooks(selected: File[]) {
    if (!selected.length) return
    const files = selected.filter((file) => file.name.toLowerCase().endsWith('.pdf'))
    setUploadError('')
    setUploadMessage('')
    if (!files.length) {
      setUploadError('No PDF files found in the selection.')
      return
    }
    setUploading(true)
    setUploadProgress(0)
    setLibraryError('')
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
              setUploadProgress((index + Math.min(loaded / Math.max(file.size, 1), 1)) / files.length * 100)
            })
            if (added) saved += 1
            else skipped += 1
          } catch (cause) {
            errors.push(`${file.name}: ${cause instanceof Error ? cause.message : 'Upload failed'}`)
          }
        }
        setUploadProgress((index + 1) / files.length * 100)
      }
      const summary = `${saved} uploaded, ${skipped} already in library${selected.length > files.length ? `, ${selected.length - files.length} non-PDF files ignored` : ''}.`
      setUploadMessage(summary)
      if (errors.length) setUploadError(errors.join('\n'))
      if (saved + skipped > 0) {
        await startUploadedScan()
        setUploadMessage(summary)
      }
    } catch (cause) {
      setUploadError(`${errors.join('\n')}${errors.length ? '\n' : ''}${cause instanceof Error ? cause.message : 'Could not start scan.'} Uploaded files remain in the library; use Scan library to retry.`)
    } finally {
      setUploading(false)
    }
  }

  function addBooks(event: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(event.target.files ?? [])
    event.target.value = ''
    void uploadBooks(selected)
  }

  function handleDragEnter(event: DragEvent<HTMLElement>) {
    if (!event.dataTransfer.types.includes('Files')) return
    event.preventDefault()
    dragDepth.current += 1
    if (!uploading) setDraggingFiles(true)
  }

  function handleDragOver(event: DragEvent<HTMLElement>) {
    if (!event.dataTransfer.types.includes('Files')) return
    event.preventDefault()
    event.dataTransfer.dropEffect = uploading ? 'none' : 'copy'
  }

  function handleDragLeave(event: DragEvent<HTMLElement>) {
    if (!event.dataTransfer.types.includes('Files')) return
    event.preventDefault()
    dragDepth.current = Math.max(0, dragDepth.current - 1)
    if (dragDepth.current === 0) setDraggingFiles(false)
  }

  function handleDrop(event: DragEvent<HTMLElement>) {
    event.preventDefault()
    dragDepth.current = 0
    setDraggingFiles(false)
    if (uploading) return
    if (Array.from(event.dataTransfer.items).some((item) => item.webkitGetAsEntry?.()?.isDirectory)) {
      setUploadMessage('')
      setUploadError('Use Add folder to upload a folder and its PDFs.')
      return
    }
    const files = Array.from(event.dataTransfer.files)
    if (!files.length && event.dataTransfer.types.includes('Files')) {
      setUploadMessage('')
      setUploadError('No files found. Use Add folder to upload a folder and its PDFs.')
      return
    }
    void uploadBooks(files)
  }

  const scanActive = job?.status === 'QUEUED' || job?.status === 'RUNNING'
  const scanButtonDisabled = uploading || startingScan || scanActive || (jobId !== null && job === null)

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 6.5c-2-2-5-2.6-8-1.6v13c3-1 6-.4 8 1.6m0-13c2-2 5-2.6 8-1.6v13c-3-1-6-.4-8 1.6m0-13v13" />
            </svg>
          </span>
          <div><strong>Custom RAG</strong><span>Your reading companion</span></div>
        </div>
        <nav className="view-nav" aria-label="Main navigation">
          <button type="button" className={activeView === 'search' ? 'active' : ''} aria-current={activeView === 'search' ? 'page' : undefined} onClick={() => setActiveView('search')}>Search</button>
          <button type="button" className={activeView === 'library' ? 'active' : ''} aria-current={activeView === 'library' ? 'page' : undefined} onClick={() => setActiveView('library')}>Library</button>
        </nav>
      </header>

      {activeView === 'search' ? (
        <>
          <section className="intro">
            <p className="eyebrow">YOUR KNOWLEDGE, WITH CONTEXT</p>
            <h1>Find where a concept lives</h1>
            <p className="lede">Search your engineering library and get the book, chapter and page behind every result.</p>
            <div className="intro-detail" aria-hidden="true"><span /><span /><span /></div>
          </section>
          <section className="search-panel" aria-label="Book search">
            <form onSubmit={search}>
              <label htmlFor="concept">What are you trying to understand?</label>
              <div className="search-row">
                <div className="search-input">
                  <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 4 4" /></svg>
                  <input id="concept" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="e.g. optimistic locking" />
                </div>
                <button type="submit" disabled={loading || !query.trim()}>{loading ? 'Searching...' : 'Search library'}</button>
              </div>
            </form>
            <p className="hint">Answers grounded in your books, with sources you can explore.</p>
          </section>
          {error && <p className="error-message" role="alert">{error}</p>}
          {response ? (
            <section className="results" aria-live="polite">
              <div className="answer-heading">
                <p className="eyebrow">ANSWER</p>
                {responseTime !== null && <span className="answer-time">Response time: {responseTime.toFixed(1)} s</span>}
              </div>
              <p className="answer-text">{response.answer}</p>
              <div className="source-heading"><h2>Sources</h2><span>{response.results.length} passages</span></div>
              {response.results.length ? <div className="source-list">{response.results.map((source, index) => (
                <article className="source-result" key={`${source.bookTitle}-${source.pageStart}-${index}`}>
                  <div className="source-meta">
                    <b className="source-number">[{index + 1}]</b>
                    <div className="source-details">
                      <strong>{source.bookTitle}</strong>
                      <div><span>{source.chapter}</span><span>{source.pageStart === source.pageEnd ? `p. ${source.pageStart}` : `pp. ${source.pageStart}-${source.pageEnd}`}</span></div>
                    </div>
                  </div>
                  <p>{source.excerpt}</p>
                </article>
              ))}</div> : <p className="no-results">No matching passages were found in the indexed books.</p>}
            </section>
          ) : loading ? <p className="loading-state" role="status">Searching your indexed books...</p> : null}
        </>
      ) : (
        <section className="library-view">
          <div className="library-heading">
            <div>
              <p className="eyebrow">LOCAL COLLECTION</p>
              <h1>Your library</h1>
              <p className="lede">Add PDF files or a folder to your library, or scan PDFs already in <code>data/</code>.</p>
            </div>
            <div className="library-actions">
              <input ref={(element) => { folderInput.current = element; element?.setAttribute('webkitdirectory', '') }} type="file" multiple hidden onChange={addBooks} />
              <button className="scan-button secondary" type="button" onClick={() => folderInput.current?.click()} disabled={uploading}>Add folder</button>
              <button className="scan-button secondary" type="button" onClick={startScan} disabled={scanButtonDisabled}>
                {startingScan ? 'Starting...' : scanActive ? 'Scanning...' : 'Scan library'}
              </button>
            </div>
          </div>

          <section
            className={`upload-dropzone${draggingFiles ? ' is-dragging' : ''}${uploading ? ' is-disabled' : ''}`}
            aria-label="Add PDF files"
            onDragEnter={handleDragEnter}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
          >
            <span className="upload-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d="M12 16V4m-4 4 4-4 4 4" /><path d="M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3" /></svg>
            </span>
            <p>Drag and drop PDF files here</p>
            <span>PDF files up to 500 MiB each</span>
            <input ref={filesInput} type="file" accept=".pdf,application/pdf" multiple hidden onChange={addBooks} />
            <button type="button" className="upload-choose" onClick={() => filesInput.current?.click()} disabled={uploading}>Choose PDF files</button>
          </section>

          {uploading && <div className="upload-progress" role="status">Preparing library: {Math.round(uploadProgress)}%<progress aria-label="Upload progress" max={100} value={uploadProgress} /></div>}
          {uploadMessage && <p className="hint" role="status">{uploadMessage}</p>}
          {uploadError && <p className="error-message" role="alert">{uploadError}</p>}
          {libraryError && <p className="error-message" role="alert">{libraryError}</p>}
          {job && (
            <section className="job-progress" aria-live="polite">
              <div className="job-summary">
                <strong className={`status-label status-${job.status.toLowerCase().replaceAll('_', '-')}`}>{statusLabel(job.status)}</strong>
                <span>{job.processedFiles} / {job.totalFiles} files</span>
              </div>
              <progress aria-label="Scan progress" max={Math.max(job.totalFiles, 1)} value={job.processedFiles} />
              <div className="job-counts">
                <span>{job.indexedFiles} indexed</span><span>{job.skippedFiles} skipped</span><span>{job.failedFiles} failed</span>
              </div>
              {job.currentFilename && <p className="current-file">Processing <code>{job.currentFilename}</code></p>}
              {job.lastError && <p className="job-error">Latest error: {job.lastError}</p>}
            </section>
          )}

          <div className="library-list-heading">
            <h2>Books</h2>
            <span>{booksLoading ? 'Loading…' : `${books.length} total`}</span>
          </div>
          {booksLoading ? <p className="loading-state" role="status">Loading library...</p> : books.length ? (
            <div className="book-table-wrap">
              <table className="book-table">
                <thead><tr><th>Book</th><th>File</th><th>Status</th><th>Added</th></tr></thead>
                <tbody>
                  {books.map((book) => (
                    <tr key={book.id}>
                      <td>{book.title}</td>
                      <td><code>{book.sourceFilename}</code></td>
                      <td><span className={`status-label status-${book.status.toLowerCase()}`}>{statusLabel(book.status)}</span></td>
                      <td>{new Date(book.createdAt).toLocaleDateString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="no-results">No books indexed yet. Add PDF files or scan the library.</p>}
        </section>
      )}
    </main>
  )
}

export default App
