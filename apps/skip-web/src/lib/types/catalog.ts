// Antworten von skip-api /api/v1 (catalog, applications); siehe apps/skip-api.

export type JsonSchema = {
	type?: string;
	title?: string;
	description?: string;
	default?: unknown;
	const?: unknown;
	enum?: unknown[];
	oneOf?: JsonSchema[];
	properties?: Record<string, JsonSchema>;
	required?: string[];
	if?: JsonSchema;
	then?: JsonSchema;
	minimum?: number;
	maximum?: number;
	minLength?: number;
	pattern?: string;
	not?: JsonSchema;
	[key: string]: unknown;
};

export type CapabilityRequirement = {
	type: string;
	parameters: Record<string, unknown>;
	parametersFrom: Record<string, string>;
	when: { parameter: string; values: unknown[] } | null;
};

export type AppTemplate = {
	id: string;
	name: string;
	description: string;
	version: string;
	defaults: Record<string, unknown>;
	configuration_schema: JsonSchema;
	capabilities: Record<string, CapabilityRequirement>;
};

export type ConfigurationError = { path: (string | number)[]; message: string };

export type ConfigurationResult = {
	valid: boolean;
	values: Record<string, unknown>;
	errors: ConfigurationError[];
};

export type InstantiationPlan = {
	template_id: string;
	template_version: string;
	chart: { source: string; name: string; version: string };
	configuration: Record<string, unknown>;
	capabilities: Record<string, { type: string; parameters: Record<string, unknown> }>;
};

export type ApplicationStatus = 'pending' | 'provisioning' | 'deployed' | 'running' | 'failed';

// Zustand eines CapabilityClaims der App (vom skip-controller)
export type ClaimStatus = {
	name: string;
	capability: string;
	phase: 'Pending' | 'Ready' | 'Failed' | string;
	message: string | null;
	outputs: Record<string, unknown>;
};

export type AppInstance = {
	id: string;
	name: string;
	plan: InstantiationPlan;
	status: ApplicationStatus;
	error: string | null;
	claims: ClaimStatus[];
	// Adresse aus einem bereiten http-exposure-Claim
	url: string | null;
};
