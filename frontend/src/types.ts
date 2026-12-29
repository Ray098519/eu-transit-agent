export interface Leg {
  mode: string; line: string; from_name: string; to_name: string
  departure: string; arrival: string; path: [number, number][]
}
export interface Route {
  duration_minutes: number; transfers: number; departure: string; arrival: string; legs: Leg[]
}
export interface ChatResponse {
  reply: string; query: Record<string, unknown>; routes: Route[]; demo_data: boolean; steps: string[]
}
