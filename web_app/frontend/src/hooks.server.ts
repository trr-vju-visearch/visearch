import { redirect } from '@sveltejs/kit';
import type { Handle } from '@sveltejs/kit/hooks';
import { building } from '$app/env';
import { GITHUB_ORG_NAME } from '$app/env/private';
import { svelteKitHandler } from 'better-auth/svelte-kit';
import { auth } from '#lib/server/auth.ts';
import { buildAuthHeaders, buildAuthRequest } from '#lib/server/request-ip.ts';
import type { ViSearchUser } from './app.d.ts';

export function isVerifiedOrgOwner(user: ViSearchUser | undefined): boolean {
	if (!user) return false;
	const role = (user.orgRole ?? '').trim().toLowerCase();
	const org = (user.githubOrg ?? '').trim().toLowerCase();
	const expectedOrg = GITHUB_ORG_NAME.trim().toLowerCase();
	return role === 'owner' && (!expectedOrg || org === expectedOrg);
}

const handleBetterAuth: Handle = async ({ event, resolve }) => {
	if (!building) {
		const authHeaders = buildAuthHeaders(event);
		const sessionData = await auth.api.getSession({ headers: authHeaders });
		if (sessionData) {
			const typedUser = sessionData.user;
			if (isVerifiedOrgOwner(typedUser)) {
				event.locals.session = sessionData.session;
				event.locals.user = typedUser;
			} else {
				console.warn('[ViSearch auth] Rejecting session with missing or invalid owner fields', {
					path: event.url.pathname,
					orgRole: typedUser.orgRole ?? null,
					githubOrg: typedUser.githubOrg ?? null
				});
				// Never expose a non-owner session in locals
				await auth.api.signOut({ headers: authHeaders }).catch(() => undefined);
			}
		}

		if (event.url.pathname.startsWith('/admin')) {
			if (!event.locals.session || !event.locals.user) {
				return redirect(303, '/login');
			}
			if (!isVerifiedOrgOwner(event.locals.user)) {
				return redirect(303, '/unauthorized');
			}
		}

		if (event.url.pathname === '/api/auth' || event.url.pathname.startsWith('/api/auth/')) {
			return auth.handler(buildAuthRequest(event));
		}
	}

	return svelteKitHandler({ event, resolve, auth, building });
};

export const handle: Handle = handleBetterAuth;
