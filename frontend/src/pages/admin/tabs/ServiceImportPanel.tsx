import { FilePlus, RefreshCw } from 'lucide-react'
import { servicesApi } from '../../../services/api'
import { SlidePanel, useToast } from '../../../components/admin/shared'
import { apiReason } from '../../../utils/apiError'
import { MAX_BOOSTERS } from '../../../utils/team'

interface ServiceImportPanelProps {
  isOpen: boolean
  onClose: () => void
  serviceImportResult: any
  importServicesMutation: {
    isPending: boolean
    mutate: (args: { file: File; updateExisting: boolean }) => void
  }
}

export default function ServiceImportPanel({
  isOpen,
  onClose,
  serviceImportResult,
  importServicesMutation,
}: ServiceImportPanelProps) {
  const { addToast } = useToast()

  const handleServiceImportFile = (e: React.ChangeEvent<HTMLInputElement>, updateExisting: boolean) => {
    const file = e.target.files?.[0]
    if (file) {
      importServicesMutation.mutate({ file, updateExisting })
    }
    e.target.value = ''  // a corrected one can be chosen again
  }

  return (
    <SlidePanel
      isOpen={isOpen}
      onClose={onClose}
      title="Import Services"
      width="lg"
    >
      <div className="space-y-4">
        <div className="bg-wow-accent/20 rounded-lg p-4">
          <h3 className="font-medium mb-2">JSON Format</h3>
          <p className="text-sm text-gray-400 mb-2">
            Upload a JSON file with a &quot;services&quot; array. Each service should have:
          </p>
          <ul className="text-sm text-gray-400 list-disc list-inside space-y-1">
            <li><span className="text-white">name</span> - Service name (required)</li>
            <li><span className="text-white">category</span> - MYTHIC_PLUS, RAID, PVP, LEVELING, ACHIEVEMENT</li>
            <li><span className="text-white">description</span> - Service description</li>
            <li><span className="text-white">price_eu, price_us, price_kr, price_tw</span> - Prices in gold</li>
            <li><span className="text-white">default_boosters_required</span> - Boosters needed, 1 to {MAX_BOOSTERS} (1 if missing)</li>
            <li><span className="text-white">role_template</span> - How many tank, healer, mdps and rdps, adding up to the boosters needed (optional)</li>
            <li><span className="text-white">game</span> - Slug of its game (optional)</li>
            <li><span className="text-white">options</span> - Array of service options (optional)</li>
            <li><span className="text-white">raid_max_players, raid_prices</span> - Only for a raid: the players that fit in it, and its types of seat and items</li>
          </ul>
          <button
            type="button"
            onClick={async () => {
              try {
                const res = await servicesApi.getImportTemplate()
                const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json' })
                const url = URL.createObjectURL(blob)
                const a = document.createElement('a')
                a.href = url
                a.download = 'services_template.json'
                a.click()
                URL.revokeObjectURL(url)
              } catch (error) {
                addToast({ type: 'error', title: 'Failed to download the template', message: apiReason(error, 'Try again.') })
              }
            }}
            className="btn-secondary text-sm mt-3"
          >
            Download Template
          </button>
        </div>

        <div className="grid md:grid-cols-2 gap-4">
          {([
            [false, 'Add New Services Only', FilePlus, 'The ones that are there already stay as they are.'],
            [true, 'Update Existing Services', RefreshCw, 'The ones with the same name get what the file says.'],
          ] as const).map(([updateExisting, title, Icon, about]) => (
            <label
              key={title}
              className="relative block border-2 border-dashed border-gray-600 rounded-lg p-6 text-center cursor-pointer hover:border-wow-gold has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-wow-gold transition-colors"
            >
              <input type="file" accept=".json" onChange={(e) => handleServiceImportFile(e, updateExisting)} disabled={importServicesMutation.isPending} className="sr-only" />
              <Icon size={28} aria-hidden="true" className="mx-auto mb-2 text-gray-400" />
              <span className="block font-medium">{title}</span>
              <span className="block text-xs text-gray-400 mt-1">{about}</span>
            </label>
          ))}
        </div>

        {importServicesMutation.isPending && (
          <div className="text-center text-wow-gold py-4">Importing services...</div>
        )}

        {serviceImportResult && (
          <div className="bg-wow-accent/20 rounded-lg p-4">
            <h3 className="font-medium mb-2">Import Results</h3>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm mb-3">
              <div>
                <div className="text-gray-400">Total</div>
                <div className="text-white font-bold">{serviceImportResult.total}</div>
              </div>
              <div>
                <div className="text-gray-400">Created</div>
                <div className="text-green-400 font-bold">{serviceImportResult.created}</div>
              </div>
              <div>
                <div className="text-gray-400">Updated</div>
                <div className="text-blue-400 font-bold">{serviceImportResult.updated}</div>
              </div>
              <div>
                <div className="text-gray-400">Skipped</div>
                <div className="text-yellow-400 font-bold">{serviceImportResult.skipped}</div>
              </div>
            </div>
            {serviceImportResult.errors?.length > 0 && (
              <div>
                <div className="text-sm text-red-400 mb-1">Errors:</div>
                <div className="max-h-32 overflow-y-auto text-xs space-y-1">
                  {serviceImportResult.errors.map((err: any, i: number) => (
                    <div key={i} className="text-red-300">
                      {err.name}: {err.error}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </SlidePanel>
  )
}
