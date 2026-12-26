export type Role = 'admin' | 'doctor' | 'nurse' | 'patient'
export type Severity = 'info' | 'warning' | 'urgent'
export type Condition = 'better' | 'same' | 'worse'
export type Metric = 'temperature' | 'systolic' | 'diastolic' | 'heart_rate' | 'oxygen_saturation' | 'pain'

export interface User { id: string; email: string; full_name: string; role: Role }
export interface Session { access_token: string; user: User }
export interface Paged<T> { items: T[]; total: number; page: number; size: number }
export interface Person { id: string; full_name: string; role: Role; specialty?: string | null }
export interface Ref { id: string; name: string }

export interface Episode {
  id: string; status: 'active' | 'completed'; starts_on: string; ends_on: string; day: number; total_days: number
  outcome: string | null; closed_at: string | null; overdue_for_review: boolean
}
export interface PatientRow {
  id: string; full_name: string; record_number: string; date_of_birth: string; sex: string; episode: Episode | null
  open_alerts: number; severity: Severity | null; last_check_in_at: string | null; condition: Condition | null
  pain_history: number[]
}
export interface PatientRecord {
  id: string; full_name: string; record_number: string; date_of_birth: string; sex: string; phone: string | null
  emergency_contact_name: string | null; emergency_contact_phone: string | null; is_synthetic: boolean
  hospital: Ref | null; episode: Episode | null; team: Person[]; open_alerts: number
}
export interface Finding { code: string; severity: Severity; text: string }
export interface CheckIn {
  id: string; patient_id: string; submitted_at: string; condition: Condition; pain_level: number | null
  adherence: 'taken' | 'partial' | 'missed' | 'none_prescribed'; comments: string | null; contact_requested: boolean
  vitals: Partial<Record<Metric, number>>; symptoms: { code: string; note: string | null }[]
  corrections: { field: string; old_value: string | null; new_value: string; reason: string; created_at: string }[]
  findings?: Finding[]; patient_name?: string
}
export interface Alert {
  id: string; patient: { id: string; full_name: string; record_number: string }; source: string; severity: Severity
  status: 'open' | 'acknowledged' | 'escalated' | 'resolved'; title: string; findings: Finding[]; created_at: string
  acknowledged_by: string | null; acknowledged_at: string | null; escalated_by: string | null
  escalated_at: string | null; escalation_note: string | null; resolved_by: string | null; resolved_at: string | null
  resolution_note: string | null
}
export interface Task {
  id: string; title: string; details: string | null; due_on: string; overdue: boolean
  status: 'pending' | 'in_progress' | 'completed' | 'cancelled'; completed_at: string | null; assignee: Person
  patient: { id: string; full_name: string }
}
export interface Appointment {
  id: string; patient: { id: string; full_name: string }; clinician: Person; starts_at: string; minutes: number
  kind: 'in_person' | 'video' | 'phone'; location: string | null; reason: string
  status: 'scheduled' | 'completed' | 'cancelled'
}
export interface Medication {
  id: string; name: string; dosage: string; times: string[]; instructions: string | null; starts_on: string
  ends_on: string | null; active: boolean; stop_reason: string | null
}
export interface Rule {
  metric: Metric; required: boolean; low: number | null; high: number | null; critical_low: number | null
  critical_high: number | null; trend_change: number | null
}
export interface CarePlan {
  id: string; episode_id: string; version: number; title: string; goals: string[]; instructions: string
  change_reason: string | null; created_at: string; author: Person; rules: Rule[]
}
export interface Discharge {
  id: string; diagnosis: string; instructions: string; medication_instructions: string | null
  recommendations: string | null; monitoring_requirements: string | null; follow_up_on: string | null
  doctor: Person; nurse: Person | null; created_at: string
  admission: { id: string; admitted_on: string; discharged_on: string | null; reason: string; department: string | null }
}
export interface Series {
  metric: Metric; label: string; unit: string; points: { at: string; value: number }[]; low: number | null; high: number | null
}
export interface Trend {
  metric: Metric; label: string; unit: string; latest: number; recent_average: number; earlier_average: number | null
  slope_per_day: number | null; direction: 'rising' | 'falling' | 'steady' | 'varying' | 'not_enough_data'; readings: number
}
export interface Summary {
  id: string; content: string; provider: string; model: string; note: string | null; is_demo: boolean
  created_at: string; reviewed_at: string | null; reviewed_by: string | null
}
export interface Message {
  id: string; body: string; created_at: string; sender: Person; read_at: string | null
  analysis?: { category: string | null; concern: string | null; summary: string | null; urgent: boolean; analyzed_by: string | null }
}
export interface Note { id: string; kind: string; content: string; created_at: string; author: Person }
export interface Notification {
  id: string; title: string; body: string; link: string | null; severity: Severity; created_at: string; read_at: string | null
}
export interface Staff {
  id: string; full_name: string; email: string; role: Role; is_active: boolean; activated: boolean; hospital: Ref
  department: string | null; specialty: string | null; can_register_patients: boolean | null; patients: number
}
export interface Hospital { id: string; name: string; city: string; phone: string | null; is_active: boolean; departments: Ref[] }
