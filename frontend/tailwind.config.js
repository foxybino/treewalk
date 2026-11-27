/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        parchment: '#FAF8F5',
        ink: '#1F2421',
        forest: {
          50: '#EEF6F3',
          100: '#D4EAE1',
          600: '#1F5E4B',
          700: '#184B3C',
          800: '#12382D',
        },
        amberwarm: '#C9822B',
        stoneborder: '#E5E2DC',
      },
      fontFamily: {
        serif: ['Fraunces', 'Georgia', 'serif'],
        sans: ['Plus Jakarta Sans', 'system-ui', '-apple-system', 'sans-serif'],
      },
    },
  },
  plugins: [],
};
