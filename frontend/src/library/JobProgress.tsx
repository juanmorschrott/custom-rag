import { formatStatusLabel } from '../types'
import type { IngestionJob } from '../types'

type JobProgressProps = {
  job: IngestionJob
}

export function JobProgress({ job }: JobProgressProps) {
  return (
    <section className="job-progress" aria-live="polite">
      <div className="job-summary">
        <strong className={`status-label status-${job.status.toLowerCase().replaceAll('_', '-')}`}>
          {formatStatusLabel(job.status)}
        </strong>
        <span>
          {job.processedFiles} / {job.totalFiles} files
        </span>
      </div>
      <progress
        aria-label="Scan progress"
        max={Math.max(job.totalFiles, 1)}
        value={job.processedFiles}
      />
      <div className="job-counts">
        <span>{job.indexedFiles} indexed</span>
        <span>{job.skippedFiles} skipped</span>
        <span>{job.failedFiles} failed</span>
      </div>
      {job.currentFilename && (
        <p className="current-file">
          Processing <code>{job.currentFilename}</code>
        </p>
      )}
      {job.lastError && <p className="job-error">Latest error: {job.lastError}</p>}
    </section>
  )
}
