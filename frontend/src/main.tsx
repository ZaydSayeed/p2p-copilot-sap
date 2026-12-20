import '@ui5/webcomponents-react/dist/Assets.js'
import '@ui5/webcomponents-icons/dist/AllIcons.js'
import { ThemeProvider } from '@ui5/webcomponents-react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { bootstrapAuth } from './auth'
import './styles.css'

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } },
})

const root = createRoot(document.getElementById('root')!)

bootstrapAuth().then(
  () => root.render(
  <StrictMode>
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>
    </ThemeProvider>
  </StrictMode>,
  ),
  (error: Error) => root.render(
    <p style={{ padding: '2rem', fontFamily: 'sans-serif' }}>
      Could not start P2P Copilot: {error.message}
    </p>,
  ),
)
