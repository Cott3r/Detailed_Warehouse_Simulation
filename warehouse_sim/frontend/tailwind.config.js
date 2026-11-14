/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        industrial: {
          dark: '#020617',
          panel: '#0f172a',
          border: '#1e293b',
          subtle: '#334155',
        },
        repack: {
          DEFAULT: '#78350f',
          dark: '#451a03',
          border: '#f59e0b',
          accent: '#d97706',
        },
        picking: {
          DEFAULT: '#581c87',
          dark: '#3b0764',
          border: '#a855f7',
          accent: '#9333ea',
        },
        reserve: {
          emerald: '#064e3b',
          emeraldBorder: '#10b981',
          amber: '#78350f',
          amberBorder: '#f59e0b',
          crimson: '#7f1d1d',
          crimsonBorder: '#ef4444',
        },
      },
      fontFamily: {
        mono: ['JetBrains Mono', 'Fira Code', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'Monaco', 'Consolas', 'monospace'],
      },
    },
  },
  plugins: [],
};
