import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { getRecording, type Recording } from '../lib/api'
import { cameraLabel, formatBytes, formatDuration } from '../lib/recorder'

export default function RecordingDetailPage() {
  const { id } = useParams()
  const [recording, setRecording] = useState<Recording | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!id) {
      setError('Recording not found.')
      return
    }
    getRecording(id)
      .then(setRecording)
      .catch((err) => setError(err instanceof Error ? err.message : 'Could not load recording'))
  }, [id])

  return (
    <main className="page">
      <p>
        <Link to="/dashboard">Back to recordings</Link>
      </p>
      {!recording && !error && <p className="status">Loading clip…</p>}
      {error && <p className="status error">{error}</p>}
      {recording && (
        <div className="detail-grid">
          <div>
            <h1>{recording.contributor_name}</h1>
            <p className="lede">
              {recording.status} · {recording.device_type || 'unknown device'} ·{' '}
              {recording.duration_ms ? formatDuration(recording.duration_ms) : 'no duration'}
            </p>
          </div>
          {recording.playback_url ? (
            <video src={recording.playback_url} controls playsInline />
          ) : (
            <div className="preview-empty">Playback is not ready for this clip.</div>
          )}
          <div className="meta-list">
            <div>
              <span>Requested</span>
              <strong>
                {recording.requested_resolution} · {recording.requested_width}×{recording.requested_height} ·{' '}
                {recording.requested_fps} fps · {cameraLabel(recording.requested_camera)} ·{' '}
                {recording.requested_channels} ch · {recording.requested_sample_rate} Hz
              </strong>
            </div>
            <div>
              <span>Captured</span>
              <strong>
                {recording.actual_width ?? '—'}×{recording.actual_height ?? '—'} · {recording.actual_fps ?? '—'} fps ·{' '}
                {recording.actual_channels ?? '—'} ch · {recording.actual_sample_rate ?? '—'} Hz
              </strong>
            </div>
            <div>
              <span>File</span>
              <strong>
                {recording.mime_type || '—'} · {formatBytes(recording.byte_size)}
              </strong>
            </div>
            <div>
              <span>Spec check</span>
              <strong>{recording.spec_ok ? 'On spec' : recording.spec_notes.join(' · ') || 'Needs review'}</strong>
            </div>
          </div>
        </div>
      )}
    </main>
  )
}
