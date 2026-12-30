from decimal import Decimal
import logging
import os
import sys

from django.core.files.base import ContentFile
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from .models import (
    CustomerOrder,
    Dispatch,
    Invoice,
    InvoiceCancellation,
    OrderCancellation,
    OrderBatchAllocation,
    SellingEntity,
    StockBatch,
    StockAdjustment,
)

logger = logging.getLogger(__name__)


class InsufficientStockError(Exception):
    def __init__(self, product, available, requested):
        self.product = product
        self.available = available
        self.requested = requested
        super().__init__(
            f"Insufficient stock for {product.sku}: "
            f"{available} available, {requested} requested"
        )


class OrderConfirmationError(Exception):
    pass


class OrderCancellationError(Exception):
    pass


@transaction.atomic
def reverse_stock_adjustment(adjustment_id, reason, reversed_by):
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("A reversal reason is required.")
    adjustment = StockAdjustment.objects.select_for_update().select_related("reversal").get(
        pk=adjustment_id
    )
    if hasattr(adjustment, "reversal"):
        return adjustment.reversal
    return StockAdjustment.objects.create(
        batch=adjustment.batch,
        quantity_change=-adjustment.quantity_change,
        reason=reason,
        adjusted_by=reversed_by,
        reversal_of=adjustment,
    )


@transaction.atomic
def cancel_order(order_id, reason, cancelled_by):
    order = CustomerOrder.objects.select_for_update().get(pk=order_id)
    reason = (reason or "").strip()
    if not reason:
        raise OrderCancellationError("A cancellation reason is required.")
    if len(reason) > 255:
        raise OrderCancellationError("The cancellation reason must be 255 characters or fewer.")
    if order.status != CustomerOrder.Status.PENDING:
        raise OrderCancellationError("Only pending orders can be cancelled.")

    order.status = CustomerOrder.Status.CANCELLED
    order.save(update_fields=["status"])
    return OrderCancellation.objects.create(
        order=order,
        reason=reason,
        cancelled_by=cancelled_by,
    )


@transaction.atomic
def confirm_order_fifo(order_id):
    order = CustomerOrder.objects.select_for_update().select_related(
        "customer",
        "selling_entity",
    ).get(pk=order_id)

    if order.status == CustomerOrder.Status.CONFIRMED:
        return order
    if order.status != CustomerOrder.Status.PENDING:
        raise OrderConfirmationError("Only pending orders can be confirmed.")

    items = list(order.items.select_related("product").all())
    if not items:
        raise OrderConfirmationError("An order must contain at least one item.")
    if any(item.quantity <= 0 for item in items):
        raise OrderConfirmationError("Order item quantities must be greater than zero.")
    if any(item.allocations.exists() for item in items):
        raise OrderConfirmationError(
            "Pending orders must not contain existing FIFO allocations."
        )

    batch_locks = {
        item.pk: list(
            StockBatch.objects.select_for_update()
            .filter(product=item.product, usable_quantity__gt=0)
            .order_by("received_at", "id")
        )
        for item in items
    }

    for item in items:
        available = sum(batch.usable_quantity for batch in batch_locks[item.pk])
        if available < item.quantity:
            raise InsufficientStockError(item.product, available, item.quantity)

    for item in items:
        quantity_remaining = item.quantity
        for batch in batch_locks[item.pk]:
            if quantity_remaining == 0:
                break

            allocated = min(batch.usable_quantity, quantity_remaining)
            if allocated <= 0:
                continue

            batch.usable_quantity -= allocated
            batch.save(update_fields=["usable_quantity"])
            OrderBatchAllocation.objects.update_or_create(
                order_item=item,
                batch=batch,
                defaults={"quantity": allocated},
            )
            quantity_remaining -= allocated

        if quantity_remaining != 0:
            raise InsufficientStockError(item.product, 0, quantity_remaining)

    order.status = CustomerOrder.Status.CONFIRMED
    order.save(update_fields=["status"])
    return order


class DispatchQuantityError(Exception):
    pass


class InvoiceGenerationError(Exception):
    pass


@transaction.atomic
def confirm_dispatch(dispatch_id):
    dispatch = (
        Dispatch.objects.select_for_update()
        .select_related("order", "order__customer", "order__selling_entity")
        .get(pk=dispatch_id)
    )
    if dispatch.status == Dispatch.Status.CONFIRMED:
        return dispatch
    if dispatch.order.status != CustomerOrder.Status.CONFIRMED:
        raise DispatchQuantityError("Only confirmed orders can be dispatched.")
    if not dispatch.items.exists():
        raise DispatchQuantityError("A dispatch must contain at least one dispatched quantity.")

    allocations = {}
    for allocation in OrderBatchAllocation.objects.select_related(
        "order_item",
        "batch",
    ).filter(order_item__order_id=dispatch.order_id):
        allocations[allocation.pk] = {
            "allocation": allocation,
            "delivered": 0,
        }

    dispatch_items = list(dispatch.items.select_related(
        "allocation",
        "allocation__batch",
        "allocation__order_item",
    ).all())
    if not dispatch_items:
        raise DispatchQuantityError("A dispatch must contain at least one dispatched quantity.")

    for dispatch_item in dispatch_items:
        allocation = dispatch_item.allocation
        if allocation.order_item.order_id != dispatch.order_id:
            raise DispatchQuantityError(
                "A dispatch item must use an allocation from the dispatch order."
            )
        if dispatch_item.delivered_quantity <= 0:
            raise DispatchQuantityError("Delivered quantity must be greater than zero.")
        if dispatch_item.delivered_quantity > allocation.quantity:
            raise DispatchQuantityError(
                f"Delivered quantity for {allocation.batch.batch_number} "
                "exceeds its allocated quantity."
            )
        allocations[allocation.pk]["delivered"] += dispatch_item.delivered_quantity

    incomplete = [
        allocation["allocation"].batch.batch_number
        for allocation in allocations.values()
        if allocation["delivered"] != allocation["allocation"].quantity
    ]
    if incomplete:
        raise DispatchQuantityError(
            "Full dispatch is required. Undelivered allocations: "
            + ", ".join(incomplete)
        )

    dispatch.status = Dispatch.Status.CONFIRMED
    dispatch.save(update_fields=["status"])
    return dispatch


@transaction.atomic
def generate_invoice(order_id, requested_by):
    order = (
        CustomerOrder.objects.select_for_update()
        .select_related("selling_entity", "customer")
        .get(pk=order_id)
    )
    existing = getattr(order, "invoice", None)
    if existing:
        return existing
    if order.status != CustomerOrder.Status.CONFIRMED:
        raise InvoiceGenerationError("Only confirmed orders can be invoiced.")

    entity = (
        SellingEntity.objects.select_for_update()
        .get(pk=order.selling_entity_id)
    )
    invoice_number = f"{entity.invoice_prefix}-{entity.invoice_sequence}"

    items = list(order.items.select_related("product").all())
    if not items:
        raise InvoiceGenerationError("An order must contain at least one item.")

    for item in items:
        allocations = list(item.allocations.select_related("batch").all())
        if sum(allocation.quantity for allocation in allocations) != item.quantity:
            raise InvoiceGenerationError(
                f"Order item {item.product.sku} does not have a complete stock allocation."
            )
        if any(allocation.batch.product_id != item.product_id for allocation in allocations):
            raise InvoiceGenerationError(
                f"Order item {item.product.sku} has an allocation for a different product."
            )

    amount = Decimal("0")
    tax_amount = Decimal("0")
    for item in items:
        line_amount = item.unit_price * item.quantity
        line_tax = line_amount * item.tax_rate / Decimal("100")
        amount += line_amount
        tax_amount += line_tax

    invoice = Invoice.objects.create(
        order=order,
        selling_entity=entity,
        invoice_number=invoice_number,
        amount=amount,
        tax_amount=tax_amount,
        status=Invoice.Status.ISSUED,
    )
    entity.invoice_sequence += 1
    entity.save(update_fields=["invoice_sequence"])

    try:
        from weasyprint import HTML

        if sys.platform == "win32":
            gtk_bin = os.getenv(
                "WEASYPRINT_GTK_BIN",
                r"C:\Program Files\GTK3-Runtime Win64\bin",
            )
            if os.path.isdir(gtk_bin):
                os.environ["PATH"] = gtk_bin + os.pathsep + os.environ.get("PATH", "")
                if hasattr(os, "add_dll_directory"):
                    os.add_dll_directory(gtk_bin)

        html = render_to_string("inventory/invoice_pdf.html", {
            "invoice": invoice,
            "order": order,
            "entity": entity,
            "items": order.items.select_related("product").all(),
            "logo_url": entity.logo.path if entity.logo else "",
        })
        pdf_bytes = HTML(string=html).write_pdf()
        invoice.pdf_file.save(
            f"{invoice.invoice_number}.pdf",
            ContentFile(pdf_bytes),
            save=True,
        )
    except (ImportError, OSError) as error:
        logger.warning(
            "Invoice PDF could not be generated for %s: %s",
            invoice.invoice_number,
            error,
        )

    return invoice


@transaction.atomic
def cancel_invoice(invoice_id, reason, cancelled_by):
    invoice = Invoice.objects.select_for_update().select_related("cancellation").get(pk=invoice_id)
    if hasattr(invoice, "cancellation"):
        return invoice

    invoice.status = Invoice.Status.CANCELLED
    invoice.save(update_fields=["status"])
    InvoiceCancellation.objects.create(
        invoice=invoice,
        reason=reason,
        cancelled_by=cancelled_by,
    )
    return invoice
