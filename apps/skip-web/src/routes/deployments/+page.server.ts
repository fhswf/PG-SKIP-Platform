import { API_URL } from '$env/static/private';
import type { PageServerLoad, Actions } from './$types';
import { fail } from '@sveltejs/kit';

const headers = { 'X-User': 'developer@skip.de' };

export const load: PageServerLoad = async ({ fetch }) => {
	const response = await fetch(`${API_URL}/api/apps`, { headers });
	if (!response.ok) throw new Error(`Failed to load deployments: ${response.status}`);
	return { deployments: await response.json() };
};

export const actions: Actions = {
	delete: async ({ fetch, request }) => {
		const form = await request.formData();
		const template = String(form.get('template') ?? '');
		const namespace = String(form.get('namespace') ?? '');
		const name = String(form.get('name') ?? '');
		const response = await fetch(
			`${API_URL}/api/apps/${encodeURIComponent(template)}/${encodeURIComponent(namespace)}/${encodeURIComponent(name)}`,
			{ method: 'DELETE', headers }
		);
		if (!response.ok) {
			const body = await response.json().catch(() => ({}));
			return fail(response.status, { error: body.detail ?? `Delete failed (${response.status})` });
		}
		return { success: true };
	}
};
