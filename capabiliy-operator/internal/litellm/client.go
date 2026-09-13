package litellm

import "context"

type CreateKeyRequest struct {
	Key      string
	KeyAlias string
	Models   []string
}

type Key struct {
	Value string
}

type Client interface {
	// Erstellt einen neuen "Virtual Key" für LiteLLM, welcher als
	// Kubernetes Secret für die anfragende App erstellt wird
	CreateKey(ctx context.Context, req CreateKeyRequest) (Key, error)

	// Checked, ob ein bestimmter Key bereits existiert
	KeyExists(ctx context.Context, key string) (bool, error)
}
