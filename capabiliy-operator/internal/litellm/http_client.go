package litellm

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

type generateKeyRequest struct {
	Key      string   `json:"key,omitempty"`
	KeyAlias string   `json:"key_alias,omitempty"`
	Models   []string `json:"models,omitempty"`
}

type generateKeyResponse struct {
	Key string `json:"key"`
}

type LiteLLMClient struct {
	baseURL   string
	masterKey string
	client    *http.Client
}

func NewLiteLLMClientWithClient(baseURL string, masterKey string, httpClient *http.Client) *LiteLLMClient {
	return &LiteLLMClient{
		baseURL:   strings.TrimRight(baseURL, "/"),
		masterKey: masterKey,
		client:    httpClient,
	}
}

func NewLiteLLMClient(
	baseUrl string,
	masterKey string,
) *LiteLLMClient {
	return NewLiteLLMClientWithClient(
		baseUrl,
		masterKey,
		&http.Client{
			Timeout: 10 * time.Second,
		},
	)
}

func (c *LiteLLMClient) CreateKey(ctx context.Context, req CreateKeyRequest) (Key, error) {
	payload := generateKeyRequest{
		Key:      req.Key,
		KeyAlias: req.KeyAlias,
		Models:   req.Models,
	}

	body, err := json.Marshal(payload)
	if err != nil {
		return Key{}, fmt.Errorf("marshal key generation request: %w", err)
	}

	httpReq, err := http.NewRequestWithContext(
		ctx,
		http.MethodPost,
		c.baseURL+"/key/generate",
		bytes.NewReader(body),
	)
	if err != nil {
		return Key{}, fmt.Errorf("create key generation request: %w", err)
	}

	httpReq.Header.Set("Authorization", "Bearer "+c.masterKey)
	httpReq.Header.Set("Content-Type", "application/json")

	resp, err := c.client.Do(httpReq)
	if err != nil {
		return Key{}, fmt.Errorf("call LiteLLM key generation API: %w", err)
	}
	defer resp.Body.Close()

	responseBody, err := io.ReadAll(resp.Body)
	if err != nil {
		return Key{}, fmt.Errorf("read LiteLLM response: %w", err)
	}

	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return Key{}, fmt.Errorf(
			"LiteLLM key generation failed with status %d",
			resp.StatusCode,
		)
	}

	var result generateKeyResponse

	if err := json.Unmarshal(responseBody, &result); err != nil {
		return Key{}, fmt.Errorf(
			"decode LiteLLM key generation response: %w",
			err,
		)
	}

	if result.Key == "" {
		return Key{}, fmt.Errorf(
			"LiteLLM key generation response did not contain a key",
		)
	}

	return Key{
		Value: result.Key,
	}, nil
}

func (c *LiteLLMClient) KeyExists(ctx context.Context, key string) (bool, error) {
	// LiteLLM erlaubt bei der Abfrage nach der Existenz eines keys `/key/info?key=...`
	// Sowohl den Plaintext-key als auch dessen SHA256 Hash. Aus Sicherheitsgründen
	// sollten wir hier entsprechend den Hash verwenden
	hash := sha256.Sum256([]byte(key))
	keyHash := hex.EncodeToString(hash[:])

	params := url.Values{}
	params.Set("key", keyHash)

	endpoint := c.baseURL + "/key/info?" + params.Encode()

	req, err := http.NewRequestWithContext(
		ctx,
		http.MethodGet,
		endpoint,
		nil,
	)
	if err != nil {
		return false, fmt.Errorf("create LiteLLM key info request: %w", err)
	}

	req.Header.Set("Authorization", "Bearer "+c.masterKey)

	resp, err := c.client.Do(req)
	if err != nil {
		return false, fmt.Errorf("call LiteLLM key info API: %w", err)
	}
	defer resp.Body.Close()

	switch resp.StatusCode {
	case http.StatusOK:
		return true, nil

	case http.StatusNotFound:
		return false, nil

	default:
		return false, fmt.Errorf("LiteLLM key info failed with status %d", resp.StatusCode)
	}
}
