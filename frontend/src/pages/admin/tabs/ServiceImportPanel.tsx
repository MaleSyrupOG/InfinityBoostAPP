import { useRef } from 'react'
import { servicesApi } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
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
  const serviceImportRef = useRef<HTMLInputElement>(null)

  const handleServiceImportFile = (e: React.ChangeEvent<HTMLInputElement>, updateExisting: boolean) => {
    const file = e.target.files?.[0]
    if (file) {
      importServicesMutation.mutate({ file, updateExisting })
    }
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
          <h4 className="font-medium mb-2">JSON Format</h4>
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
              } catch (err) {
                console.error(err)
              }
            }}
            className="btn-secondary text-sm mt-3"
          >
            Download Template
          </button>
        </div>

        <div className="grid md:grid-cols-2 gap-4">
          <div>
            <h4 className="font-medium mb-2">Add New Services Only</h4>
            <div
              onClick={() => serviceImportRef.current?.click()}
              className="border-2 border-dashed border-gray-600 rounded-lg p-6 text-center cursor-pointer hover:border-wow-gold transition-colors"
            >
              <input
                ref={serviceImportRef}
                type="file"
                accept=".json"
                onChange={(e) => handleServiceImportFile(e, false)}
                className="hidden"
              />
              <div className="text-3xl mb-2">&#128196;</div>
              <div className="text-gray-400 text-sm">Click to upload JSON</div>
              <div className="text-xs text-gray-500 mt-1">Skips existing services</div>
            </div>
          </div>
          <div>
            <h4 className="font-medium mb-2">Update Existing Services</h4>
            <div
              onClick={() => {
                const input = document.createElement('input')
                input.type = 'file'
                input.accept = '.json'
                input.onchange = (e) => handleServiceImportFile(e as any, true)
                input.click()
              }}
              className="border-2 border-dashed border-yellow-600/50 rounded-lg p-6 text-center cursor-pointer hover:border-yellow-500 transition-colors"
            >
              <div className="text-3xl mb-2">&#128260;</div>
              <div className="text-yellow-400 text-sm">Click to upload JSON</div>
              <div className="text-xs text-gray-500 mt-1">Updates services with matching names</div>
            </div>
          </div>
        </div>

        {importServicesMutation.isPending && (
          <div className="text-center text-wow-gold py-4">Importing services...</div>
        )}

        {serviceImportResult && (
          <div className="bg-wow-accent/20 rounded-lg p-4">
            <h4 className="font-medium mb-2">Import Results</h4>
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
