import type { CameraFacing, Resolution } from './api'

export type CaptureSettings = {
  width: number | null
  height: number | null
  fps: number | null
  channels: number | null
  sampleRate: number | null
}

const RESOLUTION_SIZE: Record<Resolution, { width: number; height: number }> = {
  '720p': { width: 1280, height: 720 },
  '1080p': { width: 1920, height: 1080 },
  '4k': { width: 3840, height: 2160 },
}

export function deviceType() {
  const ua = navigator.userAgent
  if (/Mobi|Android|iPhone|iPad/i.test(ua)) return 'phone'
  return 'laptop'
}

export function pickMimeType() {
  const candidates = [
    'video/webm;codecs=vp9,opus',
    'video/webm;codecs=vp8,opus',
    'video/webm',
    'video/mp4',
  ]
  return candidates.find((type) => MediaRecorder.isTypeSupported(type)) || ''
}

export async function openCaptureStream(options: {
  resolution: Resolution
  fps: number
  camera: CameraFacing
}) {
  const size = RESOLUTION_SIZE[options.resolution]
  return navigator.mediaDevices.getUserMedia({
    video: {
      facingMode: options.camera,
      width: { ideal: size.width },
      height: { ideal: size.height },
      frameRate: { ideal: options.fps },
    },
    audio: {
      channelCount: { ideal: 1 },
      sampleRate: { ideal: 48000 },
      echoCancellation: true,
      noiseSuppression: true,
    },
  })
}

export function readCaptureSettings(stream: MediaStream): CaptureSettings {
  const video = stream.getVideoTracks()[0]?.getSettings() ?? {}
  const audio = stream.getAudioTracks()[0]?.getSettings() ?? {}
  return {
    width: video.width ?? null,
    height: video.height ?? null,
    fps: video.frameRate ? Math.round(video.frameRate) : null,
    channels: audio.channelCount ?? null,
    sampleRate: audio.sampleRate ?? null,
  }
}

export function formatDuration(ms: number) {
  const total = Math.max(0, Math.round(ms / 1000))
  const minutes = Math.floor(total / 60)
  const seconds = total % 60
  return `${minutes}:${seconds.toString().padStart(2, '0')}`
}

export function formatBytes(bytes: number | null) {
  if (!bytes) return 'none'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function cameraLabel(camera: string) {
  return camera === 'environment' ? 'Rear camera' : 'Front camera'
}
