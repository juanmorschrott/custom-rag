import { useRef } from 'react'
import type { ChangeEvent } from 'react'
import { BookTable } from './BookTable'
import { JobProgress } from './JobProgress'
import { UploadDropzone } from './UploadDropzone'
import type { BookUploadState } from './useBookUpload'
import type { LibraryState } from './useLibrary'

type LibraryViewProps = {
  library: LibraryState
  upload: BookUploadState
}

export function LibraryView({ library, upload }: LibraryViewProps) {
  const folderInput = useRef<HTMLInputElement>(null)

  function handleFolderChange(event: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(event.target.files ?? [])
    event.target.value = ''
    void upload.uploadBooks(selected)
  }

  const scanButtonDisabled =
    upload.uploading ||
    library.startingScan ||
    library.scanActive ||
    library.hasPendingJobLookup

  return (
    <section className="library-view">
      <div className="library-heading">
        <div>
          <p className="eyebrow">LOCAL COLLECTION</p>
          <h1>Your library</h1>
          <p className="lede">
            Add PDF files or a folder to your library, or scan PDFs already in <code>data/</code>.
          </p>
        </div>
        <div className="library-actions">
          <input
            ref={(element) => {
              folderInput.current = element
              element?.setAttribute('webkitdirectory', '')
            }}
            type="file"
            multiple
            hidden
            onChange={handleFolderChange}
          />
          <button
            className="scan-button secondary"
            type="button"
            onClick={() => folderInput.current?.click()}
            disabled={upload.uploading}
          >
            Add folder
          </button>
          <button
            className="scan-button secondary"
            type="button"
            onClick={() => void library.startScan()}
            disabled={scanButtonDisabled}
          >
            {library.startingScan
              ? 'Starting...'
              : library.scanActive
                ? 'Scanning...'
                : 'Scan library'}
          </button>
        </div>
      </div>

      <UploadDropzone
        disabled={upload.uploading}
        onSelectFiles={(files) => void upload.uploadBooks(files)}
        onSelectionError={upload.showSelectionError}
      />

      {upload.uploading && (
        <div className="upload-progress" role="status">
          Preparing library: {Math.round(upload.progress)}%
          <progress aria-label="Upload progress" max={100} value={upload.progress} />
        </div>
      )}
      {upload.message && (
        <p className="hint" role="status">
          {upload.message}
        </p>
      )}
      {upload.error && (
        <p className="error-message" role="alert">
          {upload.error}
        </p>
      )}
      {library.error && (
        <p className="error-message" role="alert">
          {library.error}
        </p>
      )}

      {library.job && <JobProgress job={library.job} />}

      <BookTable books={library.books} loading={library.booksLoading} />
    </section>
  )
}
