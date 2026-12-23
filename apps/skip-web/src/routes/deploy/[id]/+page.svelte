<script lang="ts">
	import type { PageData, ActionData } from './$types';
	import { Button } from '$lib/components/ui/button/index.js';
	import { Input } from '$lib/components/ui/input/index.js';
	import { Label } from '$lib/components/ui/label/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import { formFields, isVisible, type FormField } from '$lib/schema-form';

	let { data, form }: { data: PageData; form: ActionData } = $props();

	const fields = $derived(formFields(data.template.configuration_schema, data.template.defaults));
	const capabilities = $derived(Object.entries(data.template.capabilities));
	const errors = $derived<Record<string, string>>(form?.fieldErrors ?? {});

	function initial(field: FormField): string {
		return form?.submitted?.[field.name] ?? field.default;
	}

	// Vom Nutzer geaenderte Auswahlfelder; der Rest kommt aus Eingabe oder Default.
	// Abgeleitet statt per $effect, damit schon das Server-Rendering die
	// bedingt sichtbaren Felder (z. B. Ordner) enthaelt.
	let changed = $state<Record<string, string>>({});
	const selection = $derived(
		Object.fromEntries(
			fields
				.filter((field) => field.kind === 'select')
				.map((field) => [field.name, changed[field.name] ?? initial(field)])
		)
	);

	function fieldLabel(name: string): string {
		return fields.find((f) => f.name === name)?.label ?? name;
	}

	// Wie skip-api: ein DNS-Label, da der Name Teil des Hostnamens wird
	const NAME_PATTERN = '[a-z0-9]([a-z0-9\\-]{0,61}[a-z0-9])?';

	const controlClass =
		'border-input bg-background ring-offset-background placeholder:text-muted-foreground focus:ring-ring flex w-full rounded-md border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-offset-2';
</script>

{#snippet parameterField(field: FormField)}
	<div class="grid gap-2">
		<Label for={field.name}>
			{field.label}
			{#if !field.required}
				<span class="text-muted-foreground text-xs">(optional)</span>
			{/if}
		</Label>

		{#if field.kind === 'select'}
			<select
				id={field.name}
				name={field.name}
				class="{controlClass} h-10"
				value={selection[field.name]}
				onchange={(event) => (changed[field.name] = event.currentTarget.value)}
				required={field.required}
			>
				{#if field.options.length === 0}
					<option value="" disabled selected>Keine Auswahl verfügbar</option>
				{:else if !field.default}
					<option value="" disabled selected={!selection[field.name]}>Bitte auswählen …</option>
				{/if}
				{#each field.options as option (option.value)}
					<option value={option.value} selected={option.value === selection[field.name]}>
						{option.label}
					</option>
				{/each}
			</select>
		{:else if field.kind === 'boolean'}
			<select id={field.name} name={field.name} class="{controlClass} h-10">
				<option value="true" selected={initial(field) === 'true'}>Ja</option>
				<option value="false" selected={initial(field) !== 'true'}>Nein</option>
			</select>
		{:else if field.kind === 'integer' || field.kind === 'number'}
			<Input
				id={field.name}
				name={field.name}
				type="number"
				step={field.kind === 'integer' ? 1 : 'any'}
				min={field.minimum}
				max={field.maximum}
				value={initial(field)}
				required={field.required}
			/>
		{:else if field.kind === 'textarea'}
			<textarea
				id={field.name}
				name={field.name}
				rows="4"
				class={controlClass}
				required={field.required}>{initial(field)}</textarea
			>
		{:else}
			<Input
				id={field.name}
				name={field.name}
				type="text"
				pattern={field.pattern}
				minlength={field.minLength}
				value={initial(field)}
				required={field.required}
			/>
		{/if}

		{#if errors[field.name]}
			<p class="text-destructive text-xs">{errors[field.name]}</p>
		{:else if field.description}
			<p class="text-muted-foreground text-xs">{field.description}</p>
		{/if}
	</div>
{/snippet}

<div class="container mx-auto px-4 py-8">
	<div class="mb-8">
		<a href="/templates" class="text-muted-foreground hover:text-foreground mb-4 inline-block text-sm">
			← Zurück zu den Templates
		</a>
		<h1 class="text-2xl font-semibold tracking-tight">{data.template.name}</h1>
		<p class="text-muted-foreground mt-1 text-sm">
			{data.template.description} · v{data.template.version}
		</p>
	</div>

	{#if form?.error}
		<div class="bg-destructive/10 text-destructive mb-6 rounded-md px-4 py-3 text-sm">
			{form.error}
			{#if errors['']}
				<div class="mt-1 text-xs">{errors['']}</div>
			{/if}
		</div>
	{/if}

	<form method="POST" action="?/deploy">
		<Card.Root>
			<Card.Header>
				<Card.Title>Anwendung</Card.Title>
			</Card.Header>
			<Card.Content class="flex flex-col gap-4">
				<div class="grid gap-2">
					<Label for="app_name">Name</Label>
					<Input
						id="app_name"
						name="app_name"
						value={form?.submitted?.app_name ?? `my-${data.template.id}`}
						pattern={NAME_PATTERN}
						maxlength={63}
						required
					/>
					{#if errors.app_name}
						<p class="text-destructive text-xs">{errors.app_name}</p>
					{:else}
						<p class="text-muted-foreground text-xs">
							Kleinbuchstaben, Ziffern und Bindestriche; wird Teil der Adresse
							(&lt;name&gt;.apps.&lt;domain&gt;)
						</p>
					{/if}
				</div>
			</Card.Content>
		</Card.Root>

		{#if fields.length > 0}
			<Card.Root class="mt-4">
				<Card.Header>
					<Card.Title>Konfiguration</Card.Title>
				</Card.Header>
				<Card.Content class="flex flex-col gap-4">
					{#each fields as field (field.name)}
						{#if isVisible(field, selection)}
							{@render parameterField(field)}
						{/if}
					{/each}
				</Card.Content>
			</Card.Root>
		{/if}

		{#if capabilities.length > 0}
			<Card.Root class="mt-4">
				<Card.Header>
					<Card.Title>Plattform-Dienste</Card.Title>
					<Card.Description>Diese Capabilities fordert die App beim Deploy an.</Card.Description>
				</Card.Header>
				<Card.Content class="flex flex-col gap-2 text-sm">
					{#each capabilities as [name, capability] (name)}
						<div class="flex items-center justify-between gap-4">
							<span><code>{name}</code> <span class="text-muted-foreground">({capability.type})</span></span>
							<span class="text-muted-foreground text-xs">
								{#if capability.when}
									nur bei {fieldLabel(capability.when.parameter)} = {capability.when.values.join(', ')}
								{:else}
									immer
								{/if}
							</span>
						</div>
					{/each}
				</Card.Content>
			</Card.Root>
		{/if}

		<div class="mt-4 flex justify-between">
			<Button variant="outline" href="/templates">Abbrechen</Button>
			<Button type="submit">Deploy →</Button>
		</div>
	</form>
</div>
