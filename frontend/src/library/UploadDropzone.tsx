import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, DragEvent } from 'react'

type UploadDropzoneProps = {
  disabled: boolean
  onSelectFiles: (files: File[]) => void
  onSelectionError: (message: string) => void
}

export function UploadDropzone({
  disabled,
  onSelectFiles,
  onSelectionError,
}: UploadDropzoneProps) {
  const [draggingFiles, setDraggingFiles] = useState(false)
  const dragDepth = useRef(0)
  const filesInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    function preventFileNavigation(event: globalThis.DragEvent) {
      if (event.dataTransfer?.types.includes('Files')) event.preventDefault()
    }
    window.addEventListener('dragover', preventFileNavigation)
    window.addEventListener('drop', preventFileNavigation)
    return () => {
      window.removeEventListener('dragover', preventFileNavigation)
      window.removeEventListener('drop', preventFileNavigation)
    }
  }, [])

  function handleFileInputChange(event: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(event.target.files ?? [])
    event.target.value = ''
    onSelectFiles(selected)
  }

  function handleDragEnter(event: DragEvent<HTMLElement>) {
    if (!event.dataTransfer.types.includes('Files')) return
    event.preventDefault()
    dragDepth.current += 1
    if (!disabled) setDraggingFiles(true)
  }

  function handleDragOver(event: DragEvent<HTMLElement>) {
    if (!event.dataTransfer.types.includes('Files')) return
    event.preventDefault()
    event.dataTransfer.dropEffect = disabled ? 'none' : 'copy'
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
    if (disabled) return
    if (
      Array.from(event.dataTransfer.items).some(
        (item) => item.webkitGetAsEntry?.()?.isDirectory,
      )
    ) {
      onSelectionError('Use Add folder to upload a folder and its PDFs.')
      return
    }
    const files = Array.from(event.dataTransfer.files)
    if (!files.length && event.dataTransfer.types.includes('Files')) {
      onSelectionError('No files found. Use Add folder to upload a folder and its PDFs.')
      return
    }
    onSelectFiles(files)
  }

  return (
    <section
      className={`upload-dropzone${draggingFiles ? ' is-dragging' : ''}${disabled ? ' is-disabled' : ''}`}
      aria-label="Add PDF files"
      onDragEnter={handleDragEnter}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <span className="upload-icon" aria-hidden="true">
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M12 16V4m-4 4 4-4 4 4" />
          <path d="M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3" />
        </svg>
      </span>
      <p>Drag and drop PDF files here</p>
      <span>PDF files up to 500 MiB each</span>
      <input
        ref={filesInput}
        type="file"
        accept=".pdf,application/pdf"
        multiple
        hidden
        onChange={handleFileInputChange}
      />
      <button
        type="button"
        className="upload-choose"
        onClick={() => filesInput.current?.click()}
        disabled={disabled}
      >
        Choose PDF files
      </button>
    </section>
  )
}
