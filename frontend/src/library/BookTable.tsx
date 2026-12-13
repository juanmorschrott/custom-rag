import { formatStatusLabel } from '../types'
import type { CatalogBook } from '../types'

type BookTableProps = {
  books: CatalogBook[]
  loading: boolean
}

export function BookTable({ books, loading }: BookTableProps) {
  return (
    <>
      <div className="library-list-heading">
        <h2>Books</h2>
        <span>{loading ? 'Loading…' : `${books.length} total`}</span>
      </div>
      {loading ? (
        <p className="loading-state" role="status">
          Loading library...
        </p>
      ) : books.length ? (
        <div className="book-table-wrap">
          <table className="book-table">
            <thead>
              <tr>
                <th>Book</th>
                <th>File</th>
                <th>Status</th>
                <th>Added</th>
              </tr>
            </thead>
            <tbody>
              {books.map((book) => (
                <tr key={book.id}>
                  <td>{book.title}</td>
                  <td>
                    <code>{book.sourceFilename}</code>
                  </td>
                  <td>
                    <span className={`status-label status-${book.status.toLowerCase()}`}>
                      {formatStatusLabel(book.status)}
                    </span>
                  </td>
                  <td>{new Date(book.createdAt).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="no-results">No books indexed yet. Add PDF files or scan the library.</p>
      )}
    </>
  )
}
