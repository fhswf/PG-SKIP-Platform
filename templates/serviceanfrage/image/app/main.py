from __future__ import annotations

from contextlib import asynccontextmanager
from decimal import Decimal
from email.message import EmailMessage
from pathlib import Path
import hashlib
import json
import mimetypes
import math
import re
import secrets
import smtplib
import sqlite3

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import Settings, load_settings
from .db import Database, MASTER_FIELDS, now
from .extraction import ALLOWED_EXTENSIONS, extract_text
from .intelligence import CATEGORIES, PRIORITIES, FORWARDING_OPTIONS, analyze, parse_inventory, detect_spare_part_ref, lookup_inventory
from .erp_export import CSV_ACTIONS, CSV_HANDOFFS, build_csv_export


BASE_DIR = Path(__file__).parent
STATUS_OPTIONS = {"Erfasst": "Erfasst", "Antwortentwurf": "In Bearbeitung", "Rückfrage offen": "Rückfrage offen",
                  "Aktion erstellt": "Weitergabe vorbereitet", "Gelöst": "Gelöst"}
STATUS_ALIASES = {"Analysiert": "Antwortentwurf", "Freigegeben": "Antwortentwurf", "Wird gelöst": "Antwortentwurf"}
STATUS_LABELS = {**STATUS_OPTIONS, **{key: STATUS_OPTIONS[value] for key, value in STATUS_ALIASES.items()}}
FORWARDING_TYPES = {
    "Ersatzteil": ("Materialbestellung",),
    "Störung": ("Support-Ticket",),
    "Wartung": ("Wartungsauftrag",),
    "Anfrage": ("Vertriebsanfrage",),
}
ACTION_TYPES = ("E-Mail-Antwort", *FORWARDING_OPTIONS)
PROCESSING_METHODS = {"delegate", "inquire", "complete"}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    database = Database(settings.database_path)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        (settings.data_dir / "knowledge").mkdir(parents=True, exist_ok=True)
        (settings.data_dir / "inventory").mkdir(parents=True, exist_ok=True)
        database.initialize()
        yield

    app = FastAPI(title="SKIP Serviceanfrage", lifespan=lifespan)
    app.state.database = database
    app.state.settings = settings
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=BASE_DIR / "templates")
    templates.env.globals["static_version"] = lambda name: (BASE_DIR / "static" / name).stat().st_mtime_ns

    def current_user(x_forwarded_user: str | None, x_user: str | None) -> str:
        return (x_forwarded_user or x_user or settings.default_user).strip().lower()

    def get_service_request(connection: sqlite3.Connection, request_id: int, owner: str) -> sqlite3.Row:
        row = connection.execute("SELECT * FROM service_requests WHERE id=? AND owner=?", (request_id, owner)).fetchone()
        if not row:
            raise HTTPException(404, "Serviceanfrage nicht gefunden")
        return row

    def action_payload(connection: sqlite3.Connection, item, action_type: str, internal_note: str = "") -> dict:
        internal_text = internal_note.strip() or item["internal_note"] or f"Kundenangaben (ungeprüft)\n{item['request_text']}\n\nNächster Schritt\nAnliegen fachlich prüfen und weitere Bearbeitung abstimmen."
        payload = {
            "customer": item["customer_name"], "recipient": item["customer_email"],
            "subject": f"AW: {item['subject']}" if action_type == "E-Mail-Antwort" else f"Servicefall #{item['id']}: {item['subject']}",
            "body": item["response_text"] if action_type == "E-Mail-Antwort" else internal_text,
            "customer_response": item["response_text"], "customer_response_subject": f"AW: {item['subject']}",
            "category": item["category"], "priority": item["priority"],
            "spare_part_ref": item["spare_part_ref"] or "", "inventory_status": item["inventory_status"] or "", "internal_note": internal_text,
            "request_subject": item["subject"], "request_text": item["request_text"], "request_created_at": item["created_at"],
            "inventory_detail": item["inventory_detail"] or "",
        }
        if action_type == "Materialbestellung":
            inventory = [dict(row) for row in connection.execute("SELECT * FROM inventory_items WHERE owner=?", (item["owner"],)).fetchall()]
            reference = detect_spare_part_ref(f"{item['subject']}\n{item['request_text']}", inventory)
            availability, detail = lookup_inventory(reference, inventory) if reference else ("unbekannt", "Keine eindeutige Ersatzteilreferenz erkannt")
            payload.update(spare_part_ref=reference, inventory_status=availability, inventory_detail=detail)
        if action_type in CSV_HANDOFFS:
            inventory = [dict(row) for row in connection.execute("SELECT * FROM inventory_items WHERE owner=? ORDER BY id", (item["owner"],))]
            # Keep explicitly saved legacy document data usable in current CSVs.
            try:
                saved_orders = json.loads(item["erp_orders"])
            except (ValueError, TypeError):
                saved_orders = {}
            order = saved_orders.get(action_type, {}) if isinstance(saved_orders, dict) else {}
            if isinstance(order, dict) and order.get("lines"):
                partner = "vendor_code" if action_type == "Materialbestellung" else "customer_code"
                payload["purchase_order" if action_type == "Materialbestellung" else "sales_order"] = {
                    **order, partner: order.get(partner) or order.get("partner_code", ""),
                }
            payload["material_items"] = json.loads(item["material_items"])
            requested_skus = {str(line.get("sku", "")).upper() for line in payload["material_items"]}
            requested_skus.add((payload["spare_part_ref"] or "").upper())
            payload["inventory_items"] = [
                {key: row[key] for key in ("sku", "description", *MASTER_FIELDS)}
                for row in inventory if row["sku"].upper() in requested_skus
            ]
        return payload

    def selected_handoff(item, action_type: str) -> bool:
        return (item["selected_action"] == action_type
                and (item["processing_method"] == "delegate" or (not item["processing_method"] and item["status"] == "Aktion erstellt"))
                and item["status"] in {"Antwortentwurf", "Freigegeben", "Aktion erstellt", "Rückfrage offen"})

    def matching_csv_action(connection: sqlite3.Connection, request_id: int, action_type: str, payload: dict):
        action = connection.execute("SELECT * FROM service_actions WHERE service_request_id=? AND action_type=? ORDER BY id DESC LIMIT 1", (request_id, action_type)).fetchone()
        saved = json.loads(action["payload"]) if action else {}
        saved.pop("erp_export", None)
        return action if action and action["status"] != "Ersetzt" and saved == payload else None

    def replace_pending_questions(connection, request_id):
        for action in connection.execute("SELECT id, payload FROM service_actions WHERE service_request_id=? AND status='Versandbereit'", (request_id,)).fetchall():
            if json.loads(action["payload"]).get("inquiry"):
                connection.execute("UPDATE service_actions SET status='Ersetzt' WHERE id=?", (action["id"],))

    def store_action(connection: sqlite3.Connection, item, owner: str, action_type: str, payload: dict) -> int:
        created_at = now()
        action_id = connection.execute(
            "INSERT INTO service_actions(service_request_id, action_type, status, payload, created_at) VALUES (?, ?, 'Entwurf', ?, ?)",
            (item["id"], action_type, json.dumps(payload, ensure_ascii=False), created_at),
        ).lastrowid
        connection.execute("UPDATE service_requests SET internal_note=?, selected_action=?, status='Aktion erstellt', updated_at=? WHERE id=?",
                           (payload["internal_note"], action_type if action_type in FORWARDING_OPTIONS else item["selected_action"], created_at, item["id"]))
        database.audit(connection, item["id"], owner, f"{action_type} erstellt", f"Aktion {action_id}")
        return action_id

    def recommended_processing(item):
        method = "inquire" if item["inquiry_needed"] == 1 else "complete" if item["direct_solution"] else "delegate"
        action_type = item["recommended_action"]
        if action_type not in FORWARDING_OPTIONS:
            action_type = FORWARDING_TYPES.get(item["category"], ("Support-Ticket",))[0]
        return method, action_type

    def prepare_processing(connection, item, owner, method, action_type, category, priority, *, automatic=False):
        chosen = {**dict(item), "category": category, "priority": priority, "processing_method": method, "selected_action": action_type}
        if method == "delegate" and action_type in CSV_HANDOFFS:
            payload = action_payload(connection, chosen, action_type)
            previous = matching_csv_action(connection, item["id"], action_type, payload)
            if previous and item["status"] == "Aktion erstellt" and all(item[key] == chosen[key] for key in ("category", "priority", "processing_method", "selected_action")):
                return
            connection.execute("UPDATE service_requests SET category=?, priority=?, processing_method=?, selected_action=?, status='Aktion erstellt', updated_at=? WHERE id=?",
                               (category, priority, method, action_type, now(), item["id"]))
            if not previous:
                store_action(connection, chosen, owner, action_type, payload)
            replace_pending_questions(connection, item["id"])
        else:
            connection.execute("UPDATE service_requests SET category=?, priority=?, processing_method=?, selected_action=?, updated_at=? WHERE id=?",
                               (category, priority, method, action_type, now(), item["id"]))
        database.audit(connection, item["id"], owner, "Weiterverarbeitung automatisch vorbereitet" if automatic else "Weiterverarbeitung gewählt", method)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    def ready() -> dict:
        with database.connect() as connection:
            connection.execute("SELECT 1")
        return {"status": "ready"}

    @app.get("/")
    def landing():
        return RedirectResponse("/anfrage", status_code=303)

    @app.get("/anfrage", response_class=HTMLResponse)
    def public_request(request: Request):
        return templates.TemplateResponse(request, "public_request.html", {"values": {}})

    @app.post("/anfrage", response_class=HTMLResponse)
    def submit_public_request(request: Request, customer_name: str = Form(max_length=200),
                              customer_email: str = Form(max_length=254), subject: str = Form(max_length=300),
                              request_text: str = Form(max_length=20000)):
        values = {"customer_name": customer_name.strip(), "customer_email": customer_email.strip(),
                  "subject": subject.strip(), "request_text": request_text.strip()}
        if (not values["customer_name"] or not values["subject"] or len(values["request_text"]) < 5
                or "@" not in values["customer_email"] or any(char.isspace() for char in values["customer_email"])):
            return templates.TemplateResponse(request, "public_request.html", {
                "values": values, "error": "Bitte füllen Sie alle Felder aus und geben Sie eine gültige E-Mail-Adresse an.",
            }, status_code=422)
        stamp = now()
        with database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO service_requests(owner, customer_name, customer_email, subject, request_text, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (settings.default_user.strip().lower(), values["customer_name"], values["customer_email"], values["subject"], values["request_text"], stamp, stamp),
            )
            database.audit(connection, cursor.lastrowid, "Öffentlicher Eingang", "Serviceanfrage eingegangen")
        return RedirectResponse("/anfrage/gesendet", status_code=303)

    @app.get("/anfrage/gesendet", response_class=HTMLResponse)
    def public_received(request: Request):
        return templates.TemplateResponse(request, "public_received.html", {})

    @app.get("/intern", response_class=HTMLResponse)
    def index(request: Request, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
              q: str = "", status: str = "", category: str = "", priority: str = "", sort: str = "updated"):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            requests = connection.execute("SELECT * FROM service_requests WHERE owner=? ORDER BY updated_at DESC", (owner,)).fetchall()
            knowledge_count = connection.execute("SELECT COUNT(*) FROM knowledge_documents WHERE owner=?", (owner,)).fetchone()[0]
            inventory_count = connection.execute("SELECT COUNT(*) FROM inventory_items WHERE owner=?", (owner,)).fetchone()[0]
            actions = connection.execute(
                "SELECT a.* FROM service_actions a JOIN service_requests r ON r.id=a.service_request_id "
                "WHERE r.owner=? ORDER BY a.created_at DESC, a.id DESC", (owner,),
            ).fetchall()
        request_actions = {}
        for action in actions:
            if action["status"] != "Ersetzt" and not any(json.loads(action["payload"]).get(kind) for kind in ("resolution", "inquiry")):
                request_actions.setdefault(action["service_request_id"], []).append(action)
        total_count = len(requests)
        statuses = STATUS_OPTIONS
        sort_options = {
            "updated": "Zuletzt geändert", "newest": "Neueste zuerst", "oldest": "Älteste zuerst",
            "priority": "Priorität: hoch zuerst", "customer": "Kunde: A–Z", "subject": "Betreff: A–Z",
        }
        status = STATUS_ALIASES.get(status, status)
        status = status if status in (*statuses, "open") else ""
        category = category if category in (*CATEGORIES, "unassigned") else ""
        priority = priority if priority in (*PRIORITIES, "unassigned") else ""
        sort = sort if sort in sort_options else "updated"
        q = q.strip()
        requests = [item for item in requests if
                    (not status or (item["status"] != "Gelöst" if status == "open" else STATUS_ALIASES.get(item["status"], item["status"]) == status))
                    and (not category or (not item["category"] if category == "unassigned" else item["category"] == category))
                    and (not priority or (not item["priority"] if priority == "unassigned" else item["priority"] == priority))
                    and (not q or any(q.casefold() in (item[field] or "").casefold()
                                      for field in ("subject", "customer_name", "customer_email", "request_text")))]
        # Stable tie-breaking keeps equally dated or classified requests in a predictable order.
        requests.sort(key=lambda item: (item["updated_at"], item["id"]), reverse=True)
        if sort in ("newest", "oldest"):
            requests.sort(key=lambda item: (item["created_at"], item["id"]), reverse=sort == "newest")
        elif sort == "priority":
            ranks = {value: rank for rank, value in enumerate(PRIORITIES)}
            requests.sort(key=lambda item: ranks.get(item["priority"], len(ranks)))
        elif sort in ("customer", "subject"):
            field = "customer_name" if sort == "customer" else "subject"
            requests.sort(key=lambda item: item[field].casefold())
        return templates.TemplateResponse(request, "index.html", {
            "owner": owner, "requests": requests, "knowledge_count": knowledge_count, "inventory_count": inventory_count,
            "total_count": total_count, "statuses": statuses, "categories": CATEGORIES, "priorities": PRIORITIES,
            "request_actions": request_actions,
            "status_labels": STATUS_LABELS,
            "sort_options": sort_options, "filters": {"q": q, "status": status, "category": category, "priority": priority, "sort": sort},
        })

    @app.post("/requests")
    def create_request(
        customer_name: str = Form(min_length=1), customer_email: str = Form(min_length=3), subject: str = Form(min_length=1), request_text: str = Form(min_length=5),
        intent: str = Form("save"),
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = current_user(x_forwarded_user, x_user)
        if "@" not in customer_email:
            raise HTTPException(422, "Ungültige Kunden-E-Mail-Adresse")
        stamp = now()
        with database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO service_requests(owner, customer_name, customer_email, subject, request_text, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (owner, customer_name.strip(), customer_email.strip(), subject.strip(), request_text.strip(), stamp, stamp),
            )
            request_id = cursor.lastrowid
            database.audit(connection, request_id, owner, "Serviceanfrage erfasst")
        if intent == "analyze":
            return analyze_request(request_id, x_forwarded_user, x_user, replace=False)
        return RedirectResponse(f"/requests/{request_id}", status_code=303)

    def render_request_detail(request: Request, request_id: int, owner: str, *, customer_reply_error: str = "",
                              customer_reply_value: str = "", status_code: int = 200):
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            actions = connection.execute("SELECT * FROM service_actions WHERE service_request_id=? ORDER BY id DESC", (request_id,)).fetchall()
            audits = connection.execute("SELECT * FROM audit_events WHERE service_request_id=? ORDER BY id DESC", (request_id,)).fetchall()
        action_views = [{**dict(action), "data": json.loads(action["payload"])} for action in actions]
        recommended_method, recommended_action = recommended_processing(item)
        selected_forwarding_type = item["selected_action"] or recommended_action
        inquiry_action = next((action for action in action_views if action["data"].get("inquiry") and action["status"] != "Ersetzt"), None)
        processing_method = item["processing_method"] or ("inquire" if item["status"] == "Rückfrage offen" else recommended_method)
        inquiry_text = item["inquiry_text"] or (inquiry_action["data"].get("body", "") if inquiry_action and item["status"] == "Rückfrage offen" else "")
        if not inquiry_text and (item["inquiry_needed"] == 1 or item["status"] == "Rückfrage offen"):
            inquiry_text = item["response_text"] or ""
        csv_handoff = item["selected_action"] in CSV_HANDOFFS and selected_handoff(item, item["selected_action"])
        return templates.TemplateResponse(request, "detail.html", {
            "item": item, "actions": action_views, "audits": audits, "status_labels": STATUS_LABELS,
            "inquiry_action": inquiry_action, "inquiry_text": inquiry_text,
            "categories": CATEGORIES, "priorities": PRIORITIES, "forwarding_options": FORWARDING_OPTIONS,
            "selected_forwarding_type": selected_forwarding_type, "recommended_method": recommended_method,
            "processing_method": processing_method, "csv_actions": CSV_ACTIONS, "csv_handoff": csv_handoff,
            "csv_url": f"/requests/{request_id}/{CSV_HANDOFFS[item['selected_action']]}-csv-download" if csv_handoff else "",
            "smtp_configured": bool(settings.smtp_host),
            "analysis_uses_llm": settings.litellm_enabled and bool(settings.litellm_api_key),
            "customer_reply_error": customer_reply_error, "customer_reply_value": customer_reply_value,
        }, status_code=status_code)

    @app.get("/requests/{request_id}", response_class=HTMLResponse)
    def detail(request: Request, request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        return render_request_detail(request, request_id, current_user(x_forwarded_user, x_user))

    @app.post("/requests/{request_id}/analyze")
    def analyze_request(request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None), replace: bool = Form(False)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            csv_prepared = item["status"] == "Aktion erstellt" and item["processing_method"] == "delegate" and item["selected_action"] in CSV_HANDOFFS
            if item["status"] != "Erfasst" and not (replace and (item["status"] in {"Antwortentwurf", "Rückfrage offen"} or csv_prepared)):
                raise HTTPException(409, "Diese Anfrage wurde bereits analysiert. Bearbeiten Sie den vorhandenen Antwortentwurf.")
            if connection.execute("SELECT 1 FROM service_actions WHERE service_request_id=? AND status='Wird versendet'", (request_id,)).fetchone():
                raise HTTPException(409, "Eine E-Mail wird gerade versendet. Bitte anschließend erneut versuchen.")
            snapshot = dict(item)
            documents = [dict(row) for row in connection.execute("SELECT * FROM knowledge_documents WHERE owner=? ORDER BY id", (owner,)).fetchall()]
            inventory = [dict(row) for row in connection.execute("SELECT * FROM inventory_items WHERE owner=? ORDER BY id", (owner,)).fetchall()]
        result, context, inventory_status, inventory_detail = analyze(settings, item["customer_name"], item["subject"], item["request_text"], documents, inventory)
        stamp = now()
        with database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = get_service_request(connection, request_id, owner)
            current_documents = [dict(row) for row in connection.execute("SELECT * FROM knowledge_documents WHERE owner=? ORDER BY id", (owner,))]
            current_inventory = [dict(row) for row in connection.execute("SELECT * FROM inventory_items WHERE owner=? ORDER BY id", (owner,))]
            if dict(current) != snapshot or current_documents != documents or current_inventory != inventory:
                raise HTTPException(409, "Anfrage oder Grundlagen wurden während der Analyse geändert. Der vorhandene Stand bleibt erhalten; bitte erneut analysieren.")
            if connection.execute("SELECT 1 FROM service_actions WHERE service_request_id=? AND status='Wird versendet'", (request_id,)).fetchone():
                raise HTTPException(409, "Eine E-Mail wird gerade versendet. Bitte anschließend erneut versuchen.")
            connection.execute("DELETE FROM rag_matches WHERE service_request_id=?", (request_id,))
            for match in context:
                connection.execute(
                    "INSERT INTO rag_matches(service_request_id, knowledge_document_id, score, excerpt) VALUES (?, ?, ?, ?)",
                    (request_id, match["document_id"], match["score"], match["excerpt"]),
                )
            connection.execute(
                "UPDATE service_requests SET category=?, priority=?, spare_part_ref=?, inventory_status=?, inventory_detail=?, response_text=?, analysis_mode=?, analysis_warning=?, analysis_summary=?, internal_note=?, recommended_action=?, selected_action='', processing_method='', inquiry_text=?, material_items=?, erp_orders='{}', inquiry_needed=?, inquiry_reason=?, direct_solution=?, status='Antwortentwurf', updated_at=? WHERE id=?",
                (result.category, result.priority, result.spare_part_ref, inventory_status, inventory_detail, result.response_text, result.mode, result.warning, result.summary, result.internal_note, result.recommended_action, result.inquiry_text, json.dumps(result.material_items, ensure_ascii=False), None if result.inquiry_needed is None else int(result.inquiry_needed), result.inquiry_reason, int(result.direct_solution), stamp, request_id),
            )
            database.audit(connection, request_id, owner, "Anfrage analysiert", f"{result.category} · {result.priority} · {result.mode}")
            replace_pending_questions(connection, request_id)
            analyzed = get_service_request(connection, request_id, owner)
            method, action_type = recommended_processing(analyzed)
            connection.execute("UPDATE service_actions SET status='Ersetzt' WHERE service_request_id=? AND status='Entwurf' AND action_type IN ('Materialbestellung','Vertriebsanfrage') AND (?<>'delegate' OR action_type<>?)",
                               (request_id, method, action_type))
            prepare_processing(connection, analyzed, owner, method, action_type, result.category, result.priority, automatic=True)
        return RedirectResponse(f"/requests/{request_id}#resolution", status_code=303)

    @app.post("/requests/{request_id}/processing")
    def choose_processing(request_id: int, processing_method: str = Form(...),
                          category: str = Form(...), priority: str = Form(...), action_type: str = Form(...),
                          x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        if processing_method not in PROCESSING_METHODS or category not in CATEGORIES or priority not in PRIORITIES or action_type not in FORWARDING_OPTIONS:
            raise HTTPException(422, "Bitte eine gültige Weiterverarbeitung auswählen")
        with database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            item = get_service_request(connection, request_id, owner)
            if item["status"] not in {"Antwortentwurf", "Freigegeben", "Aktion erstellt", "Rückfrage offen"}:
                raise HTTPException(409, "Bitte die Anfrage zuerst analysieren; abgeschlossene Anfragen können nicht geändert werden")
            if connection.execute("SELECT 1 FROM service_actions WHERE service_request_id=? AND status='Wird versendet'", (request_id,)).fetchone():
                raise HTTPException(409, "Eine E-Mail wird gerade versendet. Bitte anschließend erneut versuchen.")
            prepare_processing(connection, item, owner, processing_method, action_type, category, priority)
        return RedirectResponse(f"/requests/{request_id}#resolution", status_code=303)

    @app.post("/requests/{request_id}/review")
    def save_review(
        request_id: int, category: str = Form(...), priority: str = Form(...), response_text: str | None = Form(None, max_length=12000), intent: str = Form("save"),
        action_type: str | None = Form(None), internal_note: str | None = Form(None, max_length=12000),
        processing_method: str | None = Form(None),
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = current_user(x_forwarded_user, x_user)
        if category not in CATEGORIES or priority not in PRIORITIES:
            raise HTTPException(422, "Ungültige Kategorie oder Priorität")
        if intent not in {"save", "resolve", "follow_up", "complete", "delegate", "inquire"}:
            raise HTTPException(422, "Ungültige Aktion für den Antwortentwurf")
        if action_type is not None and action_type not in FORWARDING_OPTIONS:
            raise HTTPException(422, "Ungültige interne Weitergabeart")
        if processing_method is not None and processing_method not in PROCESSING_METHODS:
            raise HTTPException(422, "Ungültige Weiterverarbeitung")
        normalized_response = response_text.strip() if response_text is not None else None
        needs_customer_text = intent in {"resolve", "complete", "inquire", "follow_up"} or (intent == "save" and processing_method != "delegate")
        if (needs_customer_text and normalized_response is None) or (normalized_response is not None and len(normalized_response) < 5):
            raise HTTPException(422, "Der Antworttext muss mindestens fünf Zeichen enthalten")
        status = "Antwortentwurf" if intent == "save" else "Freigegeben"
        target = {"save": "review", "resolve": "resolution", "follow_up": "actions", "complete": "resolution", "delegate": "actions", "inquire": "resolution"}[intent]
        with database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            item = get_service_request(connection, request_id, owner)
            if item["status"] not in {"Antwortentwurf", "Freigegeben", "Aktion erstellt", "Rückfrage offen"}:
                raise HTTPException(409, "Der Antwortentwurf kann in diesem Status nicht bearbeitet werden")
            if intent != "save" and connection.execute("SELECT 1 FROM service_actions WHERE service_request_id=? AND status='Wird versendet'", (request_id,)).fetchone():
                raise HTTPException(409, "Eine E-Mail wird gerade versendet. Bitte anschließend erneut versuchen.")
            if processing_method is not None:
                if (item["processing_method"] != processing_method or item["selected_action"] != action_type
                        or item["category"] != category or item["priority"] != priority):
                    raise HTTPException(409, "Die Weiterverarbeitung wurde geändert. Bitte die aktuelle Auswahl erneut öffnen.")
                if intent not in {"save", processing_method}:
                    raise HTTPException(422, "Die Aktion passt nicht zur gewählten Weiterverarbeitung")
            internal_text = item["internal_note"] if internal_note is None else internal_note.strip()
            selected_action = action_type or item["selected_action"]
            forwarding_action = selected_action or item["recommended_action"] or next(iter(FORWARDING_TYPES.get(category, ())), FORWARDING_OPTIONS[0])
            if intent == "delegate" and len(internal_text) < 5:
                raise HTTPException(422, "Bitte einen aussagekräftigen Text für die interne Weitergabe angeben")
            direct_solution = item["direct_solution"] if intent == "save" else int(intent in {"resolve", "complete"})
            saved_status = item["status"] if intent == "save" else status
            if intent == "inquire":
                saved_status = "Rückfrage offen"
                inquiry_payload = {"customer": item["customer_name"], "recipient": item["customer_email"],
                                   "subject": f"Rückfrage: {item['subject']}", "body": normalized_response,
                                   "category": category, "priority": priority, "inquiry": True,
                                   "spare_part_ref": item["spare_part_ref"] or "", "inventory_status": item["inventory_status"] or "", "internal_note": ""}
                previous = connection.execute("SELECT * FROM service_actions WHERE service_request_id=? AND action_type='E-Mail-Antwort' AND status='Versandbereit' ORDER BY id DESC", (request_id,)).fetchall()
                same_draft = next((action for action in previous if json.loads(action["payload"]) == inquiry_payload), None)
                if not same_draft:
                    for action in previous:
                        if json.loads(action["payload"]).get("inquiry"):
                            connection.execute("UPDATE service_actions SET status='Ersetzt' WHERE id=?", (action["id"],))
                    inquiry_id = connection.execute("INSERT INTO service_actions(service_request_id, action_type, status, payload, created_at) VALUES (?, 'E-Mail-Antwort', 'Versandbereit', ?, ?)",
                                                    (request_id, json.dumps(inquiry_payload, ensure_ascii=False), now())).lastrowid
                    database.audit(connection, request_id, owner, "Kundenrückfrage vorbereitet", f"E-Mail-Entwurf {inquiry_id}; Anfrage bleibt offen")
            editing_inquiry = processing_method == "inquire" or intent == "inquire" or (processing_method is None and intent == "save" and item["status"] == "Rückfrage offen")
            # Legacy clients used one field for both texts. The new workflow keeps
            # the closing answer intact when a question or internal handoff is edited.
            saved_response = item["response_text"] if processing_method in {"inquire", "delegate"} or normalized_response is None else normalized_response
            saved_inquiry = normalized_response if editing_inquiry else item["inquiry_text"]
            connection.execute("UPDATE service_requests SET category=?, priority=?, response_text=?, inquiry_text=?, internal_note=?, selected_action=?, processing_method=?, direct_solution=?, status=?, updated_at=? WHERE id=?", (category, priority, saved_response, saved_inquiry, internal_text, selected_action, processing_method or item["processing_method"], direct_solution, saved_status, now(), request_id))
            if intent == "save" and item["status"] == "Rückfrage offen" and processing_method != "delegate" and processing_method != "complete":
                pending = connection.execute("SELECT id, payload FROM service_actions WHERE service_request_id=? AND status='Versandbereit'", (request_id,)).fetchall()
                for action in pending:
                    payload = json.loads(action["payload"])
                    if payload.get("inquiry"):
                        payload.update(body=normalized_response, category=category, priority=priority)
                        connection.execute("UPDATE service_actions SET payload=? WHERE id=?", (json.dumps(payload, ensure_ascii=False), action["id"]))
            if intent in {"delegate", "complete"}:
                for action in connection.execute("SELECT id, payload FROM service_actions WHERE service_request_id=? AND status='Versandbereit'", (request_id,)).fetchall():
                    if json.loads(action["payload"]).get("inquiry"):
                        connection.execute("UPDATE service_actions SET status='Ersetzt' WHERE id=?", (action["id"],))
            database.audit(connection, request_id, owner, "Antwortentwurf bearbeitet")
            if intent not in {"save", "inquire"}:
                next_step = "Anfrage lösen" if intent in {"resolve", "complete"} else "Folgeaktion erstellen"
                database.audit(connection, request_id, owner, "Antwort freigegeben", f"Nächster Schritt: {next_step}")
        if intent == "complete":
            return resolve_request(request_id, normalized_response, x_forwarded_user, x_user)
        if intent == "delegate":
            return create_action(request_id, forwarding_action, internal_text, x_forwarded_user, x_user)
        return RedirectResponse(f"/requests/{request_id}#{'resolution' if processing_method else target}", status_code=303)

    @app.post("/requests/{request_id}/customer-reply")
    def add_customer_reply(request: Request, request_id: int, customer_reply: str = Form(""),
                           intent: str = Form("save"),
                           x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        if intent not in {"save", "analyze"}:
            raise HTTPException(422, "Ungültige Aktion für die Kundenantwort")
        reply = customer_reply.strip()
        if not reply or len(customer_reply) > 20000:
            message = "Bitte die Antwort des Kunden eintragen." if not reply else "Die Kundenantwort darf höchstens 20.000 Zeichen enthalten."
            return render_request_detail(request, request_id, owner, customer_reply_error=message,
                                         customer_reply_value=customer_reply, status_code=422)
        stamp = now()
        try:
            with database.connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                item = get_service_request(connection, request_id, owner)
                if item["status"] != "Rückfrage offen":
                    raise HTTPException(409, "Kundenangaben können hier nur zu einer offenen Rückfrage ergänzt werden")
                if connection.execute("SELECT 1 FROM service_actions WHERE service_request_id=? AND status='Wird versendet'", (request_id,)).fetchone():
                    raise HTTPException(409, "Eine E-Mail wird gerade versendet. Bitte anschließend erneut versuchen.")
                last_inquiry = next((action for action in connection.execute("SELECT payload, created_at, status FROM service_actions WHERE service_request_id=? AND action_type='E-Mail-Antwort' ORDER BY id DESC", (request_id,)).fetchall()
                                     if action["status"] != "Ersetzt" and json.loads(action["payload"]).get("inquiry")), None)
                previous_question = json.loads(last_inquiry["payload"]).get("body", "") if last_inquiry else ""
                for action in connection.execute("SELECT * FROM service_actions WHERE service_request_id=? AND status='Versandbereit'", (request_id,)).fetchall():
                    if json.loads(action["payload"]).get("inquiry"):
                        connection.execute("UPDATE service_actions SET status='Ersetzt' WHERE id=?", (action["id"],))
                question_context = f"\n\nKundenrückfrage vom {last_inquiry['created_at']}:\n{previous_question}" if previous_question else ""
                text = f"{item['request_text']}{question_context}\n\nErgänzende Kundenangaben vom {stamp}:\n{reply}"
                connection.execute("UPDATE service_requests SET request_text=?, category=NULL, priority=NULL, spare_part_ref=NULL, inventory_status=NULL, inventory_detail=NULL, response_text=NULL, analysis_mode=NULL, analysis_warning=NULL, analysis_summary='', internal_note='', recommended_action='', selected_action='', processing_method='', inquiry_text='', material_items='[]', erp_orders='{}', inquiry_needed=NULL, inquiry_reason='', direct_solution=0, status='Erfasst', updated_at=? WHERE id=?", (text, stamp, request_id))
                connection.execute("DELETE FROM rag_matches WHERE service_request_id=?", (request_id,))
                database.audit(connection, request_id, owner, "Kundenangaben ergänzt", "Erneute Analyse erforderlich")
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            return render_request_detail(request, request_id, owner, customer_reply_error=exc.detail,
                                         customer_reply_value=customer_reply, status_code=409)
        if intent == "analyze":
            return analyze_request(request_id, x_forwarded_user, x_user, replace=False)
        return RedirectResponse(f"/requests/{request_id}#request", status_code=303)

    @app.post("/requests/{request_id}/actions")
    def create_action(request_id: int, action_type: str = Form(...), internal_note: str = Form(""), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        if action_type not in ACTION_TYPES:
            raise HTTPException(422, "Ungültige Folgeaktion")
        with database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            item = get_service_request(connection, request_id, owner)
            if item["status"] not in {"Freigegeben", "Aktion erstellt"}:
                raise HTTPException(409, "Antwort muss vor einer Folgeaktion freigegeben werden")
            if connection.execute("SELECT 1 FROM service_actions WHERE service_request_id=? AND status='Wird versendet'", (request_id,)).fetchone():
                raise HTTPException(409, "Eine E-Mail wird gerade versendet. Bitte anschließend erneut versuchen.")
            store_action(connection, item, owner, action_type, action_payload(connection, item, action_type, internal_note))
        return RedirectResponse(f"/requests/{request_id}#actions", status_code=303)

    @app.post("/requests/{request_id}/resolve")
    def resolve_request(
        request_id: int, response_text: str = Form(min_length=5),
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = current_user(x_forwarded_user, x_user)
        final_text = response_text.strip()
        if len(final_text) < 5:
            raise HTTPException(422, "Der Antworttext muss mindestens fünf Zeichen enthalten")
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            claimed = connection.execute(
                "UPDATE service_requests SET status='Wird gelöst' WHERE id=? AND owner=? AND status IN ('Freigegeben', 'Aktion erstellt')",
                (request_id, owner),
            )
            if not claimed.rowcount:
                raise HTTPException(409, "Die Antwort muss vor dem Lösen freigegeben werden")
            payload = {
                "customer": item["customer_name"], "recipient": item["customer_email"], "subject": f"AW: {item['subject']}",
                "body": final_text, "category": item["category"], "priority": item["priority"],
                "spare_part_ref": item["spare_part_ref"] or "", "inventory_status": item["inventory_status"] or "",
                "internal_note": "Ticketlösung", "resolution": True,
            }
            action_id = connection.execute(
                "INSERT INTO service_actions(service_request_id, action_type, status, payload, created_at) VALUES (?, 'E-Mail-Antwort', 'Versandbereit', ?, ?)",
                (request_id, json.dumps(payload, ensure_ascii=False), now()),
            ).lastrowid
            resolved_at = now()
            connection.execute(
                "UPDATE service_requests SET response_text=?, status='Gelöst', resolved_at=?, resolution_sent_at=NULL, updated_at=? WHERE id=?",
                (final_text, resolved_at, resolved_at, request_id),
            )
            database.audit(connection, request_id, owner, "Ticket fachlich gelöst", f"E-Mail-Entwurf {action_id} versandbereit")
        return RedirectResponse(f"/requests/{request_id}#resolution", status_code=303)

    @app.post("/requests/{request_id}/actions/{action_id}/send")
    def send_resolution(
        request_id: int, action_id: int,
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = current_user(x_forwarded_user, x_user)
        if not settings.smtp_host:
            raise HTTPException(409, "SMTP ist nicht konfiguriert; der Entwurf wurde nicht versendet")
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            action = connection.execute("SELECT * FROM service_actions WHERE id=? AND service_request_id=?", (action_id, request_id)).fetchone()
        if not action or action["action_type"] != "E-Mail-Antwort":
            raise HTTPException(404, "E-Mail-Entwurf nicht gefunden")
        payload = json.loads(action["payload"])
        is_inquiry = bool(payload.get("inquiry"))
        if not is_inquiry and not payload.get("resolution"):
            raise HTTPException(409, "Nur Rückfragen und Ticketlösungen können über diesen Schritt versendet werden")
        expected_status = "Rückfrage offen" if is_inquiry else "Gelöst"
        if item["status"] != expected_status:
            raise HTTPException(409, "Dieser E-Mail-Entwurf passt nicht zum aktuellen Bearbeitungsstand")
        if action["status"] == "Versendet" or (not is_inquiry and item["resolution_sent_at"]):
            raise HTTPException(409, "Dieser E-Mail-Entwurf wurde bereits versendet")
        if action["status"] != "Versandbereit":
            raise HTTPException(409, "Diese Ticketlösung ist nicht versandbereit")
        message = EmailMessage()
        message["From"] = settings.smtp_from
        message["To"] = payload["recipient"]
        message["Subject"] = payload["subject"]
        message.set_content(payload["body"])
        with database.connect() as connection:
            claimed = connection.execute(
                "UPDATE service_actions SET status='Wird versendet' WHERE id=? AND service_request_id=? AND status='Versandbereit' AND EXISTS (SELECT 1 FROM service_requests WHERE id=? AND owner=? AND status=?)",
                (action_id, request_id, request_id, owner, expected_status),
            )
            if not claimed.rowcount:
                raise HTTPException(409, "Diese Ticketlösung ist nicht mehr versandbereit")
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
                smtp.ehlo()
                if settings.smtp_starttls:
                    smtp.starttls()
                    smtp.ehlo()
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, settings.smtp_password)
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            with database.connect() as connection:
                connection.execute(
                    "UPDATE service_actions SET status='Versandbereit' WHERE id=? AND service_request_id=? AND status='Wird versendet'",
                    (action_id, request_id),
                )
            raise HTTPException(502, f"E-Mail-Versand fehlgeschlagen: {exc}") from exc
        sent_at = now()
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            connection.execute("UPDATE service_actions SET status='Versendet' WHERE id=? AND status='Wird versendet'", (action_id,))
            if is_inquiry:
                connection.execute("UPDATE service_requests SET updated_at=? WHERE id=?", (sent_at, request_id))
            else:
                connection.execute("UPDATE service_requests SET resolution_sent_at=?, updated_at=? WHERE id=?", (sent_at, sent_at, request_id))
            database.audit(connection, request_id, owner, "Kundenrückfrage versendet" if is_inquiry else "Ticketlösung versendet", payload["recipient"])
        return RedirectResponse(f"/requests/{request_id}#resolution", status_code=303)

    @app.get("/requests/{request_id}/actions/{action_id}/download")
    def download_action(request_id: int, action_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            action = connection.execute("SELECT * FROM service_actions WHERE id=? AND service_request_id=?", (action_id, request_id)).fetchone()
        if not action:
            raise HTTPException(404, "Folgeaktion nicht gefunden")
        if action["action_type"] in CSV_HANDOFFS:
            return RedirectResponse(f"/requests/{request_id}/actions/{action_id}/csv-download", status_code=303)
        payload = json.loads(action["payload"])
        if action["action_type"] == "E-Mail-Antwort":
            message = EmailMessage()
            message["To"] = payload["recipient"]
            message["Subject"] = payload["subject"]
            message.set_content(payload["body"])
            return Response(message.as_bytes(), media_type="message/rfc822", headers={"Content-Disposition": f'attachment; filename="serviceantwort-{request_id}.eml"'})
        content = "\n".join((f"Typ: {action['action_type']}", f"Status: {action['status']}", f"Kategorie: {payload['category']}", f"Priorität: {payload['priority']}", f"Kunde: {payload['customer']}", f"Betreff: {payload['subject']}", f"Ersatzteil: {payload['spare_part_ref'] or '-'}", f"Bestand: {payload['inventory_status'] or '-'}", "", payload["internal_note"] or payload["body"]))
        return Response(content, media_type="text/plain; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="serviceaktion-{request_id}-{action_id}.txt"'})

    @app.get("/requests/{request_id}/actions/{action_id}/erp-download", include_in_schema=False)
    @app.get("/requests/{request_id}/actions/{action_id}/csv-download")
    def download_csv_action(request_id: int, action_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            action = connection.execute("SELECT * FROM service_actions WHERE id=? AND service_request_id=?", (action_id, request_id)).fetchone()
        if not action or action["action_type"] not in CSV_ACTIONS:
            raise HTTPException(404, "CSV-Export nicht gefunden")
        payload = json.loads(action["payload"])
        return csv_response(dict(action), payload)

    def csv_response(action, payload):
        request_id = action["service_request_id"]
        filename = f"{action['action_type'].lower()}-{request_id}" if action["action_type"] in CSV_HANDOFFS else f"serviceaktion-{request_id}-{action['id']}"
        return Response(build_csv_export(dict(action), payload), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"',
                                 "Cache-Control": "no-store"})

    def current_handoff_csv(request_id: int, action_type: str, owner: str):
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            if not selected_handoff(item, action_type):
                raise HTTPException(409, f"Bitte zuerst die {action_type} als Weiterverarbeitung auswählen")
            action = connection.execute("SELECT * FROM service_actions WHERE service_request_id=? AND action_type=? AND status<>'Ersetzt' ORDER BY id DESC LIMIT 1", (request_id, action_type)).fetchone()
            payload = json.loads(action["payload"]) if action else action_payload(connection, item, action_type)
        metadata = dict(action) if action else {"id": None, "service_request_id": request_id, "action_type": action_type}
        return csv_response(metadata, payload)

    @app.get("/requests/{request_id}/sales-csv-download")
    def download_sales_csv(request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        return current_handoff_csv(request_id, "Vertriebsanfrage", current_user(x_forwarded_user, x_user))

    @app.get("/requests/{request_id}/material-csv-download")
    def download_material_csv(request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        return current_handoff_csv(request_id, "Materialbestellung", current_user(x_forwarded_user, x_user))

    @app.get("/requests/{request_id}/erp-order", include_in_schema=False)
    @app.get("/requests/{request_id}/erp-order/download", include_in_schema=False)
    def redirect_legacy_erp_order(request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            if not any(selected_handoff(item, action_type) for action_type in CSV_HANDOFFS):
                raise HTTPException(409, "Bitte zuerst die gewünschte Weiterverarbeitung auswählen")
            filename = CSV_HANDOFFS[item["selected_action"]]
        return RedirectResponse(f"/requests/{request_id}/{filename}-csv-download", status_code=303)

    @app.get("/requests/{request_id}/actions/{action_id}/sap-download", include_in_schema=False)
    def download_saved_erp_order(request_id: int, action_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            action = connection.execute("SELECT * FROM service_actions WHERE id=? AND service_request_id=?", (action_id, request_id)).fetchone()
        if not action or action["action_type"] not in CSV_HANDOFFS:
            raise HTTPException(404, "SAP-Beleg nicht gefunden")
        return RedirectResponse(f"/requests/{request_id}/actions/{action_id}/csv-download", status_code=303)

    @app.post("/requests/{request_id}/delete")
    def delete_request(request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            connection.execute("DELETE FROM service_requests WHERE id=? AND owner=?", (request_id, owner))
        return RedirectResponse("/intern", status_code=303)

    @app.get("/knowledge", response_class=HTMLResponse)
    def knowledge_page(request: Request, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            documents = connection.execute("SELECT * FROM knowledge_documents WHERE owner=? ORDER BY id DESC", (owner,)).fetchall()
        return templates.TemplateResponse(request, "knowledge.html", {"documents": documents})

    @app.post("/knowledge")
    async def upload_knowledge(file: UploadFile = File(...), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        original_name = Path(file.filename or "dokument").name
        suffix = Path(original_name).suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise HTTPException(415, "Nicht unterstützter Dateityp")
        content = await file.read(settings.max_upload_bytes + 1)
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "Datei ist zu groß")
        stored_name = f"{secrets.token_hex(16)}{suffix}"
        path = settings.data_dir / "knowledge" / stored_name
        path.write_bytes(content)
        try:
            text = extract_text(path)
            status = "extrahiert"
        except Exception as exc:
            text, status = "", f"Fehler: {str(exc)[:180]}"
        with database.connect() as connection:
            connection.execute(
                "INSERT INTO knowledge_documents(owner, original_name, stored_name, media_type, sha256, extracted_text, extraction_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (owner, original_name, stored_name, file.content_type or mimetypes.guess_type(original_name)[0], hashlib.sha256(content).hexdigest(), text, status, now()),
            )
        return RedirectResponse("/knowledge", status_code=303)

    @app.get("/knowledge/{document_id}/download")
    def download_knowledge(document_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            document = connection.execute("SELECT * FROM knowledge_documents WHERE id=? AND owner=?", (document_id, owner)).fetchone()
        if not document:
            raise HTTPException(404, "Wissensdokument nicht gefunden")
        path = settings.data_dir / "knowledge" / document["stored_name"]
        if not path.is_file():
            raise HTTPException(410, "Datei ist nicht mehr vorhanden")
        return FileResponse(path, filename=document["original_name"], media_type=document["media_type"] or "application/octet-stream")

    @app.post("/knowledge/{document_id}/delete")
    def delete_knowledge(document_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            document = connection.execute("SELECT * FROM knowledge_documents WHERE id=? AND owner=?", (document_id, owner)).fetchone()
            if not document:
                raise HTTPException(404, "Wissensdokument nicht gefunden")
            connection.execute("DELETE FROM knowledge_documents WHERE id=?", (document_id,))
        (settings.data_dir / "knowledge" / document["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse("/knowledge", status_code=303)

    @app.get("/inventory", response_class=HTMLResponse)
    def inventory_page(request: Request, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            inventory = connection.execute("SELECT * FROM inventory_items WHERE owner=? ORDER BY sku", (owner,)).fetchall()
        return templates.TemplateResponse(request, "inventory.html", {"inventory": inventory})

    @app.post("/inventory/{item_id}/update")
    async def update_inventory_item(request: Request, item_id: int, sku: str = Form(min_length=1), description: str = Form(min_length=1), stock: float = Form(...), unit: str = Form(min_length=1),
                              x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        sku, description, unit = sku.strip().upper(), description.strip(), unit.strip()
        if not sku or not description or not unit or not math.isfinite(stock) or stock < 0:
            raise HTTPException(422, "Artikelnummer, Bezeichnung, Einheit und einen nichtnegativen Bestand angeben.")
        submitted_form = await request.form()
        extras = {}
        for key in MASTER_FIELDS:
            if key not in submitted_form:
                continue
            value = str(submitted_form.get(key) or "").strip()
            if len(value) > 100 or any(ord(character) < 32 for character in value):
                raise HTTPException(422, "Ungültige SAP-Stammdaten")
            if key in {"purchase_price", "sales_price"} and value:
                if not re.fullmatch(r"\d+(?:[.,]\d+)?", value):
                    raise HTTPException(422, "Preise müssen nichtnegative Dezimalzahlen sein.")
                value = format(Decimal(value.replace(",", ".")), "f")
            if key == "currency" and value:
                value = value.upper()
                if not re.fullmatch(r"[A-Z]{3}", value):
                    raise HTTPException(422, "Die Währung muss ein dreistelliger ISO-Code sein.")
            extras[key] = value
        with database.connect() as connection:
            if not connection.execute("SELECT id FROM inventory_items WHERE id=? AND owner=?", (item_id, owner)).fetchone():
                raise HTTPException(404, "Bestandsposition nicht gefunden")
            if connection.execute("SELECT id FROM inventory_items WHERE owner=? AND sku=? AND id<>?", (owner, sku, item_id)).fetchone():
                raise HTTPException(409, "Diese Artikelnummer ist bereits vorhanden.")
            try:
                connection.execute("UPDATE inventory_items SET sku=?, description=?, stock=?, unit=?, updated_at=? WHERE id=? AND owner=?", (sku, description, stock, unit, now(), item_id, owner))
                if extras:
                    connection.execute("UPDATE inventory_items SET " + ", ".join(f"{key}=?" for key in extras) + " WHERE id=? AND owner=?", (*extras.values(), item_id, owner))
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "Diese Artikelnummer ist bereits vorhanden.") from exc
        return RedirectResponse(f"/inventory#item-{item_id}", status_code=303)

    @app.post("/inventory/import")
    async def import_inventory(file: UploadFile = File(...), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        original_name = Path(file.filename or "bestand").name
        suffix = Path(original_name).suffix.lower()
        if suffix not in {".csv", ".xlsx"}:
            raise HTTPException(415, "Bestandslisten müssen CSV- oder XLSX-Dateien sein")
        content = await file.read(settings.max_upload_bytes + 1)
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "Datei ist zu groß")
        stored_name = f"{secrets.token_hex(16)}{suffix}"
        path = settings.data_dir / "inventory" / stored_name
        path.write_bytes(content)
        try:
            try:
                items = parse_inventory(extract_text(path), original_name)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        finally:
            path.unlink(missing_ok=True)
        if not items:
            raise HTTPException(422, "Keine Bestandspositionen erkannt; benötigt werden Artikelnummer, Bezeichnung und Bestand")
        with database.connect() as connection:
            for item in items:
                previous = connection.execute("SELECT * FROM inventory_items WHERE owner=? AND sku=?", (owner, item["sku"])).fetchone()
                extras = [item[field] if field in item else (previous[field] if previous else "") for field in MASTER_FIELDS]
                columns = ("owner", "sku", "description", "stock", "unit", "source_name", "updated_at", *MASTER_FIELDS)
                connection.execute(
                    "INSERT INTO inventory_items(" + ", ".join(columns) + ") VALUES (" + ", ".join("?" for _ in columns) + ") ON CONFLICT(owner, sku) DO UPDATE SET " + ", ".join(f"{column}=excluded.{column}" for column in columns[2:]),
                    (owner, item["sku"], item["description"], item["stock"], item["unit"], item["source_name"], now(), *extras),
                )
        return RedirectResponse("/inventory", status_code=303)

    @app.post("/inventory/{item_id}/delete")
    def delete_inventory_item(item_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            cursor = connection.execute("DELETE FROM inventory_items WHERE id=? AND owner=?", (item_id, owner))
            if not cursor.rowcount:
                raise HTTPException(404, "Bestandsposition nicht gefunden")
        return RedirectResponse("/inventory", status_code=303)

    return app


app = create_app()
