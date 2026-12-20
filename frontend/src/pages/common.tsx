import { BusyIndicator, IllustratedMessage, MessageStrip } from '@ui5/webcomponents-react'
import type { ReactNode } from 'react'

export function Loading() {
  return <BusyIndicator active style={{ width: '100%', padding: '3rem 0' }} />
}

export function LoadError({ error }: { error: unknown }) {
  const message = error instanceof Error ? error.message : String(error)
  return (
    <MessageStrip design="Negative" hideCloseButton>
      Could not load data from the API: {message}. Check that the backend is running
      (make run) and the database is seeded (make seed match).
    </MessageStrip>
  )
}

export function Empty({ title, subtitle }: { title: string; subtitle: ReactNode }) {
  return <IllustratedMessage name="NoData" titleText={title} subtitleText={String(subtitle)} />
}
