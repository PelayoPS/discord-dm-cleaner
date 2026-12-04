// Configuración de ESLint para la interfaz (ui/*.js).
// Son scripts clásicos del navegador (no módulos) que corren en WebView2
// dentro de pywebview: i18n.js se carga antes que app.js y le deja `i18n`.
import js from "@eslint/js";
import globals from "globals";

export default [
  js.configs.recommended,
  {
    files: ["ui/**/*.js"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "script",
      globals: { ...globals.browser },
    },
    rules: {
      eqeqeq: ["error", "always"],
      "no-var": "error",
      "prefer-const": "error",
    },
  },
  {
    files: ["ui/app.js"],
    languageOptions: { globals: { i18n: "readonly" } },
  },
];
