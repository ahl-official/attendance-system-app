import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import './index.css'

// Chrome blocks GPS on plain HTTP. Send phone browsers to HTTPS (ADMS uses /iclock, not this SPA).
const HTTPS_APP = 'https://103.204.169.245.sslip.io'
if (
  typeof window !== 'undefined' &&
  !window.isSecureContext &&
  !/^localhost$|^127\.0\.0\.1$/i.test(window.location.hostname)
) {
  window.location.replace(`${HTTPS_APP}${window.location.pathname}${window.location.search}${window.location.hash}`)
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>
)
