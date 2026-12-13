import { useState } from 'react'
import './App.css'
import { Topbar } from './components/Topbar'
import { LibraryView } from './library/LibraryView'
import { useBookUpload } from './library/useBookUpload'
import { useLibrary } from './library/useLibrary'
import { SearchView } from './search/SearchView'
import { useSearch } from './search/useSearch'
import type { ActiveView } from './types'

function App() {
  const [activeView, setActiveView] = useState<ActiveView>('search')
  const search = useSearch()
  const library = useLibrary()
  const upload = useBookUpload({
    onJobStarted: library.trackJob,
    onActiveJobUpdated: library.setJob,
    onClearLibraryError: library.clearError,
  })

  return (
    <main className="app-shell">
      <Topbar activeView={activeView} onSelectView={setActiveView} />
      {activeView === 'search' ? (
        <SearchView search={search} />
      ) : (
        <LibraryView library={library} upload={upload} />
      )}
    </main>
  )
}

export default App
