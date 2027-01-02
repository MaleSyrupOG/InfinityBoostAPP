import { operationsApi } from '../services/api'
import { apiReason } from './apiError'

/** The files of a dispute, with the limits of the API. */
export const MAX_EVIDENCE_FILES = 20
const MAX_EVIDENCE_SIZE = 10 * 1024 * 1024 // 10 MB
export const EVIDENCE_TYPES = ['image/jpeg', 'image/png', 'image/gif', 'image/webp', 'application/pdf']

/** Why this one cannot be sent. Null: it can. */
export function whyNotEvidence(file: File): string | null {
  if (file.size > MAX_EVIDENCE_SIZE) return `${file.name} is larger than 10 MB`
  // Allow empty MIME: the backend validates via magic bytes
  if (file.type && !EVIDENCE_TYPES.includes(file.type)) return `${file.name} is not a JPG, PNG, GIF, WebP or PDF`
  return null
}

/** Sends them one by one: one that is refused stops none of the others, and `refused` hears why. Returns how many were sent. */
export async function sendEvidence(disputeId: string, files: File[], refused: (name: string, why: string) => void): Promise<number> {
  let sent = 0
  for (const file of files) {
    try {
      await operationsApi.uploadDisputeEvidence(disputeId, file)
      sent += 1
    } catch (error) {
      refused(file.name, apiReason(error, 'No answer came. Look at the files of the dispute, and add it there if it is missing.'))
    }
  }
  return sent
}
