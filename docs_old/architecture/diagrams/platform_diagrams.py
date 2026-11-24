# /// script
# requires-python = ">=3.10"
# dependencies = ["diagrams==0.24.4"]
# ///
"""Render the architecture atlas: uv run docs/architecture/diagrams/platform_diagrams.py."""
from pathlib import Path

from diagrams import Cluster, Diagram, Edge
from diagrams.generic.blank import Blank
from diagrams.k8s.compute import Deployment, Pod
from diagrams.k8s.controlplane import APIServer
from diagrams.k8s.network import Ingress, Service
from diagrams.k8s.storage import PVC
from diagrams.k8s.others import CRD
from diagrams.onprem.client import User
from diagrams.onprem.database import PostgreSQL
from diagrams.onprem.compute import Server
from diagrams.onprem.security import Vault
from diagrams.onprem.vcs import Git
from diagrams.programming.framework import FastAPI, Svelte

OUT = Path(__file__).resolve().parent


def diagram(title, filename):
    return Diagram(
        title, filename=str(OUT / filename), outformat=["svg", "png"],
        show=False, direction="LR", curvestyle="curved",
        graph_attr={"fontname": "DejaVu Sans", "fontsize": "24", "bgcolor": "white",
                    "splines": "polyline", "pad": "0.5", "nodesep": "0.7", "ranksep": "1.0"},
        node_attr={"fontname": "DejaVu Sans", "fontsize": "11"},
        edge_attr={"fontname": "DejaVu Sans", "fontsize": "10", "color": "#526579"},
    )


def control(label):
    return Edge(label=label, style="dashed", color="#7862a8")


def context():
    with diagram("01 | SKIP - platform context", "01-context"):
        user = User("Platform user\nIndividuals / teams")
        templates = Git("Template catalog\nLocal files / Git snapshots")
        with Cluster("SKIP self-service platform"):
            portal = Svelte("Portal + API\nCatalog / infrastructure / files / teams")
            apps = Deployment("User applications\nNotebooks / Open WebUI / Marimo")
        identity = Vault("Authentik\nIdentity / groups / app sharing")
        storage = Server("S3 object storage\nLocal: Silo / external: MinIO")
        llm = Server("LiteLLM\nShared model gateway")
        models = Server("Configured\nmodel providers")
        user >> Edge(label="Browse and configure") >> portal
        portal >> Edge(label="Read templates") >> templates
        portal >> control("Deploy and manage") >> apps
        portal >> Edge(label="OIDC / group management") >> identity
        user >> Edge(label="Use deployed infrastructure") >> apps
        portal >> Edge(label="Files / shares / signed URLs") >> storage
        apps >> Edge(label="Virtual API key") >> llm
        llm >> models


def runtime():
    with diagram("02 | SKIP - runtime components", "02-runtime"):
        browser = User("Browser")
        catalog = Git("template.yaml\nLocal / Git snapshot")
        with Cluster("Kubernetes - logical placement (environment dependent)"):
            ingress = Ingress("Traefik\nHost-based routing")
            with Cluster("Platform services"):
                web = Svelte("skip-web\nSvelteKit")
                api = FastAPI("skip-api\nFastAPI")
                operator = Deployment("capability-operator\nKopf + plugins")
            kube = APIServer("Kubernetes API\nApplication / CapabilityClaim")
            kro = Deployment("KRO controller\nApplication RGD")
            with Cluster("Personal / team namespace"):
                svc = Service("App Service\nHTTP / TCP")
                workload = Deployment("App component(s)")
                disk = PVC("Optional volume")
                secret = Vault("Claim credentials\nKubernetes Secret")
            with Cluster("Shared services - separate service namespaces locally"):
                auth = Vault("Authentik")
                llm = Server("LiteLLM")
                db = PostgreSQL("Shared PostgreSQL\nAuthentik / LiteLLM databases")
                s3 = Server("Silo / S3 storage")
        browser >> ingress
        ingress >> Edge(label="Portal") >> web
        ingress >> Edge(label="API") >> api
        ingress >> Edge(label="App host") >> svc >> workload
        web >> Edge(label="API requests") >> api
        web >> Edge(label="OIDC") >> auth
        api >> Edge(label="JWKS / groups") >> auth
        api >> Edge(label="Catalog") >> catalog
        api >> control("Create / read / delete") >> kube
        kube >> control("Watch Applications") >> kro
        kro >> control("Reconcile resources") >> workload
        kube >> control("Watch claims") >> operator
        operator >> control("Provision key") >> llm
        operator >> control("Write") >> secret
        secret >> control("secretKeyRef") >> workload
        workload >> disk
        workload >> Edge(label="Model requests") >> llm
        api >> Edge(label="Object metadata / signing") >> s3
        auth >> db
        llm >> db


def deployment():
    with diagram("03 | SKIP - application deployment flow", "03-deployment"):
        form = Svelte("1. Submit form\nPOST /api/infrastructure")
        template = Git("AppTemplate file\nParameters + components\n+ capability bindings")
        with Cluster("skip-api - synchronous request"):
            validate = FastAPI("2. Validate\nUser / namespace / limits\nTemplate parameters")
            plan = Blank("3. Render plan\nOne Application per component\nClaims + secretKeyRefs")
            dryrun = APIServer("4. Dry-run all Applications\nThen create Applications\nThen create claims")
        with Cluster("Kubernetes - asynchronous reconciliation"):
            application = CRD("Application instances\nkro.run/v1alpha1")
            claim = CRD("CapabilityClaim(s)\nplatform.skip.io/v1alpha1")
            kro = Deployment("5a. KRO\nApplication RGD")
            operator = Deployment("5b. Capability operator")
            resources = Deployment("Deployment + ServiceAccount\nOptional Service / Ingress / PVC")
            secret = Vault("Credentials Secret")
            pod = Pod("6. App starts once\nresources + credentials ready")
        form >> validate
        template >> validate >> plan >> dryrun
        dryrun >> application >> kro >> resources >> pod
        dryrun >> claim >> operator >> secret
        secret >> control("Environment via secretKeyRef") >> pod


def capabilities():
    with diagram("04 | SKIP - LLM capability lifecycle", "04-capabilities"):
        claim = CRD("CapabilityClaim\n<app>-llm\nRequested models")
        with Cluster("capability-operator"):
            dispatch = Deployment("Watch create / update / resume\nDispatch by spec.type")
            plugin = Server("llm-access plugin\nSDK: initialize / provision / cleanup")
        gateway = Server("LiteLLM management API\nCreate / revoke virtual key")
        secret = Vault("<claim>-credentials\nendpoint + api-key")
        app = Pod("App component\nTemplate-defined env names")
        inference = Server("LiteLLM inference API\nConfigured model providers")
        deletion = APIServer("Delete final Application owner\nGC deletes claim and Secret")
        claim >> control("1. Reconcile") >> dispatch >> plugin
        plugin >> control("2. Provision virtual key") >> gateway
        plugin >> control("3. Write Secret; update claim Ready + binding") >> secret
        secret >> control("4. secretKeyRef") >> app
        app >> Edge(label="5. Model requests with virtual key") >> inference
        deletion >> control("6. Claim delete handler / finalizer") >> plugin
        plugin >> control("7. cleanup: revoke key; transient errors retry") >> gateway


def storage():
    with diagram("05 | SKIP - file access and sharing", "05-storage"):
        browser = User("Browser\nFile manager")
        with Cluster("skip-api - storage service"):
            auth = FastAPI("1. Authenticate user\nUsername + groups")
            access = Blank("2. Authorize path\nOwn home prefix OR\nmatching user / group share")
            signing = Server("3. Generate short-lived\npresigned GET / PUT URL")
        with Cluster("S3-compatible storage - Silo / MinIO"):
            homes = Server("File objects\nhome/<username>/...")
            shares = Server("Share metadata\n_shares/<id>.json")
        browser >> Edge(label="Request upload / download URL") >> auth >> access >> signing
        shares >> Edge(label="Read share rules") >> access
        signing >> Edge(label="4. Return signed URL", constraint="false") >> browser
        browser >> Edge(label="5. Direct PUT / GET file bytes", color="#21836b") >> homes
        access >> Edge(label="List objects / manage share metadata") >> shares


if __name__ == "__main__":
    for render in (context, runtime, deployment, capabilities, storage):
        render()
        print(f"Rendered {render.__name__}")
