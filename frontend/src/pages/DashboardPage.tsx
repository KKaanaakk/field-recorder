import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { listRecordings, type Recording } from '../lib/api'
import { cameraLabel, formatBytes, formatDuration } from '../lib/recorder'

export default function DashboardPage() {
  const [items, setItems] = useState<Recording[]>([])
  const [total, setTotal] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const data = await listRecordings()
      setItems(data.items)
      setTotal(data.total)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load recordings')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  return (
    <main className="page" id="main">
      <div className="dashboard-head">
        <div>
          <h1>Recordings</h1>
          <p className="lede">
            {loading && items.length === 0
              ? 'Loading stored clips…'
              : `${total} clip${total === 1 ? '' : 's'} ready to play.`}
          </p>
        </div>
        <button className="btn btn-ghost" type="button" onClick={() => load()} disabled={loading}>
          Refresh
        </button>
      </div>

      <div className="table-wrap">
        {loading && items.length === 0 ? (
          <div className="skeleton" aria-busy="true" aria-live="polite">
            <span className="visually-hidden">Loading recordings…</span>
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        ) : items.length === 0 ? (
          <div className="empty">
            <p>No recordings yet. Capture a clip on the recorder page, then refresh.</p>
            <Link className="btn btn-primary" to="/">
              Record a clip
            </Link>
          </div>
        ) : (
          <>
            <table className="desktop-table">
              <thead>
                <tr>
                  <th>Contributor</th>
                  <th>When</th>
                  <th>Device</th>
                  <th>Requested</th>
                  <th>Captured</th>
                  <th>Status</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td>{item.contributor_name}</td>
                    <td>{new Date(item.created_at).toLocaleString()}</td>
                    <td>{item.device_type || 'unknown'}</td>
                    <td>
                      {item.requested_resolution}, {item.requested_fps} fps
                      <div className="muted">{cameraLabel(item.requested_camera)}</div>
                    </td>
                    <td>
                      {item.actual_width && item.actual_height
                        ? `${item.actual_width}×${item.actual_height}`
                        : 'none'}
                      {', '}
                      {item.duration_ms ? formatDuration(item.duration_ms) : 'none'}
                      {', '}
                      {formatBytes(item.byte_size)}
                      <div>
                        <span className={`badge ${item.spec_ok ? 'ok' : item.status === 'failed' ? 'fail' : 'warn'}`}>
                          {item.status === 'failed' ? 'failed' : item.spec_ok ? 'on spec' : 'check specs'}
                        </span>
                      </div>
                    </td>
                    <td>{item.status}</td>
                    <td>
                      <Link to={`/dashboard/${item.id}`}>Play</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mobile-list">
              {items.map((item) => (
                <article key={item.id} className="mobile-card">
                  <div className="mobile-card-top">
                    <strong>{item.contributor_name}</strong>
                    <Link to={`/dashboard/${item.id}`}>Play</Link>
                  </div>
                  <p>
                    {new Date(item.created_at).toLocaleString()}
                    {', '}
                    {item.device_type || 'unknown'}
                    {', '}
                    {item.duration_ms ? formatDuration(item.duration_ms) : 'none'}
                  </p>
                  <p>
                    Requested {item.requested_resolution}, {item.requested_fps} fps, {cameraLabel(item.requested_camera)}
                  </p>
                  <p>
                    {item.actual_width && item.actual_height
                      ? `${item.actual_width}×${item.actual_height}`
                      : 'none'}
                    {', '}
                    {formatBytes(item.byte_size)}
                  </p>
                  <span className={`badge ${item.spec_ok ? 'ok' : item.status === 'failed' ? 'fail' : 'warn'}`}>
                    {item.status === 'failed' ? 'failed' : item.spec_ok ? 'on spec' : 'check specs'}
                  </span>
                </article>
              ))}
            </div>
          </>
        )}
      </div>
      {error && <p className="status error">{error}</p>}
    </main>
  )
}
