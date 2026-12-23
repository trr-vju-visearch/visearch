import type { LayoutServerLoad } from './$types';
import { GITHUB_ORG_NAME } from '$app/env/private';
import type { Locale } from '#lib/i18n/translations.js';
import type { ThemeMode } from '#lib/theme/theme.svelte.js';
import { isVerifiedOrgOwner } from '../hooks.server';

export const load: LayoutServerLoad = ({ locals, cookies }) => {
	const isOwner = isVerifiedOrgOwner(locals.user);
	const cookieLang = cookies.get('visearch-lang');
	const cookieTheme = cookies.get('visearch-theme');
	const initialLocale: Locale = cookieLang === 'vi' ? 'vi' : 'en';
	const initialTheme: ThemeMode | null =
		cookieTheme === 'dark' || cookieTheme === 'light' ? cookieTheme : null;

	return {
		isOwner,
		githubOrg: GITHUB_ORG_NAME,
		initialLocale,
		initialTheme,
		user:
			isOwner && locals.user
				? {
						id: locals.user.id,
						name: locals.user.name,
						email: locals.user.email,
						image: locals.user.image ?? null
					}
				: null
	};
};
