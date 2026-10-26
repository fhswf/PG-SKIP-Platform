<script lang="ts">
	import type { PageData, ActionData } from './$types';
	import type { TemplateSource } from '$lib/types/templates';
	import { Button } from '$lib/components/ui/button/index.js';
	import { Badge } from '$lib/components/ui/badge/index.js';
	import { Input } from '$lib/components/ui/input/index.js';
	import { Label } from '$lib/components/ui/label/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import * as Table from '$lib/components/ui/table/index.js';
	import { enhance } from '$app/forms';
	import ArrowLeftIcon from '@lucide/svelte/icons/arrow-left';
	import PencilIcon from '@lucide/svelte/icons/pencil';
	import Trash2Icon from '@lucide/svelte/icons/trash-2';

	let { data, form }: { data: PageData; form: ActionData } = $props();

	// Quelle, die gerade bearbeitet wird (null = neue Quelle anlegen)
	let editing = $state<TemplateSource | null>(null);

	function startEdit(source: TemplateSource) {
		editing = source;
	}
</script>

<div class="container mx-auto px-4 py-8">
	<div class="mb-8">
		<Button href="/templates" variant="ghost" size="sm" class="mb-2 -ml-2 gap-1">
			<ArrowLeftIcon class="size-4" />
			Templates
		</Button>
		<h1 class="text-2xl font-semibold tracking-tight">Template-Quellen</h1>
		<p class="text-muted-foreground mt-1 text-sm">
			GitHub-Repositories, aus denen der Template-Katalog geladen wird. Bei doppelten Template-Namen
			gewinnt die weiter oben stehende Quelle. Änderungen gelten bis zum nächsten Neustart von
			skip-api.
		</p>
	</div>

	{#if form?.error}
		<div class="bg-destructive/10 text-destructive mb-6 rounded-md px-4 py-3 text-sm">
			{form.error}
		</div>
	{/if}
	{#if form?.message}
		<div
			class="mb-6 rounded-md bg-emerald-500/10 px-4 py-3 text-sm text-emerald-600 dark:text-emerald-400"
		>
			{form.message}
		</div>
	{/if}
	{#if form && 'warnings' in form && form.warnings?.length}
		<div
			class="mb-6 rounded-md bg-amber-500/10 px-4 py-3 text-sm text-amber-700 dark:text-amber-400"
		>
			<p class="font-medium">Beim Laden traten Fehler auf:</p>
			<ul class="mt-1 list-disc pl-5">
				{#each form.warnings as warning}
					<li class="break-words">{warning}</li>
				{/each}
			</ul>
		</div>
	{/if}

	<Card.Root class="mb-8">
		<Card.Header>
			<Card.Title>Konfigurierte Quellen</Card.Title>
		</Card.Header>
		<Card.Content>
			{#if data.sources.length === 0}
				<div class="text-muted-foreground rounded-md border border-dashed p-8 text-center text-sm">
					Keine Quellen konfiguriert.
				</div>
			{:else}
				<Table.Root>
					<Table.Header>
						<Table.Row>
							<Table.Head>Name</Table.Head>
							<Table.Head>Typ</Table.Head>
							<Table.Head>Repository</Table.Head>
							<Table.Head>Ref</Table.Head>
							<Table.Head>Pfad</Table.Head>
							<Table.Head class="text-right">Aktionen</Table.Head>
						</Table.Row>
					</Table.Header>
					<Table.Body>
						{#each data.sources as source (source.name)}
							<Table.Row>
								<Table.Cell class="font-medium">{source.name}</Table.Cell>
								<Table.Cell>
									<Badge variant={source.type === 'github' ? 'default' : 'secondary'}>
										{source.type}
									</Badge>
								</Table.Cell>
								<Table.Cell>
									{#if source.repository}
										<a
											href="https://github.com/{source.repository}"
											target="_blank"
											rel="noreferrer"
											class="hover:underline">{source.repository}</a
										>
									{:else}
										<span class="text-muted-foreground">–</span>
									{/if}
								</Table.Cell>
								<Table.Cell>{source.ref ?? '–'}</Table.Cell>
								<Table.Cell class="font-mono text-xs">{source.path || '/'}</Table.Cell>
								<Table.Cell class="text-right">
									<div class="flex justify-end gap-1">
										{#if source.editable}
											<Button
												variant="ghost"
												size="icon-sm"
												title="Bearbeiten"
												onclick={() => startEdit(source)}
											>
												<PencilIcon class="size-4" />
											</Button>
										{/if}
										<form
											method="POST"
											action="?/delete"
											use:enhance={({ cancel }) => {
												if (!confirm(`Quelle '${source.name}' entfernen?`)) cancel();
												return async ({ update }) => {
													if (editing?.name === source.name) editing = null;
													await update();
												};
											}}
										>
											<input type="hidden" name="name" value={source.name} />
											<Button type="submit" variant="destructive" size="icon-sm" title="Entfernen">
												<Trash2Icon class="size-4" />
											</Button>
										</form>
									</div>
								</Table.Cell>
							</Table.Row>
						{/each}
					</Table.Body>
				</Table.Root>
			{/if}
		</Card.Content>
	</Card.Root>

	<Card.Root>
		<Card.Header>
			<Card.Title>
				{editing ? `Quelle '${editing.name}' bearbeiten` : 'GitHub-Quelle hinzufügen'}
			</Card.Title>
			<Card.Description>
				Öffentliches Repository oder eines, auf das das Server-Token Zugriff hat. Ein Tag oder
				Commit-SHA als Ref ist stabiler als ein Branch.
			</Card.Description>
		</Card.Header>
		<Card.Content>
			{#key editing}
				<form
					method="POST"
					action={editing ? '?/update' : '?/create'}
					class="grid gap-4 sm:grid-cols-2"
					use:enhance={() =>
						async ({ result, update }) => {
							if (result.type === 'success') editing = null;
							await update();
						}}
				>
					{#if editing}
						<input type="hidden" name="original" value={editing.name} />
					{/if}
					<div class="grid gap-2">
						<Label for="source-name">Name</Label>
						<Input
							id="source-name"
							name="name"
							required
							pattern="[a-z0-9]([-a-z0-9]*[a-z0-9])?"
							maxlength={63}
							placeholder="skip"
							value={editing?.name ?? ''}
						/>
					</div>
					<div class="grid gap-2">
						<Label for="source-repository">Repository</Label>
						<Input
							id="source-repository"
							name="repository"
							required
							pattern="[\w.\-]+/[\w.\-]+"
							placeholder="owner/repo"
							value={editing?.repository ?? ''}
						/>
					</div>
					<div class="grid gap-2">
						<Label for="source-ref">Ref (Branch, Tag oder SHA)</Label>
						<Input id="source-ref" name="ref" placeholder="HEAD" value={editing?.ref ?? ''} />
					</div>
					<div class="grid gap-2">
						<Label for="source-path">Pfad im Repository</Label>
						<Input
							id="source-path"
							name="path"
							placeholder="templates"
							value={editing?.path ?? ''}
						/>
					</div>
					<div class="flex justify-end gap-2 sm:col-span-2">
						{#if editing}
							<Button type="button" variant="outline" onclick={() => (editing = null)}>
								Abbrechen
							</Button>
						{/if}
						<Button type="submit">{editing ? 'Speichern' : 'Hinzufügen'}</Button>
					</div>
				</form>
			{/key}
		</Card.Content>
	</Card.Root>
</div>
