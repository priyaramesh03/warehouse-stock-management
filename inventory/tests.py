from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from .models import (
    Category,
    Customer,
    GoodsReceiptNote,
    Location,
    Product,
    SellingEntity,
    Shipment,
    StockAdjustment,
    StockBatch,
    Supplier,
    CustomerOrder,
    CustomerOrderItem,
    OrderCancellation,
    OrderBatchAllocation,
    Dispatch,
    DispatchItem,
    Invoice,
    InvoiceCancellation,
    UserRole,
    Warehouse,
)
from .permissions import user_has_warehouse_permission


class AuthenticationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='warehouse_user',
            password='Secure-test-password-123',
        )

    def test_home_requires_login(self):
        response = self.client.get(reverse('inventory:home'))

        self.assertRedirects(response, f"{reverse('login')}?next={reverse('inventory:home')}")

    def test_user_can_login_and_logout(self):
        login_response = self.client.post(reverse('login'), {
            'username': self.user.username,
            'password': 'Secure-test-password-123',
        })

        self.assertRedirects(
            login_response,
            reverse('inventory:home'),
            fetch_redirect_response=False,
        )
        self.assertTrue('_auth_user_id' in self.client.session)

        logout_response = self.client.post(reverse('logout'))

        self.assertRedirects(logout_response, reverse('login'))
        self.assertFalse('_auth_user_id' in self.client.session)


class RoleBasedAccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin_user',
            password='Secure-test-password-123',
            is_superuser=True,
            is_staff=True,
        )
        self.manager = User.objects.create_user(
            username='manager_user',
            password='Secure-test-password-123',
        )
        self.manager.warehouse_profile.role = UserRole.MANAGER
        self.manager.warehouse_profile.save(update_fields=['role'])

        self.staff = User.objects.create_user(
            username='staff_user',
            password='Secure-test-password-123',
        )

    def login(self, user):
        self.client.force_login(user)

    def test_users_receive_profiles_and_default_staff_role(self):
        self.assertEqual(self.staff.warehouse_profile.role, UserRole.WAREHOUSE_STAFF)
        self.assertEqual(self.manager.warehouse_profile.role, UserRole.MANAGER)
        self.assertEqual(self.admin.warehouse_profile.role, UserRole.ADMIN)

    def test_admin_user_is_redirected_to_admin_dashboard(self):
        self.login(self.admin)
        response = self.client.get(reverse('inventory:home'))

        self.assertRedirects(response, reverse('inventory:admin_dashboard'))

    def test_staff_is_blocked_from_admin_and_manager_dashboards(self):
        self.login(self.staff)

        admin_response = self.client.get(reverse('inventory:admin_dashboard'))
        manager_response = self.client.get(reverse('inventory:manager_dashboard'))

        self.assertEqual(admin_response.status_code, 403)
        self.assertEqual(manager_response.status_code, 403)

    def test_manager_can_open_manager_but_not_admin_dashboard(self):
        self.login(self.manager)

        manager_response = self.client.get(reverse('inventory:manager_dashboard'))
        admin_response = self.client.get(reverse('inventory:admin_dashboard'))

        self.assertEqual(manager_response.status_code, 200)
        self.assertEqual(admin_response.status_code, 403)

    def test_staff_can_open_staff_dashboard(self):
        self.login(self.staff)
        response = self.client.get(reverse('inventory:staff_dashboard'))

        self.assertEqual(response.status_code, 200)

    def test_manager_and_admin_can_open_reports_but_staff_cannot(self):
        self.login(self.manager)
        manager_response = self.client.get(reverse('inventory:reports'))
        self.assertEqual(manager_response.status_code, 200)

        self.login(self.admin)
        admin_response = self.client.get(reverse('inventory:reports'))
        self.assertEqual(admin_response.status_code, 200)

        self.login(self.staff)
        staff_response = self.client.get(reverse('inventory:reports'))
        self.assertEqual(staff_response.status_code, 403)

    def test_role_permission_matrix(self):
        self.assertTrue(user_has_warehouse_permission(self.admin, 'manage_users'))
        self.assertFalse(user_has_warehouse_permission(self.manager, 'manage_users'))
        self.assertTrue(user_has_warehouse_permission(self.manager, 'view_reports'))
        self.assertTrue(user_has_warehouse_permission(self.staff, 'record_dispatches'))
        self.assertFalse(user_has_warehouse_permission(self.staff, 'manage_dispatches'))
        self.assertTrue(user_has_warehouse_permission(self.staff, 'receive_stock'))

    def test_staff_can_record_dispatch_but_cannot_confirm_it(self):
        self.login(self.staff)

        list_response = self.client.get(reverse('inventory:dispatch_list'))
        create_response = self.client.get(reverse('inventory:dispatch_create'))
        confirm_response = self.client.post(reverse('inventory:dispatch_confirm', args=[999]))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(create_response.status_code, 200)
        self.assertEqual(confirm_response.status_code, 403)

    def test_admin_area_is_limited_to_admin_role(self):
        self.login(self.manager)
        response = self.client.get(reverse('admin:index'))

        self.assertNotEqual(response.status_code, 200)


class SellingEntityTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='entity_admin',
            email='admin@example.com',
            password='Secure-test-password-123',
        )
        self.manager = User.objects.create_user(
            username='entity_manager',
            password='Secure-test-password-123',
        )
        self.manager.warehouse_profile.role = UserRole.MANAGER
        self.manager.warehouse_profile.save(update_fields=['role'])

    def test_admin_can_create_selling_entity(self):
        self.client.force_login(self.admin)

        response = self.client.post(reverse('inventory:selling_entity_create'), {
            'name': 'Main Retail Entity',
            'code': 'MRE',
            'address': '123 Warehouse Road',
            'tax_details': 'GST123',
            'invoice_prefix': 'MRE',
            'invoice_sequence': 1,
            'is_active': 'on',
        })

        self.assertRedirects(response, reverse('inventory:selling_entity_list'))
        self.assertTrue(SellingEntity.objects.filter(code='MRE').exists())

    def test_duplicate_code_is_rejected(self):
        SellingEntity.objects.create(
            name='Existing',
            code='DUP',
            address='Address',
            invoice_prefix='INV',
        )
        self.client.force_login(self.admin)

        response = self.client.post(reverse('inventory:selling_entity_create'), {
            'name': 'Duplicate',
            'code': 'DUP',
            'address': 'Another address',
            'invoice_prefix': 'NEW',
            'invoice_sequence': 1,
            'is_active': 'on',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(SellingEntity.objects.filter(code='DUP').count(), 1)

    def test_manager_cannot_access_selling_entity_management(self):
        self.client.force_login(self.manager)

        response = self.client.get(reverse('inventory:selling_entity_list'))

        self.assertEqual(response.status_code, 403)


class CategoryAndProductTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='master_admin',
            email='master@example.com',
            password='Secure-test-password-123',
        )
        self.manager = User.objects.create_user(
            username='master_manager',
            password='Secure-test-password-123',
        )
        self.manager.warehouse_profile.role = UserRole.MANAGER
        self.manager.warehouse_profile.save(update_fields=['role'])
        self.category = Category.objects.create(name='Electronics', code='ELEC')

    def test_admin_can_create_category_and_product(self):
        self.client.force_login(self.admin)

        category_response = self.client.post(reverse('inventory:category_create'), {
            'name': 'Furniture',
            'code': 'FURN',
            'is_active': 'on',
        })
        product_response = self.client.post(reverse('inventory:product_create'), {
            'category': self.category.pk,
            'name': 'Barcode Scanner',
            'sku': 'SCN-001',
            'hsn_code': '8471',
            'tax_rate': '18.00',
            'price': '12500.00',
            'reorder_level': 10,
            'barcode': 'BAR-SCN-001',
            'is_active': 'on',
        })

        self.assertRedirects(category_response, reverse('inventory:category_list'))
        self.assertRedirects(product_response, reverse('inventory:product_list'))
        self.assertTrue(Product.objects.filter(sku='SCN-001').exists())

    def test_duplicate_sku_and_barcode_are_rejected(self):
        Product.objects.create(
            category=self.category,
            name='Existing Product',
            sku='DUP-SKU',
            hsn_code='1234',
            tax_rate='18.00',
            price='100.00',
            reorder_level=5,
            barcode='DUP-BAR',
        )
        self.client.force_login(self.admin)

        response = self.client.post(reverse('inventory:product_create'), {
            'category': self.category.pk,
            'name': 'Duplicate Product',
            'sku': 'DUP-SKU',
            'hsn_code': '5678',
            'tax_rate': '18.00',
            'price': '200.00',
            'reorder_level': 5,
            'barcode': 'DUP-BAR',
            'is_active': 'on',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Product.objects.filter(sku='DUP-SKU').count(), 1)

    def test_manager_cannot_access_master_data_management(self):
        self.client.force_login(self.manager)

        category_response = self.client.get(reverse('inventory:category_list'))
        product_response = self.client.get(reverse('inventory:product_list'))

        self.assertEqual(category_response.status_code, 403)
        self.assertEqual(product_response.status_code, 403)


class SupplierAndCustomerTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='contacts_admin',
            email='contacts@example.com',
            password='Secure-test-password-123',
        )
        self.manager = User.objects.create_user(
            username='contacts_manager',
            password='Secure-test-password-123',
        )
        self.manager.warehouse_profile.role = UserRole.MANAGER
        self.manager.warehouse_profile.save(update_fields=['role'])

    def test_admin_can_create_supplier_and_customer(self):
        self.client.force_login(self.admin)

        supplier_response = self.client.post(reverse('inventory:supplier_create'), {
            'name': 'Global Supplies',
            'code': 'SUP-001',
            'contact_person': 'Ravi',
            'phone': '9876543210',
            'email': 'supplier@example.com',
            'address': 'Supplier address',
            'tax_details': 'GST-SUP',
            'is_active': 'on',
        })
        customer_response = self.client.post(reverse('inventory:customer_create'), {
            'name': 'Retail Customer',
            'code': 'CUS-001',
            'contact_person': 'Kumar',
            'phone': '9123456780',
            'email': 'customer@example.com',
            'address': 'Customer address',
            'tax_details': 'GST-CUS',
            'is_active': 'on',
        })

        self.assertRedirects(supplier_response, reverse('inventory:supplier_list'))
        self.assertRedirects(customer_response, reverse('inventory:customer_list'))
        self.assertTrue(Supplier.objects.filter(code='SUP-001').exists())
        self.assertTrue(Customer.objects.filter(code='CUS-001').exists())

    def test_duplicate_contact_codes_are_rejected(self):
        Supplier.objects.create(name='Existing Supplier', code='SUP-DUP')
        Customer.objects.create(name='Existing Customer', code='CUS-DUP')
        self.client.force_login(self.admin)

        supplier_response = self.client.post(reverse('inventory:supplier_create'), {
            'name': 'Duplicate Supplier',
            'code': 'SUP-DUP',
            'is_active': 'on',
        })
        customer_response = self.client.post(reverse('inventory:customer_create'), {
            'name': 'Duplicate Customer',
            'code': 'CUS-DUP',
            'is_active': 'on',
        })

        self.assertEqual(supplier_response.status_code, 200)
        self.assertEqual(customer_response.status_code, 200)

    def test_manager_cannot_access_supplier_or_customer_management(self):
        self.client.force_login(self.manager)

        supplier_response = self.client.get(reverse('inventory:supplier_list'))
        customer_response = self.client.get(reverse('inventory:customer_list'))

        self.assertEqual(supplier_response.status_code, 403)
        self.assertEqual(customer_response.status_code, 403)


class WarehouseAndLocationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='warehouse_admin',
            email='warehouse@example.com',
            password='Secure-test-password-123',
        )
        self.manager = User.objects.create_user(
            username='warehouse_manager',
            password='Secure-test-password-123',
        )
        self.manager.warehouse_profile.role = UserRole.MANAGER
        self.manager.warehouse_profile.save(update_fields=['role'])
        self.warehouse = Warehouse.objects.create(
            name='Main Warehouse',
            code='WH-001',
            address='Main warehouse address',
        )

    def test_admin_can_create_warehouse_and_location(self):
        self.client.force_login(self.admin)

        warehouse_response = self.client.post(reverse('inventory:warehouse_create'), {
            'name': 'Secondary Warehouse',
            'code': 'WH-002',
            'address': 'Secondary address',
            'is_active': 'on',
        })
        location_response = self.client.post(reverse('inventory:location_create'), {
            'warehouse': self.warehouse.pk,
            'code': 'A-01',
            'name': 'Rack A Bin 01',
            'is_active': 'on',
        })

        self.assertRedirects(warehouse_response, reverse('inventory:warehouse_list'))
        self.assertRedirects(location_response, reverse('inventory:location_list'))
        self.assertTrue(Location.objects.filter(code='A-01', warehouse=self.warehouse).exists())

    def test_duplicate_location_code_per_warehouse_is_rejected(self):
        Location.objects.create(
            warehouse=self.warehouse,
            code='A-01',
            name='Existing location',
        )
        self.client.force_login(self.admin)

        response = self.client.post(reverse('inventory:location_create'), {
            'warehouse': self.warehouse.pk,
            'code': 'A-01',
            'name': 'Duplicate location',
            'is_active': 'on',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Location.objects.filter(warehouse=self.warehouse, code='A-01').count(), 1)

    def test_manager_cannot_access_warehouse_or_location_management(self):
        self.client.force_login(self.manager)

        warehouse_response = self.client.get(reverse('inventory:warehouse_list'))
        location_response = self.client.get(reverse('inventory:location_list'))

        self.assertEqual(warehouse_response.status_code, 403)
        self.assertEqual(location_response.status_code, 403)


class ShipmentAndStockTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username='receiving_staff',
            password='Secure-test-password-123',
        )
        self.staff.warehouse_profile.role = UserRole.WAREHOUSE_STAFF
        self.staff.warehouse_profile.save(update_fields=['role'])
        self.supplier = Supplier.objects.create(name='Stock Supplier', code='SUP-STOCK')
        self.category = Category.objects.create(name='Stock Category', code='STOCK-CAT')
        self.product = Product.objects.create(
            category=self.category,
            name='Test Product',
            sku='TEST-SKU',
            hsn_code='1234',
            tax_rate='18.00',
            price='100.00',
            reorder_level=5,
        )
        self.warehouse = Warehouse.objects.create(name='Stock Warehouse', code='STOCK-WH')
        self.location = Location.objects.create(
            warehouse=self.warehouse,
            code='RACK-1',
            name='Rack 1',
        )

    def test_staff_can_create_shipment_grn_and_stock_batch(self):
        self.client.force_login(self.staff)

        shipment_response = self.client.post(reverse('inventory:shipment_create'), {
            'supplier': self.supplier.pk,
            'reference_number': 'SHIP-001',
            'shipment_date': '2026-12-24',
            'status': 'PENDING',
        })
        shipment = Shipment.objects.get(reference_number='SHIP-001')
        grn_response = self.client.post(reverse('inventory:grn_create'), {
            'shipment': shipment.pk,
            'grn_number': 'GRN-001',
        })
        grn = GoodsReceiptNote.objects.get(grn_number='GRN-001')
        batch_response = self.client.post(reverse('inventory:stock_batch_create'), {
            'grn': grn.pk,
            'product': self.product.pk,
            'warehouse': self.warehouse.pk,
            'location': self.location.pk,
            'received_quantity': 20,
            'damaged_quantity': 3,
        })

        self.assertRedirects(shipment_response, reverse('inventory:shipment_list'))
        self.assertRedirects(grn_response, reverse('inventory:shipment_list'))
        self.assertRedirects(batch_response, reverse('inventory:stock_batch_list'))

        batch = StockBatch.objects.get(grn=grn)
        self.assertEqual(batch.usable_quantity, 17)
        self.assertTrue(batch.batch_number.startswith('BATCH-'))
        self.assertEqual(batch.created_by, self.staff)

    def test_damaged_quantity_cannot_exceed_received_quantity(self):
        shipment = Shipment.objects.create(
            supplier=self.supplier,
            reference_number='SHIP-002',
        )
        grn = GoodsReceiptNote.objects.create(
            shipment=shipment,
            grn_number='GRN-002',
            received_by=self.staff,
        )
        batch = StockBatch(
            grn=grn,
            product=self.product,
            warehouse=self.warehouse,
            location=self.location,
            received_quantity=5,
            damaged_quantity=6,
            created_by=self.staff,
        )

        with self.assertRaises(ValidationError):
            batch.full_clean()

    def test_stock_adjustment_updates_usable_quantity_and_preserves_audit(self):
        shipment = Shipment.objects.create(
            supplier=self.supplier,
            reference_number='SHIP-003',
        )
        grn = GoodsReceiptNote.objects.create(
            shipment=shipment,
            grn_number='GRN-003',
            received_by=self.staff,
        )
        batch = StockBatch.objects.create(
            grn=grn,
            product=self.product,
            warehouse=self.warehouse,
            location=self.location,
            received_quantity=10,
            damaged_quantity=2,
            created_by=self.staff,
        )

        adjustment = StockAdjustment(
            batch=batch,
            quantity_change=-3,
            reason='Cycle count correction',
            adjusted_by=self.staff,
        )
        adjustment.full_clean()
        adjustment.save()

        batch.refresh_from_db()
        self.assertEqual(batch.usable_quantity, 5)
        self.assertEqual(StockAdjustment.objects.count(), 1)

        adjustment.reason = "Updated cycle count note"
        with self.assertRaises(ValidationError):
            adjustment.save()

        from .services import reverse_stock_adjustment

        reversal = reverse_stock_adjustment(
            adjustment.pk,
            "Corrected cycle count",
            self.staff,
        )
        batch.refresh_from_db()
        self.assertEqual(batch.usable_quantity, 8)
        self.assertEqual(reversal.quantity_change, 3)
        self.assertEqual(reversal.reversal_of, adjustment)

    def test_stock_adjustment_cannot_make_usable_quantity_negative(self):
        shipment = Shipment.objects.create(
            supplier=self.supplier,
            reference_number='SHIP-NEG',
        )
        grn = GoodsReceiptNote.objects.create(
            shipment=shipment,
            grn_number='GRN-NEG',
            received_by=self.staff,
        )
        batch = StockBatch.objects.create(
            grn=grn,
            product=self.product,
            warehouse=self.warehouse,
            location=self.location,
            received_quantity=2,
            damaged_quantity=0,
            created_by=self.staff,
        )

        adjustment = StockAdjustment(
            batch=batch,
            quantity_change=-3,
            reason='Invalid cycle count correction',
            adjusted_by=self.staff,
        )

        with self.assertRaises(ValidationError):
            adjustment.save()

        batch.refresh_from_db()
        self.assertEqual(batch.usable_quantity, 2)
        self.assertFalse(StockAdjustment.objects.filter(batch=batch).exists())

    def test_unrelated_batch_save_does_not_restore_allocated_quantity(self):
        shipment = Shipment.objects.create(
            supplier=self.supplier,
            reference_number='SHIP-RESET',
        )
        grn = GoodsReceiptNote.objects.create(
            shipment=shipment,
            grn_number='GRN-RESET',
            received_by=self.staff,
        )
        batch = StockBatch.objects.create(
            grn=grn,
            product=self.product,
            warehouse=self.warehouse,
            location=self.location,
            received_quantity=100,
            damaged_quantity=0,
            created_by=self.staff,
        )
        batch.usable_quantity = 40
        batch.save(update_fields=["usable_quantity"])
        batch.location = self.location
        batch.save()
        batch.refresh_from_db()
        self.assertEqual(batch.usable_quantity, 40)

    def test_received_and_damaged_quantities_cannot_be_edited_directly(self):
        shipment = Shipment.objects.create(
            supplier=self.supplier,
            reference_number='SHIP-IMMUTABLE',
        )
        grn = GoodsReceiptNote.objects.create(
            shipment=shipment,
            grn_number='GRN-IMMUTABLE',
            received_by=self.staff,
        )
        batch = StockBatch.objects.create(
            grn=grn,
            product=self.product,
            warehouse=self.warehouse,
            location=self.location,
            received_quantity=20,
            damaged_quantity=2,
            created_by=self.staff,
        )
        batch.received_quantity = 30
        with self.assertRaises(ValidationError):
            batch.save()

    def test_stock_view_filters_by_product_warehouse_and_location(self):
        shipment = Shipment.objects.create(
            supplier=self.supplier,
            reference_number='SHIP-004',
        )
        grn = GoodsReceiptNote.objects.create(
            shipment=shipment,
            grn_number='GRN-004',
            received_by=self.staff,
        )
        StockBatch.objects.create(
            grn=grn,
            product=self.product,
            warehouse=self.warehouse,
            location=self.location,
            received_quantity=12,
            damaged_quantity=2,
            created_by=self.staff,
        )
        self.client.force_login(self.staff)

        response = self.client.get(reverse('inventory:stock_batch_list'), {
            'product': self.product.pk,
            'warehouse': self.warehouse.pk,
            'location': self.location.pk,
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'TEST-SKU')
        self.assertContains(response, 'STOCK-WH')
        self.assertContains(response, 'RACK-1')
        self.assertContains(response, '10 units')

    def test_received_stock_is_not_assigned_to_a_selling_entity(self):
        stock_batch_fields = {
            field.name for field in StockBatch._meta.get_fields()
        }

        self.assertNotIn('selling_entity', stock_batch_fields)
        self.assertNotIn('entity', stock_batch_fields)


class OrderFifoTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            username='order_manager',
            password='Secure-test-password-123',
        )
        self.manager.warehouse_profile.role = UserRole.MANAGER
        self.manager.warehouse_profile.save(update_fields=['role'])
        self.customer = Customer.objects.create(name='FIFO Customer', code='FIFO-CUS')
        self.entity = SellingEntity.objects.create(
            name='FIFO Entity',
            code='FIFO-ENT',
            address='Entity address',
            invoice_prefix='FIFO',
        )
        self.category = Category.objects.create(name='FIFO Category', code='FIFO-CAT')
        self.product = Product.objects.create(
            category=self.category,
            name='FIFO Product',
            sku='FIFO-SKU',
            hsn_code='1234',
            tax_rate='18.00',
            price='500.00',
            reorder_level=1,
        )
        self.supplier = Supplier.objects.create(name='FIFO Supplier', code='FIFO-SUP')
        self.warehouse_one = Warehouse.objects.create(name='Warehouse One', code='FIFO-W1')
        self.warehouse_two = Warehouse.objects.create(name='Warehouse Two', code='FIFO-W2')
        self.location_one = Location.objects.create(
            warehouse=self.warehouse_one,
            code='R1',
            name='Rack 1',
        )
        self.location_two = Location.objects.create(
            warehouse=self.warehouse_two,
            code='R2',
            name='Rack 2',
        )
        shipment = Shipment.objects.create(
            supplier=self.supplier,
            reference_number='FIFO-SHIP',
        )
        self.grn = GoodsReceiptNote.objects.create(
            shipment=shipment,
            grn_number='FIFO-GRN',
            received_by=self.manager,
        )

    def create_batch(self, quantity, location, age_offset=0):
        return StockBatch.objects.create(
            grn=self.grn,
            product=self.product,
            warehouse=location.warehouse,
            location=location,
            received_quantity=quantity,
            damaged_quantity=0,
            received_at=timezone.now() - timedelta(days=age_offset),
            created_by=self.manager,
        )

    def create_order(self, quantity):
        order = CustomerOrder.objects.create(
            order_number=f'ORDER-{quantity}',
            customer=self.customer,
            selling_entity=self.entity,
            created_by=self.manager,
        )
        item = CustomerOrderItem.objects.create(
            order=order,
            product=self.product,
            quantity=quantity,
        )
        return order, item

    def test_fifo_allocates_across_oldest_batches(self):
        from .services import confirm_order_fifo

        older = self.create_batch(10, self.location_one, age_offset=10)
        newer = self.create_batch(10, self.location_two, age_offset=1)
        order, item = self.create_order(12)

        confirm_order_fifo(order.pk)
        order.refresh_from_db()
        older.refresh_from_db()
        newer.refresh_from_db()

        allocations = list(
            OrderBatchAllocation.objects.filter(order_item=item).order_by("allocated_at")
        )
        allocated_by_batch = {allocation.batch_id: allocation.quantity for allocation in allocations}

        self.assertEqual(order.status, CustomerOrder.Status.CONFIRMED)
        self.assertEqual(allocated_by_batch, {older.pk: 10, newer.pk: 2})
        self.assertEqual(older.usable_quantity, 0)
        self.assertEqual(newer.usable_quantity, 8)

    def test_insufficient_stock_keeps_order_pending(self):
        from .services import InsufficientStockError, confirm_order_fifo

        self.create_batch(5, self.location_one)
        order, item = self.create_order(6)

        with self.assertRaises(InsufficientStockError):
            confirm_order_fifo(order.pk)

        order.refresh_from_db()
        self.assertEqual(order.status, CustomerOrder.Status.PENDING)
        self.assertFalse(OrderBatchAllocation.objects.filter(order_item=item).exists())

    def test_empty_order_cannot_be_confirmed(self):
        from .services import OrderConfirmationError, confirm_order_fifo

        order, _ = self.create_order(1)
        order.items.all().delete()

        with self.assertRaises(OrderConfirmationError):
            confirm_order_fifo(order.pk)

    def test_confirmed_order_cannot_receive_more_items(self):
        from .services import confirm_order_fifo

        self.create_batch(5, self.location_one)
        order, _ = self.create_order(5)
        confirm_order_fifo(order.pk)

        with self.assertRaises(ValidationError):
            CustomerOrderItem.objects.create(
                order=order,
                product=self.product,
                quantity=1,
            )

    def test_manager_can_cancel_pending_order_with_audit(self):
        batch = self.create_batch(5, self.location_one)
        order, _ = self.create_order(3)
        self.client.force_login(self.manager)

        response = self.client.post(
            reverse("inventory:order_cancel", kwargs={"pk": order.pk}),
            {"reason": "Customer requested cancellation"},
        )

        self.assertRedirects(
            response,
            reverse("inventory:order_detail", kwargs={"pk": order.pk}),
        )
        order.refresh_from_db()
        batch.refresh_from_db()
        cancellation = OrderCancellation.objects.get(order=order)
        self.assertEqual(order.status, CustomerOrder.Status.CANCELLED)
        self.assertEqual(cancellation.reason, "Customer requested cancellation")
        self.assertEqual(cancellation.cancelled_by, self.manager)
        self.assertEqual(batch.usable_quantity, 5)
        self.assertNotContains(
            self.client.get(reverse("inventory:order_detail", kwargs={"pk": order.pk})),
            "Cancel pending order",
        )

        with self.assertRaises(ValidationError):
            CustomerOrderItem.objects.create(
                order=order,
                product=self.product,
                quantity=1,
            )

    def test_cancellation_requires_reason_and_manager_role(self):
        order, _ = self.create_order(1)
        self.client.force_login(self.manager)

        response = self.client.post(
            reverse("inventory:order_cancel", kwargs={"pk": order.pk}),
            {"reason": "   "},
        )
        self.assertRedirects(
            response,
            reverse("inventory:order_detail", kwargs={"pk": order.pk}),
        )
        order.refresh_from_db()
        self.assertEqual(order.status, CustomerOrder.Status.PENDING)
        self.assertFalse(OrderCancellation.objects.filter(order=order).exists())

        staff = User.objects.create_user(
            username="cancellation_staff",
            password="Secure-test-password-123",
        )
        self.client.force_login(staff)
        denied_response = self.client.post(
            reverse("inventory:order_cancel", kwargs={"pk": order.pk}),
            {"reason": "Not authorized"},
        )
        self.assertEqual(denied_response.status_code, 403)

    def test_confirmed_order_cannot_be_cancelled(self):
        from .services import (
            OrderCancellationError,
            cancel_order,
            confirm_order_fifo,
        )

        batch = self.create_batch(5, self.location_one)
        order, _ = self.create_order(3)
        confirm_order_fifo(order.pk)

        with self.assertRaises(OrderCancellationError):
            cancel_order(order.pk, "Too late", self.manager)

        order.refresh_from_db()
        batch.refresh_from_db()
        self.assertEqual(order.status, CustomerOrder.Status.CONFIRMED)
        self.assertEqual(batch.usable_quantity, 2)
        self.assertFalse(OrderCancellation.objects.filter(order=order).exists())

    def test_manager_can_create_and_confirm_order(self):
        self.create_batch(12, self.location_one)
        self.client.force_login(self.manager)

        create_response = self.client.post(reverse('inventory:order_create'), {
            'order_number': 'WEB-ORDER-1',
            'customer': self.customer.pk,
            'selling_entity': self.entity.pk,
        })
        order = CustomerOrder.objects.get(order_number='WEB-ORDER-1')
        item_response = self.client.post(
            reverse('inventory:order_item_create', kwargs={'order_id': order.pk}),
            {'product': self.product.pk, 'quantity': 12},
        )
        confirm_response = self.client.post(
            reverse('inventory:order_confirm', kwargs={'pk': order.pk})
        )

        self.assertRedirects(create_response, reverse('inventory:order_list'))
        self.assertRedirects(
            item_response,
            reverse('inventory:order_detail', kwargs={'pk': order.pk}),
        )
        self.assertRedirects(
            confirm_response,
            reverse('inventory:order_detail', kwargs={'pk': order.pk}),
        )
        order.refresh_from_db()
        self.assertEqual(order.status, CustomerOrder.Status.CONFIRMED)
        late_item_response = self.client.post(
            reverse('inventory:order_item_create', kwargs={'order_id': order.pk}),
            {'product': self.product.pk, 'quantity': 1},
        )
        self.assertEqual(late_item_response.status_code, 403)


class DispatchAndInvoiceTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            username='dispatch_manager',
            password='Secure-test-password-123',
        )
        self.manager.warehouse_profile.role = UserRole.MANAGER
        self.manager.warehouse_profile.save(update_fields=['role'])
        self.customer = Customer.objects.create(name='Dispatch Customer', code='DISP-CUS')
        self.entity = SellingEntity.objects.create(
            name='Dispatch Entity',
            code='DISP-ENT',
            address='Dispatch address',
            tax_details='GST-DISP',
            invoice_prefix='DISP',
            invoice_sequence=1,
        )
        self.category = Category.objects.create(name='Dispatch Category', code='DISP-CAT')
        self.product = Product.objects.create(
            category=self.category,
            name='Dispatch Product',
            sku='DISP-SKU',
            hsn_code='1234',
            tax_rate='18.00',
            price='100.00',
        )
        self.supplier = Supplier.objects.create(name='Dispatch Supplier', code='DISP-SUP')
        self.warehouse = Warehouse.objects.create(name='Dispatch Warehouse', code='DISP-WH')
        self.location = Location.objects.create(
            warehouse=self.warehouse,
            code='DISP-R1',
            name='Dispatch Rack',
        )
        shipment = Shipment.objects.create(
            supplier=self.supplier,
            reference_number='DISP-SHIP',
        )
        grn = GoodsReceiptNote.objects.create(
            shipment=shipment,
            grn_number='DISP-GRN',
            received_by=self.manager,
        )
        self.batch = StockBatch.objects.create(
            grn=grn,
            product=self.product,
            warehouse=self.warehouse,
            location=self.location,
            received_quantity=20,
            damaged_quantity=0,
            created_by=self.manager,
        )
        self.order = CustomerOrder.objects.create(
            order_number='DISP-ORDER',
            customer=self.customer,
            selling_entity=self.entity,
            created_by=self.manager,
        )
        self.order_item = CustomerOrderItem.objects.create(
            order=self.order,
            product=self.product,
            quantity=5,
        )
        self.allocation = OrderBatchAllocation.objects.create(
            order_item=self.order_item,
            batch=self.batch,
            quantity=5,
        )
        self.batch.usable_quantity = 15
        self.batch.save(update_fields=['usable_quantity'])
        self.order.status = CustomerOrder.Status.CONFIRMED
        self.order.save(update_fields=['status'])

    def test_dispatch_confirmed_and_delivered_quantity_cannot_exceed_allocation(self):
        dispatch = Dispatch.objects.create(
            order=self.order,
            vehicle_number='TN-01-1234',
            created_by=self.manager,
        )
        dispatch_item = DispatchItem.objects.create(
            dispatch=dispatch,
            allocation=self.allocation,
            delivered_quantity=5,
        )

        from .services import confirm_dispatch

        confirmed = confirm_dispatch(dispatch.pk)

        self.assertEqual(confirmed.status, Dispatch.Status.CONFIRMED)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.usable_quantity, 15)
        dispatch_item.delivered_quantity = 4
        with self.assertRaises(ValidationError):
            dispatch_item.save()

        invalid_dispatch = Dispatch.objects.create(
            order=CustomerOrder.objects.create(
                order_number='DISP-INVALID',
                customer=self.customer,
                selling_entity=self.entity,
                status=CustomerOrder.Status.CONFIRMED,
                created_by=self.manager,
            ),
            vehicle_number='TN-02-5678',
            created_by=self.manager,
        )
        invalid_item = DispatchItem(
            dispatch=invalid_dispatch,
            allocation=self.allocation,
            delivered_quantity=6,
        )
        with self.assertRaises(ValidationError):
            invalid_item.full_clean()

        empty_dispatch = Dispatch.objects.create(
            order=CustomerOrder.objects.create(
                order_number='DISP-EMPTY',
                customer=self.customer,
                selling_entity=self.entity,
                status=CustomerOrder.Status.CONFIRMED,
                created_by=self.manager,
            ),
            vehicle_number='TN-03-9999',
            created_by=self.manager,
        )
        from .services import DispatchQuantityError

        with self.assertRaises(DispatchQuantityError):
            confirm_dispatch(empty_dispatch.pk)

        mismatched_order = CustomerOrder.objects.create(
            order_number='DISP-MISMATCH',
            customer=self.customer,
            selling_entity=self.entity,
            status=CustomerOrder.Status.CONFIRMED,
            created_by=self.manager,
        )
        mismatched_dispatch = Dispatch.objects.create(
            order=mismatched_order,
            vehicle_number='TN-04-2468',
            created_by=self.manager,
        )
        DispatchItem.objects.create(
            dispatch=mismatched_dispatch,
            allocation=self.allocation,
            delivered_quantity=5,
        )

        with self.assertRaises(DispatchQuantityError):
            confirm_dispatch(mismatched_dispatch.pk)

    def test_invoice_uses_entity_sequence_and_cancellation_is_audited(self):
        from .services import cancel_invoice, generate_invoice

        invoice = generate_invoice(self.order.pk, self.manager)

        self.assertEqual(invoice.invoice_number, 'DISP-1')
        self.assertEqual(invoice.selling_entity, self.entity)
        self.assertEqual(invoice.amount, Decimal('500.00'))
        self.assertEqual(invoice.tax_amount, Decimal('90.00'))
        self.assertTrue(invoice.pdf_file)
        self.assertTrue(invoice.pdf_file.name.endswith('.pdf'))

        cancel_invoice(invoice.pk, 'Customer cancelled', self.manager)
        invoice.refresh_from_db()

        self.assertEqual(invoice.status, Invoice.Status.CANCELLED)
        self.assertEqual(invoice.cancellation.reason, 'Customer cancelled')
        self.assertEqual(InvoiceCancellation.objects.count(), 1)
        self.entity.refresh_from_db()
        self.assertEqual(self.entity.invoice_sequence, 2)

    def test_invoice_uses_confirmed_order_price_snapshot(self):
        from .services import generate_invoice

        self.product.price = Decimal("999.00")
        self.product.tax_rate = Decimal("25.00")
        self.product.save(update_fields=["price", "tax_rate"])

        invoice = generate_invoice(self.order.pk, self.manager)

        self.assertEqual(invoice.amount, Decimal("500.00"))
        self.assertEqual(invoice.tax_amount, Decimal("90.00"))

    def test_partial_full_dispatch_is_rejected(self):
        dispatch = Dispatch.objects.create(
            order=self.order,
            vehicle_number='TN-PARTIAL-1234',
            created_by=self.manager,
        )
        DispatchItem.objects.create(
            dispatch=dispatch,
            allocation=self.allocation,
            delivered_quantity=3,
        )
        from .services import DispatchQuantityError, confirm_dispatch

        with self.assertRaises(DispatchQuantityError):
            confirm_dispatch(dispatch.pk)

    def test_invoice_rejects_pending_or_unallocated_orders(self):
        from .services import InvoiceGenerationError, generate_invoice

        pending_order = CustomerOrder.objects.create(
            order_number='PENDING-INVOICE',
            customer=self.customer,
            selling_entity=self.entity,
            created_by=self.manager,
        )
        CustomerOrderItem.objects.create(
            order=pending_order,
            product=self.product,
            quantity=1,
        )
        with self.assertRaises(InvoiceGenerationError):
            generate_invoice(pending_order.pk, self.manager)

        unallocated_order = CustomerOrder.objects.create(
            order_number='UNALLOCATED-INVOICE',
            customer=self.customer,
            selling_entity=self.entity,
            created_by=self.manager,
        )
        unallocated_item = CustomerOrderItem.objects.create(
            order=unallocated_order,
            product=self.product,
            quantity=1,
        )
        unallocated_order.status = CustomerOrder.Status.CONFIRMED
        unallocated_order.save(update_fields=['status'])
        with self.assertRaises(InvoiceGenerationError):
            generate_invoice(unallocated_order.pk, self.manager)
        self.assertFalse(Invoice.objects.filter(order=unallocated_order).exists())
        self.assertFalse(unallocated_item.allocations.exists())

    def test_invoice_sequences_are_independent_for_each_selling_entity(self):
        from .services import generate_invoice

        other_entity = SellingEntity.objects.create(
            name='Other Dispatch Entity',
            code='OTHER-DISP',
            address='Other address',
            invoice_prefix='OTHER',
            invoice_sequence=7,
        )
        other_order = CustomerOrder.objects.create(
            order_number='OTHER-DISP-ORDER',
            customer=self.customer,
            selling_entity=other_entity,
            created_by=self.manager,
        )
        other_item = CustomerOrderItem.objects.create(
            order=other_order,
            product=self.product,
            quantity=2,
        )
        OrderBatchAllocation.objects.create(
            order_item=other_item,
            batch=self.batch,
            quantity=2,
        )
        other_order.status = CustomerOrder.Status.CONFIRMED
        other_order.save(update_fields=['status'])

        invoice = generate_invoice(other_order.pk, self.manager)

        self.assertEqual(invoice.invoice_number, 'OTHER-7')
        other_entity.refresh_from_db()
        self.assertEqual(other_entity.invoice_sequence, 8)
        self.entity.refresh_from_db()
        self.assertEqual(self.entity.invoice_sequence, 1)


class OptionalFeatureTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='optional_admin',
            password='Secure-test-password-123',
        )
        self.admin.warehouse_profile.role = UserRole.ADMIN
        self.admin.warehouse_profile.save(update_fields=['role'])
        self.category = Category.objects.create(
            name='Optional Category',
            code='OPTIONAL-CAT',
        )
        self.product = Product.objects.create(
            category=self.category,
            name='Scannable Widget',
            sku='SCAN-001',
            hsn_code='1234',
            tax_rate='18.00',
            price='25.00',
            barcode='8901234567890',
        )

    def test_product_search_matches_name_sku_and_barcode(self):
        self.client.force_login(self.admin)

        by_name = self.client.get(reverse('inventory:product_list'), {'q': 'Scannable'})
        by_sku = self.client.get(reverse('inventory:product_list'), {'q': 'SCAN-001'})
        by_barcode = self.client.get(reverse('inventory:product_list'), {'q': '890123'})

        self.assertContains(by_name, 'Scannable Widget')
        self.assertContains(by_sku, 'Scannable Widget')
        self.assertContains(by_barcode, 'Scannable Widget')

    def test_barcode_lookup_finds_product_and_reports_missing_barcode(self):
        self.client.force_login(self.admin)

        found = self.client.get(reverse('inventory:barcode_lookup'), {
            'barcode': '8901234567890',
        })
        missing = self.client.get(reverse('inventory:barcode_lookup'), {
            'barcode': 'NOT-IN-SYSTEM',
        })

        self.assertContains(found, 'Scannable Widget')
        self.assertContains(found, '8901234567890')
        self.assertContains(missing, 'No product found')

    def test_zero_stock_product_is_included_in_low_stock_report(self):
        self.product.reorder_level = 5
        self.product.save(update_fields=["reorder_level"])
        self.client.force_login(self.admin)

        response = self.client.get(reverse('inventory:reports'))

        self.assertContains(response, 'Scannable Widget')
        self.assertContains(response, '0 available')

    def test_reports_export_returns_excel_workbook(self):
        from openpyxl import load_workbook

        self.client.force_login(self.admin)
        response = self.client.get(reverse('inventory:reports_export'))

        self.assertEqual(
            response['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        self.assertIn('warehouse_report.xlsx', response['Content-Disposition'])
        workbook = load_workbook(BytesIO(response.content))
        self.assertIn('Warehouse Stock', workbook.sheetnames)
        self.assertIn('Low Stock', workbook.sheetnames)
