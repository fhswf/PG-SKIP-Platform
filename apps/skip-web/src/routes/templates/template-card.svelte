<script lang="ts">
	import { Button } from '$lib/components/ui/button/index.js';
	import { Badge } from '$lib/components/ui/badge/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import LayoutTemplateIcon from '@lucide/svelte/icons/layout-template';
	import type { AppTemplate } from '$lib/types/catalog';

	let {
		template,
		selected = false,
		onSelect
	}: {
		template: AppTemplate;
		selected?: boolean;
		onSelect: () => void;
	} = $props();

	// Jede Capability-Art einmal, z. B. llm-inference, s3-access
	const capabilityTypes = $derived([
		...new Set(Object.values(template.capabilities).map((c) => c.type))
	]);
</script>

<Card.Root
	class="w-full cursor-pointer transition-all {selected
		? 'ring-primary ring-2'
		: 'hover:border-primary/50'}"
	onclick={onSelect}
>
	<Card.Header>
		<div class="flex items-start gap-3">
			<div class="bg-muted flex size-10 shrink-0 items-center justify-center rounded-md">
				<LayoutTemplateIcon class="text-muted-foreground size-5" />
			</div>
			<div class="min-w-0">
				<Card.Title>{template.name}</Card.Title>
			</div>
		</div>
		{#if template.description}
			<Card.Description>{template.description}</Card.Description>
		{/if}
	</Card.Header>

	<Card.Content>
		<div class="flex flex-wrap gap-2">
			<Badge variant="outline">v{template.version}</Badge>
			{#each capabilityTypes as type (type)}
				<Badge variant="secondary">{type}</Badge>
			{/each}
		</div>
	</Card.Content>

	<Card.Footer>
		<Button
			class="w-full"
			variant={selected ? 'default' : 'outline'}
			onclick={onSelect}
		>
			{selected ? '✓ Ausgewählt' : 'Auswählen'}
		</Button>
	</Card.Footer>
</Card.Root>
