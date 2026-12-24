import { isIP } from 'node:net';
import type { RequestEvent } from '@sveltejs/kit';

export const RESOLVED_CLIENT_IP_HEADER = 'x-visearch-client-ip';

// server.mjs resolves the proxy chain before SvelteKit receives the request;
// buildAuthHeaders supplies the same header for direct server-side auth calls.
// Do not set trustedProxies here: Better Auth would strip an already-resolved
// loopback/LAN client IP as a proxy hop and return no address in production.
export const AUTH_IP_ADDRESS_OPTIONS = {
	ipAddressHeaders: [RESOLVED_CLIENT_IP_HEADER]
};

function normalizeIpLiteral(raw: string | null | undefined): string | null {
	if (!raw) return null;
	let candidate = raw.trim();
	if (!candidate) return null;

	if (candidate.startsWith('[')) {
		const closeIdx = candidate.indexOf(']');
		if (closeIdx > 1) {
			candidate = candidate.slice(1, closeIdx);
		}
	}

	const zoneIdx = candidate.indexOf('%');
	if (zoneIdx !== -1) {
		candidate = candidate.slice(0, zoneIdx);
	}

	if (candidate.toLowerCase().startsWith('::ffff:')) {
		const v4 = candidate.slice(7);
		if (isIP(v4) === 4) return v4;
	}

	if (isIP(candidate) === 0 && candidate.includes('.') && candidate.includes(':')) {
		const hostOnly = candidate.slice(0, candidate.lastIndexOf(':'));
		if (isIP(hostOnly) === 4) return hostOnly;
	}

	return isIP(candidate) !== 0 ? candidate : null;
}

/**
 * Resolve a single valid client IP from proxy headers or SvelteKit's `getClientAddress()`.
 * In production Docker (`server.mjs`), `x-visearch-client-ip` is already normalized at the
 * Node HTTP layer; this fallback guarantees `vite dev` and `vite preview` also provide a
 * valid IP to BetterAuth's rate limiter with zero warnings.
 */
export function resolveEventClientIp(
	event: Pick<RequestEvent, 'request' | 'getClientAddress'>
): string {
	const { headers } = event.request;

	for (const headerName of [
		RESOLVED_CLIENT_IP_HEADER,
		'cf-connecting-ip',
		'true-client-ip',
		'x-real-ip'
	]) {
		const raw = headers.get(headerName);
		if (raw) {
			const normalized = normalizeIpLiteral(raw.split(',')[0]);
			if (normalized) return normalized;
		}
	}

	const xff = headers.get('x-forwarded-for');
	if (xff) {
		for (const part of xff.split(',')) {
			const normalized = normalizeIpLiteral(part);
			if (normalized) return normalized;
		}
	}

	try {
		const addr = normalizeIpLiteral(event.getClientAddress());
		if (addr) return addr;
	} catch {
		// Ignore if getClientAddress() is unavailable during prerendering
	}

	return '127.0.0.1';
}

/**
 * Build a `Headers` instance guaranteed to include `x-visearch-client-ip` and `x-forwarded-proto`
 * for direct `auth.api.*` server calls.
 */
export function buildAuthHeaders(
	event: Pick<RequestEvent, 'request' | 'url' | 'getClientAddress'>
): Headers {
	const headers = new Headers(event.request.headers);
	if (!normalizeIpLiteral(headers.get(RESOLVED_CLIENT_IP_HEADER))) {
		headers.set(RESOLVED_CLIENT_IP_HEADER, resolveEventClientIp(event));
	}
	if (!headers.get('x-forwarded-proto')) {
		const proto = event.url.protocol === 'https:' ? 'https' : 'http';
		headers.set('x-forwarded-proto', proto);
	}
	return headers;
}

/**
 * Build a `Request` guaranteed to include `x-visearch-client-ip` and `x-forwarded-proto`
 * when delegating `/api/auth/*` routes to `auth.handler(...)`.
 */
export function buildAuthRequest(
	event: Pick<RequestEvent, 'request' | 'url' | 'getClientAddress'>
): Request {
	const existingIp = normalizeIpLiteral(event.request.headers.get(RESOLVED_CLIENT_IP_HEADER));
	const existingProto = event.request.headers.get('x-forwarded-proto');
	if (existingIp && existingProto) {
		return event.request;
	}
	const headers = buildAuthHeaders(event);
	return new Request(event.request, {
		headers,
		// @ts-expect-error Node 24 Undici requires duplex: 'half' when cloning streaming bodies
		duplex: 'half'
	});
}
