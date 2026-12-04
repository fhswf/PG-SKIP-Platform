<script lang="ts">
	import { Button } from '$lib/components/ui/button/index.js';
	import { Badge } from '$lib/components/ui/badge/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import LayoutTemplateIcon from '@lucide/svelte/icons/layout-template';
	import type { TemplateSummary } from '$lib/types/templates';

	let {
		template,
		selected = false,
		onSelect
	}: {
		template: TemplateSummary;
		selected?: boolean;
		onSelect: () => void;
	} = $props();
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
				{#if template.logoUrl}
					<img
						src="/templates/{encodeURIComponent(template.name)}/logo"
						alt=""
						class="size-8 object-contain"
					/>
				{:else}
					<LayoutTemplateIcon class="text-muted-foreground size-5" />
				{/if}
			</div>
			<div class="min-w-0">
				<Card.Title>{template.displayName}</Card.Title>
				{#if template.author}
					<p class="text-muted-foreground mt-1 text-xs">{template.author}</p>
				{/if}
			</div>
		</div>
		{#if template.summary}
			<Card.Description>{template.summary}</Card.Description>
		{/if}
	</Card.Header>

	<Card.Content>
		<div class="flex flex-wrap gap-2">
			<Badge variant="outline">v{template.version}</Badge>
			{#each template.categories as category (category)}
				<Badge>{category}</Badge>
			{/each}
			{#each template.tags as tag (tag)}
				<Badge variant="secondary">{tag}</Badge>
			{/each}
		</div>
	</Card.Content>

	<Card.Footer>
		<Button
			class="w-full"
			variant={selected ? 'default' : 'outline'}
			onclick={onSelect}
		>
			{selected ? '✓ Selected' : 'Select'}
		</Button>
	</Card.Footer>
</Card.Root>
