import { useState } from 'react'
import { searchBooks } from '../api/client'
import type { SearchResponse } from '../types'

export type SearchState = {
  query: string
  setQuery: (value: string) => void
  response: SearchResponse | null
  responseTime: number | null
  loading: boolean
  error: string
  submit: () => Promise<void>
}

export function useSearch(): SearchState {
  const [query, setQuery] = useState('')
  const [response, setResponse] = useState<SearchResponse | null>(null)
  const [responseTime, setResponseTime] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function submit() {
    const normalizedQuery = query.trim()
    if (!normalizedQuery) return

    setLoading(true)
    setError('')
    setResponse(null)
    setResponseTime(null)
    const startedAt = performance.now()
    try {
      const body = await searchBooks(normalizedQuery)
      setResponseTime((performance.now() - startedAt) / 1000)
      setResponse(body)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Search failed. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  return { query, setQuery, response, responseTime, loading, error, submit }
}
