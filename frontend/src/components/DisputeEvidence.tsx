import type { ReactNode } from 'react'
import { FileText, Film, ImageOff } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { operationsApi, type DisputeEvidenceFile } from '../services/api'
import { resolveUploadUrl } from '../services/api/client'
import PrivateImage from './PrivateImage'
import { formatDate } from '../utils/format'

/** Without the signature of its link, which opens the file. */
const fileName = (file: DisputeEvidenceFile) => file.file_url.split('?')[0].split('/').pop() ?? ''

/** A dispute with its messages and its files, for whoever has it open. */
export function useDisputeDetail(disputeId: string | undefined) {
  return useQuery({
    queryKey: ['dispute-detail', disputeId],
    queryFn: () => operationsApi.getDispute(disputeId!),
    enabled: !!disputeId,
    // Somebody can settle it meanwhile. And the links of the files last five minutes at least: whoever clicks on one needs it to work.
    refetchInterval: 60 * 1000,
    refetchIntervalInBackground: true,
    refetchOnWindowFocus: 'always',
  })
}

interface DisputeEvidenceProps {
  disputeId: string
  /** The button to add more, where somebody can. */
  children?: ReactNode
}

/** The files of a dispute, for the people in it and for the admins who resolve it. */
export default function DisputeEvidence({ disputeId, children }: DisputeEvidenceProps) {
  const { data, isLoading, isError, refetch } = useDisputeDetail(disputeId)
  const files: DisputeEvidenceFile[] = data?.data?.evidence ?? []

  return (
    <div>
      <div className="flex items-center justify-between gap-2 mb-2">
        <div className="text-sm text-gray-400">Evidence{data && ` (${files.length})`}</div>
        {children}
      </div>
      {files.length > 0 ? (
        <div className="space-y-2">
          {files.map((file) => (
            <div key={file.id} className="flex items-center gap-3 bg-midnight-deep rounded-lg p-3">
              <div className="flex-shrink-0 w-8 h-8 rounded bg-gray-700 flex items-center justify-center text-gray-300">
                {file.file_type === 'image' ? (
                  <PrivateImage
                    link={file.file_url}
                    renew={refetch}
                    alt={fileName(file)}
                    className="w-8 h-8 object-cover rounded"
                    fallback={(
                      <span role="img" aria-label="This picture cannot be shown" title="This picture cannot be shown"><ImageOff size={16} aria-hidden="true" /></span>
                    )}
                  />
                ) : file.file_type === 'video' ? <Film size={16} aria-hidden="true" /> : <FileText size={16} aria-hidden="true" />}
              </div>
              <div className="flex-1 min-w-0">
                <a
                  href={resolveUploadUrl(file.file_url)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-sm text-blue-400 hover:underline truncate block"
                >
                  {fileName(file)}
                </a>
                {file.description && (
                  <p className="text-xs text-gray-500 truncate">{file.description}</p>
                )}
              </div>
              <div className="text-xs text-gray-500 flex-shrink-0">
                {formatDate(file.uploaded_at)}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="text-sm text-gray-500 bg-midnight-deep rounded-lg p-3 text-center">
          {isLoading ? 'Loading...' : isError && !data ? 'The evidence could not be loaded' : 'No evidence uploaded yet'}
        </div>
      )}
    </div>
  )
}
