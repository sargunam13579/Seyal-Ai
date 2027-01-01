import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { initAppearanceFromStorage } from './utils/appearance'
import App from './App.tsx'

initAppearanceFromStorage()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
