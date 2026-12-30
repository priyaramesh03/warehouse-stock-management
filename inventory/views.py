from django.contrib.auth.decorators import login_required
from django.db.models import F, Q, Sum
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from datetime import timedelta
from django.shortcuts import render, redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView
from django.contrib import messages
from django.core.exceptions import PermissionDenied

from .models import (
    Category,
    Customer,
    Location,
    Product,
    SellingEntity,
    Supplier,
    UserRole,
    Warehouse,
    Shipment,
    GoodsReceiptNote,
    StockBatch,
    StockAdjustment,
    CustomerOrder,
    CustomerOrderItem,
    OrderBatchAllocation,
    Dispatch,
    DispatchItem,
    Invoice,
)
from .permissions import (
    RoleRequiredMixin,
    get_user_role,
    permission_required,
    role_required,
)

@login_required
def home(request):
	role = get_user_role(request.user)
	if role == UserRole.ADMIN:
		return redirect("inventory:admin_dashboard")
	if role == UserRole.MANAGER:
		return redirect("inventory:manager_dashboard")
	return redirect("inventory:staff_dashboard")


def get_low_stock_products(warehouse_id=None):
    queryset = Product.objects.filter(is_active=True)
    if warehouse_id:
        queryset = queryset.annotate(
            usable=Coalesce(
                Sum(
                    "stock_batches__usable_quantity",
                    filter=Q(stock_batches__warehouse_id=warehouse_id),
                ),
                0,
            )
        )
    else:
        queryset = queryset.annotate(
            usable=Coalesce(Sum("stock_batches__usable_quantity"), 0)
        )
    return queryset.filter(usable__lte=F("reorder_level")).order_by("name")


def get_dashboard_context():
    stock_by_warehouse = (
        StockBatch.objects.values("warehouse__id", "warehouse__name")
        .annotate(usable=Sum("usable_quantity"))
        .filter(usable__gt=0)
        .order_by("warehouse__name")
    )
    low_stock = [
        {
            "product__id": product.pk,
            "product__name": product.name,
            "product__sku": product.sku,
            "product__reorder_level": product.reorder_level,
            "usable": product.usable,
        }
        for product in get_low_stock_products()
    ]
    old_batch_threshold = timezone.now() - timedelta(days=90)

    return {
        "products_count": Product.objects.filter(is_active=True).count(),
        "available_units": StockBatch.objects.aggregate(total=Sum("usable_quantity"))["total"] or 0,
        "open_orders": CustomerOrder.objects.filter(status=CustomerOrder.Status.PENDING).count(),
        "warehouses_count": Warehouse.objects.filter(is_active=True).count(),
        "stock_by_warehouse": stock_by_warehouse,
        "recent_orders": CustomerOrder.objects.select_related(
            "customer", "selling_entity"
        ).order_by("-created_at", "-id")[:5],
        "low_stock": low_stock,
        "old_stock": StockBatch.objects.filter(
            usable_quantity__gt=0,
            received_at__lt=old_batch_threshold,
        ).select_related("product", "warehouse", "location").order_by("received_at")[:10],
        "damaged_stock": StockBatch.objects.filter(damaged_quantity__gt=0)
        .select_related("product", "warehouse", "location")
        .order_by("-damaged_quantity")[:10],
    }


@login_required
@permission_required("manage_users")
def admin_dashboard(request):
	context = get_dashboard_context()
	context["dashboard_role"] = "Admin"
	return render(request, 'inventory/home.html', context)


@login_required
@role_required(UserRole.ADMIN, UserRole.MANAGER)
def manager_dashboard(request):
	context = get_dashboard_context()
	context["dashboard_role"] = "Manager"
	return render(request, 'inventory/home.html', context)


@login_required
@role_required(UserRole.ADMIN, UserRole.MANAGER, UserRole.WAREHOUSE_STAFF)
def staff_dashboard(request):
	context = get_dashboard_context()
	context["dashboard_role"] = "Warehouse Staff"
	return render(request, 'inventory/home.html', context)


@login_required
@role_required(UserRole.ADMIN, UserRole.MANAGER)
def reports(request):
    warehouse_id = request.GET.get("warehouse") or None
    stock_by_warehouse = (
        StockBatch.objects.values("warehouse__name")
        .annotate(usable=Sum("usable_quantity"))
        .filter(usable__gt=0)
        .order_by("warehouse__name")
    )
    if warehouse_id:
        stock_by_warehouse = stock_by_warehouse.filter(
            warehouse__id=warehouse_id
        )
    old_batch_threshold = timezone.now() - timedelta(days=90)
    old_batches = StockBatch.objects.filter(
        usable_quantity__gt=0,
        received_at__lt=old_batch_threshold,
    ).select_related("product", "warehouse", "location").order_by("received_at")
    sales_by_entity = (
        Invoice.objects.filter(status=Invoice.Status.ISSUED)
        .values("selling_entity__name")
        .annotate(sales=Sum("amount"), tax=Sum("tax_amount"))
        .order_by("-sales")
    )
    damaged_batches = StockBatch.objects.filter(damaged_quantity__gt=0).select_related(
        "product", "warehouse", "location"
    ).order_by("-damaged_quantity")
    low_stock = [
        {
            "product__name": product.name,
            "product__sku": product.sku,
            "usable": product.usable,
            "product__reorder_level": product.reorder_level,
        }
        for product in get_low_stock_products(warehouse_id)
    ]

    return render(request, "inventory/reports.html", {
        "stock_by_warehouse": stock_by_warehouse,
        "old_batches": old_batches,
        "sales_by_entity": sales_by_entity,
        "damaged_batches": damaged_batches,
        "low_stock": low_stock,
        "warehouses": Warehouse.objects.filter(is_active=True).order_by("name"),
        "selected_warehouse": warehouse_id or "",
    })


@login_required
@role_required(UserRole.ADMIN, UserRole.MANAGER)
def export_reports_excel(request):
    from openpyxl import Workbook

    warehouse_id = request.GET.get("warehouse") or None
    stock_by_warehouse = (
        StockBatch.objects.values("warehouse__name")
        .annotate(usable=Sum("usable_quantity"))
        .filter(usable__gt=0)
        .order_by("warehouse__name")
    )
    if warehouse_id:
        stock_by_warehouse = stock_by_warehouse.filter(
            warehouse__id=warehouse_id
        )
    old_batch_threshold = timezone.now() - timedelta(days=90)
    old_batches = StockBatch.objects.filter(
        usable_quantity__gt=0,
        received_at__lt=old_batch_threshold,
    ).select_related("product", "warehouse", "location").order_by("received_at")
    sales_by_entity = (
        Invoice.objects.filter(status=Invoice.Status.ISSUED)
        .values("selling_entity__name")
        .annotate(sales=Sum("amount"), tax=Sum("tax_amount"))
        .order_by("-sales")
    )
    damaged_batches = StockBatch.objects.filter(damaged_quantity__gt=0).select_related(
        "product", "warehouse", "location"
    ).order_by("-damaged_quantity")
    low_stock = [
        {
            "product__name": product.name,
            "product__sku": product.sku,
            "usable": product.usable,
            "product__reorder_level": product.reorder_level,
        }
        for product in get_low_stock_products(warehouse_id)
    ]

    workbook = Workbook()
    warehouse_sheet = workbook.active
    warehouse_sheet.title = "Warehouse Stock"
    warehouse_sheet.append(["Warehouse", "Usable Units"])
    for row in stock_by_warehouse:
        warehouse_sheet.append([row["warehouse__name"], row["usable"]])

    low_stock_sheet = workbook.create_sheet("Low Stock")
    low_stock_sheet.append(["Product", "SKU", "Usable", "Reorder Level"])
    for row in low_stock:
        low_stock_sheet.append([
            row["product__name"],
            row["product__sku"],
            row["usable"],
            row["product__reorder_level"],
        ])

    old_stock_sheet = workbook.create_sheet("Old Stock")
    old_stock_sheet.append(["Product", "SKU", "Batch", "Warehouse", "Location", "Usable"])
    for batch in old_batches:
        old_stock_sheet.append([
            batch.product.name,
            batch.product.sku,
            batch.batch_number,
            batch.warehouse.name,
            batch.location.code,
            batch.usable_quantity,
        ])

    sales_sheet = workbook.create_sheet("Entity Sales")
    sales_sheet.append(["Selling Entity", "Sales", "Tax"])
    for row in sales_by_entity:
        sales_sheet.append([
            row["selling_entity__name"],
            row["sales"],
            row["tax"],
        ])

    damaged_sheet = workbook.create_sheet("Damaged Goods")
    damaged_sheet.append(["Product", "SKU", "Damaged", "Warehouse", "Location"])
    for batch in damaged_batches:
        damaged_sheet.append([
            batch.product.name,
            batch.product.sku,
            batch.damaged_quantity,
            batch.warehouse.name,
            batch.location.code,
        ])

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="warehouse_report.xlsx"'
    workbook.save(response)
    return response


@login_required
@role_required(UserRole.ADMIN, UserRole.MANAGER, UserRole.WAREHOUSE_STAFF)
def barcode_lookup(request):
    barcode = request.GET.get("barcode", "").strip()
    product = None
    if barcode:
        product = Product.objects.filter(barcode=barcode).select_related("category").first()
    return render(request, "inventory/barcode_lookup.html", {
        "barcode": barcode,
        "product": product,
    })


class SellingEntityAdminMixin(RoleRequiredMixin):
    allowed_roles = (UserRole.ADMIN,)


class SellingEntityListView(SellingEntityAdminMixin, ListView):
    model = SellingEntity
    template_name = "inventory/selling_entity_list.html"
    context_object_name = "entities"


class SellingEntityDetailView(SellingEntityAdminMixin, DetailView):
    model = SellingEntity
    template_name = "inventory/selling_entity_detail.html"
    context_object_name = "entity"


class SellingEntityCreateView(SellingEntityAdminMixin, CreateView):
    model = SellingEntity
    fields = (
        "name",
        "code",
        "address",
        "tax_details",
        "logo",
        "invoice_prefix",
        "invoice_sequence",
        "is_active",
    )
    template_name = "inventory/selling_entity_form.html"
    success_url = reverse_lazy("inventory:selling_entity_list")


class SellingEntityUpdateView(SellingEntityAdminMixin, UpdateView):
    model = SellingEntity
    fields = (
        "name",
        "code",
        "address",
        "tax_details",
        "logo",
        "invoice_prefix",
        "invoice_sequence",
        "is_active",
    )
    template_name = "inventory/selling_entity_form.html"
    success_url = reverse_lazy("inventory:selling_entity_list")


class SellingEntityDeleteView(SellingEntityAdminMixin, DeleteView):
    model = SellingEntity
    template_name = "inventory/selling_entity_confirm_delete.html"
    success_url = reverse_lazy("inventory:selling_entity_list")


class CategoryAdminMixin(RoleRequiredMixin):
    allowed_roles = (UserRole.ADMIN,)


class CategoryListView(CategoryAdminMixin, ListView):
    model = Category
    template_name = "inventory/category_list.html"
    context_object_name = "categories"


class CategoryCreateView(CategoryAdminMixin, CreateView):
    model = Category
    fields = ("name", "code", "is_active")
    template_name = "inventory/category_form.html"
    success_url = reverse_lazy("inventory:category_list")


class CategoryUpdateView(CategoryAdminMixin, UpdateView):
    model = Category
    fields = ("name", "code", "is_active")
    template_name = "inventory/category_form.html"
    success_url = reverse_lazy("inventory:category_list")


class CategoryDeleteView(CategoryAdminMixin, DeleteView):
    model = Category
    template_name = "inventory/category_confirm_delete.html"
    success_url = reverse_lazy("inventory:category_list")


class ProductAdminMixin(RoleRequiredMixin):
    allowed_roles = (UserRole.ADMIN,)


class ProductListView(ProductAdminMixin, ListView):
    model = Product
    template_name = "inventory/product_list.html"
    context_object_name = "products"

    def get_queryset(self):
        queryset = super().get_queryset().select_related("category")
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(name__icontains=query)
                | Q(sku__icontains=query)
                | Q(barcode__icontains=query)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = self.request.GET.get("q", "")
        return context


class ProductDetailView(ProductAdminMixin, DetailView):
    model = Product
    template_name = "inventory/product_detail.html"
    context_object_name = "product"


class ProductCreateView(ProductAdminMixin, CreateView):
    model = Product
    fields = (
        "category",
        "name",
        "sku",
        "hsn_code",
        "tax_rate",
        "price",
        "reorder_level",
        "barcode",
        "is_active",
    )
    template_name = "inventory/product_form.html"
    success_url = reverse_lazy("inventory:product_list")


class ProductUpdateView(ProductAdminMixin, UpdateView):
    model = Product
    fields = (
        "category",
        "name",
        "sku",
        "hsn_code",
        "tax_rate",
        "price",
        "reorder_level",
        "barcode",
        "is_active",
    )
    template_name = "inventory/product_form.html"
    success_url = reverse_lazy("inventory:product_list")


class ProductDeleteView(ProductAdminMixin, DeleteView):
    model = Product
    template_name = "inventory/product_confirm_delete.html"
    success_url = reverse_lazy("inventory:product_list")


class ContactAdminMixin(RoleRequiredMixin):
    allowed_roles = (UserRole.ADMIN,)


class SupplierListView(ContactAdminMixin, ListView):
    model = Supplier
    template_name = "inventory/supplier_list.html"
    context_object_name = "suppliers"


class SupplierCreateView(ContactAdminMixin, CreateView):
    model = Supplier
    fields = ("name", "code", "contact_person", "phone", "email", "address", "tax_details", "is_active")
    template_name = "inventory/supplier_form.html"
    success_url = reverse_lazy("inventory:supplier_list")


class SupplierUpdateView(ContactAdminMixin, UpdateView):
    model = Supplier
    fields = ("name", "code", "contact_person", "phone", "email", "address", "tax_details", "is_active")
    template_name = "inventory/supplier_form.html"
    success_url = reverse_lazy("inventory:supplier_list")


class SupplierDeleteView(ContactAdminMixin, DeleteView):
    model = Supplier
    template_name = "inventory/supplier_confirm_delete.html"
    success_url = reverse_lazy("inventory:supplier_list")


class CustomerListView(ContactAdminMixin, ListView):
    model = Customer
    template_name = "inventory/customer_list.html"
    context_object_name = "customers"


class CustomerCreateView(ContactAdminMixin, CreateView):
    model = Customer
    fields = ("name", "code", "contact_person", "phone", "email", "address", "tax_details", "is_active")
    template_name = "inventory/customer_form.html"
    success_url = reverse_lazy("inventory:customer_list")


class CustomerUpdateView(ContactAdminMixin, UpdateView):
    model = Customer
    fields = ("name", "code", "contact_person", "phone", "email", "address", "tax_details", "is_active")
    template_name = "inventory/customer_form.html"
    success_url = reverse_lazy("inventory:customer_list")


class CustomerDeleteView(ContactAdminMixin, DeleteView):
    model = Customer
    template_name = "inventory/customer_confirm_delete.html"
    success_url = reverse_lazy("inventory:customer_list")


class WarehouseAdminMixin(RoleRequiredMixin):
    allowed_roles = (UserRole.ADMIN,)


class WarehouseListView(WarehouseAdminMixin, ListView):
    model = Warehouse
    template_name = "inventory/warehouse_list.html"
    context_object_name = "warehouses"


class WarehouseCreateView(WarehouseAdminMixin, CreateView):
    model = Warehouse
    fields = ("name", "code", "address", "is_active")
    template_name = "inventory/warehouse_form.html"
    success_url = reverse_lazy("inventory:warehouse_list")


class WarehouseUpdateView(WarehouseAdminMixin, UpdateView):
    model = Warehouse
    fields = ("name", "code", "address", "is_active")
    template_name = "inventory/warehouse_form.html"
    success_url = reverse_lazy("inventory:warehouse_list")


class WarehouseDeleteView(WarehouseAdminMixin, DeleteView):
    model = Warehouse
    template_name = "inventory/warehouse_confirm_delete.html"
    success_url = reverse_lazy("inventory:warehouse_list")


class LocationListView(WarehouseAdminMixin, ListView):
    model = Location
    template_name = "inventory/location_list.html"
    context_object_name = "locations"


class LocationCreateView(WarehouseAdminMixin, CreateView):
    model = Location
    fields = ("warehouse", "code", "name", "is_active")
    template_name = "inventory/location_form.html"
    success_url = reverse_lazy("inventory:location_list")


class LocationUpdateView(WarehouseAdminMixin, UpdateView):
    model = Location
    fields = ("warehouse", "code", "name", "is_active")
    template_name = "inventory/location_form.html"
    success_url = reverse_lazy("inventory:location_list")


class LocationDeleteView(WarehouseAdminMixin, DeleteView):
    model = Location
    template_name = "inventory/location_confirm_delete.html"
    success_url = reverse_lazy("inventory:location_list")


class ReceivingMixin(RoleRequiredMixin):
    allowed_roles = (
        UserRole.ADMIN,
        UserRole.WAREHOUSE_STAFF,
    )


class ShipmentListView(ReceivingMixin, ListView):
    model = Shipment
    template_name = "inventory/shipment_list.html"
    context_object_name = "shipments"


class ShipmentCreateView(ReceivingMixin, CreateView):
    model = Shipment
    fields = ("supplier", "reference_number", "shipment_date", "status")
    template_name = "inventory/shipment_form.html"
    success_url = reverse_lazy("inventory:shipment_list")


class GRNCreateView(ReceivingMixin, CreateView):
    model = GoodsReceiptNote
    fields = ("shipment", "grn_number")
    template_name = "inventory/grn_form.html"
    success_url = reverse_lazy("inventory:shipment_list")

    def form_valid(self, form):
        form.instance.received_by = self.request.user
        return super().form_valid(form)


class StockBatchListView(RoleRequiredMixin, ListView):
    allowed_roles = (
        UserRole.ADMIN,
        UserRole.MANAGER,
        UserRole.WAREHOUSE_STAFF,
    )
    model = StockBatch
    template_name = "inventory/stock_batch_list.html"
    context_object_name = "batches"

    def get_queryset(self):
        queryset = super().get_queryset().select_related(
            "product",
            "warehouse",
            "location",
            "grn",
            "grn__shipment",
        )
        query = self.request.GET.get("q", "").strip()
        product = self.request.GET.get("product")
        warehouse = self.request.GET.get("warehouse")
        location = self.request.GET.get("location")

        if query:
            queryset = queryset.filter(
                Q(batch_number__icontains=query)
                | Q(product__name__icontains=query)
                | Q(product__sku__icontains=query)
            )
        if product:
            queryset = queryset.filter(product_id=product)
        if warehouse:
            queryset = queryset.filter(warehouse_id=warehouse)
        if location:
            queryset = queryset.filter(location_id=location)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        filtered_batches = context["batches"]
        context["product_totals"] = (
            filtered_batches.values("product__name", "product__sku")
            .annotate(usable=Sum("usable_quantity"))
            .order_by("product__name")
        )
        context["products"] = Product.objects.filter(is_active=True).order_by("name")
        context["warehouses"] = Warehouse.objects.filter(is_active=True).order_by("name")
        context["locations"] = Location.objects.filter(is_active=True).select_related("warehouse").order_by(
            "warehouse__name",
            "code",
        )
        context["selected_product"] = self.request.GET.get("product", "")
        context["selected_warehouse"] = self.request.GET.get("warehouse", "")
        context["selected_location"] = self.request.GET.get("location", "")
        context["q"] = self.request.GET.get("q", "")
        return context


class StockBatchCreateView(ReceivingMixin, CreateView):
    model = StockBatch
    fields = (
        "grn",
        "product",
        "warehouse",
        "location",
        "received_quantity",
        "damaged_quantity",
    )
    template_name = "inventory/stock_batch_form.html"
    success_url = reverse_lazy("inventory:stock_batch_list")

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        return super().form_valid(form)


class StockAdjustmentCreateView(ReceivingMixin, CreateView):
    model = StockAdjustment
    fields = ("batch", "quantity_change", "reason")
    template_name = "inventory/stock_adjustment_form.html"
    success_url = reverse_lazy("inventory:stock_batch_list")

    def form_valid(self, form):
        form.instance.adjusted_by = self.request.user
        return super().form_valid(form)


class OrderManagerMixin(RoleRequiredMixin):
    allowed_roles = (
        UserRole.ADMIN,
        UserRole.MANAGER,
    )


class OrderListView(OrderManagerMixin, ListView):
    model = CustomerOrder
    template_name = "inventory/order_list.html"
    context_object_name = "orders"

    def get_queryset(self):
        queryset = super().get_queryset().select_related("customer", "selling_entity")
        query = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "")
        if query:
            queryset = queryset.filter(
                Q(order_number__icontains=query)
                | Q(customer__name__icontains=query)
                | Q(selling_entity__name__icontains=query)
            )
        if status:
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = self.request.GET.get("q", "")
        context["selected_status"] = self.request.GET.get("status", "")
        context["statuses"] = CustomerOrder.Status.choices
        return context


class OrderCreateView(OrderManagerMixin, CreateView):
    model = CustomerOrder
    fields = ("order_number", "customer", "selling_entity")
    template_name = "inventory/order_form.html"
    success_url = reverse_lazy("inventory:order_list")

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        form.instance.status = CustomerOrder.Status.PENDING
        return super().form_valid(form)


class OrderDetailView(OrderManagerMixin, DetailView):
    model = CustomerOrder
    template_name = "inventory/order_detail.html"
    context_object_name = "order"


class OrderItemCreateView(OrderManagerMixin, CreateView):
    model = CustomerOrderItem
    fields = ("product", "quantity")
    template_name = "inventory/order_item_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.order = CustomerOrder.objects.get(pk=kwargs["order_id"])
        if self.order.status != CustomerOrder.Status.PENDING:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        form.instance.order = self.order
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("inventory:order_detail", kwargs={"pk": self.order.pk})


@login_required
@role_required(UserRole.ADMIN, UserRole.MANAGER)
def confirm_order(request, pk):
    from .services import (
        InsufficientStockError,
        OrderConfirmationError,
        confirm_order_fifo,
    )

    if request.method != "POST":
        raise PermissionDenied

    try:
        confirm_order_fifo(pk)
        messages.success(request, "Order confirmed and stock allocated using FIFO.")
    except (InsufficientStockError, OrderConfirmationError) as error:
        messages.error(request, str(error))

    return redirect("inventory:order_detail", pk=pk)


@login_required
@role_required(UserRole.ADMIN, UserRole.MANAGER)
def cancel_order(request, pk):
    if request.method != "POST":
        raise PermissionDenied

    from .services import OrderCancellationError, cancel_order as cancel_order_service

    try:
        cancellation = cancel_order_service(
            pk,
            request.POST.get("reason", ""),
            request.user,
        )
    except OrderCancellationError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f"Order {cancellation.order.order_number} cancelled.",
        )

    return redirect("inventory:order_detail", pk=pk)


class DispatchManagerMixin(RoleRequiredMixin):
    allowed_roles = (
        UserRole.ADMIN,
        UserRole.MANAGER,
        UserRole.WAREHOUSE_STAFF,
    )


class DispatchListView(DispatchManagerMixin, ListView):
    model = Dispatch
    template_name = "inventory/dispatch_list.html"
    context_object_name = "dispatches"


class DispatchCreateView(DispatchManagerMixin, CreateView):
    model = Dispatch
    fields = ("order", "dispatch_date", "vehicle_number")
    template_name = "inventory/dispatch_form.html"
    success_url = reverse_lazy("inventory:dispatch_list")

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["order"].queryset = CustomerOrder.objects.filter(
            status=CustomerOrder.Status.CONFIRMED,
        )
        return form

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        return super().form_valid(form)


class DispatchItemCreateView(DispatchManagerMixin, CreateView):
    model = DispatchItem
    fields = ("allocation", "delivered_quantity")
    template_name = "inventory/dispatch_item_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.dispatch_object = Dispatch.objects.get(pk=kwargs["dispatch_id"])
        if self.dispatch_object.status != Dispatch.Status.PENDING:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["allocation"].queryset = OrderBatchAllocation.objects.filter(
            order_item__order_id=self.dispatch_object.order_id,
        )
        return form

    def form_valid(self, form):
        form.instance.dispatch = self.dispatch_object
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("inventory:dispatch_list")


@login_required
@role_required(UserRole.ADMIN, UserRole.MANAGER)
def confirm_dispatch(request, pk):
    from .services import DispatchQuantityError, confirm_dispatch as confirm_dispatch_service

    if request.method != "POST":
        raise PermissionDenied

    try:
        confirm_dispatch_service(pk)
        messages.success(request, "Dispatch confirmed.")
    except DispatchQuantityError as error:
        messages.error(request, str(error))

    return redirect("inventory:dispatch_list")


class InvoiceListView(OrderManagerMixin, ListView):
    model = Invoice
    template_name = "inventory/invoice_list.html"
    context_object_name = "invoices"

    def get_queryset(self):
        queryset = super().get_queryset().select_related("selling_entity", "order")
        query = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "")
        if query:
            queryset = queryset.filter(
                Q(invoice_number__icontains=query)
                | Q(selling_entity__name__icontains=query)
                | Q(order__order_number__icontains=query)
            )
        if status:
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = self.request.GET.get("q", "")
        context["selected_status"] = self.request.GET.get("status", "")
        context["statuses"] = Invoice.Status.choices
        return context


@login_required
@role_required(UserRole.ADMIN, UserRole.MANAGER)
def generate_invoice(request, order_id):
    if request.method != "POST":
        raise PermissionDenied

    from .services import (
        InvoiceGenerationError,
        generate_invoice as generate_invoice_service,
    )

    try:
        invoice = generate_invoice_service(order_id, request.user)
    except InvoiceGenerationError as error:
        messages.error(request, str(error))
        return redirect("inventory:order_detail", pk=order_id)
    messages.success(request, f"Invoice {invoice.invoice_number} generated.")
    return redirect("inventory:invoice_list")


@login_required
@role_required(UserRole.ADMIN)
def cancel_invoice(request, pk):
    if request.method != "POST":
        raise PermissionDenied

    reason = request.POST.get("reason", "").strip()
    if not reason:
        messages.error(request, "Cancellation reason is required.")
        return redirect("inventory:invoice_list")

    from .services import cancel_invoice as cancel_invoice_service

    invoice = cancel_invoice_service(pk, reason, request.user)
    messages.success(request, f"Invoice {invoice.invoice_number} cancelled.")
    return redirect("inventory:invoice_list")
