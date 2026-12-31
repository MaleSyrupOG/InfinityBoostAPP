import { useState } from 'react'
import { Download, Upload } from 'lucide-react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { adminApi } from '../../../services/api'
import PageHead from '../../../components/admin/PageHead'
import { useToast } from '../../../components/admin/shared'
import BlockTitle from '../../../components/ui/BlockTitle'
import { FailedQuery } from '../../../components/ui/QueryError'
import { apiReason } from '../../../utils/apiError'
import { counted } from '../../../utils/format'

interface ImportResult {
  total_rows: number
  successful: number
  failed: number
  errors: { row: number; error: string }[]
}

export default function BulkImportTab() {
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const [importResult, setImportResult] = useState<ImportResult | null>(null)
  const [refusal, setRefusal] = useState<string | null>(null)

  const templateQuery = useQuery({
    queryKey: ['import-template'],
    queryFn: () => adminApi.getBulkImportTemplate(),
  })

  const importMutation = useMutation({
    mutationFn: (file: File) => adminApi.bulkImportOrders(file),
    onSuccess: (res) => {
      setImportResult(res.data)
      if (!res.data.successful) {
        addToast({
          type: 'error',
          title: 'No orders were imported',
          message: res.data.total_rows
            ? 'Correct the rows below and choose the file again.'
            : 'The file has no orders under the names of the columns.',
        })
        return
      }
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      addToast({ type: 'success', title: `${res.data.successful} of ${counted(res.data.total_rows, 'order')} imported` })
    },
    // Here and not in a notice that goes away: it says what to correct in the file.
    onError: (err) => setRefusal(apiReason(err, err.message)),
  })

  const template = templateQuery.data?.data
  const columns = template?.columns || []

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    // The browser says nothing when the same file is chosen again, and that is how a corrected one comes back.
    e.target.value = ''
    if (!file) return
    // Also for a file that is not sent: the old result would look like its own.
    setImportResult(null)
    setRefusal(null)
    if (!file.name.toLowerCase().endsWith('.csv')) {
      addToast({ type: 'error', title: 'It is not a CSV file', message: 'Save it as CSV and choose it again.' })
      return
    }
    // The API refuses it too, for a file that is chosen before the template arrives.
    if (template && file.size > template.max_mb * 1024 * 1024) {
      addToast({ type: 'error', title: 'The file is too large', message: `It can have ${template.max_mb} MB at most.` })
      return
    }
    importMutation.mutate(file)
  }

  const downloadTemplate = () => {
    if (!template?.example) return
    const blob = new Blob([template.example], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'order_import_template.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead />
      <div className="grid lg:grid-cols-2 gap-4 sm:gap-6 items-start">
        {/* Upload Section */}
        <div className="card p-4 sm:p-6">
          <BlockTitle>Import a File</BlockTitle>
          {/* The first step: the file is this one, filled in */}
          {!templateQuery.isLoadingError && (
            <button type="button" onClick={downloadTemplate} disabled={!template} className="btn-secondary text-sm w-full inline-flex items-center justify-center gap-1.5 mb-4">
              <Download size={14} aria-hidden="true" /> Download Template CSV
            </button>
          )}
          <label className="relative block border-2 border-dashed border-gray-600 rounded-lg p-8 text-center cursor-pointer hover:border-wow-gold has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-wow-gold transition-colors">
            {/* Out of sight and not hidden: the keyboard goes to it, and the box shows its focus */}
            <input
              type="file"
              accept=".csv"
              onChange={handleFileSelect}
              disabled={importMutation.isPending}
              className="sr-only"
            />
            <Upload size={32} aria-hidden="true" className="mx-auto mb-2 text-gray-400" />
            <span className="text-gray-400">Select CSV file</span>
          </label>
          <p className="mt-3 text-xs text-gray-400">
            Imported orders wait for their payment, like any other, and are cancelled if it does not arrive in time.
            No ticket is opened in Discord and nobody tells the customers about the new order: let them know
            yourself, or the first thing they hear may be that it was cancelled.
          </p>

          {importMutation.isPending && (
            <div className="mt-4 text-center text-wow-gold">Importing orders...</div>
          )}

          {refusal && (
            <div role="alert" className="mt-4 p-4 bg-red-500/10 border border-red-500/30 rounded-lg text-sm text-red-300 break-words">
              <h3 className="font-medium text-red-400 mb-1">Import failed</h3>
              <p>{refusal}</p>
            </div>
          )}

          {importResult && (
            <div className="mt-4 p-4 bg-wow-accent/20 rounded-lg">
              <h3 className="font-medium mb-2">Import Results</h3>
              <div className="text-sm space-y-1">
                <div>Total rows: <span className="text-white">{importResult.total_rows}</span></div>
                <div>Successful: <span className="text-green-400">{importResult.successful}</span></div>
                <div>Failed: <span className="text-red-400">{importResult.failed}</span></div>
              </div>
              {importResult.successful > 0 && importResult.failed > 0 && (
                <p className="mt-3 text-sm text-yellow-400">
                  The other rows are already orders. Leave only the ones below in the file before you choose it
                  again, or they will be created twice.
                </p>
              )}
              {importResult.errors.length > 0 && (
                <div className="mt-3">
                  <div className="text-sm text-red-400 mb-1">Errors:</div>
                  <div className="max-h-32 overflow-y-auto text-xs">
                    {importResult.errors.map((err, i) => (
                      <div key={i} className="text-red-300">Row {err.row}: {err.error}</div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Template Info */}
        <div className="card p-4 sm:p-6">
          <BlockTitle>CSV Format</BlockTitle>
          {templateQuery.isLoadingError ? <FailedQuery query={templateQuery} what="the template" /> : !template ? (
            <div className="h-64 bg-wow-accent/30 rounded animate-pulse" />
          ) : (
            <>
              <p className="mb-3 text-sm text-gray-400">Up to {template.max_rows} orders and {template.max_mb} MB in each file.</p>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-gray-700 text-left text-gray-400">
                    <th className="py-1 font-medium">Column</th>
                    <th className="py-1 font-medium">In the File</th>
                  </tr>
                </thead>
                <tbody>
                  {columns.map((col: any) => (
                    <tr key={col.name} className="border-b border-gray-800 align-top">
                      <td className="py-1.5 pr-3">
                        <div className="font-mono text-white [overflow-wrap:anywhere]">{col.name}</div>
                        <div className="text-xs text-gray-400">{col.description}</div>
                      </td>
                      <td className="py-1.5"><span className={col.required ? 'text-white' : 'text-gray-400'}>{col.required ? 'Required' : 'Optional'}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
