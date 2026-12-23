import { env } from '$env/dynamic/private';
import { getApiAuthHeaders } from './auth';

// skip-api ist nur serverseitig erreichbar; alle Routen liegen unter /api/v1.
export function apiUrl(path: string): string {
	return `${env.API_URL}/api/v1${path}`;
}

export function apiFetch(
	fetch: typeof globalThis.fetch,
	locals: App.Locals,
	path: string,
	init: RequestInit = {}
): Promise<Response> {
	const headers: Record<string, string> = {
		...getApiAuthHeaders(locals),
		...(init.body ? { 'Content-Type': 'application/json' } : {}),
		...((init.headers as Record<string, string> | undefined) ?? {})
	};

	return fetch(apiUrl(path), { ...init, headers });
}

// FastAPI liefert Fehler als {"detail": "..."}; bei 422 ist detail ein Objekt.
export async function errorDetail(response: Response, fallback: string): Promise<string> {
	const body = await response.json().catch(() => ({}));
	return typeof body.detail === 'string' ? body.detail : `${fallback} (${response.status})`;
}
