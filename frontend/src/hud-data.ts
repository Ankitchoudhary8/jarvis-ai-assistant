export type SystemMetrics = {
  cpu: number | null
  ram: number | null
  battery: number | null
  charging: boolean | null
}

export type Task = {id: number; title: string; due_at: string | null; completed: boolean}
export type ActivityEntry = {
  id: number
  title: string
  detail: string
  time: Date
  outcome: 'completed' | 'cancelled' | 'failed'
}

export function readSystemMetrics(report: string): SystemMetrics {
  function percent(match: RegExpMatchArray | null) {
    if (!match) return null
    const value = Number(match[1])
    return Number.isFinite(value) && value >= 0 && value <= 100 ? value : null
  }
  const battery = report.match(/^Battery:\s*(\d+(?:\.\d+)?)%,\s*(plugged in|on battery power)\./m)
  return {
    cpu: percent(report.match(/^CPU usage:\s*(\d+(?:\.\d+)?)%\./m)),
    ram: percent(report.match(/^RAM usage:\s*(\d+(?:\.\d+)?)%(?=[\s.]|$)/m)),
    battery: percent(battery),
    charging: battery ? battery[2] === 'plugged in' : null,
  }
}

export async function readChatStream(response: Response, onDelta: (text: string) => void) {
  const reader = response.body?.getReader()
  if (!reader) throw new Error('The backend returned an empty stream.')
  const decoder = new TextDecoder()
  let buffer = ''
  let text = ''
  function consume(line: string) {
    if (!line.trim()) return false
    const event = JSON.parse(line)
    if (event.type === 'error') {
      throw new Error(typeof event.message === 'string' ? event.message : 'The AI stream failed.')
    }
    if (event.type === 'delta' && typeof event.text === 'string') {
      text += event.text
      if (text.length > 64000) throw new Error('The streamed response exceeded its size limit.')
      onDelta(text)
    }
    return event.type === 'done'
  }
  try {
    while (true) {
      const { done, value } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''
      for (const line of lines) {
        if (consume(line)) return text
      }
      if (buffer.length > 262144) throw new Error('The backend sent an oversized stream event.')
      if (done) {
        if (consume(buffer)) return text
        throw new Error('The AI stream ended before the response was complete.')
      }
    }
  } finally {
    void reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export function greetingFor(date: Date) {
  const hour = date.getHours()
  if (hour >= 5 && hour < 12) return 'Good morning'
  if (hour >= 12 && hour < 17) return 'Good afternoon'
  return 'Good evening'
}
