"""Staff API for customer (online) orders. Every endpoint needs a logged-in staff session."""

from django.http import Http404, HttpResponse
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import OnlineOrder, ReceiptSubmission
from .mongo import MongoSyncError
from .online_staff import (
    FILTERS,
    StaffActionError,
    reject_order,
    resend_failed_emails,
    set_order_status,
    staff_counts,
    staff_order_payload,
    verify_order,
)


def _error(exc: StaffActionError):
    return Response({"detail": exc.message, "code": exc.code}, status=exc.http_status)


def _mongo_unavailable():
    return Response(
        {"detail": "Couldn't reach the order system. Nothing was changed. Try again in a moment.", "code": "sync"},
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


class OnlineStaffCountsView(APIView):
    """GET — How many orders are waiting in each online-order list."""

    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request):
        return Response(staff_counts())


class OnlineStaffOrderListView(APIView):
    """GET — Orders for one list: ?filter=pending (default), preparing, ready, done, rejected."""

    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request):
        name = (request.query_params.get("filter") or "pending").strip().lower()
        if name not in FILTERS:
            return Response({"detail": "Unknown list.", "code": "invalid_filter"}, status=400)
        orders = FILTERS[name](OnlineOrder.objects.all())[:200]
        return Response({
            "filter": name,
            "counts": staff_counts(),
            "orders": [staff_order_payload(order) for order in orders],
        })


class OnlineStaffOrderDetailView(APIView):
    """GET — One order with its items, receipts and email status."""

    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request, pk):
        order = OnlineOrder.objects.filter(pk=pk).first()
        if order is None:
            return Response({"detail": "That order was not found.", "code": "not_found"}, status=404)
        return Response(staff_order_payload(order))


class OnlineStaffReceiptImageView(APIView):
    """GET — The payment screenshot itself. Staff only; never served as a public media file."""

    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request, pk, sequence):
        receipt = ReceiptSubmission.objects.filter(order_id=pk, sequence=sequence).first()
        if receipt is None or not receipt.image or receipt.image_deleted_at is not None:
            raise Http404
        with receipt.image.open("rb") as handle:
            data = handle.read()
        response = HttpResponse(data, content_type="image/webp")
        response["Cache-Control"] = "private, no-store"
        return response


class OnlineStaffVerifyView(APIView):
    """POST — Confirm the payment with the GCash reference number. Body: {reference_number}."""

    permission_classes = (permissions.IsAuthenticated,)

    def post(self, request, pk):
        try:
            order, changed = verify_order(pk, request.data.get("reference_number"), request.user)
        except StaffActionError as exc:
            return _error(exc)
        except MongoSyncError:
            return _mongo_unavailable()
        payload = staff_order_payload(order)
        payload["changed"] = changed
        return Response(payload)


class OnlineStaffRejectView(APIView):
    """POST — Reject a pending payment. Body: {reason}."""

    permission_classes = (permissions.IsAuthenticated,)

    def post(self, request, pk):
        try:
            order, changed = reject_order(pk, request.data.get("reason"), request.user)
        except StaffActionError as exc:
            return _error(exc)
        except MongoSyncError:
            return _mongo_unavailable()
        payload = staff_order_payload(order)
        payload["changed"] = changed
        return Response(payload)


class OnlineStaffStatusView(APIView):
    """POST — Move a verified order on. Body: {order_status: ready_for_pickup | completed}."""

    permission_classes = (permissions.IsAuthenticated,)

    def post(self, request, pk):
        try:
            order, changed = set_order_status(pk, str(request.data.get("order_status", "")).strip())
        except StaffActionError as exc:
            return _error(exc)
        except MongoSyncError:
            return _mongo_unavailable()
        payload = staff_order_payload(order)
        payload["changed"] = changed
        return Response(payload)


class OnlineStaffResendEmailView(APIView):
    """POST — Send again the customer emails that failed for this order."""

    permission_classes = (permissions.IsAuthenticated,)

    def post(self, request, pk):
        try:
            sent = resend_failed_emails(pk)
        except StaffActionError as exc:
            return _error(exc)
        except MongoSyncError:
            return _mongo_unavailable()
        order = OnlineOrder.objects.filter(pk=pk).first()
        payload = staff_order_payload(order)
        payload["resent"] = sent
        return Response(payload)
