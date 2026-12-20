export const BOOST_STEPS = [
  { value: 'waiting', label: 'Waiting to Start', icon: '\u23F3', description: 'Order received, preparing to begin' },
  { value: 'preparing', label: 'Preparing', icon: '\u2699\uFE0F', description: 'Getting character/account ready' },
  { value: 'in_progress', label: 'In Progress', icon: '\uD83C\uDFAE', description: 'Actively working on the boost' },
  { value: 'final_stage', label: 'Final Stage', icon: '\uD83C\uDFC1', description: 'Almost done, finishing up objectives' },
  { value: 'wrapping_up', label: 'Wrapping Up', icon: '\u2728', description: 'Final checks and cleanup' },
  { value: 'waiting_completion', label: 'Waiting for Completion', icon: '\u2705', description: 'Ready for admin to mark complete' },
  { value: 'completed', label: 'Completed', icon: '\uD83C\uDFC6', description: 'Boost finished successfully' },
]
