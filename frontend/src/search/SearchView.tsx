import type { FormEvent } from 'react'
import { SourceList } from './SourceList'
import type { SearchState } from './useSearch'

type SearchViewProps = {
  search: SearchState
}

export function SearchView({ search }: SearchViewProps) {
  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void search.submit()
  }

  return (
    <>
      <section className="intro">
        <p className="eyebrow">YOUR KNOWLEDGE, WITH CONTEXT</p>
        <h1>Find where a concept lives</h1>
        <p className="lede">
          Search your engineering library and get the book, chapter and page behind every result.
        </p>
        <div className="intro-detail" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
      </section>

      <section className="search-panel" aria-label="Book search">
        <form onSubmit={handleSubmit}>
          <label htmlFor="concept">What are you trying to understand?</label>
          <div className="search-row">
            <div className="search-input">
              <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.7"
                strokeLinecap="round"
              >
                <circle cx="10.5" cy="10.5" r="6.5" />
                <path d="m16 16 4 4" />
              </svg>
              <input
                id="concept"
                value={search.query}
                onChange={(event) => search.setQuery(event.target.value)}
                placeholder="e.g. optimistic locking"
              />
            </div>
            <button type="submit" disabled={search.loading || !search.query.trim()}>
              {search.loading ? 'Searching...' : 'Search library'}
            </button>
          </div>
        </form>
        <p className="hint">Answers grounded in your books, with sources you can explore.</p>
      </section>

      {search.error && (
        <p className="error-message" role="alert">
          {search.error}
        </p>
      )}

      {search.response ? (
        <section className="results" aria-live="polite">
          <div className="answer-heading">
            <p className="eyebrow">ANSWER</p>
            {search.responseTime !== null && (
              <span className="answer-time">
                Response time: {search.responseTime.toFixed(1)} s
              </span>
            )}
          </div>
          <p className="answer-text">{search.response.answer}</p>
          <div className="source-heading">
            <h2>Sources</h2>
            <span>{search.response.results.length} passages</span>
          </div>
          <SourceList results={search.response.results} />
        </section>
      ) : search.loading ? (
        <p className="loading-state" role="status">
          Searching your indexed books...
        </p>
      ) : null}
    </>
  )
}
