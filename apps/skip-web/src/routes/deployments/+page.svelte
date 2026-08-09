<script lang="ts">
	import type { PageData, ActionData } from './$types';
	import { Button } from '$lib/components/ui/button/index.js';
	import { Badge } from '$lib/components/ui/badge/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import * as Table from '$lib/components/ui/table/index.js';
	import { enhance } from '$app/forms';
	import { invalidateAll } from '$app/navigation';

	let { data, form }: { data: PageData; form: ActionData } = $props();

	const statusVariant: Record<string, 'default' | 'secondary' | 'destructive' | 'outline'> = {
		Running: 'default',
		Deploying: 'secondary',
		Failed: 'destructive'
	};
</script>

<div class="container mx-auto px-4 py-8">
	<div class="mb-8 flex items-center justify-between">
		<div>
			<h1 class="text-2xl font-semibold tracking-tight">Deployments</h1>
			<p class="text-muted-foreground mt-1 text-sm">
				Your KRO-managed applications
			</p>
		</div>
		<Button href="/">+ New deployment</Button>
	</div>

	{#if form?.error}
		<div class="bg-destructive/10 text-destructive mb-6 rounded-md px-4 py-3 text-sm">
			{form.error}
		</div>
	{/if}

	{#if data.deployments.length === 0}
		<Card.Root>
			<Card.Content class="flex flex-col items-center justify-center py-16 text-center">
				<p class="text-muted-foreground text-sm">No deployments yet.</p>
				<Button href="/" class="mt-4" variant="outline">Deploy a template</Button>
			</Card.Content>
		</Card.Root>
	{:else}
		<Card.Root>
			<Table.Root>
				<Table.Header>
					<Table.Row>
						<Table.Head>Template</Table.Head>
						<Table.Head>Name</Table.Head>
						<Table.Head>Namespace</Table.Head>
						<Table.Head>Status</Table.Head>
						<Table.Head>Message</Table.Head>
						<Table.Head></Table.Head>
					</Table.Row>
				</Table.Header>
				<Table.Body>
					{#each data.deployments as dep (`${dep.template}/${dep.namespace}/${dep.name}`)}
						<Table.Row>
							<Table.Cell>{dep.template}</Table.Cell>
							<Table.Cell class="font-mono text-sm">{dep.name}</Table.Cell>
							<Table.Cell class="font-mono text-sm">{dep.namespace}</Table.Cell>
							<Table.Cell>
								<Badge variant={statusVariant[dep.phase] ?? 'outline'}>
									{dep.phase}
								</Badge>
							</Table.Cell>
							<Table.Cell class="text-muted-foreground text-sm">
								{dep.message ?? ''}
							</Table.Cell>
							<Table.Cell>
								<form
									method="POST"
									action="?/delete"
									use:enhance={() => {
										return async ({ update }) => {
											await update();
											await invalidateAll();
										};
									}}
								>
									<input type="hidden" name="template" value={dep.template} />
									<input type="hidden" name="namespace" value={dep.namespace} />
									<input type="hidden" name="name" value={dep.name} />
									<Button
										type="submit"
										variant="ghost"
										size="sm"
										class="text-destructive hover:text-destructive"
									>
										Uninstall
									</Button>
								</form>
							</Table.Cell>
						</Table.Row>
					{/each}
				</Table.Body>
			</Table.Root>
		</Card.Root>
	{/if}
</div>
