import { apiFetch, errorDetail } from '$lib/server/api';
import { fieldErrors, formValues } from '$lib/schema-form';
import type { PageServerLoad, Actions } from './$types';
import type { AppTemplate, ConfigurationResult } from '$lib/types/catalog';
import { error, fail, redirect } from '@sveltejs/kit';

async function loadTemplate(
	fetch: typeof globalThis.fetch,
	locals: App.Locals,
	id: string
): Promise<AppTemplate> {
	// Liefert das Schema mit aufgeloesten Auswahllisten (z. B. Modelle)
	const res = await apiFetch(fetch, locals, `/catalog/templates/${encodeURIComponent(id)}`);

	if (res.status === 404) {
		throw error(404, `Template '${id}' nicht gefunden`);
	}
	if (res.status === 503) {
		throw error(503, 'Die Modelle des LLM-Gateways konnten nicht geladen werden. Bitte später erneut versuchen.');
	}
	if (!res.ok) {
		throw error(res.status, `Template '${id}' konnte nicht geladen werden`);
	}

	return res.json();
}

export const load: PageServerLoad = async ({ fetch, params, locals }) => {
	return { template: await loadTemplate(fetch, locals, params.id) };
};

export const actions: Actions = {
	deploy: async ({ fetch, request, params, locals }) => {
		const template = await loadTemplate(fetch, locals, params.id);
		const form = await request.formData();
		const name = String(form.get('app_name') ?? '').trim();

		// Eingaben unveraendert zurueckgeben, damit das Formular sie behaelt
		const submitted = Object.fromEntries(
			[...form.entries()].filter((entry): entry is [string, string] => typeof entry[1] === 'string')
		);

		const response = await apiFetch(fetch, locals, '/applications', {
			method: 'POST',
			body: JSON.stringify({
				name,
				template_id: template.id,
				values: formValues(template.configuration_schema, form.entries())
			})
		});

		if (response.status === 422) {
			const body = await response.json().catch(() => ({}));
			const detail = body.detail;

			// Konfigurationsfehler des Katalogs: ConfigurationResult
			if (detail && typeof detail === 'object' && 'errors' in detail) {
				const errors = fieldErrors((detail as ConfigurationResult).errors);
				return fail(422, { error: 'Bitte die markierten Felder prüfen.', fieldErrors: errors, submitted });
			}

			// Request-Validierung von FastAPI, z. B. leerer Name
			return fail(422, { error: 'Name fehlt oder ist ungültig.', fieldErrors: {}, submitted });
		}

		if (response.status === 409) {
			return fail(409, {
				error: 'Der Name ist schon vergeben.',
				fieldErrors: { app_name: 'Bereits vergeben, bitte einen anderen Namen wählen' },
				submitted
			});
		}

		if (!response.ok) {
			return fail(response.status, {
				error: await errorDetail(response, 'Deployment fehlgeschlagen'),
				fieldErrors: {},
				submitted
			});
		}

		redirect(303, `/deployments?success=${encodeURIComponent(name)}`);
	}
};
