/*
Copyright 2026.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
*/

package controller

import (
	"context"
	"fmt"

	apierrors "k8s.io/apimachinery/pkg/api/errors"
	"k8s.io/apimachinery/pkg/api/meta"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	ctrl "sigs.k8s.io/controller-runtime"
	"sigs.k8s.io/controller-runtime/pkg/client"
	logf "sigs.k8s.io/controller-runtime/pkg/log"

	platformv1alpha1 "github.com/fhswf/PG-SKIP-Platform/api/v1alpha1"
	"github.com/fhswf/PG-SKIP-Platform/internal/capability"
)

const (
	conditionTypeReady = "Ready"

	reasonPending               = "Pending"
	reasonUnsupportedCapability = "UnsupportedCapability"
)

// CapabilityClaimReconciler reconciles a CapabilityClaim object
type CapabilityClaimReconciler struct {
	client.Client
	Scheme *runtime.Scheme

	Provisioners map[string]capability.Provisioner
}

// +kubebuilder:rbac:groups=platform.skip.io,resources=capabilityclaims,verbs=get;list;watch;create;update;patch;delete
// +kubebuilder:rbac:groups=platform.skip.io,resources=capabilityclaims/status,verbs=get;update;patch
// +kubebuilder:rbac:groups=platform.skip.io,resources=capabilityclaims/finalizers,verbs=update

// Reconcile is part of the main kubernetes reconciliation loop which aims to
// move the current state of the cluster closer to the desired state.
// TODO(user): Modify the Reconcile function to compare the state specified by
// the CapabilityClaim object against the actual cluster state, and then
// perform operations to make the cluster state reflect the state specified by
// the user.
//
// For more details, check Reconcile and its Result here:
// - https://pkg.go.dev/sigs.k8s.io/controller-runtime@v0.24.1/pkg/reconcile
func (r *CapabilityClaimReconciler) Reconcile(ctx context.Context, req ctrl.Request) (ctrl.Result, error) {
	log := logf.FromContext(ctx)

	log.Info(
		"Reconciling CapabilityClaim",
		"name", req.Name,
		"namespace", req.Namespace,
	)

	claim := &platformv1alpha1.CapabilityClaim{}

	if err := r.Get(ctx, req.NamespacedName, claim); err != nil {
		if apierrors.IsNotFound(err) {
			log.Info("CapabilityClaim not found, probably deleted")
			return ctrl.Result{}, nil
		}

		return ctrl.Result{}, err
	}

	log.Info(
		"CapabilityClaim found",
		"capability", claim.Spec.Capability,
		"plan", claim.Spec.Plan,
	)

	provisioner, ok := r.Provisioners[claim.Spec.Capability]
	if !ok {
		changed := meta.SetStatusCondition(
			&claim.Status.Conditions,
			metav1.Condition{
				Type:               conditionTypeReady,
				Status:             metav1.ConditionFalse,
				Reason:             reasonUnsupportedCapability,
				Message:            fmt.Sprintf("Capability %q is not supported", claim.Spec.Capability),
				ObservedGeneration: claim.Generation,
			},
		)

		if changed {
			if err := r.Status().Update(ctx, claim); err != nil {
				return ctrl.Result{}, err
			}
		}

		return ctrl.Result{}, nil
	}

	if err := provisioner.Provision(ctx, claim); err != nil {
		return ctrl.Result{}, err
	}

	changed := meta.SetStatusCondition(
		&claim.Status.Conditions,
		metav1.Condition{
			Type:               conditionTypeReady,
			Status:             metav1.ConditionFalse,
			Reason:             reasonPending,
			Message:            "Capability has not been provisioned yet",
			ObservedGeneration: claim.Generation,
		},
	)

	if changed {
		if err := r.Status().Update(ctx, claim); err != nil {
			log.Error(err, "Failed to update CapabilityClaim status")
			return ctrl.Result{}, err
		}
	}

	return ctrl.Result{}, nil
}

// SetupWithManager sets up the controller with the Manager.
func (r *CapabilityClaimReconciler) SetupWithManager(mgr ctrl.Manager) error {
	return ctrl.NewControllerManagedBy(mgr).
		For(&platformv1alpha1.CapabilityClaim{}).
		Named("capabilityclaim").
		Complete(r)
}
