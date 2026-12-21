import { describe, expect, it } from 'vitest'
import {
  MAX_MEDIA_UPLOAD_SIZE_BYTES,
  validateMediaSelection,
  validateReferenceSelection,
} from './mediaValidation'

describe('media upload validation', () => {
  it('accepts supported media extensions regardless of case', () => {
    expect(validateMediaSelection({ name: 'cut.MP4', size: 1 }, '')).toBeNull()
    expect(
      validateMediaSelection({ name: 'cut.mp4', size: MAX_MEDIA_UPLOAD_SIZE_BYTES }, ''),
    ).toBeNull()
    expect(validateMediaSelection({ name: '.mp4', size: 1 }, '')).toMatch(/Unsupported/)
  })

  it('rejects unsupported, empty, and oversized media files', () => {
    expect(validateMediaSelection({ name: 'cut.txt', size: 1 }, '')).toMatch(/Unsupported/)
    expect(validateMediaSelection({ name: 'cut.mp4', size: 0 }, '')).toMatch(/empty/)
    expect(
      validateMediaSelection({ name: 'cut.mp4', size: MAX_MEDIA_UPLOAD_SIZE_BYTES + 1 }, ''),
    ).toMatch(/upload limit/)
  })

  it('requires exactly one valid media source', () => {
    expect(validateMediaSelection(null, '')).toMatch(/Choose/)
    expect(validateMediaSelection({ name: 'cut.mp4', size: 1 }, 'https://example.com/video'))
      .toMatch(/either/)
    expect(validateMediaSelection(null, 'file:///video.mp4')).toMatch(/HTTP\(S\)/)
    expect(validateMediaSelection(null, 'https://example.com/video')).toBeNull()
  })

  it('allows only supported non-empty reference image and audio files', () => {
    expect(validateReferenceSelection({ name: 'brand.webp', size: 1 })).toBeNull()
    expect(validateReferenceSelection({ name: 'track.mp3', size: 1 })).toBeNull()
    expect(validateReferenceSelection({ name: 'clip.mp4', size: 1 })).toMatch(/Unsupported/)
    expect(validateReferenceSelection({ name: 'empty.wav', size: 0 })).toMatch(/empty/)
  })
})
