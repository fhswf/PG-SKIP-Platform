package capability

import (
	"context"

	platformv1alpha1 "github.com/fhswf/PG-SKIP-Platform/api/v1alpha1"
)

type Binding struct {
	Endpoint   string
	SecretName string
}

type Result struct {
	Ready   bool
	Reason  string
	Message string

	Binding *Binding
}

type Provisioner interface {
	Provision(
		ctx context.Context,
		claim *platformv1alpha1.CapabilityClaim,
	) (Result, error)
}
