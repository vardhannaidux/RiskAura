import js from "@eslint/js";
import jsxA11y from "eslint-plugin-jsx-a11y";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "dist-vercel", "e2e", "node_modules", "*.config.*"] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["src/**/*.{ts,tsx}"],
    plugins: { "react-hooks": reactHooks, "jsx-a11y": jsxA11y },
    languageOptions: { ecmaVersion: 2022, sourceType: "module" },
    rules: {
      ...reactHooks.configs.recommended.rules,
      ...jsxA11y.configs.recommended.rules,
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
      "jsx-a11y/no-autofocus": "off",            // the login and dialogs focus their first field on purpose
      "react-hooks/set-state-in-effect": "off",  // resetting pagination when filters change is intended
      "react-hooks/refs": "off",
      "react-hooks/purity": "off",
    },
  },
  { files: ["src/test/**"], rules: { "@typescript-eslint/no-explicit-any": "off" } },
);
