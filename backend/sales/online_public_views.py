"""Public (no login) endpoints for the customer ordering website."""

import hashlib
import json

from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import OnlineOrder, Product, ReceiptSubmission, ShopSettings
from .online_service import (
    IDEMPOTENCY_KEY_RE,
    OnlineOrderError,
    create_online_order,
    find_existing_order,
    replay_existing_order,
    resubmit_receipt,
)
from .ratelimit import allow_request

MAX_ITEMS_JSON_CHARS = 20_000


def _money(value) -> str:
    return f"{value:.2f}"


def _versioned_image_url(image):
    """Product photo URL with a version taken from the stored file name.

    Upload names are unique per upload, so a new photo gets a new URL and
    phones or edge caches that remembered an old 404 for the old name are
    not reused. The file name is hashed, so the raw name is not exposed.
    """
    if not image:
        return None
    digest = hashlib.sha256(image.name.encode("utf-8")).hexdigest()[:10]
    return f"{image.url}?v={digest}"


def _receipt_url(name):
    return f"/media/{name}" if name else None


class OnlineMenuView(APIView):
    """GET — What the customer can order, plus the payment details. Public, read-only."""

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def get(self, request):
        shop = ShopSettings.current()
        products = (
            Product.objects.filter(is_active=True, is_available=True)
            .prefetch_related("variants")
            .order_by("category", "name")
        )
        return Response({
            "shop": {
                "name": shop.shop_name,
                "open": shop.online_ordering_open,
                "address": shop.shop_address,
                "contact": shop.contact_info,
                "email": shop.shop_email,
                "hours": shop.operating_hours,
            },
            "payment": {
                "qr_url": shop.payment_qr.url if shop.payment_qr else None,
                "account_name": shop.payment_account_name,
                "instructions": shop.payment_instructions,
            },
            "products": [
                {
                    "id": p.id,
                    "name": p.name,
                    "category": p.category,
                    "description": p.description,
                    "price": _money(p.price),
                    "image_url": _versioned_image_url(p.image),
                    "variants": [
                        {"id": v.id, "name": v.name, "price": _money(v.price)}
                        for v in p.variants.all()
                    ],
                }
                for p in products
            ],
        })


def _order_payload(order: OnlineOrder) -> dict:
    return {
        "order_number": order.order_number,
        "tracking_token": order.tracking_token,
        "total_amount": _money(order.total_amount),
        "payment_status": order.payment_status,
        "order_status": order.order_status,
        "created_at": order.created_at.isoformat(),
        "items": [
            {
                "product_name": i.product_name,
                "variant_name": i.variant_name,
                "quantity": i.quantity,
                "line_total": _money(i.line_total),
            }
            for i in order.items.all()
        ],
    }


def _rate_limited():
    return Response(
        {"code": "rate_limited", "detail": "Too many attempts. Please wait a few minutes and try again.", "field": None},
        status=status.HTTP_429_TOO_MANY_REQUESTS,
    )


def _not_found():
    return Response(
        {"code": "not_found", "detail": "We couldn't find this order. Check the link and try again.", "field": None},
        status=status.HTTP_404_NOT_FOUND,
    )


def _progress(order: OnlineOrder) -> int:
    """Which step of the 5-step tracker is current (0 = order received)."""
    if order.payment_status != OnlineOrder.PAYMENT_VERIFIED:
        return 1  # Order submitted (done); checking payment (current)
    return {
        OnlineOrder.STATUS_PREPARING: 2,
        OnlineOrder.STATUS_READY: 3,
        OnlineOrder.STATUS_COMPLETED: 4,
    }.get(order.order_status, 2)


def _track_payload(order: OnlineOrder) -> dict:
    shop = ShopSettings.current()
    if order.order_status == OnlineOrder.STATUS_CANCELLED:
        state = "cancelled"
    elif order.payment_status == OnlineOrder.PAYMENT_REJECTED:
        state = "rejected"
    elif order.order_status == OnlineOrder.STATUS_COMPLETED:
        state = "completed"
    else:
        state = "in_progress"
    resent = ReceiptSubmission.objects.filter(order=order, is_resubmission=True).count()
    left = max(ReceiptSubmission.MAX_RESUBMISSIONS - resent, 0)
    return {
        "order_number": order.order_number,
        "created_at": order.created_at.isoformat(),
        "customer_name": order.customer_name,
        "total_amount": _money(order.total_amount),
        "items": [
            {
                "product_name": i.product_name,
                "variant_name": i.variant_name,
                "quantity": i.quantity,
                "line_total": _money(i.line_total),
            }
            for i in order.items.all()
        ],
        "payment_status": order.payment_status,
        "order_status": order.order_status,
        "state": state,
        "progress_step": _progress(order),
        "rejection_reason": order.rejection_reason if state == "rejected" else "",
        "can_resubmit": state == "rejected" and left > 0,
        "receipts_left": left,
        "shop": {
            "name": shop.shop_name,
            "address": shop.shop_address,
            "hours": shop.operating_hours,
            "contact": shop.contact_info,
            "pickup_instructions": shop.pickup_instructions,
        },
    }


def _find_by_token(token: str):
    if not token or len(token) < 32 or len(token) > 64:
        return None
    return OnlineOrder.objects.filter(tracking_token=token).first()


class OnlineTrackView(APIView):
    """GET — Current status of one order, found by its secret tracking token. Public.

    Never returns phone, email, receipt images or the payment reference.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def get(self, request, token):
        if not allow_request(request, "track", 60, 60, extra=token):
            return _rate_limited()
        order = _find_by_token(token)
        if order is None:
            return _not_found()
        return Response(_track_payload(order))


class OnlineReceiptResubmitView(APIView):
    """POST — Send a new payment screenshot for a rejected order (multipart: receipt). Public."""

    authentication_classes = ()
    permission_classes = (AllowAny,)
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request, token):
        if not allow_request(request, "receipt", 5, 600, extra=token):
            return _rate_limited()
        order = _find_by_token(token)
        if order is None:
            return _not_found()
        receipt = request.FILES.get("receipt")
        if receipt is None:
            return _error(OnlineOrderError("Please upload your payment screenshot.", "receipt_required", "receipt"))
        try:
            order = resubmit_receipt(order, receipt)
        except OnlineOrderError as exc:
            return _error(exc)
        return Response(_track_payload(order))


def _error(exc: OnlineOrderError):
    if exc.code == "closed":
        http_status = status.HTTP_403_FORBIDDEN
    elif exc.code in ("not_rejected", "limit_reached", "key_reused"):
        http_status = status.HTTP_409_CONFLICT
    else:
        http_status = status.HTTP_400_BAD_REQUEST
    return Response(
        {"code": exc.code, "detail": exc.message, "field": exc.field},
        status=http_status,
    )


class OnlineOrderCreateView(APIView):
    """POST — Submit an order with its payment screenshot (multipart). Public.

    Fields: name, email, items (JSON list of {product_id, variant_id?, quantity}),
    receipt (image file). Send an Idempotency-Key header so a double tap never
    creates two orders. Prices are never taken from the request.
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        if not allow_request(request, "order-create", 10, 600):
            return _rate_limited()
        key = (request.headers.get("Idempotency-Key") or "").strip() or None
        if key is not None and not IDEMPOTENCY_KEY_RE.match(key):
            return Response(
                {"code": "invalid_key", "detail": "Something went wrong. Please refresh and try again.", "field": None},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_items = request.data.get("items") or ""
        if len(raw_items) > MAX_ITEMS_JSON_CHARS:
            return _error(OnlineOrderError("Your cart is too large.", "too_many_items", "items"))
        try:
            items = json.loads(raw_items)
        except (TypeError, ValueError):
            return _error(OnlineOrderError("Some items in your cart are invalid.", "invalid_item", "items"))

        # A retry of a request that already made an order gets that order back, but only when it is
        # the same customer and the same items. Anyone else holding the key gets nothing.
        existing = find_existing_order(key)
        if existing is not None:
            try:
                replay_existing_order(existing, {"email": request.data.get("email", "")}, items)
            except OnlineOrderError as exc:
                return _error(exc)
            response = Response(_order_payload(existing), status=status.HTTP_200_OK)
            response["Idempotent-Replayed"] = "true"
            return response

        receipts = request.FILES.getlist("receipt")
        if not receipts:
            return _error(OnlineOrderError("Please upload your payment screenshot.", "receipt_required", "receipt"))

        customer = {
            "name": request.data.get("name", ""),
            "email": request.data.get("email", ""),
        }
        try:
            order = create_online_order(
                customer=customer,
                items=items,
                idempotency_key=key,
                receipts=receipts,
            )
        except OnlineOrderError as exc:
            return _error(exc)
        return Response(_order_payload(order), status=status.HTTP_201_CREATED)
