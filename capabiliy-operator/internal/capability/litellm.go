package capability

import (
	"context"

	platformv1alpha1 "github.com/fhswf/PG-SKIP-Platform/api/v1alpha1"
	logf "sigs.k8s.io/controller-runtime/pkg/log"
)

type LiteLLMProvisioner struct{}

func NewLiteLLMProvisioner() *LiteLLMProvisioner {
	return &LiteLLMProvisioner{}
}

func (p *LiteLLMProvisioner) Provision(
	ctx context.Context,
	claim *platformv1alpha1.CapabilityClaim,
) error {
	log := logf.FromContext(ctx)

	log.Info(
		"Provisioning LiteLLM capability",
		"name", claim.Name,
		"namespace", claim.Namespace,
		"plane", claim.Spec.Plan,
	)

	return nil
}
