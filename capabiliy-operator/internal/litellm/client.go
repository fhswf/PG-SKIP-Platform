package litellm

import "context"

type CreateKeyRequest struct {
	KeyAlias string
	Models   []string
}

type Key struct {
	Value string
}

type Client interface {
	CreateKey(ctx context.Context, req CreateKeyRequest) (Key, error)
}
