/* eslint-disable react-refresh/only-export-components -- provider + hook pair */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import i18n, { isLanguage, SUPPORTED_LANGUAGES } from '../i18n/config';
import type { Language } from '../i18n/config';

interface LanguageContextValue {
  language: Language;
  setLanguage: (next: Language) => void;
  available: readonly Language[];
}

const LanguageContext = createContext<LanguageContextValue | null>(null);

const STORAGE_KEY = 'aushadhcheck.language';

function readStored(): Language | null {
  try {
    // A UI language preference is not sensitive data. The localStorage ban
    // exists to keep tokens and PII out of it (CLAUDE.md §3.1); this is neither.
    // eslint-disable-next-line no-restricted-properties -- see above
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return stored && isLanguage(stored) ? stored : null;
  } catch {
    // Storage can be unavailable in private browsing modes.
    return null;
  }
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguageState] = useState<Language>(() => readStored() ?? 'en');

  useEffect(() => {
    void i18n.changeLanguage(language);
    document.documentElement.lang = language;
  }, [language]);

  const setLanguage = useCallback((next: Language) => {
    setLanguageState(next);
    try {
      // eslint-disable-next-line no-restricted-properties -- see readStored above
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Preference simply will not persist. Not worth surfacing.
    }
  }, []);

  const value = useMemo<LanguageContextValue>(
    () => ({ language, setLanguage, available: SUPPORTED_LANGUAGES }),
    [language, setLanguage],
  );

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage(): LanguageContextValue {
  const context = useContext(LanguageContext);
  if (!context) throw new Error('useLanguage must be used inside <LanguageProvider>');
  return context;
}
