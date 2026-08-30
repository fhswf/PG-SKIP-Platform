<script lang="ts">
	import type { PageData, ActionData } from './$types';
	import { Button } from '$lib/components/ui/button/index.js';
	import { Input } from '$lib/components/ui/input/index.js';
	import { Label } from '$lib/components/ui/label/index.js';
	import * as Card from '$lib/components/ui/card/index.js';

	let { data, form }: { data: PageData; form: ActionData } = $props();

	let releaseName = $state('');
	let namespace = $state('');

	$effect(() => {
		if (!releaseName && data.template?.name) {
			releaseName = `my-${data.template.name}`;
		}
		if (!namespace && data.allowedNamespaces?.length) {
			namespace = data.allowedNamespaces[0];
		}
	});

	type FieldSchema = {
		type?: string;
		description?: string;
		default?: unknown;
		enum?: string[];
	};

	const properties = $derived<Record<string, FieldSchema>>(data.template.formSchema?.properties ?? {});
	const required = $derived<string[]>(data.template.formSchema?.required ?? []);
	const fields = $derived(
		Object.entries(properties).map(([key, schema]) => ({
			key,
			schema,
			required: required.includes(key)
		}))
	);
	const labels = $derived<Record<string, string>>(data.template.formHints?.labels ?? {});
</script>

<div class="container mx-auto max-w-2xl px-4 py-8">
	<div class="mb-8">
		<a href="/templates" class="text-muted-foreground hover:text-foreground mb-4 inline-block text-sm">
			← Back to templates
		</a>
		<h1 class="text-2xl font-semibold tracking-tight">{data.template.displayName}</h1>
		<p class="text-muted-foreground mt-1 text-sm">
			{data.template.description || data.template.summary}
		</p>
	</div>

	{#if form?.error}
		<div class="bg-destructive/10 text-destructive mb-6 rounded-md px-4 py-3 text-sm">
			{form.error}
		</div>
	{/if}

	<form method="POST" action="?/deploy">
		<Card.Root>
			<Card.Header>
				<Card.Title>Deployment</Card.Title>
			</Card.Header>
			<Card.Content class="flex flex-col gap-4">
				<div class="grid gap-2">
					<Label for="release_name">Release name</Label>
					<Input
						id="release_name"
						name="release_name"
						bind:value={releaseName}
						pattern="[a-z0-9\-]+"
						required
					/>
					<p class="text-muted-foreground text-xs">Lowercase letters, numbers and hyphens only</p>
				</div>
				<div class="grid gap-2">
					<Label for="namespace">Namespace</Label>
					<select
						id="namespace"
						name="namespace"
						bind:value={namespace}
						class="border-input bg-background ring-offset-background placeholder:text-muted-foreground focus:ring-ring flex h-10 w-full rounded-md border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-offset-2"
						required
					>
						{#each data.allowedNamespaces as ns (ns)}
							<option value={ns}>{ns}</option>
						{/each}
					</select>
					<p class="text-muted-foreground text-xs">Namespaces basierend auf deinen Authentik-Gruppen</p>
				</div>
			</Card.Content>
		</Card.Root>

		<Card.Root class="mt-4">
			<Card.Header>
				<Card.Title>Configuration</Card.Title>
			</Card.Header>
			<Card.Content class="flex flex-col gap-4">
				{#each fields as field (field.key)}
					<div class="grid gap-2">
						<Label for={field.key}>
							{labels[field.key] ?? field.key}
							{#if !field.required}
								<span class="text-muted-foreground text-xs">(optional)</span>
							{/if}
						</Label>

						{#if field.schema.enum}
							<select
								id={field.key}
								name={field.key}
								class="border-input bg-background ring-offset-background placeholder:text-muted-foreground focus:ring-ring flex h-10 w-full rounded-md border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-offset-2"
							>
								{#each field.schema.enum as option (option)}
									<option value={option} selected={option === field.schema.default}>
										{option}
									</option>
								{/each}
							</select>
						{:else if field.schema.type === 'integer' || field.schema.type === 'number'}
							<Input
								id={field.key}
								name={field.key}
								type="number"
								value={field.schema.default ?? ''}
								required={field.required}
							/>
						{:else if field.schema.type === 'boolean'}
							<select
								id={field.key}
								name={field.key}
								class="border-input bg-background ring-offset-background focus:ring-ring flex h-10 w-full rounded-md border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-offset-2"
							>
								<option value="true" selected={field.schema.default === true}>true</option>
								<option value="false" selected={field.schema.default !== true}>false</option>
							</select>
						{:else}
							<Input
								id={field.key}
								name={field.key}
								type="text"
								value={field.schema.default ?? ''}
								required={field.required}
							/>
						{/if}

						{#if field.schema.description}
							<p class="text-muted-foreground text-xs">{field.schema.description}</p>
						{/if}
					</div>
				{/each}
			</Card.Content>

			<Card.Footer class="flex justify-between">
				<Button variant="outline" href="/templates">Cancel</Button>
				<Button type="submit">Deploy →</Button>
			</Card.Footer>
		</Card.Root>
	</form>
</div>
