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

package v1alpha1

import (
	corev1 "k8s.io/api/core/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
)

// EDIT THIS FILE!  THIS IS SCAFFOLDING FOR YOU TO OWN!
// NOTE: json tags are required.  Any new fields you add must have json tags for the fields to be serialized.

// CapabilityClaimSpec defines the desired state of CapabilityClaim
type CapabilityClaimSpec struct {
	// Capability definiert den Angeforderten Platform-Service
	// z.B.: LiteLLM, S3-Bucket etc.
	// +kubebuilder:validation:MinLength=1
	Capability string `json:"capability"`

	// Wählt eine Plattform-definierten service tier.
	// TODO: Denke, das kann wieder entfernt werden.
	// +optional
	Plan string `json:"plan,omitempty"`
}

// CapabilityClaimStatus defines the observed state of CapabilityClaim.
type CapabilityClaimStatus struct {
	// Conditions repräsentieren den Status von CapabilityClaim.
	// +optional
	// +listType=map
	// +listMapKey=type
	Conditions []metav1.Condition `json:"conditions,omitempty"`

	// +optional
	Binding *CapabilityBindingStatus `json:"binding,omitempty"`
}

// +kubebuilder:object:root=true
// +kubebuilder:subresource:status

// CapabilityClaim is the Schema for the capabilityclaims API
type CapabilityClaim struct {
	metav1.TypeMeta `json:",inline"`

	// metadata is a standard object metadata
	// +optional
	metav1.ObjectMeta `json:"metadata,omitzero"`

	// spec defines the desired state of CapabilityClaim
	// +required
	Spec CapabilityClaimSpec `json:"spec"`

	// status defines the observed state of CapabilityClaim
	// +optional
	Status CapabilityClaimStatus `json:"status,omitzero"`
}

// +kubebuilder:object:root=true

// CapabilityClaimList contains a list of CapabilityClaim
type CapabilityClaimList struct {
	metav1.TypeMeta `json:",inline"`
	metav1.ListMeta `json:"metadata,omitzero"`
	Items           []CapabilityClaim `json:"items"`
}

type CapabilityBindingStatus struct {
	// Der Endpunkt des Plattform-Services welchen Anwendungen konsumieren sollen
	// +optional
	Endpoint string `json:"endpoint,omitempty"`

	// Referenz auf Secrets welche von Apps zum Konsumieren der Plattform-Services
	// benötigt werden
	// +optional
	SecretRef *corev1.LocalObjectReference `json:"secretRef,omitempty"`
}

func init() {
	SchemeBuilder.Register(func(s *runtime.Scheme) error {
		s.AddKnownTypes(SchemeGroupVersion, &CapabilityClaim{}, &CapabilityClaimList{})
		return nil
	})
}
