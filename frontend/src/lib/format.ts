import type { Metric } from './types'

const locale = 'en-IE'
export const date = (value: string | Date) =>
  new Date(value).toLocaleDateString(locale, { day: 'numeric', month: 'short', year: 'numeric' })
export const shortDate = (value: string | Date) =>
  new Date(value).toLocaleDateString(locale, { day: 'numeric', month: 'short' })
export const time = (value: string | Date) =>
  new Date(value).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' })
export const dateTime = (value: string | Date) => `${shortDate(value)}, ${time(value)}`

export function ago(value: string): string {
  const minutes = Math.round((Date.now() - new Date(value).getTime()) / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.round(minutes / 60)} h ago`
  const days = Math.round(minutes / 1440)
  return days === 1 ? 'yesterday' : days < 14 ? `${days} days ago` : shortDate(value)
}

export function age(born: string): number {
  const birth = new Date(born), today = new Date()
  const hadBirthday = today.getMonth() > birth.getMonth()
    || (today.getMonth() === birth.getMonth() && today.getDate() >= birth.getDate())
  return today.getFullYear() - birth.getFullYear() - (hadBirthday ? 0 : 1)
}

/** 'shortness_of_breath' becomes 'Shortness of breath'. */
export const words = (value: string) => {
  const plain = value.replaceAll('_', ' ')
  return plain.charAt(0).toUpperCase() + plain.slice(1)
}
export const initials = (name: string) =>
  name.replace(/^Dr /, '').split(' ').map((part) => part[0]).slice(0, 2).join('').toUpperCase()
export const firstName = (name: string) => name.replace(/^Dr /, '').split(' ')[0]
export const isoToday = () => new Date().toLocaleDateString('en-CA')

export const METRICS: Record<Metric, { label: string; unit: string }> = {
  pain: { label: 'Pain', unit: '/10' },
  temperature: { label: 'Temperature', unit: '°C' },
  systolic: { label: 'Systolic pressure', unit: 'mmHg' },
  diastolic: { label: 'Diastolic pressure', unit: 'mmHg' },
  heart_rate: { label: 'Heart rate', unit: 'bpm' },
  oxygen_saturation: { label: 'Oxygen saturation', unit: '%' },
}
/** Measurements in a fixed order, with blood pressure written the usual way: 129/76. */
export function readings(vitals: Partial<Record<Metric, number>>): { label: string; value: string }[] {
  const { temperature, systolic, diastolic, heart_rate, oxygen_saturation } = vitals
  return [
    temperature !== undefined && { label: 'Temperature', value: withUnit('temperature', temperature) },
    systolic !== undefined && diastolic !== undefined && { label: 'Blood pressure', value: `${systolic}/${diastolic} mmHg` },
    heart_rate !== undefined && { label: 'Heart rate', value: withUnit('heart_rate', heart_rate) },
    oxygen_saturation !== undefined && { label: 'Oxygen saturation', value: withUnit('oxygen_saturation', oxygen_saturation) },
  ].filter((item) => item !== false)
}
export const withUnit = (metric: Metric, value: number) => {
  const { unit } = METRICS[metric]
  return `${value}${unit === '/10' || unit === '%' ? '' : ' '}${unit}`
}
