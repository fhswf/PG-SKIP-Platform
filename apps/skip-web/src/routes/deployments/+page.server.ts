import type { PageServerLoad, Actions } from './$types';
import { fail } from '@sveltejs/kit';
import { API_URL } from '$env/static/private';

export const load: PageServerLoad = async ({ fetch }) => {
	const res = await fetch(`${API_URL}/api/deployments`);

	if (!res.ok) {
		throw new Error(`Failed to load deployments: ${res.status}`);
	}

	const deployments = await res.json();

	return { deployments };
};

export const actions: Actions = {
	delete: async ({ fetch, request }) => {
		const form = await request.formData();
		const id = form.get('id') as string;

		const res = await fetch(`${API_URL}/api/deployments/${id}`, {
			method: 'DELETE'
		});

		if (!res.ok) {
			return fail(res.status, { error: `Failed to delete deployment ${id}` });
		}

		return { success: true };
	}
};
