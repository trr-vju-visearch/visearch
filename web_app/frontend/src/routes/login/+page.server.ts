import { fail, redirect } from '@sveltejs/kit';
import type { Actions, PageServerLoad } from './$types';
import { GITHUB_ORG_NAME } from '$app/env/private';
import { auth } from '#lib/server/auth.ts';
import { buildAuthHeaders } from '#lib/server/request-ip.ts';
import { isVerifiedOrgOwner } from '../../hooks.server';

export const load: PageServerLoad = ({ locals }) => {
	if (locals.session && isVerifiedOrgOwner(locals.user)) {
		return redirect(302, '/admin');
	}
	return {
		githubOrg: GITHUB_ORG_NAME
	};
};

export const actions: Actions = {
	signInGithub: async (event) => {
		const result = await auth.api.signInSocial({
			headers: buildAuthHeaders(event),
			body: {
				provider: 'github',
				callbackURL: '/admin',
				errorCallbackURL: '/unauthorized'
			}
		});

		if (result.url) {
			// SvelteKit 3 requires an explicit `external` origin allowlist when redirecting off-origin
			return redirect(302, result.url, {
				external: ['https://github.com']
			});
		}
		return fail(400, { message: 'Unable to initiate GitHub OAuth flow.' });
	},
	signOut: async (event) => {
		await auth.api.signOut({ headers: buildAuthHeaders(event) });
		return redirect(302, '/');
	}
};
