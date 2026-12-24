import http from 'node:http';
import { isIP } from 'node:net';

/**
 * Normalize an IPv4 or IPv6 literal, stripping IPv4-mapped IPv6 prefixes (`::ffff:`),
 * zone indices (`%eth0`), and surrounding brackets.
 *
 * @param {string | undefined | null} raw
 * @returns {string | null}
 */
function normalizeIp(raw) {
	if (!raw || typeof raw !== 'string') return null;
	let candidate = raw.trim();
	if (!candidate) return null;

	// Strip brackets around IPv6 (e.g. "[::1]:3000" or "[::1]")
	if (candidate.startsWith('[')) {
		const closeIdx = candidate.indexOf(']');
		if (closeIdx > 1) {
			candidate = candidate.slice(1, closeIdx);
		}
	}

	// Strip zone index (e.g. "fe80::1%eth0")
	const zoneIdx = candidate.indexOf('%');
	if (zoneIdx !== -1) {
		candidate = candidate.slice(0, zoneIdx);
	}

	// Strip IPv4-mapped IPv6 prefix (e.g. "::ffff:172.18.0.1")
	if (candidate.toLowerCase().startsWith('::ffff:')) {
		const v4Part = candidate.slice(7);
		if (isIP(v4Part) === 4) {
			return v4Part;
		}
	}

	// Strip ":port" on plain IPv4 strings (e.g. "203.0.113.10:54321")
	if (isIP(candidate) === 0 && candidate.includes('.') && candidate.includes(':')) {
		const lastColon = candidate.lastIndexOf(':');
		const hostOnly = candidate.slice(0, lastColon);
		if (isIP(hostOnly) === 4) {
			return hostOnly;
		}
	}

	return isIP(candidate) !== 0 ? candidate : null;
}

/**
 * Check whether a TCP peer IP belongs to loopback or a private / Docker network
 * (such as a local browser, host `cloudflared`, Docker `cloudflared`, or Nginx/Caddy).
 *
 * @param {string | null} ip
 * @returns {boolean}
 */
function isTrustedProxyPeer(ip) {
	if (!ip) return false;
	const lower = ip.toLowerCase();

	if (isIP(lower) === 4) {
		const parts = lower.split('.').map(Number);
		if (parts.length !== 4 || parts.some((n) => Number.isNaN(n))) return false;
		// 127.0.0.0/8 (loopback)
		if (parts[0] === 127) return true;
		// 10.0.0.0/8 (RFC1918 / Docker)
		if (parts[0] === 10) return true;
		// 172.16.0.0/12 (RFC1918 / Docker bridge networks 172.16.x.x - 172.31.x.x)
		if (parts[0] === 172 && parts[1] >= 16 && parts[1] <= 31) return true;
		// 192.168.0.0/16 (RFC1918 / Docker Desktop host gateway 192.168.65.x)
		if (parts[0] === 192 && parts[1] === 168) return true;
		return false;
	}

	if (isIP(lower) === 6) {
		if (lower === '::1') return true;
		// Unique local fc00::/7 (fc00:: - fdff::) & link-local fe80::/10
		if (lower.startsWith('fc') || lower.startsWith('fd') || lower.startsWith('fe80:')) {
			return true;
		}
	}

	return false;
}

/**
 * Extract single first header string value.
 *
 * @param {string | string[] | undefined} value
 * @returns {string}
 */
function firstHeaderValue(value) {
	if (Array.isArray(value)) return value[0] ?? '';
	return typeof value === 'string' ? value : '';
}

/**
 * Resolve visitor scheme ('http' | 'https') for both direct local connections
 * and Cloudflare Tunnel / reverse proxy requests.
 *
 * @param {http.IncomingMessage} req
 * @param {boolean} trustedPeer
 * @returns {'http' | 'https'}
 */
function resolveProtocol(req, trustedPeer) {
	if (trustedPeer) {
		// 1. Cloudflare Tunnel / Cloudflare proxy authoritative CF-Visitor JSON header
		const cfVisitorRaw = firstHeaderValue(req.headers['cf-visitor']);
		if (cfVisitorRaw) {
			try {
				const parsed = JSON.parse(cfVisitorRaw);
				if (parsed?.scheme === 'https' || parsed?.scheme === 'http') {
					return parsed.scheme;
				}
			} catch {
				// Ignore malformed JSON and fall through to X-Forwarded-Proto
			}
		}

		// 2. Standard reverse proxy X-Forwarded-Proto (take first hop scheme)
		const xfpRaw = firstHeaderValue(req.headers['x-forwarded-proto']);
		if (xfpRaw) {
			const firstProto = xfpRaw.split(',')[0].trim().toLowerCase();
			if (firstProto === 'https' || firstProto === 'http') {
				return firstProto;
			}
		}
	}

	// 3. Direct unproxied TCP connection (e.g. http://localhost:3000)
	// @ts-expect-error TLSSocket sets `encrypted: true`
	return req.socket?.encrypted ? 'https' : 'http';
}

/**
 * Resolve authoritative client IP address for BetterAuth rate limiting and SvelteKit `getClientAddress()`.
 *
 * @param {http.IncomingMessage} req
 * @param {string} socketIp
 * @param {boolean} trustedPeer
 * @returns {string}
 */
function resolveClientIp(req, socketIp, trustedPeer) {
	if (trustedPeer) {
		// 1. Cloudflare Tunnel / Cloudflare edge single-IP headers
		for (const headerName of ['cf-connecting-ip', 'true-client-ip', 'x-real-ip']) {
			const rawVal = firstHeaderValue(req.headers[headerName]);
			if (rawVal) {
				const ip = normalizeIp(rawVal.split(',')[0]);
				if (ip) return ip;
			}
		}

		// 2. Multi-hop X-Forwarded-For chain: pick rightmost untrusted public IP, else leftmost valid IP
		const xffRaw = firstHeaderValue(req.headers['x-forwarded-for']);
		if (xffRaw) {
			const chain = xffRaw
				.split(',')
				.map((part) => normalizeIp(part))
				.filter((ip) => ip !== null);
			for (let i = chain.length - 1; i >= 0; i -= 1) {
				if (!isTrustedProxyPeer(chain[i])) {
					return chain[i];
				}
			}
			if (chain.length > 0) {
				return chain[0];
			}
		}
	}

	return socketIp || '127.0.0.1';
}

// ---------------------------------------------------------------------------
// Pre-configure environment BEFORE importing `./build/handler.js`
// ---------------------------------------------------------------------------
// `@sveltejs/adapter-node` locks onto a single static origin if `process.env.ORIGIN`
// is defined (ignoring `x-forwarded-proto` and `host` / `x-forwarded-host`), and
// crashes if `ORIGIN=""` (empty string). Deleting `process.env.ORIGIN` while storing
// any configured value in `PUBLIC_FALLBACK_ORIGIN` allows the exact same container
// to serve both `http://localhost:3000` and `https://<cloudflare-tunnel-domain>`.
const configuredOrigin = (process.env.DOCKER_ORIGIN || process.env.ORIGIN || '').trim();
if (configuredOrigin && !process.env.PUBLIC_FALLBACK_ORIGIN) {
	process.env.PUBLIC_FALLBACK_ORIGIN = configuredOrigin;
}
if (process.env.STRICT_ORIGIN !== 'true') {
	delete process.env.ORIGIN;
} else if (!configuredOrigin) {
	delete process.env.ORIGIN;
}

process.env.PROTOCOL_HEADER ||= 'x-forwarded-proto';
process.env.HOST_HEADER ||= 'x-forwarded-host';
process.env.ADDRESS_HEADER ||= 'x-visearch-client-ip';
process.env.BODY_SIZE_LIMIT ||= '32M';

const { handler } = await import('./build/handler.js');

const host = process.env.HOST || '0.0.0.0';
const port = Number(process.env.PORT || 3000);

const server = http.createServer((req, res) => {
	// Never trust an external caller supplying our internal resolved-IP header
	delete req.headers['x-visearch-client-ip'];

	const socketIp = normalizeIp(req.socket?.remoteAddress) || '127.0.0.1';
	const trustedPeer = isTrustedProxyPeer(socketIp);

	if (!trustedPeer) {
		// Direct connection from a non-private peer: strip spoofable forwarding headers
		delete req.headers['cf-connecting-ip'];
		delete req.headers['cf-visitor'];
		delete req.headers['true-client-ip'];
		delete req.headers['x-real-ip'];
		delete req.headers['x-forwarded-for'];
		delete req.headers['x-forwarded-host'];
		delete req.headers['x-forwarded-proto'];
	} else if (req.headers['x-forwarded-host']) {
		// Normalize multi-hop `X-Forwarded-Host: public.example.com, internal:3000`
		const firstHost = firstHeaderValue(req.headers['x-forwarded-host']).split(',')[0].trim();
		if (firstHost) {
			req.headers['x-forwarded-host'] = firstHost;
		} else {
			delete req.headers['x-forwarded-host'];
		}
	}

	// Ensure adapter-node & BetterAuth always see an explicit scheme ('http' locally, 'https' on Cloudflare Tunnel)
	req.headers['x-forwarded-proto'] = resolveProtocol(req, trustedPeer);
	req.headers['x-visearch-client-ip'] = resolveClientIp(req, socketIp, trustedPeer);

	handler(req, res);
});

server.listen({ host, port }, () => {
	console.log(
		`[ViSearch frontend] Listening on http://${host}:${port} (dual mode: local HTTP + Cloudflare Tunnel / reverse proxy)`
	);
});

function shutdown(signal) {
	console.log(`[ViSearch frontend] Received ${signal}, shutting down gracefully...`);
	server.close(() => {
		process.exit(0);
	});
	setTimeout(() => process.exit(0), 10_000).unref();
}

process.on('SIGINT', () => shutdown('SIGINT'));
process.on('SIGTERM', () => shutdown('SIGTERM'));
