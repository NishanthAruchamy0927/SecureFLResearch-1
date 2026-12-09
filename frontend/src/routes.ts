import {
  Activity, BarChart3, BookOpen, Boxes, FileCheck2, Gauge, LayoutDashboard, Network, ShieldAlert, SlidersHorizontal, Target, Users,
} from 'lucide-react'

export type Route =
  | 'overview'
  | 'objectives'
  | 'architecture'
  | 'configuration'
  | 'simulation'
  | 'attacks'
  | 'comparison'
  | 'clients'
  | 'performance'
  | 'results'
  | 'provenance'
  | 'documentation'

export const NAV_ITEMS: { id: Route; label: string; icon: typeof Activity; section: string }[] = [
  { id: 'overview', label: 'Research overview', icon: LayoutDashboard, section: 'Research' },
  { id: 'objectives', label: 'Research objectives', icon: Target, section: 'Research' },
  { id: 'architecture', label: 'System architecture', icon: Network, section: 'Research' },
  { id: 'configuration', label: 'Experiment configuration', icon: SlidersHorizontal, section: 'Experiments' },
  { id: 'simulation', label: 'Federated simulation', icon: Activity, section: 'Experiments' },
  { id: 'attacks', label: 'Attack simulation', icon: ShieldAlert, section: 'Experiments' },
  { id: 'comparison', label: 'Aggregation comparison', icon: BarChart3, section: 'Analysis' },
  { id: 'clients', label: 'Client analysis', icon: Users, section: 'Analysis' },
  { id: 'performance', label: 'Performance dashboard', icon: Gauge, section: 'Analysis' },
  { id: 'results', label: 'Results & statistics', icon: Boxes, section: 'Analysis' },
  { id: 'provenance', label: 'Provenance & reproducibility', icon: FileCheck2, section: 'Analysis' },
  { id: 'documentation', label: 'Research documentation', icon: BookOpen, section: 'Reference' },
]

export const NAV_SECTIONS = ['Research', 'Experiments', 'Analysis', 'Reference']

export function routeFromHash(): Route {
  const route = window.location.hash.replace(/^#\/?/, '').split('?')[0] as Route
  return NAV_ITEMS.some(item => item.id === route) ? route : 'overview'
}
