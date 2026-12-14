from decimal import Decimal

from django import forms

from marketplace.models import Category, Product, Review

INPUT = (
    'w-full px-4 py-2.5 rounded-lg border border-gray-300 bg-white text-gray-900 '
    'placeholder-gray-400 focus:ring-2 focus:ring-indigo-500 focus:border-transparent transition'
)
CHECKBOX = 'h-4 w-4 rounded border-gray-300 text-indigo-600 focus:ring-indigo-500'


class StyledFormMixin:
    """Give every widget the shared Tailwind input classes."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault('class', CHECKBOX)
            elif isinstance(widget, (forms.FileInput, forms.ClearableFileInput)):
                continue
            else:
                widget.attrs.setdefault('class', INPUT)
            if isinstance(widget, forms.Textarea):
                widget.attrs.setdefault('rows', 4)


class ProductForm(StyledFormMixin, forms.ModelForm):
    current_price = forms.DecimalField(label='Price (¥)', min_value=Decimal('0.01'), max_digits=10, decimal_places=2)

    class Meta:
        model = Product
        fields = [
            'name',
            'description',
            'product_type',
            'category',
            'current_price',
            'royalty_percentage',
            'condition',
            'condition_description',
            'clay_body',
            'glaze',
            'firing_technique',
            'makers_mark',
            'location',
            'dimensions',
            'weight',
            'digital_file',
        ]
        labels = {'royalty_percentage': 'Royalty on resales (%)'}
        widgets = {
            'description': forms.Textarea(attrs={'rows': 5, 'placeholder': 'Tell the story of this piece…'}),
            'condition_description': forms.Textarea(attrs={'rows': 3}),
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Celadon Tea Bowl'}),
            'glaze': forms.TextInput(attrs={'placeholder': 'e.g. Celadon, Tenmoku, Shino'}),
            'makers_mark': forms.TextInput(attrs={'placeholder': 'Stamp or signature on the base'}),
            'location': forms.TextInput(attrs={'placeholder': 'e.g. Kyoto, Japan'}),
            'dimensions': forms.TextInput(attrs={'placeholder': 'e.g. 12 × 12 × 8 cm'}),
            'weight': forms.TextInput(attrs={'placeholder': 'e.g. 450 g'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = Category.objects.filter(is_active=True)
        self.fields['category'].empty_label = 'Select category'
        self.fields['royalty_percentage'].min_value = 0
        self.fields['royalty_percentage'].max_value = 20
        self.fields['product_type'].widget.attrs['x-model'] = 'ptype'  # shows the file field for digital assets
        self.fields['digital_file'].label = 'Digital file (delivered to the buyer)'

    def clean_royalty_percentage(self):
        value = self.cleaned_data['royalty_percentage']
        if value is None or value < 0 or value > 20:
            raise forms.ValidationError('Royalty must be between 0 and 20%.')
        return value

    DIGITAL_EXT = ('.zip', '.pdf', '.stl', '.obj', '.png', '.jpg', '.jpeg', '.svg', '.txt')
    DIGITAL_MAX = 50 * 1024 * 1024

    def clean_digital_file(self):
        f = self.cleaned_data.get('digital_file')
        if f and hasattr(f, 'size'):
            if not f.name.lower().endswith(self.DIGITAL_EXT):
                raise forms.ValidationError('Allowed: ZIP, PDF, STL, OBJ, PNG, JPG, SVG or TXT.')
            if f.size > self.DIGITAL_MAX:
                raise forms.ValidationError('The file must be 50 MB or smaller.')
        return f

    def clean(self):
        data = super().clean()
        if data.get('product_type') == Product.TYPE_DIGITAL and not data.get('digital_file'):
            self.add_error('digital_file', 'Digital assets need a file that buyers can download.')
        return data


class ResaleForm(StyledFormMixin, forms.Form):
    current_price = forms.DecimalField(
        label='Resale Price (¥)', min_value=Decimal('0.01'), max_digits=10, decimal_places=2
    )
    condition = forms.ChoiceField(choices=[c for c in Product.CONDITION_CHOICES if c[0] != 'new'])
    condition_description = forms.CharField(label='Condition Details', required=False, widget=forms.Textarea)


class ReviewForm(StyledFormMixin, forms.ModelForm):
    rating = forms.IntegerField(min_value=1, max_value=5)

    class Meta:
        model = Review
        fields = ['rating', 'title', 'body']


class CategoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'slug', 'description', 'icon', 'is_active']
