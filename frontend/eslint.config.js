// Flat ESLint config. Not in the §1 tree — added because `npm run lint` needs it.
import js from '@eslint/js';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';

export default tseslint.config(
  { ignores: ['dist', 'coverage', 'node_modules'] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['**/*.{ts,tsx}'],
    plugins: {
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      'react-refresh/only-export-components': ['warn', { allowConstantExport: true }],

      // CLAUDE.md §4: no `any`. Narrow from `unknown` instead.
      '@typescript-eslint/no-explicit-any': 'error',
      '@typescript-eslint/consistent-type-imports': 'error',
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],

      // CLAUDE.md §3.1 / §4: tokens must never touch localStorage or sessionStorage.
      // IndexedDB is for the public offline registry cache only.
      //
      // Both rules are needed. no-restricted-globals catches a bare
      // `localStorage`; no-restricted-properties catches `window.localStorage`,
      // which would otherwise sail straight past the guard.
      'no-restricted-globals': [
        'error',
        { name: 'localStorage', message: 'Never store tokens or PII here — CLAUDE.md §3.1.' },
        { name: 'sessionStorage', message: 'Never store tokens or PII here — CLAUDE.md §3.1.' },
      ],
      'no-restricted-properties': [
        'error',
        {
          object: 'window',
          property: 'localStorage',
          message: 'Never store tokens or PII here — CLAUDE.md §3.1.',
        },
        {
          object: 'window',
          property: 'sessionStorage',
          message: 'Never store tokens or PII here — CLAUDE.md §3.1.',
        },
      ],
    },
  },
);
