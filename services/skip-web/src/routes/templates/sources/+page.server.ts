import { env } from '$env/dynamic/private';
import { getApiAuthHeaders } from '$lib/server/auth';
import type { PageServerLoad, Actions } from './$types';
import type { TemplateSource, TemplateSourceMutationResult } from '$lib/types/templates';
import { error, fail, redirect } from '@sveltejs/kit';

const SOURCES_URL = () => `${env.API_URL}/api/template-sources`;

export const load: PageServerLoad = async ({ fetch, cookies, locals }) => {
	const res = await fetch(SOURCES_URL(), { headers: getApiAuthHeaders(locals) });

	if (res.status === 401) {
		cookies.delete('skip_token', { path: '/' });
		cookies.delete('skip_user', { path: '/' });
		throw redirect(303, '/login');
	}

	if (res.status === 403) {
		throw error(403, 'Nur Administratoren können Template-Quellen verwalten.');
	}

	if (!res.ok) {
		throw error(res.status, `Template-Quellen konnten nicht geladen werden (${res.status})`);
	}

	const sources: TemplateSource[] = await res.json();

	return { sources };
};

function readSource(form: FormData) {
	return {
		name: form.get('name')?.toString().trim() ?? '',
		repository: form.get('repository')?.toString().trim() ?? '',
		ref: form.get('ref')?.toString().trim() || 'HEAD',
		path: form.get('path')?.toString().trim() ?? ''
	};
}

// FastAPI liefert bei Validierungsfehlern eine Liste in `detail`
function errorDetail(err: { detail?: unknown }, fallback: string): string {
	if (typeof err.detail === 'string') return err.detail;
	if (Array.isArray(err.detail)) {
		return err.detail.map((item) => `${item.loc?.at(-1) ?? ''}: ${item.msg}`).join('; ');
	}
	return fallback;
}

async function saveResult(res: Response, fallback: string, success: string) {
	if (!res.ok) {
		const err = await res.json().catch(() => ({}));
		return fail(res.status, { error: errorDetail(err, fallback) });
	}

	const result: TemplateSourceMutationResult = await res.json();
	return {
		message: `${success} ${result.reload.templates} Templates geladen.`,
		warnings: result.reload.errors
	};
}

export const actions: Actions = {
	create: async ({ request, fetch, locals }) => {
		const source = readSource(await request.formData());

		if (!source.name || !source.repository) {
			return fail(400, { error: 'Name und Repository sind erforderlich.' });
		}

		const res = await fetch(SOURCES_URL(), {
			method: 'POST',
			headers: { ...getApiAuthHeaders(locals), 'Content-Type': 'application/json' },
			body: JSON.stringify(source)
		});

		return saveResult(
			res,
			'Quelle konnte nicht angelegt werden.',
			`Quelle '${source.name}' angelegt.`
		);
	},

	update: async ({ request, fetch, locals }) => {
		const form = await request.formData();
		const original = form.get('original')?.toString();
		const source = readSource(form);

		if (!original || !source.name || !source.repository) {
			return fail(400, { error: 'Name und Repository sind erforderlich.' });
		}

		const res = await fetch(`${SOURCES_URL()}/${encodeURIComponent(original)}`, {
			method: 'PUT',
			headers: { ...getApiAuthHeaders(locals), 'Content-Type': 'application/json' },
			body: JSON.stringify(source)
		});

		return saveResult(
			res,
			'Quelle konnte nicht gespeichert werden.',
			`Quelle '${source.name}' gespeichert.`
		);
	},

	delete: async ({ request, fetch, locals }) => {
		const name = (await request.formData()).get('name')?.toString();

		if (!name) {
			return fail(400, { error: 'Name der Quelle fehlt.' });
		}

		const res = await fetch(`${SOURCES_URL()}/${encodeURIComponent(name)}`, {
			method: 'DELETE',
			headers: getApiAuthHeaders(locals)
		});

		if (!res.ok) {
			const err = await res.json().catch(() => ({}));
			return fail(res.status, {
				error: errorDetail(err, 'Quelle konnte nicht gelöscht werden.')
			});
		}

		return { message: `Quelle '${name}' entfernt.` };
	}
};
