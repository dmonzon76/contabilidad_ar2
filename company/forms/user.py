from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import Group, User

from company.models import CompanyUser


class CompanyUserForm(forms.ModelForm):
    """
    Edit an existing user's company association.
    """

    class Meta:
        model = CompanyUser
        fields = [
            "user",
            "role",
            "can_view_accounting",
            "can_edit_accounting",
            "can_view_fiscal",
            "can_edit_fiscal",
            "can_view_documents",
            "can_edit_documents",
            "is_active",
        ]


class ERPUserCreationForm(UserCreationForm):
    """
    Create a Django user and prepare their ERP role.
    """

    first_name = forms.CharField(
        max_length=150,
        required=True,
    )

    last_name = forms.CharField(
        max_length=150,
        required=True,
    )

    email = forms.EmailField(
        required=True,
    )

    company_role = forms.ChoiceField(
        choices=[
            ("DATAENTRY", "Data Entry"),
            ("VIEWER", "Viewer"),
            ("AUDITOR", "Auditor"),
            ("ACCOUNTANT", "Accountant"),
        ],
    )

    permission_group = forms.ModelChoiceField(
        queryset=Group.objects.none(),
        label="ERP Permission Group",
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
        ]

    def __init__(self, *args, **kwargs):
        allowed_groups = kwargs.pop(
            "allowed_groups",
            [],
        )

        super().__init__(*args, **kwargs)

        self.fields["permission_group"].queryset = Group.objects.filter(
            name__in=allowed_groups,
        ).order_by("name")

        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs["class"] = "form-select"
            else:
                field.widget.attrs["class"] = "form-control"
