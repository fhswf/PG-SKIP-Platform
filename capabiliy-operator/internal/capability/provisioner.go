package capability

import (
	"context"

	platformv1alpha1 "github.com/fhswf/PG-SKIP-Platform/api/v1alpha1"
)

type Provisioner interface {
	Provision(
		ctx context.Context,
		claim *platformv1alpha1.CapabilityClaim,
	) error
}
