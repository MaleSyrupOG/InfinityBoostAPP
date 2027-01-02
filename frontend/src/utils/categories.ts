import { Gamepad2, KeyRound, LayoutGrid, Medal, Package, PenLine, Swords, TrendingUp, Trophy, type LucideIcon } from 'lucide-react'

/** The icon of each tab of the shop on the web. Discord has the emojis of the API, because it has nothing else. */
const ICONS: Record<string, LucideIcon> = {
  all: LayoutGrid,
  bundles: Package,
  MYTHIC_PLUS: KeyRound,
  RAID: Swords,
  PVP: Trophy,
  LEVELING: TrendingUp,
  ACHIEVEMENT: Medal,
  custom_order: PenLine,
}

export const categoryIcon = (category: string): LucideIcon => ICONS[category] ?? Gamepad2
