export type ThemeMode = 'light' | 'dark';

const STORAGE_KEY = 'visearch-theme';

class ThemeController {
	current = $state<ThemeMode>('light');
	private initialized = false;

	get isDark(): boolean {
		return this.current === 'dark';
	}

	hydrateFromServer(serverTheme?: ThemeMode | null): void {
		if (typeof window === 'undefined') {
			this.current = serverTheme === 'dark' ? 'dark' : 'light';
			return;
		}
		if (!this.initialized && (serverTheme === 'dark' || serverTheme === 'light')) {
			this.current = serverTheme;
		}
	}

	init(): void {
		if (typeof window === 'undefined' || this.initialized) return;
		this.initialized = true;

		const stored = window.localStorage.getItem(STORAGE_KEY);
		if (stored === 'dark' || stored === 'light') {
			this.apply(stored, true);
		} else if (document.documentElement.classList.contains('dark')) {
			this.apply('dark', false);
		} else {
			const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
			this.apply(prefersDark ? 'dark' : 'light', false);
		}
	}

	set(mode: ThemeMode): void {
		this.initialized = true;
		this.apply(mode, true);
	}

	toggle(): void {
		this.initialized = true;
		this.apply(this.current === 'dark' ? 'light' : 'dark', true);
	}

	private apply(mode: ThemeMode, persist: boolean): void {
		this.current = mode;
		if (typeof document !== 'undefined') {
			const root = document.documentElement;
			root.classList.toggle('dark', mode === 'dark');
			root.style.colorScheme = mode;
			if (persist) {
				try {
					window.localStorage.setItem(STORAGE_KEY, mode);
					document.cookie = `${STORAGE_KEY}=${mode}; Path=/; Max-Age=31536000; SameSite=Lax`;
				} catch {
					// Ignore storage errors in private browsing
				}
			}
		}
	}
}

export const themeState = new ThemeController();
