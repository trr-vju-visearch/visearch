import { json } from '@sveltejs/kit';
import type { RequestHandler } from './$types';
import { FASTAPI_URL } from '$app/env/private';
import { auth } from '#lib/server/auth.ts';
import { buildAuthRequest, resolveEventClientIp } from '#lib/server/request-ip.ts';

const FORWARDED_HEADERS = ['content-type', 'accept', 'cookie'] as const;

const proxyToFastApi: RequestHandler = async (event) => {
	const { request, params, url, locals } = event;
	const subpath = params.path ?? '';
	if (subpath === 'auth' || subpath.startsWith('auth/')) {
		return auth.handler(buildAuthRequest(event));
	}
	const backendBase = FASTAPI_URL.replace(/\/+$/, '');
	const targetUrl = `${backendBase}/api/${subpath}${url.search}`;

	const headers = new Headers();
	for (const headerName of FORWARDED_HEADERS) {
		const val = request.headers.get(headerName);
		if (val) headers.set(headerName, val);
	}
	headers.set('X-Real-IP', resolveEventClientIp(event));
	if (locals.session?.token) {
		headers.set('Authorization', `Bearer ${locals.session.token}`);
	}

	const hasBody = request.method !== 'GET' && request.method !== 'HEAD';
	try {
		const upstream = await fetch(targetUrl, {
			method: request.method,
			headers,
			body: hasBody ? await request.arrayBuffer() : undefined
		});

		const responseHeaders = new Headers();
		const upstreamContentType = upstream.headers.get('content-type');
		if (upstreamContentType) {
			responseHeaders.set('content-type', upstreamContentType);
		}

		return new Response(upstream.body, {
			status: upstream.status,
			headers: responseHeaders
		});
	} catch (err) {
		const message = err instanceof Error ? err.message : 'FastAPI backend unreachable';
		return json(
			{
				status: 'error',
				error: `Backend connection failed (${backendBase}): ${message}`,
				detail: `Backend connection failed (${backendBase}): ${message}`
			},
			{ status: 502 }
		);
	}
};

export const GET = proxyToFastApi;
export const POST = proxyToFastApi;
export const DELETE = proxyToFastApi;
