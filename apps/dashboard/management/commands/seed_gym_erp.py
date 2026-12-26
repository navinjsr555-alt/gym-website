import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance.models import Attendance
from apps.billing.models import Payment
from apps.members.models import Member, MembershipPlan
from apps.store.models import Category, Order, OrderItem, Product, ProductVariant, StockMovement


FIRST_NAMES = [
    "Aarav", "Priya", "Rohan", "Ananya", "Vikram", "Neha", "Karthik", "Sneha",
    "Arjun", "Divya", "Siddharth", "Pooja", "Rahul", "Kavya", "Aditya", "Meera",
    "Nikhil", "Ishita", "Varun", "Tanvi", "Harsh", "Riya", "Manish", "Shreya",
]
LAST_NAMES = [
    "Sharma", "Patel", "Verma", "Nair", "Reddy", "Iyer", "Gupta", "Mehta",
    "Joshi", "Rao", "Kulkarni", "Desai", "Singh", "Kapoor", "Menon", "Bhat",
]


class Command(BaseCommand):
    help = "Seed sample plans, accounts, members, attendance, payments, and supplement store inventory."

    def add_arguments(self, parser):
        parser.add_argument("--members", type=int, default=40, help="Total dummy members to ensure exist (default: 40)")

    @transaction.atomic
    def handle(self, *args, **options):
        today = timezone.localdate()
        rng = random.Random(42)

        # 1. Users (Admin, Staff, Demo Member)
        admin_user, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@akashfitness.local",
                "first_name": "Raj",
                "last_name": "Owner",
                "phone": "+91 98765 00001",
                "role": User.Role.ADMIN,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            admin_user.set_password("admin12345")
            admin_user.save()

        staff_user, created = User.objects.get_or_create(
            username="staff",
            defaults={
                "email": "reception@akashfitness.local",
                "first_name": "Maya",
                "last_name": "Desk",
                "phone": "+91 98765 00002",
                "role": User.Role.STAFF,
                "is_staff": True,
            },
        )
        if created:
            staff_user.set_password("staff12345")
            staff_user.save()

        member_user, created = User.objects.get_or_create(
            username="member",
            defaults={
                "email": "aarav.sharma@example.com",
                "first_name": "Aarav",
                "last_name": "Sharma",
                "phone": "+91 98450 11111",
                "role": User.Role.MEMBER,
            },
        )
        if created:
            member_user.set_password("member12345")
            member_user.save()

        # 2. Membership Plans
        plan_specs = [
            ("Monthly Plan", 30, Decimal("1000.00"), "Full gym floor, cardio zone, and locker access. New admissions pay a one-time ₹1,000 admission fee.", 1),
            ("Quarterly Strength", 90, Decimal("2800.00"), "90 days access + 1 body assessment.", 2),
            ("Half-Yearly Pro", 180, Decimal("5400.00"), "6-month plan with nutrition consultation.", 3),
            ("Annual Elite", 365, Decimal("9999.00"), "All-access annual membership + priority PT booking.", 4),
        ]
        plans = []
        for name, days, price, desc, order in plan_specs:
            plan, _ = MembershipPlan.objects.get_or_create(
                name=name,
                defaults={
                    "duration_days": days,
                    "price": price,
                    "description": desc,
                    "display_order": order,
                    "is_active": True,
                },
            )
            plans.append(plan)

        # 3. Demo Linked Member
        demo_member, _ = Member.objects.get_or_create(
            user=member_user,
            defaults={
                "full_name": "Aarav Sharma",
                "email": "aarav.sharma@example.com",
                "phone": "+91 98450 11111",
                "gender": Member.Gender.MALE,
                "emergency_contact_name": "Suresh Sharma",
                "emergency_contact_phone": "+91 98450 11112",
                "join_date": today - timedelta(days=85),
                "plan": plans[1],
                "start_date": today - timedelta(days=85),
                "expiry_date": today + timedelta(days=5),  # Expiring soon so demo shows renewal flow!
                "notes": "Demo member portal account.",
            },
        )

        # 4. Dummy Members
        target_count = max(1, options["members"])
        existing_count = Member.objects.count()
        created_members = [demo_member]
        for idx in range(existing_count, target_count):
            fn = rng.choice(FIRST_NAMES)
            ln = rng.choice(LAST_NAMES)
            plan = rng.choice(plans)
            bucket = idx % 10
            if bucket in {0, 1, 2, 3, 4, 5}:
                # Active
                rem = rng.randint(12, 160)
                expiry = today + timedelta(days=rem)
                start = expiry - timedelta(days=plan.duration_days)
                suspended = False
            elif bucket in {6, 7}:
                # Expiring soon (1-7 days)
                rem = rng.randint(1, 7)
                expiry = today + timedelta(days=rem)
                start = expiry - timedelta(days=plan.duration_days)
                suspended = False
            elif bucket == 8:
                # Expired
                ago = rng.randint(2, 45)
                expiry = today - timedelta(days=ago)
                start = expiry - timedelta(days=plan.duration_days)
                suspended = False
            else:
                # Suspended
                expiry = today + timedelta(days=25)
                start = today - timedelta(days=plan.duration_days - 25)
                suspended = True

            m = Member.objects.create(
                full_name=f"{fn} {ln}",
                email=f"{fn.lower()}.{ln.lower()}.{idx}@example.com",
                phone=f"+91 98{rng.randint(100, 999)} {rng.randint(10000, 99999)}",
                gender=rng.choice([Member.Gender.MALE, Member.Gender.FEMALE]),
                emergency_contact_name=f"{rng.choice(FIRST_NAMES)} {ln}",
                emergency_contact_phone=f"+91 97{rng.randint(100, 999)} {rng.randint(10000, 99999)}",
                join_date=min(start, today),
                plan=plan,
                start_date=start,
                expiry_date=expiry,
                is_suspended=suspended,
            )
            created_members.append(m)

        all_members = list(Member.objects.select_related("plan").all()[:50])

        # 5. Payments (Approved + Pending QR queue)
        if Payment.objects.count() == 0:
            for i, m in enumerate(all_members[:12]):
                plan = m.plan or plans[0]
                Payment.objects.create(
                    member=m,
                    plan=plan,
                    amount=plan.price,
                    method=Payment.Method.CASH if i % 3 == 0 else Payment.Method.UPI_QR,
                    payment_type=Payment.PaymentType.RENEWAL,
                    status=Payment.Status.APPROVED,
                    utr_reference=f"SEEDUTR{100000 + i}" if i % 3 != 0 else "",
                    applied_start_date=m.start_date,
                    applied_expiry_date=m.expiry_date,
                    verified_by=admin_user,
                    verified_at=timezone.now() - timedelta(days=rng.randint(1, 12)),
                    paid_at=timezone.now() - timedelta(days=rng.randint(1, 12)),
                )

            # Pending QR Renewal Requests
            for j, m in enumerate(all_members[:3]):
                plan = plans[(j + 1) % len(plans)]
                Payment.objects.create(
                    member=m,
                    plan=plan,
                    amount=plan.price,
                    method=Payment.Method.UPI_QR,
                    payment_type=Payment.PaymentType.RENEWAL,
                    status=Payment.Status.PENDING,
                    utr_reference=f"4321987600{j + 10}",
                    notes="Paid via PhonePe QR at front desk.",
                    paid_at=timezone.now() - timedelta(hours=j * 3 + 1),
                )

        # 6. Today's Attendance Logs
        if Attendance.objects.filter(check_in_at__date=today).count() == 0:
            now = timezone.now()
            for idx, m in enumerate(all_members[:8]):
                in_time = now - timedelta(minutes=idx * 22 + 15)
                out_time = in_time + timedelta(minutes=65) if idx >= 4 else None
                Attendance.objects.create(
                    member=m,
                    check_in_at=in_time,
                    check_out_at=out_time,
                    method=Attendance.Method.QR if idx % 2 == 0 else Attendance.Method.MEMBER_ID,
                    was_expired=m.status in {Member.Status.EXPIRED, Member.Status.SUSPENDED},
                    recorded_by=staff_user,
                )

        # 7. Supplement Store Categories, Products & Variants
        cat_specs = [
            ("Protein", "Whey isolates, blends, and plant proteins", 1),
            ("Creatine", "Micronized creatine monohydrate & HCL", 2),
            ("Pre-Workout", "Energy, pump, and focus formulas", 3),
            ("Accessories", "Shakers, lifting straps, belts, and wraps", 4),
        ]
        cats = {}
        for name, desc, order in cat_specs:
            cat, _ = Category.objects.get_or_create(
                name=name,
                defaults={"description": desc, "display_order": order},
            )
            cats[name] = cat

        if Product.objects.count() == 0:
            whey = Product.objects.create(
                category=cats["Protein"],
                name="Gold Standard 100% Whey",
                sku="WHEY-GS-BASE",
                brand="Optimum Nutrition",
                description="24g fast-digesting whey protein isolate blend per serving with 5.5g BCAAs.",
                price=Decimal("3299.00"),
                stock_quantity=0,
                low_stock_threshold=5,
            )
            v1 = ProductVariant.objects.create(
                product=whey, name="Double Rich Chocolate / 1kg", sku="WHEY-GS-CHOC-1KG",
                price_override=Decimal("3299.00"), stock_quantity=14, low_stock_threshold=5,
            )
            v2 = ProductVariant.objects.create(
                product=whey, name="Vanilla Ice Cream / 2kg", sku="WHEY-GS-VAN-2KG",
                price_override=Decimal("6199.00"), stock_quantity=3, low_stock_threshold=4,  # Low stock!
            )
            StockMovement.objects.create(product=whey, variant=v1, delta=14, balance_after=14, reason=StockMovement.Reason.INITIAL, note="Opening inventory", performed_by=admin_user)
            StockMovement.objects.create(product=whey, variant=v2, delta=3, balance_after=3, reason=StockMovement.Reason.INITIAL, note="Opening inventory", performed_by=admin_user)

            simple_products = [
                (cats["Protein"], "Iso-Pure Zero Carb Whey", "WHEY-ISO-1KG", "Dymatize", "25g pure whey isolate, zero sugar, lactose-friendly.", Decimal("4499.00"), 8, 4),
                (cats["Creatine"], "Micronized Creatine Monohydrate 250g", "CREA-MONO-250", "MuscleBlaze", "100% pure unflavored creatine monohydrate for strength & power.", Decimal("899.00"), 22, 6),
                (cats["Creatine"], "Creapure German Creatine 300g", "CREA-PURE-300", "Wellcore", "Ultra-pure Creapure grade creatine with lab certificate.", Decimal("1299.00"), 4, 5),  # Low stock!
                (cats["Pre-Workout"], "Ignite Surge Pre-Workout 300g", "PRE-IGN-300", "Akash Fitness Labs", "200mg caffeine, 6g L-Citrulline, 3.2g Beta-Alanine.", Decimal("1499.00"), 11, 5),
                (cats["Pre-Workout"], "Stim-Free Pump Matrix", "PRE-PUMP-250", "Akash Fitness Labs", "Night-friendly nitric oxide pump formula without caffeine.", Decimal("1399.00"), 2, 4),  # Low stock!
                (cats["Accessories"], "Pro Steel Shaker Bottle 700ml", "ACC-SHK-700", "Akash Fitness Gear", "Leak-proof stainless steel insulated shaker with mixing ball.", Decimal("699.00"), 28, 8),
                (cats["Accessories"], "Heavy Duty Lifting Straps (Pair)", "ACC-STRP-01", "Akash Fitness Gear", "Padded cotton wrist straps for deadlifts and heavy rows.", Decimal("449.00"), 16, 5),
            ]
            for cat, name, sku, brand, desc, price, qty, threshold in simple_products:
                p = Product.objects.create(
                    category=cat,
                    name=name,
                    sku=sku,
                    brand=brand,
                    description=desc,
                    price=price,
                    stock_quantity=qty,
                    low_stock_threshold=threshold,
                )
                StockMovement.objects.create(
                    product=p, delta=qty, balance_after=qty,
                    reason=StockMovement.Reason.INITIAL, note="Opening inventory", performed_by=admin_user,
                )

            # Seed one sample store order for demo member
            shaker = Product.objects.get(sku="ACC-SHK-700")
            order = Order.objects.create(
                user=member_user,
                member=demo_member,
                status=Order.Status.APPROVED,
                total_amount=shaker.price * 1,
                payment_method=Order.PaymentMethod.UPI_QR,
                utr_reference="ORDUTR998811",
                status_updated_by=admin_user,
            )
            OrderItem.objects.create(
                order=order, product=shaker, product_name=shaker.name,
                variant_name="", sku=shaker.sku, unit_price=shaker.price, quantity=1, line_total=shaker.price,
            )

        self.stdout.write(self.style.SUCCESS("Seed complete!"))
        self.stdout.write("  Admin login  : admin  / admin12345")
        self.stdout.write("  Staff login  : staff  / staff12345")
        self.stdout.write("  Member login : member / member12345")
