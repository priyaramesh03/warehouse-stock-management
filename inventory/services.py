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
    OrderBatchAllocation,
    SellingEntity,
    StockBatch,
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


@transaction.atomic
def confirm_order_fifo(order_id):
    order = CustomerOrder.objects.select_for_update().select_related(
        "customer",
        "selling_entity",
    ).get(pk=order_id)

    if order.status == CustomerOrder.Status.CONFIRMED:
        return order

    items = list(order.items.select_related("product").all())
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


@transaction.atomic
def confirm_dispatch(dispatch_id):
    dispatch = (
        Dispatch.objects.select_for_update()
        .select_related("order", "order__customer", "order__selling_entity")
        .get(pk=dispatch_id)
    )
    if dispatch.status == Dispatch.Status.CONFIRMED:
        return dispatch
    if not dispatch.items.exists():
        raise DispatchQuantityError("A dispatch must contain at least one dispatched quantity.")

    allocation_ids = []
    for dispatch_item in dispatch.items.select_related(
        "allocation",
        "allocation__batch",
        "allocation__order_item",
    ).all():
        allocation = dispatch_item.allocation
        if allocation.order_item.order_id != dispatch.order_id:
            raise DispatchQuantityError(
                "A dispatch item must use an allocation from the dispatch order."
            )
        if dispatch_item.delivered_quantity > allocation.quantity:
            raise DispatchQuantityError(
                f"Delivered quantity for {allocation.batch.batch_number} "
                "exceeds its allocated quantity."
            )
        allocation_ids.append(allocation.pk)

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

    entity = (
        SellingEntity.objects.select_for_update()
        .get(pk=order.selling_entity_id)
    )
    invoice_number = f"{entity.invoice_prefix}-{entity.invoice_sequence}"

    amount = Decimal("0")
    tax_amount = Decimal("0")
    for item in order.items.select_related("product").all():
        line_amount = item.product.price * item.quantity
        line_tax = line_amount * item.product.tax_rate / Decimal("100")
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
            gtk_bin = r"C:\Program Files\GTK3-Runtime Win64\bin"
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
