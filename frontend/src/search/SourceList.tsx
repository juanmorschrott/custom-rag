import type { SearchResult } from '../types'

type SourceListProps = {
  results: SearchResult[]
}

export function SourceList({ results }: SourceListProps) {
  if (!results.length) {
    return <p className="no-results">No matching passages were found in the indexed books.</p>
  }

  return (
    <div className="source-list">
      {results.map((source, index) => (
        <article className="source-result" key={`${source.bookTitle}-${source.pageStart}-${index}`}>
          <div className="source-meta">
            <b className="source-number">[{index + 1}]</b>
            <div className="source-details">
              <strong>{source.bookTitle}</strong>
              <div>
                <span>{source.chapter}</span>
                <span>
                  {source.pageStart === source.pageEnd
                    ? `p. ${source.pageStart}`
                    : `pp. ${source.pageStart}-${source.pageEnd}`}
                </span>
              </div>
            </div>
          </div>
          <p>{source.excerpt}</p>
        </article>
      ))}
    </div>
  )
}
