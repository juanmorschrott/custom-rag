import type { ActiveView } from '../types'

type TopbarProps = {
  activeView: ActiveView
  onSelectView: (view: ActiveView) => void
}

export function Topbar({ activeView, onSelectView }: TopbarProps) {
  return (
    <header className="topbar">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M12 6.5c-2-2-5-2.6-8-1.6v13c3-1 6-.4 8 1.6m0-13c2-2 5-2.6 8-1.6v13c-3-1-6-.4-8 1.6m0-13v13" />
          </svg>
        </span>
        <div>
          <strong>Custom RAG</strong>
          <span>Your reading companion</span>
        </div>
      </div>
      <nav className="view-nav" aria-label="Main navigation">
        <button
          type="button"
          className={activeView === 'search' ? 'active' : ''}
          aria-current={activeView === 'search' ? 'page' : undefined}
          onClick={() => onSelectView('search')}
        >
          Search
        </button>
        <button
          type="button"
          className={activeView === 'library' ? 'active' : ''}
          aria-current={activeView === 'library' ? 'page' : undefined}
          onClick={() => onSelectView('library')}
        >
          Library
        </button>
      </nav>
    </header>
  )
}
