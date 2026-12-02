import {
  Activity, Aperture, Bell, Database, FileText, Globe, LayoutDashboard, MessageSquare, Monitor, Music2, Orbit, Radar, Settings,
} from 'lucide-react'

export const modules = [
  { id: 'systems', label: 'Command Center', icon: LayoutDashboard },
  { id: 'ambient', label: 'Ambient Intelligence', icon: Radar },
  { id: 'conversation', label: 'AI Conversation', icon: MessageSquare },
  { id: 'vision', label: 'AI Vision', icon: Aperture },
  { id: 'desktop', label: 'Desktop Control', icon: Monitor },
  { id: 'files', label: 'File Management', icon: FileText },
  { id: 'browser', label: 'Browser Intelligence', icon: Globe },
  { id: 'media', label: 'Media Center', icon: Music2 },
  { id: 'memory', label: 'Memory', icon: Database },
  { id: 'tasks', label: 'Reminders', icon: Bell },
  { id: 'settings', label: 'Settings', icon: Settings },
  { id: 'mission', label: 'Mission Center', icon: Orbit },
  { id: 'weather', label: 'Weather', icon: Activity },
] as const

export type ModuleId = typeof modules[number]['id']
