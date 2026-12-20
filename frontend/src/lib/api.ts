const API_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

export type Resolution = '720p' | '1080p' | '4k'
export type CameraFacing = 'user' | 'environment'

export type SpecProfile = {
  resolutions: Resolution[]
  default_resolution: Resolution
  fps_options: number[]
  default_fps: number
  cameras: CameraFacing[]
  default_camera: CameraFacing
  channels: number
  sample_rate: number
  color: boolean
  max_duration_ms: number
  chunk_size_bytes: number
  max_upload_bytes_by_resolution: Record<string, number>
}

export type Contributor = {
  id: string
  display_name: string
  created_at: string
}

export type Recording = {
  id: string
  contributor_id: string
  contributor_name: string
  status: string
  mime_type: string | null
  byte_size: number | null
  duration_ms: number | null
  requested_resolution: string
  requested_width: number
  requested_height: number
  requested_fps: number
  requested_camera: string
  requested_channels: number
  requested_sample_rate: number
  actual_width: number | null
  actual_height: number | null
  actual_fps: number | null
  actual_channels: number | null
  actual_sample_rate: number | null
  device_type: string | null
  user_agent: string | null
  created_at: string
  completed_at: string | null
  playback_url: string | null
  spec_ok: boolean
  spec_notes: string[]
}

export type RecordingList = {
  items: Recording[]
  page: number
  page_size: number
  total: number
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, init)
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const body = await response.json()
      detail = body.detail || detail
    } catch {
      /* keep default */
    }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

export function getSpecs() {
  return request<SpecProfile>('/specs')
}

export function createContributor(display_name: string) {
  return request<Contributor>('/contributors', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ display_name }),
  })
}

export function initRecording(payload: {
  contributor_id: string
  mime_type: string
  resolution: Resolution
  fps: number
  camera: CameraFacing
  device_type: string
  user_agent: string
}) {
  return request<{
    recording_id: string
    storage_key: string
    chunk_size_bytes: number
    max_upload_bytes: number
    uploaded_parts: number[]
  }>('/recordings/init', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function getUploadStatus(recordingId: string) {
  return request<{
    recording_id: string
    status: string
    uploaded_parts: number[]
    chunk_size_bytes: number
    max_upload_bytes: number
  }>(`/recordings/${recordingId}/upload`)
}

export function createPartUpload(recordingId: string, partNumber: number) {
  return request<{
    recording_id: string
    part_number: number
    upload_url: string
    upload_method: string
    headers: Record<string, string>
  }>(`/recordings/${recordingId}/parts/${partNumber}`, { method: 'POST' })
}

export function ackPart(recordingId: string, partNumber: number) {
  return request<{
    recording_id: string
    part_number: number
    etag: string
    size: number
    status: string
  }>(`/recordings/${recordingId}/parts/${partNumber}/ack`, { method: 'POST' })
}

export function completeRecording(recordingId: string, payload: Record<string, unknown>) {
  return request<Recording>(`/recordings/${recordingId}/complete`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function failRecording(recordingId: string) {
  return request<Recording>(`/recordings/${recordingId}/fail`, { method: 'POST' })
}

export function listRecordings(page = 1) {
  return request<RecordingList>(`/recordings?page=${page}&page_size=20`)
}

export function getRecording(id: string) {
  return request<Recording>(`/recordings/${id}`)
}

export function uploadPartWithProgress(
  url: string,
  blob: Blob,
  headers: Record<string, string>,
  onProgress: (percent: number) => void,
) {
  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    Object.entries(headers).forEach(([key, value]) => xhr.setRequestHeader(key, value))
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        onProgress(Math.round((event.loaded / event.total) * 100))
      }
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve()
      else reject(new Error(`Chunk upload failed (${xhr.status})`))
    }
    xhr.onerror = () => reject(new Error('Chunk upload failed. Check your connection and retry.'))
    xhr.send(blob)
  })
}

export { API_URL }
