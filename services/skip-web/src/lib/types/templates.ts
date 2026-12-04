// Antworten von skip-api /api/templates (siehe services/skip-api/templates/dtos.py).

export type TemplateSummary = {
	name: string;
	displayName: string;
	summary: string | null;
	version: string;
	author: string | null;
	categories: string[];
	tags: string[];
	// API-relativer Pfad; im Browser ueber /templates/{name}/logo laden
	logoUrl: string | null;
	source: string | null;
	revision: string | null;
};

export type ParameterValue = {
	name: string;
	displayName?: string | null;
	description?: string | null;
};

export type Parameter = {
	name: string;
	displayName?: string | null;
	description?: string | null;
	type: 'string' | 'integer' | 'number' | 'boolean' | 'enum';
	default?: unknown;
	required?: boolean;
	values?: ParameterValue[];
	pattern?: string | null;
	minimum?: number | null;
	maximum?: number | null;
	advanced?: boolean;
};

export type Capability = { name: string; type: string; class: string; optional: boolean };

export type TemplateDetails = TemplateSummary & {
	descriptionMarkdown: string | null;
	parameters: Parameter[];
	capabilities: Capability[];
	components: Record<string, unknown>[];
	configurationSchema: Record<string, unknown>;
	formHints: Record<string, unknown>;
};

// Antworten von skip-api /api/template-sources (nur fuer Admins).
export type TemplateSource = {
	name: string;
	type: 'local' | 'github';
	repository: string | null;
	ref: string | null;
	path: string | null;
	editable: boolean;
};

export type TemplateReloadResult = { templates: number; errors: string[] };

export type TemplateSourceMutationResult = {
	source: TemplateSource;
	reload: TemplateReloadResult;
};
