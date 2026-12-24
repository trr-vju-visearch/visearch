import {
	ALLOWED_HOSTS,
	BETTER_AUTH_SECRET,
	FORCE_SECURE_COOKIES,
	GITHUB_CLIENT_ID,
	GITHUB_CLIENT_SECRET,
	GITHUB_ORG_NAME,
	ORIGIN,
	PUBLIC_FALLBACK_ORIGIN
} from '$app/env/private';
import { getRequestEvent } from '$app/server';
import { drizzleAdapter } from 'better-auth/adapters/drizzle';
import { APIError } from 'better-auth/api';
import { betterAuth } from 'better-auth/minimal';
import { sveltekitCookies } from 'better-auth/svelte-kit';
import { db, sqliteClient } from '#lib/server/db/index.ts';
import { createGithubOwnerPersistence } from '#lib/server/github-owner.ts';
import { AUTH_IP_ADDRESS_OPTIONS } from '#lib/server/request-ip.ts';

const UNAUTHORIZED_NOTICE =
	'You are not an owner of the organization. You can only search documents.';
const githubOwnerPersistence = createGithubOwnerPersistence(GITHUB_ORG_NAME);

interface GitHubOrgMembershipResponse {
	state?: string;
	role?: string;
	organization?: { login?: string };
}

function resolveConfiguredHost(originUrl: string): string | null {
	try {
		return new URL(originUrl).host;
	} catch {
		return null;
	}
}

const fallbackOrigin = PUBLIC_FALLBACK_ORIGIN || ORIGIN || 'http://localhost:3000';
const configuredHost = resolveConfiguredHost(fallbackOrigin);
const envAllowedHosts = ALLOWED_HOSTS.split(',')
	.map((host) => host.trim())
	.filter(Boolean);
const allowedHosts = Array.from(
	new Set([
		'localhost:*',
		'127.0.0.1:*',
		'[::1]:*',
		...envAllowedHosts,
		...(configuredHost ? [configuredHost] : [])
	])
);
const trustedOrigins = Array.from(
	new Set([
		'http://localhost:3000',
		'http://localhost:5173',
		'http://127.0.0.1:3000',
		'http://127.0.0.1:5173',
		...(fallbackOrigin ? [fallbackOrigin] : []),
		...(ORIGIN ? [ORIGIN] : [])
	])
);

async function verifyGithubOrgOwnerOrThrow(
	accessToken: string | undefined,
	email: string | null | undefined,
	orgName: string
): Promise<void> {
	if (!accessToken) {
		throw new APIError('FORBIDDEN', {
			code: 'NOT_ORG_OWNER',
			message: UNAUTHORIZED_NOTICE
		});
	}

	let isActiveOwner = false;
	let orgRestricted = false;
	try {
		const res = await fetch(
			`https://api.github.com/user/memberships/orgs/${encodeURIComponent(orgName)}`,
			{
				headers: {
					Authorization: `Bearer ${accessToken}`,
					Accept: 'application/vnd.github+json',
					'X-GitHub-Api-Version': '2022-11-28',
					'User-Agent': 'ViSearch-BetterAuth'
				}
			}
		);
		if (res.ok) {
			const membership = (await res.json()) as GitHubOrgMembershipResponse;
			// GitHub Organization REST API represents org owners as role === "admin"
			isActiveOwner = membership.state === 'active' && membership.role === 'admin';
			if (!isActiveOwner) {
				console.warn(
					`[ViSearch auth] membership in ${orgName}: state=${membership.state} role=${membership.role}`
				);
			}
		} else {
			const bodyText = await res.text().catch(() => '');
			orgRestricted = res.status === 403 && /OAuth App access restrictions/i.test(bodyText);
			console.warn(
				`[ViSearch auth] GitHub membership check failed: status=${res.status} scopes=${res.headers.get('x-oauth-scopes') ?? ''} body=${bodyText.slice(0, 200)}`
			);
		}
	} catch (err) {
		console.warn('[ViSearch auth] GitHub membership request error', err);
		isActiveOwner = false;
	}

	if (!isActiveOwner) {
		if (orgRestricted) {
			throw new APIError('FORBIDDEN', {
				code: 'ORG_OAUTH_RESTRICTED',
				message: 'The organization restricts third-party OAuth app access.'
			});
		}
		// Defensive cleanup: if an existing owner was later demoted, purge their stored sessions
		if (email) {
			try {
				const purgeStmt = sqliteClient.prepare(`
					DELETE FROM "session"
					WHERE "user_id" IN (SELECT "id" FROM "user" WHERE lower("email") = lower(?))
				`);
				purgeStmt.run(email);
				const demoteStmt = sqliteClient.prepare(`
					UPDATE "user" SET "org_role" = 'none' WHERE lower("email") = lower(?)
				`);
				demoteStmt.run(email);
			} catch {
				// Ignore if user row does not exist yet
			}
		}

		// Abort OAuth callback BEFORE any user/account/session record or cookie is persisted
		throw new APIError('FORBIDDEN', {
			code: 'NOT_ORG_OWNER',
			message: UNAUTHORIZED_NOTICE
		});
	}
}

export const auth = betterAuth({
	baseURL: {
		allowedHosts,
		protocol: 'auto',
		fallback: fallbackOrigin
	},
	trustedOrigins,
	secret: BETTER_AUTH_SECRET,
	database: drizzleAdapter(db, { provider: 'sqlite' }),
	databaseHooks: githubOwnerPersistence.databaseHooks,
	emailAndPassword: { enabled: false },
	advanced: {
		trustedProxyHeaders: true,
		useSecureCookies: FORCE_SECURE_COOKIES.toLowerCase() === 'true',
		ipAddress: AUTH_IP_ADDRESS_OPTIONS
	},
	onAPIError: {
		errorURL: '/unauthorized'
	},
	user: {
		additionalFields: {
			orgRole: {
				type: 'string',
				required: false,
				input: false
			},
			githubOrg: {
				type: 'string',
				required: false,
				input: false
			}
		}
	},
	socialProviders: {
		github: {
			clientId: GITHUB_CLIENT_ID,
			clientSecret: GITHUB_CLIENT_SECRET,
			scope: ['read:org'],
			overrideUserInfoOnSignIn: true,
			getAccountFields: async (tokens, userInfo) => {
				await verifyGithubOrgOwnerOrThrow(tokens.accessToken, userInfo.email, GITHUB_ORG_NAME);
				if (userInfo.email) githubOwnerPersistence.markVerifiedOwner(userInfo.email);
				return {};
			}
		}
	},
	plugins: [
		sveltekitCookies(getRequestEvent) // must be the last plugin in the array
	]
});
