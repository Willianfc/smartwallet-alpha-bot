/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        base: '#0b0e11',
        panel: '#11151a',
        border: '#1e242c',
        muted: '#8b95a3',
        accent: '#4f8ff7',
        up: '#22b573',
        down: '#e5484d',
        warn: '#f0b429',
      },
      fontFamily: {
        mono: ['ui-monospace', 'SFMono-Regular', 'Consolas', 'monospace'],
      },
    },
  },
  plugins: [],
}
