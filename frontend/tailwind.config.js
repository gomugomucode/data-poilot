/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#edf3ff',
          100: '#dbe7ff',
          200: '#bfd4ff',
          300: '#93b7ff',
          400: '#5c8eff',
          500: '#2d6dff',
          600: '#0b5fff',
          700: '#0748cc',
          800: '#0b3ba3',
          900: '#0f3480',
          950: '#0a204f',
        },
      },
      fontFamily: {
        display: [
          'Space Grotesk',
          'Plus Jakarta Sans',
          '-apple-system',
          'BlinkMacSystemFont',
          'sans-serif',
        ],
        sans: [
          'Plus Jakarta Sans',
          '-apple-system',
          'BlinkMacSystemFont',
          'Segoe UI',
          'Roboto',
          'sans-serif',
        ],
        mono: [
          'JetBrains Mono',
          'SFMono-Regular',
          'Menlo',
          'Monaco',
          'Consolas',
          'monospace',
        ],
      },
    },
  },
  plugins: [],
}
