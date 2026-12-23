// Formular aus dem configuration_schema eines Templates (JSON Schema, Draft 7).
import type { ConfigurationError, JsonSchema } from './types/catalog';

export type FieldOption = { value: string; label: string };

export type FormField = {
	name: string;
	label: string;
	description: string | null;
	kind: 'select' | 'boolean' | 'integer' | 'number' | 'text' | 'textarea';
	options: FieldOption[];
	default: string;
	required: boolean;
	// Feld gilt nur, wenn ein anderes Feld einen der Werte hat (if/then im Schema)
	visibleWhen: { field: string; values: string[] } | null;
	minimum?: number;
	maximum?: number;
	minLength?: number;
	pattern?: string;
};

// Lange Standardtexte (z. B. System-Prompts) bekommen ein mehrzeiliges Feld.
const TEXTAREA_MIN_LENGTH = 60;

function options(schema: JsonSchema): FieldOption[] {
	if (schema.oneOf?.every((option) => 'const' in option)) {
		return schema.oneOf.map((option) => ({
			value: String(option.const),
			label: option.title ?? String(option.const)
		}));
	}

	return (schema.enum ?? []).map((value) => ({ value: String(value), label: String(value) }));
}

// skip-api setzt "not": {}, wenn eine Auswahlliste (z. B. Modelle) leer ist
function hasNoOptions(schema: JsonSchema): boolean {
	return schema.not !== undefined && Object.keys(schema.not).length === 0;
}

function kind(schema: JsonSchema, fieldOptions: FieldOption[], fallback: string): FormField['kind'] {
	if (fieldOptions.length > 0 || hasNoOptions(schema)) return 'select';

	switch (schema.type) {
		case 'boolean':
			return 'boolean';
		case 'integer':
			return 'integer';
		case 'number':
			return 'number';
		default:
			return fallback.length > TEXTAREA_MIN_LENGTH ? 'textarea' : 'text';
	}
}

// Bedingte Pflichtfelder: {"if": {"properties": {"source": {"const": "s3"}}}, "then": {"required": ["folder"]}}
function conditions(schema: JsonSchema): Map<string, { field: string; values: string[] }> {
	const result = new Map<string, { field: string; values: string[] }>();
	const conditionProperties = Object.entries(schema.if?.properties ?? {});

	if (conditionProperties.length !== 1) return result;

	const [field, condition] = conditionProperties[0];
	const values = 'const' in condition ? [String(condition.const)] : (condition.enum ?? []).map(String);

	for (const name of schema.then?.required ?? []) {
		result.set(name, { field, values });
	}

	return result;
}

export function formFields(schema: JsonSchema, defaults: Record<string, unknown> = {}): FormField[] {
	const required = new Set(schema.required ?? []);
	const conditional = conditions(schema);

	return Object.entries(schema.properties ?? {}).map(([name, property]) => {
		const fieldOptions = options(property);
		const value = defaults[name] ?? property.default;
		const fallback = value === undefined || value === null ? '' : String(value);

		return {
			name,
			label: property.title ?? name,
			description: property.description ?? null,
			kind: kind(property, fieldOptions, fallback),
			options: fieldOptions,
			default: fallback,
			required: required.has(name) || conditional.has(name),
			visibleWhen: conditional.get(name) ?? null,
			minimum: property.minimum,
			maximum: property.maximum,
			minLength: property.minLength,
			pattern: property.pattern
		};
	});
}

export function isVisible(field: FormField, current: Record<string, string>): boolean {
	return !field.visibleWhen || field.visibleWhen.values.includes(current[field.visibleWhen.field] ?? '');
}

function convert(property: JsonSchema, raw: string): unknown {
	const option = property.oneOf?.find((o) => String(o.const) === raw);
	if (option) return option.const;

	switch (property.type) {
		case 'integer': {
			const value = Number(raw);
			return Number.isInteger(value) ? value : raw;
		}
		case 'number': {
			const value = Number(raw);
			return Number.isNaN(value) ? raw : value;
		}
		case 'boolean':
			return raw === 'true';
		default:
			return raw;
	}
}

// Formularwerte typgerecht fuer die API; leere Felder entfallen, damit die
// Defaults des Templates greifen.
export function formValues(
	schema: JsonSchema,
	entries: Iterable<[string, FormDataEntryValue]>
): Record<string, unknown> {
	const properties = schema.properties ?? {};
	const values: Record<string, unknown> = {};

	for (const [name, entry] of entries) {
		const property = properties[name];
		if (!property || typeof entry !== 'string') continue;

		const raw = property.type === 'string' && !property.oneOf ? entry : entry.trim();
		if (raw === '') continue;

		values[name] = convert(property, raw);
	}

	return values;
}

const REQUIRED_MESSAGE = /^'([^']+)' is a required property$/;

// Fehler je Feld; Fehler ohne Feld unter ''.
export function fieldErrors(errors: ConfigurationError[]): Record<string, string> {
	const result: Record<string, string> = {};

	for (const error of errors) {
		const required = REQUIRED_MESSAGE.exec(error.message);
		const field = error.path.length > 0 ? String(error.path[0]) : required ? required[1] : '';
		const message = required ? 'Pflichtfeld' : error.message;

		result[field] = result[field] ? `${result[field]}; ${message}` : message;
	}

	return result;
}
