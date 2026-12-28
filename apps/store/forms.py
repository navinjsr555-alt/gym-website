from django import forms

from .models import Order, Product, ProductVariant, StockMovement

INPUT_CLS = "block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
CHECK_CLS = "h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
FILE_CLS = "block w-full text-sm text-slate-700 file:mr-3 file:rounded-lg file:border-0 file:bg-indigo-50 file:px-3 file:py-2 file:text-xs file:font-semibold file:text-indigo-700 hover:file:bg-indigo-100"


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "category",
            "name",
            "sku",
            "brand",
            "description",
            "price",
            "stock_quantity",
            "low_stock_threshold",
            "image",
            "image_url",
            "is_active",
        ]
        widgets = {
            "category": forms.Select(attrs={"class": INPUT_CLS}),
            "name": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "e.g. Gold Standard Whey"}),
            "sku": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "e.g. WHEY-ON-2KG"}),
            "brand": forms.TextInput(attrs={"class": INPUT_CLS}),
            "description": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 3}),
            "price": forms.NumberInput(attrs={"class": INPUT_CLS, "step": "0.01", "min": "0"}),
            "stock_quantity": forms.NumberInput(attrs={"class": INPUT_CLS, "min": "0"}),
            "low_stock_threshold": forms.NumberInput(attrs={"class": INPUT_CLS, "min": "0"}),
            "image": forms.ClearableFileInput(attrs={"class": FILE_CLS}),
            "image_url": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "https://… or /static/… (optional)"}),
            "is_active": forms.CheckboxInput(attrs={"class": CHECK_CLS}),
        }


class ProductVariantForm(forms.ModelForm):
    class Meta:
        model = ProductVariant
        fields = ["name", "sku", "price_override", "stock_quantity", "low_stock_threshold", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "e.g. Double Chocolate / 2kg"}),
            "sku": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "e.g. WHEY-ON-CHOC-2KG"}),
            "price_override": forms.NumberInput(attrs={"class": INPUT_CLS, "step": "0.01", "min": "0"}),
            "stock_quantity": forms.NumberInput(attrs={"class": INPUT_CLS, "min": "0"}),
            "low_stock_threshold": forms.NumberInput(attrs={"class": INPUT_CLS, "min": "0"}),
            "is_active": forms.CheckboxInput(attrs={"class": CHECK_CLS}),
        }


class StockAdjustmentForm(forms.Form):
    direction = forms.ChoiceField(
        choices=[("add", "Add Stock (+)"), ("remove", "Deduct Stock (-)")],
        widget=forms.Select(attrs={"class": INPUT_CLS}),
    )
    quantity = forms.IntegerField(min_value=1, widget=forms.NumberInput(attrs={"class": INPUT_CLS, "min": 1}))
    reason = forms.ChoiceField(
        choices=[
            (StockMovement.Reason.RESTOCK, "Restock / Purchase"),
            (StockMovement.Reason.DAMAGE, "Damaged / Expired"),
            (StockMovement.Reason.ADJUSTMENT, "Manual Audit Adjustment"),
        ],
        widget=forms.Select(attrs={"class": INPUT_CLS}),
    )
    note = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "Batch / invoice / audit reason"}),
    )


class CheckoutForm(forms.Form):
    payment_method = forms.ChoiceField(
        choices=Order.PaymentMethod.choices,
        widget=forms.Select(attrs={"class": INPUT_CLS}),
    )
    utr_reference = forms.CharField(
        required=False,
        max_length=80,
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "UTR / ref if paid via UPI QR"}),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": INPUT_CLS, "rows": 2, "placeholder": "Pickup preference or note"}),
    )
