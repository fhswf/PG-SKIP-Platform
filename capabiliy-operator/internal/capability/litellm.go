package capability

import (
	"context"
	"fmt"

	platformv1alpha1 "github.com/fhswf/PG-SKIP-Platform/api/v1alpha1"
	corev1 "k8s.io/api/core/v1"
	apiequality "k8s.io/apimachinery/pkg/api/equality"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/types"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/controller/controllerutil"
	logf "sigs.k8s.io/controller-runtime/pkg/log"
)

const (
	liteLLMSecretKey = "api-key"

	liteLLMDummyAPIKey = "dummy-not-a-real-key"
)

type LiteLLMProvisioner struct {
	client   client.Client
	scheme   *runtime.Scheme
	endpoint string
}

func (p *LiteLLMProvisioner) result(secretName string) Result {
	return Result{
		Ready:   false,
		Reason:  "WaitingForLiteLLM",
		Message: "Binding Secret exists; LiteLLM provisioning is not implemented yet",
		Binding: &Binding{
			Endpoint:   p.endpoint,
			SecretName: secretName,
		},
	}
}

// Der Konstruktor für unseren Provisioner
func NewLiteLLMProvisioner(
	k8sClient client.Client,
	scheme *runtime.Scheme,
	endpoint string,
) *LiteLLMProvisioner {
	return &LiteLLMProvisioner{
		client:   k8sClient,
		scheme:   scheme,
		endpoint: endpoint,
	}
}

func (p *LiteLLMProvisioner) Provision(
	ctx context.Context,
	claim *platformv1alpha1.CapabilityClaim,
) (Result, error) {
	log := logf.FromContext(ctx)

	secretName := claim.Name + "-binding"

	desiredSecret := &corev1.Secret{
		ObjectMeta: metav1.ObjectMeta{
			Name:      secretName,
			Namespace: claim.Namespace,
		},
		Type: corev1.SecretTypeOpaque,
		Data: map[string][]byte{
			liteLLMSecretKey: []byte(liteLLMDummyAPIKey),
		},
	}

	if err := controllerutil.SetControllerReference(
		claim,
		desiredSecret,
		p.scheme,
	); err != nil {
		return Result{}, fmt.Errorf(
			"set controller reference on Secret %s/%s: %w",
			desiredSecret.Namespace,
			desiredSecret.Name,
			err,
		)
	}

	existingSecret := &corev1.Secret{}

	err := p.client.Get(
		ctx,
		types.NamespacedName{
			Name:      secretName,
			Namespace: claim.Namespace,
		},
		existingSecret,
	)

	if apierrors.IsNotFound(err) {
		log.Info(
			"Creating LiteLLM binding Secret",
			"name", secretName,
			"namespace", claim.Namespace,
		)

		if err := p.client.Create(ctx, desiredSecret); err != nil {
			return Result{}, fmt.Errorf(
				"create Secret %s/%s: %w",
				claim.Namespace,
				secretName,
				err,
			)
		}

		return p.result(secretName), nil
	}

	if err != nil {
		return Result{}, fmt.Errorf(
			"get Secret %s/%s: %w",
			claim.Namespace,
			secretName,
			err,
		)
	}

	if !metav1.IsControlledBy(existingSecret, claim) {
		return Result{}, fmt.Errorf(
			"Secret %s/%s already exists but is not controlled by CapabilityClaim %s",
			claim.Namespace,
			secretName,
			claim.Name,
		)
	}

	// Secret changed
	secretChanged :=
		existingSecret.Type != desiredSecret.Type ||
			!apiequality.Semantic.DeepEqual(
				existingSecret.Data,
				desiredSecret.Data,
			)

	if secretChanged {
		log.Info(
			"Updating LiteLLM binding Secret",
			"name", secretName,
			"namespace", claim.Namespace,
		)

		existingSecret.Type = desiredSecret.Type
		existingSecret.Data = desiredSecret.Data

		if err := p.client.Update(ctx, existingSecret); err != nil {
			return Result{}, fmt.Errorf(
				"update Secret %s/%s: %w",
				claim.Namespace,
				secretName,
				err,
			)
		}
	}

	return p.result(secretName), nil
}
