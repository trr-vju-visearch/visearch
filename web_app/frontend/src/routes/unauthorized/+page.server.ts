import type { PageServerLoad } from './$types';
import { auth } from '#lib/server/auth.ts';
import { buildAuthHeaders } from '#lib/server/request-ip.ts';

const AUTH_COOKIES = [
	'better-auth.session_token',
	'__Secure-better-auth.session_token',
	'better-auth.session_data',
	'__Secure-better-auth.session_data',
	'better-auth.dont_remember',
	'__Secure-better-auth.dont_remember'
];

const OAUTH_FLOW_ERRORS = new Set([
	'state_not_found',
	'state_mismatch',
	'invalid_code',
	'unable_to_get_user_info',
	'invalid_callback_request',
	'ORG_OAUTH_RESTRICTED',
	'access_denied'
]);

export const load: PageServerLoad = async (event) => {
	const { cookies, url } = event;
	// Ensure zero persisted session or cookies remain for non-owners / non-members
	await auth.api.signOut({ headers: buildAuthHeaders(event) }).catch(() => undefined);
	for (const name of AUTH_COOKIES) {
		if (cookies.get(name)) {
			cookies.delete(name, { path: '/' });
		}
	}

	const raw = url.searchParams.get('error') ?? 'NOT_ORG_OWNER';
	const errorCode = OAUTH_FLOW_ERRORS.has(raw) ? raw : 'NOT_ORG_OWNER';
	return {
		errorCode,
		isFlowError: errorCode !== 'NOT_ORG_OWNER'
	};
};
