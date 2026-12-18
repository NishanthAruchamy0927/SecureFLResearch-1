/// <reference types="vitest/config" />
import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// The browser only ever talks to this dev server; /api is forwarded to the agent backend on
// 127.0.0.1:8100. The Gemini key stays in the backend and never reaches the browser.
const proxy = {
  '/api': {
    target: 'http://127.0.0.1:8100',
    changeOrigin: false,
    rewrite: (path: string) => path.replace(/^\/api/, ''),
  },
}

// Strict Content Security Policy for production builds (dev mode needs Vite's inline
// HMR preamble). No external scripts, styles, images, fonts or connections.
const CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self'",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
  "frame-ancestors 'none'",
].join('; ')

const csp = (): Plugin => ({
  name: 'securefl-csp',
  apply: 'build',
  transformIndexHtml: (html) =>
    html.replace('<head>', `<head><meta http-equiv="Content-Security-Policy" content="${CSP}"/>`),
})

export default defineConfig({
  plugins: [react(), csp()],
  // 5174 only: the original project's dashboard uses 5173 and its API 8000.
  server: { host: '127.0.0.1', port: 5174, strictPort: true, proxy },
  preview: { host: '127.0.0.1', port: 5174, strictPort: true, proxy },
  test: {
    environment: 'jsdom',
    setupFiles: ['src/test/setup.ts'],
  },
})
