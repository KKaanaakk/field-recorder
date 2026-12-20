import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ackPart,
  completeRecording,
  createContributor,
  createPartUpload,
  failRecording,
  getSpecs,
  getUploadStatus,
  initRecording,
  uploadPartWithProgress,
  type CameraFacing,
  type Resolution,
  type SpecProfile,
} from '../lib/api'
import {
  cameraLabel,
  deviceType,
  formatDuration,
  openCaptureStream,
  pickMimeType,
  readCaptureSettings,
  type CaptureSettings,
} from '../lib/recorder'

type Phase = 'idle' | 'ready' | 'recording' | 'review' | 'uploading' | 'done'

const POSTER = '/viewfinder-poster.svg'

export default function RecorderPage() {
  const videoRef = useRef<HTMLVideoElement>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const streamRef = useRef<MediaStream | null>(null)
  const startedAtRef = useRef<number>(0)
  const timerRef = useRef<number | null>(null)

  const [name, setName] = useState('')
  const [resolution, setResolution] = useState<Resolution>('1080p')
  const [fps, setFps] = useState(30)
  const [camera, setCamera] = useState<CameraFacing>('user')
  const [phase, setPhase] = useState<Phase>('idle')
  const [specs, setSpecs] = useState<SpecProfile | null>(null)
  const [settings, setSettings] = useState<CaptureSettings | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const [blob, setBlob] = useState<Blob | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [progress, setProgress] = useState(0)
  const [chunkLabel, setChunkLabel] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [apiHint, setApiHint] = useState<string | null>(null)
  const [pendingRecordingId, setPendingRecordingId] = useState<string | null>(null)

  const mimeType = useMemo(() => pickMimeType(), [])
  const maxMs = specs?.max_duration_ms ?? 60_000
  const settingsLocked = phase !== 'idle'

  useEffect(() => {
    getSpecs()
      .then((profile) => {
        setSpecs(profile)
        setResolution(profile.default_resolution)
        setFps(profile.default_fps)
        setCamera(profile.default_camera)
      })
      .catch(() => setApiHint('Recorder API is offline. Start the FastAPI server on port 8000.'))
    return () => stopTracks()
  }, [])

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl)
    }
  }, [previewUrl])

  function stopTracks() {
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
    if (timerRef.current) window.clearInterval(timerRef.current)
  }

  async function enableCamera() {
    setError(null)
    if (!name.trim()) {
      setError('Enter your name before enabling the camera.')
      return
    }
    try {
      stopTracks()
      const stream = await openCaptureStream({ resolution, fps, camera })
      streamRef.current = stream
      if (videoRef.current) {
        videoRef.current.srcObject = stream
        await videoRef.current.play()
      }
      setSettings(readCaptureSettings(stream))
      setPhase('ready')
    } catch {
      setError('Camera or microphone permission was blocked. Allow access and try again.')
    }
  }

  function startRecording() {
    if (!streamRef.current) return
    chunksRef.current = []
    const recorder = new MediaRecorder(streamRef.current, mimeType ? { mimeType } : undefined)
    mediaRecorderRef.current = recorder
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunksRef.current.push(event.data)
    }
    recorder.onstop = () => {
      const recorded = new Blob(chunksRef.current, { type: recorder.mimeType || mimeType || 'video/webm' })
      setBlob(recorded)
      setPreviewUrl(URL.createObjectURL(recorded))
      setPhase('review')
      if (videoRef.current) videoRef.current.srcObject = null
    }
    startedAtRef.current = Date.now()
    setElapsed(0)
    recorder.start(250)
    setPhase('recording')
    timerRef.current = window.setInterval(() => {
      const next = Date.now() - startedAtRef.current
      setElapsed(next)
      if (next >= maxMs) stopRecording()
    }, 200)
  }

  function stopRecording() {
    if (timerRef.current) window.clearInterval(timerRef.current)
    if (mediaRecorderRef.current?.state === 'recording') {
      mediaRecorderRef.current.stop()
    }
  }

  async function upload() {
    if (!blob || !settings) return
    setPhase('uploading')
    setProgress(0)
    setError(null)
    let recordingId = pendingRecordingId
    try {
      let chunkSize = specs?.chunk_size_bytes ?? 5 * 1024 * 1024
      if (!recordingId) {
        const contributor = await createContributor(name.trim())
        const init = await initRecording({
          contributor_id: contributor.id,
          mime_type: blob.type || mimeType || 'video/webm',
          resolution,
          fps,
          camera,
          device_type: deviceType(),
          user_agent: navigator.userAgent,
        })
        recordingId = init.recording_id
        chunkSize = init.chunk_size_bytes
        setPendingRecordingId(recordingId)
      }
      const partCount = Math.max(1, Math.ceil(blob.size / chunkSize))
      const status = await getUploadStatus(recordingId)
      const already = new Set(status.uploaded_parts)

      for (let partNumber = 1; partNumber <= partCount; partNumber += 1) {
        setChunkLabel(`Chunk ${partNumber} of ${partCount}`)
        if (already.has(partNumber)) {
          setProgress(Math.round((partNumber / partCount) * 100))
          continue
        }
        const start = (partNumber - 1) * chunkSize
        const chunk = blob.slice(start, Math.min(start + chunkSize, blob.size))
        const part = await createPartUpload(recordingId, partNumber)
        await uploadPartWithProgress(part.upload_url, chunk, part.headers, (partPercent) => {
          const overall = ((partNumber - 1) + partPercent / 100) / partCount
          setProgress(Math.round(overall * 100))
        })
        await ackPart(recordingId, partNumber)
      }

      await completeRecording(recordingId, {
        mime_type: blob.type || mimeType || 'video/webm',
        byte_size: blob.size,
        duration_ms: elapsed,
        part_count: partCount,
        actual_width: settings.width,
        actual_height: settings.height,
        actual_fps: settings.fps,
        actual_channels: settings.channels,
        actual_sample_rate: settings.sampleRate,
        device_type: deviceType(),
        user_agent: navigator.userAgent,
      })
      stopTracks()
      setPendingRecordingId(null)
      setPhase('done')
    } catch (err) {
      setPhase('review')
      setError(
        err instanceof Error
          ? `${err.message} Retry continues from the last successful chunk.`
          : 'Upload failed. Retry continues from the last successful chunk.',
      )
    }
  }

  function reset() {
    if (pendingRecordingId) {
      void failRecording(pendingRecordingId).catch(() => undefined)
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setBlob(null)
    setPreviewUrl(null)
    setElapsed(0)
    setProgress(0)
    setChunkLabel('')
    setError(null)
    setPendingRecordingId(null)
    setPhase('idle')
    stopTracks()
  }

  const belowSpec =
    settings &&
    ((settings.width && settings.width < (resolution === '4k' ? 3840 : resolution === '1080p' ? 1920 : 1280)) ||
      (settings.height && settings.height < (resolution === '4k' ? 2160 : resolution === '1080p' ? 1080 : 720)) ||
      (settings.channels && settings.channels !== 1))

  const livePreview = phase === 'ready' || phase === 'recording' || phase === 'uploading'

  return (
    <main className="page recorder-page" id="main">
      <div className="page-head">
        <h1>Record a field clip</h1>
        <p className="lede">
          Choose resolution, frame rate, and camera. The dashboard stores what the device actually captured.
        </p>
      </div>

      <div className="recorder">
        <section className="stage" aria-label="Camera">
          <div className={`preview-wrap${phase === 'idle' || phase === 'done' ? ' is-idle' : ''}`}>
            {phase === 'review' && previewUrl ? (
              <video src={previewUrl} controls playsInline poster={POSTER} />
            ) : (
              <video
                ref={videoRef}
                muted
                playsInline
                autoPlay
                poster={POSTER}
                className={livePreview ? '' : 'is-hidden'}
              />
            )}
            {phase === 'idle' && (
              <div className="preview-empty">Camera preview starts after you choose settings and enable access.</div>
            )}
            {phase === 'done' && (
              <div className="preview-empty">Upload complete. The clip is on the dashboard.</div>
            )}
            <div className={`rec-pill${phase === 'recording' ? ' on' : ''}`}>
              <span className="rec-dot" />
              REC {formatDuration(elapsed)}
            </div>
          </div>

          {phase !== 'done' && (
            <label className="field name-field">
              <span>Your name</span>
              <input
                type="text"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Name shown on the dashboard"
                autoComplete="name"
                disabled={settingsLocked}
              />
            </label>
          )}

          <div className="actions">
            {phase === 'idle' && (
              <button className="btn btn-primary" type="button" onClick={enableCamera}>
                Enable camera
              </button>
            )}
            {phase === 'ready' && (
              <>
                <button className="btn btn-primary" type="button" onClick={startRecording}>
                  Start recording
                </button>
                <button className="btn btn-ghost" type="button" onClick={reset}>
                  Change settings
                </button>
              </>
            )}
            {phase === 'recording' && (
              <button className="btn btn-primary" type="button" onClick={stopRecording}>
                Stop
              </button>
            )}
            {phase === 'review' && (
              <>
                <button className="btn btn-primary" type="button" onClick={upload}>
                  {error ? 'Retry upload' : 'Upload recording'}
                </button>
                <button className="btn btn-ghost" type="button" onClick={reset}>
                  Record again
                </button>
              </>
            )}
            {phase === 'done' && (
              <>
                <Link className="btn btn-primary" to="/dashboard">
                  Open dashboard
                </Link>
                <button className="btn btn-ghost" type="button" onClick={reset}>
                  Record another clip
                </button>
              </>
            )}
          </div>

          {phase === 'uploading' && (
            <>
              <p className="status">
                Uploading {progress}%{chunkLabel ? `. ${chunkLabel}` : ''}
              </p>
              <div className="progress" aria-hidden="true">
                <span style={{ transform: `scaleX(${progress / 100})` }} />
              </div>
            </>
          )}
        </section>

        <aside className="rail">
          {phase !== 'done' && (
            <div className="setup-grid">
              <label className="field">
                <span>Resolution</span>
                <select
                  value={resolution}
                  onChange={(event) => setResolution(event.target.value as Resolution)}
                  disabled={settingsLocked}
                >
                  {(specs?.resolutions ?? ['720p', '1080p', '4k']).map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Frame rate</span>
                <select
                  value={fps}
                  onChange={(event) => setFps(Number(event.target.value))}
                  disabled={settingsLocked}
                >
                  {(specs?.fps_options ?? [24, 30, 60]).map((option) => (
                    <option key={option} value={option}>
                      {option} fps
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Camera</span>
                <select
                  value={camera}
                  onChange={(event) => setCamera(event.target.value as CameraFacing)}
                  disabled={settingsLocked}
                >
                  <option value="user">Front camera</option>
                  <option value="environment">Rear camera</option>
                </select>
              </label>
            </div>
          )}

          <dl className="spec-list">
            <div>
              <dt>Requested</dt>
              <dd>
                {resolution}, {fps} fps, {cameraLabel(camera)}
              </dd>
            </div>
            <div>
              <dt>Audio</dt>
              <dd>mono, 48 kHz</dd>
            </div>
            <div>
              <dt>Actual</dt>
              <dd>
                {settings?.width && settings?.height ? `${settings.width}×${settings.height}` : 'waiting'}
                {settings?.fps ? `, ${settings.fps} fps` : ''}
              </dd>
            </div>
            <div className={belowSpec ? 'warn' : undefined}>
              <dt>Captured audio</dt>
              <dd>
                {settings?.channels && settings?.sampleRate
                  ? `${settings.channels} ch, ${settings.sampleRate} Hz`
                  : 'waiting'}
              </dd>
            </div>
          </dl>
        </aside>
      </div>

      {apiHint && <p className="status">{apiHint}</p>}
      {error && <p className="status error">{error}</p>}
      {belowSpec && phase !== 'idle' && (
        <p className="status">This device did not hit every chosen spec. The clip can still be uploaded.</p>
      )}
    </main>
  )
}
