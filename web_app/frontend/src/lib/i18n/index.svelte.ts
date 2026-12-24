import { translations, type Locale, type TranslationDictionary } from './translations.js';

const STORAGE_KEY = 'visearch-lang';

class LocaleController {
	current = $state<Locale>('en');
	private initialized = false;

	get t(): TranslationDictionary {
		return translations[this.current];
	}

	hydrateFromServer(serverLocale?: Locale | null): void {
		if (typeof window === 'undefined') {
			this.current = serverLocale === 'vi' ? 'vi' : 'en';
			return;
		}
		if (!this.initialized && (serverLocale === 'vi' || serverLocale === 'en')) {
			this.current = serverLocale;
		}
	}

	init(): void {
		if (typeof window === 'undefined' || this.initialized) return;
		this.initialized = true;

		const stored = window.localStorage.getItem(STORAGE_KEY);
		if (stored === 'vi' || stored === 'en') {
			this.apply(stored, true);
		} else {
			const htmlLang = document.documentElement.lang?.toLowerCase();
			if (htmlLang === 'vi') {
				this.apply('vi', false);
			}
		}
	}

	set(locale: Locale): void {
		this.initialized = true;
		this.apply(locale, true);
	}

	toggle(): void {
		this.initialized = true;
		this.apply(this.current === 'en' ? 'vi' : 'en', true);
	}

	private apply(locale: Locale, persist: boolean): void {
		this.current = locale;
		if (typeof document !== 'undefined') {
			document.documentElement.lang = locale;
			if (persist) {
				try {
					window.localStorage.setItem(STORAGE_KEY, locale);
					document.cookie = `${STORAGE_KEY}=${locale}; Path=/; Max-Age=31536000; SameSite=Lax`;
				} catch {
					// Ignore storage errors
				}
			}
		}
	}
}

export const localeState = new LocaleController();
export type { Locale, TranslationDictionary };
