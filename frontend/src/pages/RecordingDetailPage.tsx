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
    <main className="page" id="main">
      <p>
        <Link to="/dashboard">Back to recordings</Link>
      </p>
      {!recording && !error && (
        <div className="skeleton" aria-busy="true" aria-live="polite">
          <span className="visually-hidden">Loading clip…</span>
          <div className="skeleton-player" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      )}
      {error && <p className="status error">{error}</p>}
      {recording && (
        <div className="detail-grid">
          <div>
            <h1>{recording.contributor_name}</h1>
            <p className="lede">
              {recording.status}, {recording.device_type || 'unknown device'}, {recording.duration_ms ? formatDuration(recording.duration_ms) : 'no duration'}
            </p>
          </div>
          {recording.playback_url ? (
            <video src={recording.playback_url} controls playsInline poster="/viewfinder-poster.svg" />
          ) : (
            <div className="preview-empty">Playback is not ready for this clip.</div>
          )}
          <dl className="meta-list">
            <div>
              <dt>Requested</dt>
              <dd>
                {recording.requested_resolution}, {recording.requested_width}×{recording.requested_height},{' '}
                {recording.requested_fps} fps, {cameraLabel(recording.requested_camera)},{' '}
                {recording.requested_channels} ch, {recording.requested_sample_rate} Hz
              </dd>
            </div>
            <div>
              <dt>Captured</dt>
              <dd>
                {recording.actual_width ?? 'none'}×{recording.actual_height ?? 'none'}, {recording.actual_fps ?? 'none'} fps,{' '}
                {recording.actual_channels ?? 'none'} ch, {recording.actual_sample_rate ?? 'none'} Hz
              </dd>
            </div>
            <div>
              <dt>File</dt>
              <dd>
                {recording.mime_type || 'none'}, {formatBytes(recording.byte_size)}
              </dd>
            </div>
            <div>
              <dt>Spec check</dt>
              <dd>{recording.spec_ok ? 'On spec' : recording.spec_notes.join(', ') || 'Needs review'}</dd>
            </div>
          </dl>
        </div>
      )}
    </main>
  )
}
