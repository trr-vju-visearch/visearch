import { defineEnvVars } from '@sveltejs/kit/env';

const trimmed = (fallback?: string) => (value: string | undefined) => {
	const v = (value ?? '').trim().replace(/^["']|["']$/g, '').trim();
	return v || fallback || '';
};

export const variables = defineEnvVars({
	DATABASE_URL: {
		description: 'Path to the shared SQLite database file (e.g. /app/data/visearch.db).',
		schema: trimmed('../../shared/sqlite/visearch.db')
	},
	ORIGIN: {
		description: 'The fallback app origin (base URL), e.g. `http://localhost:3000`.',
		schema: trimmed('http://localhost:5173')
	},
	PUBLIC_FALLBACK_ORIGIN: {
		description:
			'Fallback origin captured by server.mjs before enabling dynamic per-request origin resolution.',
		schema: trimmed('')
	},
	ALLOWED_HOSTS: {
		description:
			'Comma-separated host patterns allowed by BetterAuth dynamic baseURL (supports localhost, *.trycloudflare.com, and custom domains).',
		schema: trimmed('localhost:*,127.0.0.1:*,[::1]:*,*.trycloudflare.com,*.*')
	},
	FORCE_SECURE_COOKIES: {
		description:
			'Set to "true" to force `__Secure-` HTTPS-only cookies even when accessed locally over HTTP.',
		schema: trimmed('false')
	},
	BETTER_AUTH_SECRET: {
		description: 'Secret used to sign BetterAuth session tokens (32+ high-entropy chars).',
		schema: trimmed()
	},
	GITHUB_CLIENT_ID: {
		description: 'GitHub OAuth application Client ID.',
		schema: trimmed()
	},
	GITHUB_CLIENT_SECRET: {
		description: 'GitHub OAuth application Client Secret.',
		schema: trimmed()
	},
	GITHUB_ORG_NAME: {
		description: 'GitHub organization requiring owner (admin) membership.',
		schema: trimmed('trr-vju-visearch')
	},
	FASTAPI_URL: {
		description: 'Internal FastAPI backend URL (http://backend:8000 in Docker).',
		schema: trimmed('http://127.0.0.1:8000')
	}
});
