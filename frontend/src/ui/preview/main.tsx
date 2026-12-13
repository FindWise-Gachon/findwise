import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../../tokens.css'
import './preview.css'
import { Preview } from './Preview'

createRoot(document.getElementById('root')!).render(<StrictMode><Preview /></StrictMode>)
