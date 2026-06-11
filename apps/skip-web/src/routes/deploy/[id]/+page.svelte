<script lang="ts">
	import type { PageData, ActionData } from './$types';
	import { Button } from '$lib/components/ui/button/index.js';
	import { Input } from '$lib/components/ui/input/index.js';
	import { Label } from '$lib/components/ui/label/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import * as Select from '$lib/components/ui/select/index.js';

	let { data, form }: { data: PageData; form: ActionData } = $props();

	let releaseName = $state(`my-${data.template.id}`);
	let namespace = $state(data.template.id);
</script>

<div class="container mx-auto max-w-2xl px-4 py-8">
	<div class="mb-8">
		<a href="/" class="text-muted-foreground hover:text-foreground mb-4 inline-block text-sm">
			← Back to templates
		</a>
		<h1 class="text-2xl font-semibold tracking-tight">{data.template.name}</h1>
		<p class="text-muted-foreground mt-1 text-sm">{data.template.description}</p>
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
					<Input
						id="namespace"
						name="namespace"
						bind:value={namespace}
						pattern="[a-z0-9\-]+"
						required
					/>
				</div>
			</Card.Content>
		</Card.Root>

		<Card.Root class="mt-4">
			<Card.Header>
				<Card.Title>Configuration</Card.Title>
			</Card.Header>
			<Card.Content class="flex flex-col gap-4">
				{#each data.template.fields as field (field.key)}
					<div class="grid gap-2">
						<Label for={field.key}>
							{field.label}
							{#if !field.required}
								<span class="text-muted-foreground text-xs">(optional)</span>
							{/if}
						</Label>

						{#if field.type === 'select'}
							<select
								id={field.key}
								name={field.key}
								class="border-input bg-background ring-offset-background placeholder:text-muted-foreground focus:ring-ring flex h-10 w-full rounded-md border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-offset-2"
							>
								{#each field.options as option (option)}
									<option value={option} selected={option === field.default}>
										{option}
									</option>
								{/each}
							</select>
						{:else if field.type === 'number'}
							<Input
								id={field.key}
								name={field.key}
								type="number"
								value={field.default}
								required={field.required}
							/>
						{:else}
							<Input
								id={field.key}
								name={field.key}
								type="text"
								value={field.default}
								required={field.required}
							/>
						{/if}

						{#if field.hint}
							<p class="text-muted-foreground text-xs">{field.hint}</p>
						{/if}
					</div>
				{/each}
			</Card.Content>

			<Card.Footer class="flex justify-between">
				<Button variant="outline" href="/">Cancel</Button>
				<Button type="submit">Deploy →</Button>
			</Card.Footer>
		</Card.Root>
	</form>
</div>