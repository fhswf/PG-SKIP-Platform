package litellm

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestHTTPClientCreateKey(t *testing.T) {
	server := httptest.NewServer(
		http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.Method != http.MethodPost {
				t.Fatalf(
					"expected POST, got %s",
					r.Method,
				)
			}

			if r.URL.Path != "/key/generate" {
				t.Fatalf(
					"expected /key/generate, got %s",
					r.URL.Path,
				)
			}

			if got := r.Header.Get("Authorization"); got != "Bearer sk-master" {
				t.Fatalf(
					"unexpected Authorization header: %s",
					got,
				)
			}

			var body generateKeyRequest

			if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
				t.Fatalf("decode request body: %v", err)
			}

			if body.KeyAlias != "capability-test-my-llm" {
				t.Fatalf(
					"unexpected key alias: %s",
					body.KeyAlias,
				)
			}

			w.Header().Set("Content-Type", "application/json")

			_, _ = w.Write([]byte(`{
				"key": "sk-generated-key"
			}`))
		}),
	)
	defer server.Close()

	client := NewLiteLLMClient(
		server.URL,
		"sk-master",
	)

	key, err := client.CreateKey(
		context.Background(),
		CreateKeyRequest{
			KeyAlias: "capability-test-my-llm",
			Models: []string{
				"gpt-5",
			},
		},
	)
	if err != nil {
		t.Fatalf("CreateKey returned error: %v", err)
	}

	if key.Value != "sk-generated-key" {
		t.Fatalf(
			"unexpected key: %s",
			key.Value,
		)
	}
}

func TestHTTPClientCreateKeyReturnsErrorOnFailure(t *testing.T) {
	server := httptest.NewServer(
		http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			http.Error(
				w,
				`{"error":"unauthorized"}`,
				http.StatusUnauthorized,
			)
		}),
	)
	defer server.Close()

	client := NewLiteLLMClient(
		server.URL,
		"wrong-master-key",
	)

	_, err := client.CreateKey(
		context.Background(),
		CreateKeyRequest{
			KeyAlias: "my-test-key",
		},
	)

	if err == nil {
		t.Fatal("expected error, got nil")
	}
}
