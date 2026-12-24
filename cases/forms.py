from django import forms

from .models import Decision, Visitor


class ReviewForm(forms.Form):
    state = forms.ChoiceField(choices=Decision.State.choices)
    reason = forms.ChoiceField(choices=Decision.Reason.choices)
    revision = forms.IntegerField(
        min_value=0, max_value=2_147_483_647, widget=forms.HiddenInput
    )


class Filters(forms.Form):
    q = forms.RegexField(
        r"^[a-zA-Z0-9-]*$",
        required=False,
        max_length=24,
        label="Visitor ID",
        widget=forms.TextInput(attrs={"placeholder": "Search ID", "type": "search"}),
    )
    tier = forms.ChoiceField(
        required=False,
        choices=[("", "All risk levels"), *Visitor._meta.get_field("tier").choices],
    )
    state = forms.ChoiceField(
        required=False, choices=[("", "All statuses"), *Decision.State.choices]
    )
    sort = forms.ChoiceField(
        required=False,
        choices=[
            ("", "Highest score"),
            ("lowest", "Lowest score"),
            ("reference", "Visitor ID"),
        ],
    )
