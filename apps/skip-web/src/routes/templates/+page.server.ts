import { API_URL } from '$env/static/private';

import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async ({ fetch }) => {
	const res = await fetch(`${API_URL}/api/templates`, {
		headers: { 'X-User': 'developer@skip.de' }
	});

	if (!res.ok) {
		throw new Error(`Failed to load templates: ${res.status}`);
	}

	const templates = await res.json();

	return { templates };
};
