import {
  Activity, BarChart3, BookOpen, Boxes, FileCheck2, LayoutDashboard, Network, ShieldAlert, SlidersHorizontal,
} from 'lucide-react'

export type Route =
  | 'overview'
  | 'architecture'
  | 'configuration'
  | 'simulation'
  | 'attacks'
  | 'comparison'
  | 'results'
  | 'provenance'
  | 'documentation'

export const NAV_ITEMS: { id: Route; label: string; icon: typeof Activity; section: string }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, section: 'Research' },
  { id: 'architecture', label: 'Architecture', icon: Network, section: 'Research' },
  { id: 'configuration', label: 'Experiment configuration', icon: SlidersHorizontal, section: 'Experiments' },
  { id: 'simulation', label: 'Federated simulation', icon: Activity, section: 'Experiments' },
  { id: 'attacks', label: 'Attack simulation', icon: ShieldAlert, section: 'Experiments' },
  { id: 'comparison', label: 'Aggregation comparison', icon: BarChart3, section: 'Analysis' },
  { id: 'results', label: 'Results dashboard', icon: Boxes, section: 'Analysis' },
  { id: 'provenance', label: 'Provenance', icon: FileCheck2, section: 'Analysis' },
  { id: 'documentation', label: 'Documentation', icon: BookOpen, section: 'Reference' },
]

export const NAV_SECTIONS = ['Research', 'Experiments', 'Analysis', 'Reference']

export function routeFromHash(): Route {
  const route = window.location.hash.replace(/^#\/?/, '').split('?')[0] as Route
  return NAV_ITEMS.some(item => item.id === route) ? route : 'overview'
}
