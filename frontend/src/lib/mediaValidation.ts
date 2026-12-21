export const MEDIA_FILE_EXTENSIONS = [
  '.mp4',
  '.mov',
  '.mkv',
  '.webm',
  '.avi',
  '.jpg',
  '.jpeg',
  '.png',
  '.webp',
  '.mp3',
  '.wav',
] as const

export const REFERENCE_FILE_EXTENSIONS = [
  '.jpg',
  '.jpeg',
  '.png',
  '.webp',
  '.mp3',
  '.wav',
] as const

const configuredMaxUploadSizeMb = Number(import.meta.env.VITE_MAX_UPLOAD_SIZE_MB)

export const MAX_MEDIA_UPLOAD_SIZE_MB =
  Number.isFinite(configuredMaxUploadSizeMb) && configuredMaxUploadSizeMb > 0
    ? configuredMaxUploadSizeMb
    : 500
export const MAX_MEDIA_UPLOAD_SIZE_BYTES = MAX_MEDIA_UPLOAD_SIZE_MB * 1024 * 1024

type FileInfo = Pick<File, 'name' | 'size'>

function validateFile(
  file: FileInfo,
  allowedExtensions: readonly string[],
  label: string,
): string | null {
  const lastDotIndex = file.name.lastIndexOf('.')
  const extension = lastDotIndex > 0 ? file.name.slice(lastDotIndex).toLowerCase() : ''
  if (!allowedExtensions.includes(extension)) {
    return `Unsupported ${label} format. Supported formats: ${allowedExtensions.join(', ')}.`
  }
  if (file.size === 0) {
    return `${label} file is empty. Choose a non-empty file.`
  }
  if (file.size > MAX_MEDIA_UPLOAD_SIZE_BYTES) {
    return `${label} file exceeds the ${MAX_MEDIA_UPLOAD_SIZE_MB} MB upload limit.`
  }
  return null
}

export function validateMediaSelection(
  file: FileInfo | null,
  sourceUrl: string,
): string | null {
  const trimmedUrl = sourceUrl.trim()
  if (file && trimmedUrl) {
    return 'Choose either a media file or a public video URL, not both.'
  }
  if (!file && !trimmedUrl) {
    return 'Choose a media file or enter a public HTTP(S) video URL.'
  }
  if (file) {
    return validateFile(file, MEDIA_FILE_EXTENSIONS, 'media')
  }

  try {
    const url = new URL(trimmedUrl)
    if (!['http:', 'https:'].includes(url.protocol) || !url.hostname) {
      return 'Enter a valid public HTTP(S) URL.'
    }
  } catch {
    return 'Enter a valid public HTTP(S) URL.'
  }
  return null
}

export function validateReferenceSelection(file: FileInfo | null): string | null {
  if (!file) return 'Choose a reference image or audio file.'
  return validateFile(file, REFERENCE_FILE_EXTENSIONS, 'reference')
}
