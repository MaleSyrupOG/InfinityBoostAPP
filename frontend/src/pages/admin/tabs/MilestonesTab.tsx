import { formatGold } from '../../../utils/format'
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi } from '../../../services/api'
import type { MilestoneConfig, MilestoneConfigUpdate } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
import { toast } from 'sonner'

interface EditFormData {
  label: string
  order_threshold: number
  reward_type: string
  reward_value: number
  description: string
  icon: string
  is_active: boolean
  retroactive: boolean
}

export default function MilestonesTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [selectedConfig, setSelectedConfig] = useState<MilestoneConfig | null>(null)
  const [formData, setFormData] = useState<EditFormData | null>(null)

  const { data: configsData, isLoading, isError, refetch } = useQuery({
    queryKey: ['admin-milestone-configs'],
    queryFn: () => adminApi.getMilestoneConfigs(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const configs: MilestoneConfig[] = configsData?.data || []

  const updateMutation = useMutation({
    mutationFn: ({ milestone, data }: { milestone: string; data: MilestoneConfigUpdate }) =>
      adminApi.updateMilestoneConfig(milestone, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-milestone-configs'] })
      toast.success('Milestone config updated')
      setSelectedConfig(null)
      setFormData(null)
    },
    onError: (error: { response?: { data?: { detail?: string } } }) => {
      toast.error(error.response?.data?.detail || 'Failed to update milestone config')
    },
  })

  const openEdit = (config: MilestoneConfig) => {
    setSelectedConfig(config)
    setFormData({
      label: config.label,
      order_threshold: config.order_threshold,
      reward_type: config.reward_type,
      reward_value: config.reward_value,
      description: config.description || '',
      icon: config.icon || '',
      is_active: config.is_active,
      retroactive: config.retroactive,
    })
  }

  const handleSave = () => {
    if (!selectedConfig || !formData) return
    const update: MilestoneConfigUpdate = {
      label: formData.label,
      order_threshold: formData.order_threshold,
      reward_type: formData.reward_type,
      reward_value: formData.reward_value,
      description: formData.description || undefined,
      icon: formData.icon || undefined,
      is_active: formData.is_active,
      retroactive: formData.retroactive,
    }
    updateMutation.mutate({ milestone: selectedConfig.milestone, data: update })
  }

  const rewardTypeLabel = (type: string) => {
    switch (type) {
      case 'bonus_gold': return 'Bonus Gold'
      case 'recognition': return 'Recognition'
      case 'discount_code': return 'Discount Code'
      default: return type
    }
  }

  return (
    <div className="space-y-4 sm:space-y-6">
      <h3 className="text-lg font-bold text-white">Customer Milestone Configs</h3>

      {isLoading ? (
        <div className="space-y-3">
          {[...Array(6)].map((_, i) => (
            <div key={i} className="card p-4 animate-pulse">
              <div className="h-5 w-40 bg-wow-accent/50 rounded" />
            </div>
          ))}
        </div>
      ) : isError ? (
        <div className="card p-6 text-center">
          <div className="text-red-400 mb-2">Failed to load milestone configs.</div>
          <button type="button" onClick={() => refetch()} className="text-sm text-wow-gold hover:underline">
            Try again
          </button>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-gray-400 border-b border-gray-700">
                <th className="text-left py-3 px-4">Milestone</th>
                <th className="text-left py-3 px-4">Label</th>
                <th className="text-right py-3 px-4">Threshold</th>
                <th className="text-left py-3 px-4">Reward</th>
                <th className="text-right py-3 px-4">Value</th>
                <th className="text-center py-3 px-4">Active</th>
                <th className="text-center py-3 px-4">Retro</th>
                <th className="text-right py-3 px-4">Actions</th>
              </tr>
            </thead>
            <tbody>
              {configs.map((c) => (
                <tr key={c.id} className="border-b border-gray-800 hover:bg-wow-card/50">
                  <td className="py-3 px-4 text-gray-300">{c.icon} {c.milestone.replace(/_/g, ' ')}</td>
                  <td className="py-3 px-4 text-white font-medium">{c.label}</td>
                  <td className="py-3 px-4 text-right text-gray-300">{c.order_threshold}</td>
                  <td className="py-3 px-4 text-gray-300">{rewardTypeLabel(c.reward_type)}</td>
                  <td className="py-3 px-4 text-right text-wow-gold">
                    {c.reward_type === 'bonus_gold' ? `${formatGold(c.reward_value)}` : c.reward_value}
                  </td>
                  <td className="py-3 px-4 text-center">
                    <span className={`inline-block w-2 h-2 rounded-full ${c.is_active ? 'bg-green-400' : 'bg-red-400'}`} />
                  </td>
                  <td className="py-3 px-4 text-center">
                    <span className={`inline-block w-2 h-2 rounded-full ${c.retroactive ? 'bg-yellow-400' : 'bg-gray-600'}`} />
                  </td>
                  <td className="py-3 px-4 text-right">
                    <button
                      type="button"
                      onClick={() => openEdit(c)}
                      className="text-wow-gold hover:text-wow-gold/80 text-sm"
                    >
                      Edit
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Edit SlidePanel */}
      <SlidePanel
        isOpen={selectedConfig !== null}
        onClose={() => { setSelectedConfig(null); setFormData(null) }}
        title={`Edit: ${selectedConfig?.label || ''}`}
      >
        {formData && (
          <div className="space-y-4 p-4">
            <div>
              <label className="block text-sm text-gray-400 mb-1">Label</label>
              <input
                type="text"
                className="input w-full"
                value={formData.label}
                onChange={(e) => setFormData({ ...formData, label: e.target.value })}
              />
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Order Threshold</label>
              <input
                type="number"
                className="input w-full"
                min={1}
                value={formData.order_threshold}
                onChange={(e) => setFormData({ ...formData, order_threshold: parseInt(e.target.value) || 1 })}
              />
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Reward Type</label>
              <select
                className="input w-full"
                value={formData.reward_type}
                onChange={(e) => setFormData({ ...formData, reward_type: e.target.value })}
              >
                <option value="recognition">Recognition</option>
                <option value="bonus_gold">Bonus Gold</option>
                <option value="discount_code">Discount Code</option>
              </select>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Reward Value</label>
              <input
                type="number"
                className="input w-full"
                min={0}
                value={formData.reward_value}
                onChange={(e) => setFormData({ ...formData, reward_value: parseInt(e.target.value) || 0 })}
              />
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Description</label>
              <textarea
                className="input w-full"
                rows={3}
                value={formData.description}
                onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              />
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Icon (emoji)</label>
              <input
                type="text"
                className="input w-full"
                value={formData.icon}
                onChange={(e) => setFormData({ ...formData, icon: e.target.value })}
              />
            </div>
            <div className="flex items-center gap-4">
              <label className="flex items-center gap-2 text-sm text-gray-300">
                <input
                  type="checkbox"
                  checked={formData.is_active}
                  onChange={(e) => setFormData({ ...formData, is_active: e.target.checked })}
                />
                Active
              </label>
              <label className="flex items-center gap-2 text-sm text-gray-300" title="If enabled, qualifying customers who already passed this threshold will be retroactively awarded">
                <input
                  type="checkbox"
                  checked={formData.retroactive}
                  onChange={(e) => setFormData({ ...formData, retroactive: e.target.checked })}
                />
                Retroactive
              </label>
            </div>
            {formData.retroactive && (
              <div className="text-xs text-yellow-400 bg-yellow-400/10 rounded p-2">
                Enabling retroactive will award this milestone to all customers who already have enough completed orders.
              </div>
            )}
            <button
              type="button"
              className="btn-primary w-full"
              disabled={updateMutation.isPending}
              onClick={handleSave}
            >
              {updateMutation.isPending ? 'Saving...' : 'Save Changes'}
            </button>
          </div>
        )}
      </SlidePanel>
    </div>
  )
}
