/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./*.html"],
  theme: {
    extend: {
      colors: {
        brand: {
          primary: '#efaa46',
          'primary-dark': '#d89635',
          'primary-light': '#f9e5c8',
          'primary-lighter': '#fef6eb',
          light: '#ffffff',
          'light-gray': '#f8f9fa',
          'light-card': '#ffffff',
          border: '#e5e7eb',
          'border-light': '#f3f4f6',
        }
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
