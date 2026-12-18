"""Password forms for the local editor, including an explicitly empty password."""
from django.contrib.admin import AdminSite
from django.contrib.admin.forms import AdminAuthenticationForm, AdminPasswordChangeForm
from django.contrib.auth import authenticate
from django.contrib.auth.views import PasswordChangeView
from django.core.exceptions import ValidationError
from django.urls import reverse


class LocalLoginForm(AdminAuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password"].required = False

    def clean(self):
        data = super().clean()
        # Django skips authentication for an empty string. Check it like any password.
        if data.get("username") and data.get("password") == "":
            self.user_cache = authenticate(self.request, username=data["username"], password="")
            if self.user_cache is None:
                raise self.get_invalid_login_error()
            self.confirm_login_allowed(self.user_cache)
        return data


class LocalPasswordChangeForm(AdminPasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("old_password", "new_password1", "new_password2"):
            self.fields[name].required = False
        self.fields["new_password1"].help_text = (
            "للدخول باسم المستخدم وحده، اترك حقلَي كلمة المرور الجديدة وتأكيدها فارغين."
        )
        self.fields["new_password2"].help_text = ""

    def validate_passwords(self, password1_field_name, password2_field_name):
        # Missing inputs are not a request to clear the password.
        for name in (password1_field_name, password2_field_name):
            if self.add_prefix(name) not in self.data:
                self.add_error(name, self.fields[name].error_messages["required"])
                return
        if self.cleaned_data.get(password1_field_name) != self.cleaned_data.get(password2_field_name):
            self.add_error(
                password2_field_name,
                ValidationError(self.error_messages["password_mismatch"], code="password_mismatch"),
            )


class LocalAdminSite(AdminSite):
    login_form = LocalLoginForm

    def password_change(self, request, extra_context=None):
        request.current_app = self.name
        return PasswordChangeView.as_view(
            form_class=LocalPasswordChangeForm,
            success_url=reverse("admin:password_change_done", current_app=self.name),
            extra_context={**self.each_context(request), **(extra_context or {})},
        )(request)
